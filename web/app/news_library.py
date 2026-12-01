"""귀여운 소식 설정 자료 보관함. 사용자가 입력 화면에 적은 설정(newsSetting)과 첨부 이미지를 이름을 붙여 저장하고 다시 씁니다.

캐릭터 소개의 조사 자료 보관함(research_library.py)과 같은 방식을 따릅니다.
- 저장 위치: data/news-settings/<자료 id>/record.json + images/<번호>.<확장자> (작업 파일과 같은 JSON 방식, 별도 데이터베이스 없음)
- 자료 id와 이미지 파일 이름은 서버가 정합니다. 자료 이름은 record.json의 name 필드일 뿐이라 이름을 바꿔도 경로가 바뀌지 않습니다.
- 자료 이름과 카드뉴스 제목(setting.title)은 따로입니다. 이름을 바꿔도 제목은 그대로입니다.
- 조사 자료 보관함과 섞이지 않게 폴더를 나눕니다 (data/research ↔ data/news-settings).
- AI를 부르지 않습니다. 필수 칸이 비어 있어도(초안) 저장합니다. 형식·글자 수만 news.clean_setting으로 확인합니다.
- 불러오기는 아직 시작하지 않은 작업(draft)에만 합니다. 저장한 이미지를 그 작업의 이미지로 복사하고 표지 연결을 다시 잇습니다.
- 팀 예시 설정(web/fixtures/news)은 읽기 전용 '예시'로 함께 보여 줍니다 (이름 변경·덮어쓰기·삭제 없음).
"""

import copy
import json
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from . import jobs, news
from .research_library import clean_name

DIR = Path(os.environ.get("SEMOGWI_DATA_DIR", Path(__file__).resolve().parent.parent / "data")) / "news-settings"
FORMAT = "semogwi-news-setting"
VERSION = 1
ID_RE = re.compile(r"^[0-9a-f]{32}$")
EXAMPLE_PREFIX = "example:"  # 팀 예시 설정의 id 앞머리 (예: example:semogwi-winter-popup)
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


class LibraryError(ValueError):
    """화면에 그대로 보여 주는 보관함 오류 (예: 시작한 작업에는 불러올 수 없음)."""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _dir(save_id: str) -> Path:
    if not ID_RE.match(save_id or ""):
        raise KeyError(save_id)
    return DIR / save_id


def _read(save_id: str) -> dict:
    try:
        return json.loads((_dir(save_id) / "record.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise KeyError(save_id) from None


def _write_record(folder: Path, record: dict) -> None:
    tmp = folder / "record.tmp"
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(folder / "record.json")


def _summary(record: dict) -> dict:
    setting = record.get("setting") or {}
    main = (setting.get("characters") or [{}])[0]
    return {
        "id": record["id"], "source": record.get("source", "saved"), "name": record.get("name") or "",
        "title": setting.get("title", ""),  # 카드뉴스 제목 (자료 이름과 따로)
        "infoType": setting.get("infoType", ""), "kinds": setting.get("kinds", []), "mainName": main.get("name", ""),
        "createdAt": record.get("createdAt", ""), "updatedAt": record.get("updatedAt", ""),
        "imageCount": len(record.get("images", [])), "hasCover": "0" in (record.get("links") or {}),
        "missing": news.missing(news.clean_setting(setting)) if setting else [],  # 초안이면 비어 있는 필수 칸 (안내용)
    }


def _examples() -> list[dict]:
    return [{"id": f"{EXAMPLE_PREFIX}{e['id']}", "source": "example", "name": e["name"], "setting": e["setting"], "images": [], "links": {}}
            for e in news.examples()]


def items() -> list[dict]:
    """저장한 자료(최근 수정 순) + 팀 예시(읽기 전용)."""
    saved = []
    if DIR.is_dir():
        for folder in DIR.iterdir():
            if folder.is_dir() and ID_RE.match(folder.name):
                try:
                    saved.append(_read(folder.name))
                except KeyError:
                    continue
    saved.sort(key=lambda r: r.get("updatedAt", ""), reverse=True)
    return [_summary(r) for r in saved] + [_summary(r) for r in _examples()]


# ---------- 저장 ----------
def _snapshot(job: dict, folder: Path) -> tuple[dict, list[dict], dict]:
    """작업의 설정 자료와 보이는 이미지(표지·굿즈 등)를 folder/images에 복사합니다. (setting, images, links)"""
    try:
        setting = news.clean_setting(job.get("newsSetting") or {})
    except news.SettingError as e:
        raise LibraryError(str(e)) from None
    images_dir = folder / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    images, key_of = [], {}
    for n, asset in enumerate([a for a in job["assets"] if not a.get("removed")], 1):
        source = jobs.uploads_dir(job["id"]) / f"{asset['id']}{asset['ext']}"
        if asset["ext"] not in IMAGE_EXTS or not source.is_file():
            continue
        key = str(n)
        shutil.copyfile(source, images_dir / f"{key}{asset['ext']}")
        entry = {"key": key, "file": f"{key}{asset['ext']}", "cutoutFile": None, "cutout": None,
                 **{k: asset.get(k) for k in ("name", "ext", "mime", "rights", "source")},
                 "useVariant": asset.get("useVariant") if asset.get("useVariant") in ("original", "cutout") else "original"}
        cut = jobs.cutout_path(job["id"], asset)
        if cut and cut.is_file() and (asset.get("cutout") or {}).get("status") == "done":
            shutil.copyfile(cut, images_dir / f"{key}-cutout.png")
            entry["cutoutFile"] = f"{key}-cutout.png"
            entry["cutout"] = {k: asset["cutout"].get(k) for k in ("version", "model", "stats")}  # stats: 렌더러가 피사체 위치를 맞출 때 씀
        images.append(entry)
        key_of[asset["id"]] = key
    # 캐릭터 칸의 그림 연결(assetId)은 작업마다 달라서, 저장할 때는 이미지 번호로 바꿔 둡니다
    links = {}
    for i, character in enumerate(setting["characters"]):
        if character.get("assetId") in key_of:
            links[str(i)] = key_of[character["assetId"]]
        character["assetId"] = ""
    return setting, images, links


def _build(job: dict, record: dict, target: Path, now: str | None = None) -> dict:
    """임시 폴더에 새 내용을 만든 뒤 target으로 바꿉니다 (덮어쓰기 중 실패해도 예전 자료가 남게).

    now: 새로 저장할 때 처음 저장 시각과 같은 값 (이미지를 복사하는 사이 초가 넘어가도 createdAt = updatedAt)."""
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / f".tmp-{uuid.uuid4().hex}"
    tmp.mkdir()
    try:
        setting, images, links = _snapshot(job, tmp)
        record.update(setting=setting, images=images, links=links, updatedAt=now or _now())
        _write_record(tmp, record)
        old = None
        if target.exists():
            old = DIR / f".old-{uuid.uuid4().hex}"
            target.rename(old)
        tmp.rename(target)
        if old:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return record


def _default_name(job: dict) -> str:
    title = ((job.get("newsSetting") or {}).get("title") or "").strip()
    return clean_name(title) or "이름 없는 설정 자료"


def save_new(job: dict, name: str = "") -> dict:
    """현재 입력 내용을 새 자료로 저장합니다 ('저장' · '다른 이름으로 저장')."""
    save_id = uuid.uuid4().hex
    now = _now()
    record = {"format": FORMAT, "version": VERSION, "id": save_id, "name": clean_name(name) or _default_name(job), "createdAt": now, "jobId": job["id"]}
    return _summary(_build(job, record, DIR / save_id, now))


def overwrite(save_id: str, job: dict) -> dict:
    """기존 자료를 지금 입력 내용으로 덮어씁니다. 자료 이름과 처음 저장한 날짜는 그대로 둡니다."""
    record = _read(save_id)
    return _summary(_build(job, {**record, "jobId": job["id"]}, _dir(save_id)))


def rename(save_id: str, name: str) -> dict:
    """자료 이름만 바꿉니다 (카드뉴스 제목·이미지 경로는 그대로). 빈 이름이면 바꾸지 않습니다."""
    name = clean_name(name)
    if not name:
        raise LibraryError("자료 이름을 적어 주세요")
    record = _read(save_id)
    record.update(name=name, updatedAt=_now())
    _write_record(_dir(save_id), record)
    return _summary(record)


def delete(save_id: str) -> None:
    folder = _dir(save_id)
    _read(save_id)  # 없으면 KeyError
    shutil.rmtree(folder)


# ---------- 불러오기 ----------
def load_into(job_id: str, save_id: str) -> dict:
    """저장한 자료(또는 팀 예시)를 시작 전 작업에 불러옵니다. 지금 있던 이미지는 목록에서 빼고(파일은 작업 폴더에 남음),
    저장한 이미지를 새 이미지로 복사한 뒤 표지 연결을 다시 잇습니다. AI를 부르지 않습니다."""
    job = jobs.load(job_id)
    if job is None:
        raise KeyError(job_id)
    if job["state"] != "draft":
        raise LibraryError("이미 시작한 작업에는 불러올 수 없어요. '새 카드뉴스'에서 불러와 주세요")
    if save_id.startswith(EXAMPLE_PREFIX):
        record = next((r for r in _examples() if r["id"] == save_id), None)
        if record is None:
            raise KeyError(save_id)
        folder = None
    else:
        record = _read(save_id)
        folder = _dir(save_id) / "images"
    for asset in job["assets"]:
        asset["removed"] = True
    jobs.uploads_dir(job_id).mkdir(parents=True, exist_ok=True)
    id_of = {}
    for image in record.get("images", [])[: jobs.MAX_ASSETS]:
        path = folder / image["file"] if folder else None
        if not path or not path.is_file():
            continue
        asset = jobs.new_asset(job_id, image.get("name") or image["file"], path.read_bytes(), image["ext"], image["mime"],
                               image.get("rights") or jobs.UNCHECKED, image.get("source") or "")
        cut = folder / image["cutoutFile"] if image.get("cutoutFile") else None
        if cut and cut.is_file():
            info = image.get("cutout") or {}
            version = info.get("version") or 1
            name = f"{asset['id']}-cutout-{version}.png"
            shutil.copyfile(cut, jobs.uploads_dir(job_id) / name)
            asset["cutout"] = {"status": "done", "file": name, "version": version, "model": info.get("model"), "stats": info.get("stats"),
                               "error": None, "pendingModel": None}
            asset["useVariant"] = image.get("useVariant", "original")
        job["assets"].append(asset)
        id_of[image["key"]] = asset["id"]
    jobs.save(job)
    setting = copy.deepcopy(record["setting"])
    for index, key in (record.get("links") or {}).items():
        if index.isdigit() and int(index) < len(setting.get("characters", [])):
            setting["characters"][int(index)]["assetId"] = id_of.get(key, "")
    return jobs.set_news_setting(job_id, setting)
