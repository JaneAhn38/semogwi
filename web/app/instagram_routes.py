"""인스타그램 API 라우트 (1단계: status / connect / callback). 게시(publish)는 다음 단계.

- GET /api/instagram/status?jobId=...  계정 연결 상태 (토큰은 보내지 않음)
- GET /api/instagram/connect           연결 버튼이 팝업으로 엽니다 → Facebook 로그인으로 보냄 (이 컴퓨터에서만)
- GET /api/instagram/callback          Facebook이 돌려보내는 주소 (http://localhost:8000/api/instagram/callback 고정)
"""

from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import access, instagram, jobs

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


@router.get("/status")
async def instagram_status(jobId: str = ""):
    job = jobs.load(jobId) if jobId else None
    return instagram.status(job, check_job=bool(jobId))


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
