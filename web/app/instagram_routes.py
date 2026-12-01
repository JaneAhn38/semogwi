"""인스타그램 API 라우트.

- GET  /api/instagram/status?jobId=...    계정 연결 상태 (토큰은 보내지 않음)
- GET  /api/instagram/connect             연결 버튼이 팝업으로 엽니다 → Facebook 로그인으로 보냄 (이 컴퓨터에서만)
- GET  /api/instagram/callback            Facebook이 돌려보내는 주소 (http://localhost:8000/api/instagram/callback 고정)
- POST /api/instagram/publish             게시 요청 → 202 {publishId, status: "queued"} (같은 requestId면 200, 처음 기록)
- GET  /api/instagram/publish/{id}        게시 진행 상태
- GET  /ig-media/<이름>.jpg               Meta가 내려받는 임시 JPEG (터널에서 접속 코드 없이)
오류: {"detail": {"code", "message"}}
"""

from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.datastructures import UploadFile as StarletteUploadFile

from . import access, instagram, instagram_publish, jobs

router = APIRouter(prefix="/api/instagram")


def _is_local(request: Request) -> bool:
    return access.is_local(access.hostname(request.headers.get("host", "")), request.headers)


def _result_page(ok: bool, message: str, origin: str = "", status_code: int = 200) -> HTMLResponse:
    """팝업에 보이는 결과 화면. 연 창(opener)에 결과를 알리는 일은 /instagram-callback.js가 합니다 (CSP: 인라인 스크립트 금지)."""
    title = "인스타그램 연결 완료" if ok else "인스타그램 연결 실패"
    html = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>{title}</title></head>
<body style="font-family:system-ui,sans-serif;padding:32px;line-height:1.6;color:#222;background:#fff">
<main id="instagram-result" data-result="{'connected' if ok else 'failed'}" data-origin="{escape(origin, quote=True)}"
 data-message="{escape(message, quote=True)}">
<h1 style="font-size:20px">{title}</h1><p>{escape(message)}</p>
<p style="color:#666;font-size:14px">이 창은 닫아도 돼요.</p></main>
<script src="/instagram-callback.js"></script></body></html>"""
    response = HTMLResponse(html, status_code=status_code)
    response.headers["Cache-Control"] = "no-store"
    return response


def _learn_public(request: Request) -> None:
    """팀원이 터널 주소로 쓰고 있으면 그 주소를 이미지 공개 주소로 기억합니다 (SEMOGWI_PUBLIC_URL이 없을 때)."""
    host = access.hostname(request.headers.get("host", ""))
    if access.via_tunnel(request.headers) and access.share_host(host):
        instagram.learn_public_host(host)


def _error(exc: instagram.InstagramError, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"detail": {"code": exc.code, "message": exc.message}},
                        status_code=getattr(exc, "http_status", status_code))


@router.get("/status")
async def instagram_status(request: Request, jobId: str = ""):
    _learn_public(request)
    await instagram.discover_public_url()
    job = jobs.load(jobId) if jobId else None
    return instagram.status(job, check_job=bool(jobId))


@router.post("/publish")
async def instagram_publish_start(request: Request):
    """multipart: jobId, approvalHash, requestId, caption, card-01 ~ card-05 (PNG)."""
    _learn_public(request)
    await instagram.discover_public_url()
    try:
        form = await request.form(max_files=len(instagram_publish.FRAMES), max_fields=10)
    except Exception:
        return _error(instagram_publish.PublishError("bad_request", "게시 요청 형식이 맞지 않아요. 카드는 5장까지 보낼 수 있어요."))
    text = {k: form.get(k) if isinstance(form.get(k), str) else "" for k in ("jobId", "approvalHash", "requestId", "caption")}
    files = {}
    for frame in instagram_publish.FRAMES:
        upload = form.get(frame)
        if isinstance(upload, StarletteUploadFile):
            files[frame] = await upload.read(instagram_publish.MAX_IMAGE_BYTES + 1)
    try:
        record, created = instagram_publish.start(text["jobId"].strip(), text["approvalHash"].strip(), text["requestId"].strip(),
                                                  text["caption"], files)
    except instagram.InstagramError as exc:
        return _error(exc)
    return JSONResponse({"publishId": record["publishId"], "status": record["status"]}, status_code=202 if created else 200)


@router.get("/publish/{publish_id}")
async def instagram_publish_status(publish_id: str):
    record = instagram_publish.get(publish_id)
    if record is None:
        return _error(instagram_publish.PublishError("publish_not_found", "게시 기록을 찾지 못했어요.", 404))
    return record


# Instagram(Meta 서버)이 이미지를 내려받는 주소. 터널에서도 접속 코드 없이 열립니다 (main.py local_only 참고).
# 이름은 추측할 수 없는 임의 값이고, 게시가 끝나면 파일을 지워 404가 됩니다.
media_router = APIRouter()


@media_router.get("/ig-media/ping")
async def ig_media_ping():
    return PlainTextResponse("ok")


@media_router.get("/ig-media/{name}")
async def ig_media(name: str):
    path = instagram_publish.media_path(name)
    if path is None:
        return PlainTextResponse("not found", status_code=404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/connect")
async def instagram_connect(request: Request):
    if not _is_local(request):
        return _result_page(False, "계정 연결은 웹앱을 켠 컴퓨터(localhost)에서만 할 수 있어요. 호스트 컴퓨터에서 연결해 주세요.", status_code=403)
    # 연결이 끝나면 결과를 알릴 원래 화면 주소 (127.0.0.1:8000 또는 localhost:8000). 로컬 Host만 여기까지 옵니다
    origin = f"http://{request.headers.get('host', '')}"
    try:
        url = instagram.login_url(instagram.new_state(origin))
    except instagram.InstagramError as exc:
        return _result_page(False, exc.message, origin, status_code=400)
    return RedirectResponse(url, status_code=303)


@router.get("/callback")
async def instagram_callback(request: Request, code: str = "", state: str = "", error: str = "", error_description: str = ""):
    if not _is_local(request):
        return _result_page(False, "계정 연결은 웹앱을 켠 컴퓨터에서만 할 수 있어요.", status_code=403)
    saved = instagram.take_state(state)
    if saved is None:
        return _result_page(False, "로그인 요청이 만료됐거나 맞지 않아요. 연결 버튼을 다시 눌러 주세요.", status_code=400)
    origin = saved["origin"]
    if error:
        reason = "로그인을 취소했어요." if error == "access_denied" else f"Facebook 로그인이 끝나지 않았어요. ({error_description[:200] or error})"
        return _result_page(False, reason, origin, status_code=400)
    if not code:
        return _result_page(False, "Facebook에서 로그인 코드를 받지 못했어요. 다시 시도해 주세요.", origin, status_code=400)
    try:
        async with instagram.connect_lock:
            result = await instagram.connect_with_code(code)
    except instagram.InstagramError as exc:
        return _result_page(False, exc.message, origin, status_code=400)
    who = f"@{result['username']}" if result["username"] else "인스타그램 계정"
    return _result_page(True, f"{who} 계정이 연결됐어요.", origin)
