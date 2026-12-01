"""인스타그램 게시 2단계: 승인된 카드 PNG 5장 → JPEG → 터널(/ig-media/)로 임시 공개 → 캐러셀 게시.

상태: queued → converting → uploading → publishing → done | failed
기록: web/data/instagram/publishes/<publishId>.json (토큰 없음)
임시 JPEG: web/data/instagram/media/<임의 이름>.jpg — 게시가 끝나면(성공·실패 모두) 지웁니다.

중복 게시 방지
- 같은 requestId로 다시 보내면 새로 게시하지 않고 처음 기록을 돌려줍니다 (네트워크 오류 뒤 다시 보내기).
- 같은 작업이 게시 중이면 publish_in_progress.
- media_publish(실제 게시)는 자동으로 다시 시도하지 않습니다.
"""

import asyncio
import io
import json
import os
import re
import secrets
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import instagram, jobs

FRAMES = ("card-01", "card-02", "card-03", "card-04", "card-05")
WIDTH, HEIGHT = 1080, 1350
MAX_IMAGE_BYTES = 10 * 1024 * 1024
CAPTION_MAX = 2200
HASHTAG_MAX = 30
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
PUBLISH_ID_RE = re.compile(r"^ig_[0-9a-f]{16}$")
MEDIA_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{43}\.jpg$")
HASHTAG_RE = re.compile(r"#[^\s#]+")
JPEG_QUALITY = 92
POLL_SECONDS = 3.0
POLL_TRIES = 40  # 컨테이너 준비를 최대 2분 기다림
MEDIA_MAX_AGE = 60 * 60  # 남아 있는 임시 JPEG는 1시간 뒤 지움
DONE_STATES = ("done", "failed")

# 테스트에서 줄입니다
poll_seconds = POLL_SECONDS
# 게시 중인 작업: publishId → asyncio.Task
_tasks: dict[str, asyncio.Task] = {}


class PublishError(instagram.InstagramError):
    def __init__(self, code: str, message: str, http_status: int = 400):
        super().__init__(code, message)
        self.http_status = http_status


def _now() -> str:
    return datetime.now(instagram.KST).isoformat(timespec="seconds")


def base_dir() -> Path:
    return instagram.config_path().parent / "instagram"


def records_dir() -> Path:
    return base_dir() / "publishes"


def media_dir() -> Path:
    return base_dir() / "media"


# ---------- 기록 ----------
def _write(record: dict) -> None:
    folder = records_dir()
    folder.mkdir(parents=True, exist_ok=True)
    record["updatedAt"] = _now()
    path = folder / f"{record['publishId']}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read(publish_id: str) -> dict | None:
    path = records_dir() / f"{publish_id}.json"
    if not PUBLISH_ID_RE.match(publish_id) or not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not record.get("done") and publish_id not in _tasks:
        # 서버가 다시 켜져 게시가 끊긴 경우. 이미 올라갔을 수도 있어 확인을 부탁합니다
        _finish(record, error=("interrupted", "서버가 다시 시작돼 게시가 중단됐어요. 인스타그램에 올라갔는지 확인한 뒤 다시 시도해 주세요."))
    return record


def _all() -> list[dict]:
    folder = records_dir()
    if not folder.is_dir():
        return []
    return [r for r in (_read(p.stem) for p in folder.glob("ig_*.json")) if r]


def public(record: dict) -> dict:
    keys = ("publishId", "jobId", "status", "done", "success", "mediaId", "permalink", "error", "createdAt", "updatedAt")
    return {k: record.get(k) for k in keys}


def get(publish_id: str) -> dict | None:
    record = _read(publish_id)
    return public(record) if record else None


def _finish(record: dict, *, media_id: str = "", permalink: str = "", error: tuple[str, str] | None = None,
            meta: dict | None = None) -> None:
    """meta: Meta 원본 오류(code·error_subcode·type·fbtrace_id·step 등). 원인 확인용으로 error.meta에 남깁니다."""
    detail = None
    if error:
        # stage: 실패한 단계 (queued·converting·uploading·publishing). publishing이면 실제 게시 요청을 보낸 뒤라
        # 올라갔을 수 있어, 화면이 실패로 지우지 않고 '결과 모름'으로 다룹니다 (static/instagram-live.js)
        detail = {"code": error[0], "message": error[1], "stage": record.get("status")}
        if meta:
            detail["meta"] = meta
    record.update(done=True, success=error is None, status="failed" if error else "done",
                  mediaId=media_id or None, permalink=permalink or None, error=detail)
    _write(record)


# ---------- 입력 검사 ----------
def png_size(data: bytes) -> tuple[int, int] | None:
    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def check_images(files: dict[str, bytes]) -> None:
    missing = [f for f in FRAMES if f not in files]
    if missing:
        raise PublishError("invalid_image", f"카드 이미지 5장이 모두 필요해요. 빠진 카드: {', '.join(missing)}")
    for frame in FRAMES:
        data = files[frame]
        if len(data) > MAX_IMAGE_BYTES:
            raise PublishError("invalid_image", f"{frame} 이미지가 10MB보다 커요.")
        size = png_size(data)
        if size is None:
            raise PublishError("invalid_image", f"{frame} 이미지가 PNG가 아니에요.")
        if size != (WIDTH, HEIGHT):
            raise PublishError("invalid_image", f"{frame} 이미지 크기가 {size[0]}×{size[1]}예요. 1080×1350이어야 해요.")


def check_caption(caption: str) -> None:
    if len(caption) > CAPTION_MAX:
        raise PublishError("caption_too_long", f"게시글이 {len(caption):,}자예요. {CAPTION_MAX:,}자까지 쓸 수 있어요.")
    tags = len(HASHTAG_RE.findall(caption))
    if tags > HASHTAG_MAX:
        raise PublishError("too_many_hashtags", f"해시태그가 {tags}개예요. {HASHTAG_MAX}개까지 쓸 수 있어요.")


def check_ready(job_id: str, approval_hash: str) -> dict:
    """계정·공개 주소·작업 승인 상태를 확인합니다. 통과하면 설정(토큰 포함)을 돌려줍니다."""
    state = instagram.status()
    if state["reason"] in ("not_configured", "not_connected", "bad_config"):
        raise PublishError("not_connected", "인스타그램 계정이 연결되지 않았어요. 호스트 컴퓨터에서 먼저 연결해 주세요.", 409)
    if state["reason"] == "token_expired":
        raise PublishError("token_expired", "인스타그램 연결이 만료됐어요. 호스트 컴퓨터에서 다시 연결해 주세요.", 409)
    if state["reason"] == "no_public_url":
        raise PublishError("no_public_url", "인스타그램이 이미지를 가져갈 공개 주소가 없어요. share.bat과 Cloudflare 터널을 켜 주세요.", 409)
    job = jobs.load(job_id)
    if job is None:
        raise PublishError("job_not_found", "카드뉴스 작업을 찾지 못했어요.", 404)
    reason = instagram.job_reason(job)
    if reason == "demo_job":
        raise PublishError("demo_job", "데모 작업은 인스타그램에 게시할 수 없어요.", 403)
    if reason == "not_approved":
        raise PublishError("not_approved", "디자인을 최종 승인한 뒤에 게시할 수 있어요.", 409)
    if approval_hash != job["preview"]["approvalHash"]:
        raise PublishError("stale_approval", "승인한 뒤에 카드가 바뀌었어요. 화면을 새로 고친 뒤 다시 시도해 주세요.", 409)
    return instagram.load_config()


# ---------- 시작 ----------
def start(job_id: str, approval_hash: str, request_id: str, caption: str, files: dict[str, bytes]) -> tuple[dict, bool]:
    """(기록, 새로 만들었는지). 같은 requestId면 처음 기록을 그대로 돌려줍니다."""
    if not REQUEST_ID_RE.match(request_id or ""):
        raise PublishError("bad_request", "requestId가 없거나 형식이 맞지 않아요.")
    records = _all()
    same = next((r for r in records if r.get("requestId") == request_id), None)
    if same:
        if same.get("jobId") != job_id:
            raise PublishError("bad_request", "다른 작업에서 쓴 requestId예요.")
        return public(same), False
    if any(r.get("jobId") == job_id and not r.get("done") for r in records):
        raise PublishError("publish_in_progress", "이 카드뉴스를 게시하고 있어요. 끝날 때까지 기다려 주세요.", 409)
    config = check_ready(job_id, approval_hash)
    check_caption(caption)
    check_images(files)
    record = {"publishId": f"ig_{secrets.token_hex(8)}", "requestId": request_id, "jobId": job_id,
              "approvalHash": approval_hash, "status": "queued", "done": False, "success": None,
              "mediaId": None, "permalink": None, "error": None, "createdAt": _now()}
    _write(record)
    _tasks[record["publishId"]] = asyncio.create_task(_run(record, config, caption, files))
    return public(record), True


# ---------- 진행 ----------
def _to_jpeg(png: bytes) -> bytes:
    from PIL import Image  # Pillow (requirements.txt)

    with Image.open(io.BytesIO(png)) as img:
        img.load()
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            flat = Image.new("RGB", rgba.size, (255, 255, 255))  # 투명한 곳은 흰 바탕
            flat.paste(rgba, mask=rgba.getchannel("A"))
        else:
            flat = img.convert("RGB")
    out = io.BytesIO()
    flat.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return out.getvalue()


def clean_old_media(now: float | None = None) -> None:
    folder = media_dir()
    if not folder.is_dir():
        return
    now = now or time.time()
    for path in folder.glob("*.jpg"):
        try:
            if now - path.stat().st_mtime > MEDIA_MAX_AGE:
                path.unlink()
        except OSError:
            pass


def media_path(name: str) -> Path | None:
    """/ig-media/<name>에서 내보낼 파일. 이름 규칙에 맞고 지금 있는 파일만."""
    if not MEDIA_NAME_RE.match(name):
        return None
    path = media_dir() / name
    return path if path.is_file() else None


async def _wait_ready(client, base: str, container: str, auth: dict, step: str) -> None:
    for _ in range(POLL_TRIES):
        data = await instagram._get(client, f"{base}/{container}", {"fields": "status_code,status", **auth}, step)
        code = data.get("status_code")
        if code in ("FINISHED", "PUBLISHED"):
            return
        if code in ("ERROR", "EXPIRED"):
            detail = str(data.get("status") or "").strip()[:200]
            raise PublishError("meta_error", f"{step}에 실패했어요." + (f" (Meta: {detail})" if detail else ""))
        await asyncio.sleep(poll_seconds)
    raise PublishError("meta_error", f"{step}이 너무 오래 걸려요. 잠시 뒤에 다시 시도해 주세요.")


async def _check_public(client, url: str) -> None:
    try:
        response = await client.get(f"{url}/ig-media/ping")
    except httpx.HTTPError:
        response = None
    if response is None or response.status_code != 200 or response.text != "ok":
        raise PublishError("no_public_url", "공개 주소(Cloudflare 터널)로 이 컴퓨터에 들어오지 못했어요. 터널과 share.bat이 켜져 있는지 확인해 주세요.")


async def _run(record: dict, config: dict, caption: str, files: dict[str, bytes]) -> None:
    saved: list[Path] = []
    try:
        record["status"] = "converting"
        _write(record)
        clean_old_media()
        folder = media_dir()
        folder.mkdir(parents=True, exist_ok=True)
        names = []
        for frame in FRAMES:
            jpeg = await asyncio.to_thread(_to_jpeg, files[frame])
            name = f"{secrets.token_urlsafe(32)}.jpg"
            path = folder / name
            path.write_bytes(jpeg)
            saved.append(path)
            names.append(name)

        record["status"] = "uploading"
        _write(record)
        base = instagram.graph_base(config)
        ig = str(config["igUserId"])
        auth = instagram.auth_params(config)
        url = instagram.public_url()
        record["publicUrl"] = url  # 기록 파일에만 (Meta가 이미지를 가져간 주소 확인용)
        async with httpx.AsyncClient(timeout=instagram.HTTP_TIMEOUT, transport=instagram.transport) as client:
            await _check_public(client, url)
            try:  # 24시간 게시 한도 미리 확인 (확인이 안 되면 그냥 진행)
                limit = (await instagram._get(client, f"{base}/{ig}/content_publishing_limit",
                                              {"fields": "quota_usage,config", **auth}, "게시 한도 확인")).get("data") or [{}]
                used, total = limit[0].get("quota_usage"), (limit[0].get("config") or {}).get("quota_total")
                if isinstance(used, int) and isinstance(total, int) and used >= total:
                    raise PublishError("rate_limited", f"오늘 게시 한도({total}개)를 다 썼어요. 내일 다시 시도해 주세요.")
            except instagram.InstagramError as exc:
                if exc.code in ("rate_limited", "token_expired"):
                    raise
            children = []
            for n, name in enumerate(names, 1):
                item = await instagram._request(client, "POST", f"{base}/{ig}/media",
                                                {"image_url": f"{url}/ig-media/{name}", "is_carousel_item": "true", **auth},
                                                f"{n}번째 이미지 올리기")
                children.append(str(item["id"]))
            for n, child in enumerate(children, 1):
                await _wait_ready(client, base, child, auth, f"{n}번째 이미지 준비")

            record["status"] = "publishing"
            _write(record)
            carousel = await instagram._request(client, "POST", f"{base}/{ig}/media",
                                                {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption, **auth},
                                                "슬라이드 묶기")
            await _wait_ready(client, base, str(carousel["id"]), auth, "슬라이드 준비")
            # 실제 게시. 다시 시도하지 않습니다 (두 번 올라갈 수 있음)
            published = await instagram._request(client, "POST", f"{base}/{ig}/media_publish",
                                                 {"creation_id": str(carousel["id"]), **auth}, "게시")
            media_id = str(published.get("id") or "")
            permalink = ""
            try:
                permalink = (await instagram._get(client, f"{base}/{media_id}", {"fields": "permalink", **auth}, "게시물 주소 확인")).get("permalink", "")
            except instagram.InstagramError:
                pass  # 게시는 됐음. 주소만 못 받음
        _finish(record, media_id=media_id, permalink=permalink)
    except instagram.InstagramError as exc:
        _finish(record, error=(exc.code, exc.message), meta=exc.meta)
    except Exception:  # 예상하지 못한 오류도 기록을 끝내 둡니다 (토큰이 들어갈 수 있는 예외 문장은 쓰지 않음)
        _finish(record, error=("meta_error", "게시 중에 알 수 없는 오류가 났어요. 인스타그램에 올라갔는지 확인한 뒤 다시 시도해 주세요."))
    finally:
        for path in saved:
            try:
                path.unlink()
            except OSError:
                pass
        _tasks.pop(record["publishId"], None)
