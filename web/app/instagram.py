"""인스타그램 계정 연결 (Instagram API with Facebook Login, 개발 모드로 우리 계정에만 게시).

설정·토큰은 web/data/instagram.json 한 곳에만 둡니다 (web/data/는 .gitignore). 브라우저에는 토큰을 보내지 않습니다.
- 사람이 직접 넣는 값: appId, appSecret (메모장으로)
- 서버가 연결 뒤 채우는 값: accessToken(장기 사용자 토큰), tokenExpiresAt, igUserId, username, pageId, pageName, connectedAt
- 선택 값: graphVersion (기본 DEFAULT_GRAPH_VERSION), configId (Facebook 로그인 구성 ID를 쓰고 싶을 때만)

연결 흐름: /api/instagram/connect → Facebook 로그인 → /api/instagram/callback (localhost:8000 고정)
- 웹앱을 127.0.0.1:8000으로 열어도 콜백은 localhost:8000으로 옵니다. 두 주소는 쿠키가 따로라,
  state를 쿠키가 아니라 서버 메모리에 한 번만 쓸 수 있게 보관합니다 (10분).
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("semogwi.instagram")
DEFAULT_GRAPH_VERSION = "v24.0"
REDIRECT_URI = "http://localhost:8000/api/instagram/callback"
SCOPES = ("instagram_basic", "instagram_content_publish", "pages_show_list", "pages_read_engagement", "business_management")
REQUIRED_SCOPES = ("instagram_basic", "instagram_content_publish", "pages_show_list")
STATE_TTL = 10 * 60
HTTP_TIMEOUT = 20.0
KST = timezone(timedelta(hours=9))

# 테스트에서 httpx.MockTransport로 바꿉니다 (실제 Meta 서버에 요청하지 않게)
transport: httpx.AsyncBaseTransport | None = None


class InstagramError(Exception):
    """화면에 그대로 보여 줄 수 있는 문장과 코드. 토큰·시크릿을 넣지 않습니다."""

    def __init__(self, code: str, message: str, meta: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.meta = meta  # Meta 원본 오류의 code·error_subcode·type·fbtrace_id 등 (토큰 없음)


# ---------- 설정 파일 ----------
def config_path() -> Path:
    return Path(os.environ.get("SEMOGWI_DATA_DIR", ROOT / "data")) / "instagram.json"


def load_config() -> dict:
    path = config_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))  # 메모장이 BOM을 붙여 저장해도 읽습니다
    except (OSError, ValueError):
        raise InstagramError("bad_config", "web/data/instagram.json을 읽지 못했어요. 따옴표·쉼표를 확인해 주세요.")
    return data if isinstance(data, dict) else {}


def save_config(data: dict) -> None:
    """사람이 넣은 값(appId, appSecret 등)은 그대로 두고 덮어씁니다. 중간에 끊겨도 파일이 깨지지 않게 바꿔치기합니다."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _app_keys(config: dict) -> tuple[str, str]:
    return str(config.get("appId") or "").strip(), str(config.get("appSecret") or "").strip()


def configured(config: dict) -> bool:
    app_id, secret = _app_keys(config)
    return bool(app_id and secret)


def graph_base(config: dict) -> str:
    version = str(config.get("graphVersion") or DEFAULT_GRAPH_VERSION).strip()
    return f"https://graph.facebook.com/{version}"


# ---------- 상태 ----------
def _expires(config: dict) -> datetime | None:
    value = config.get("tokenExpiresAt")
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


_learned_public_url = ""


def public_url() -> str:
    """Instagram이 이미지를 내려받을 공개 주소 (Cloudflare Tunnel, https만).
    SEMOGWI_PUBLIC_URL이 있으면 그 값, 없으면 터널로 들어온 인스타그램 API 요청의 주소를 기억해 씁니다."""
    value = os.environ.get("SEMOGWI_PUBLIC_URL", "").strip().rstrip("/") or _learned_public_url
    return value if value.startswith("https://") else ""


def learn_public_host(host: str) -> None:
    """터널(허용한 공개 주소)로 들어온 요청의 주소를 기억합니다. 확인은 부르는 쪽(access.share_host)이 합니다."""
    global _learned_public_url
    _learned_public_url = f"https://{host}"


QUICK_TUNNEL_RE = re.compile(r"https://([a-z0-9-]+\.trycloudflare\.com)\b")


async def discover_public_url() -> None:
    """share.bat이 켠 cloudflared의 공개 주소를 찾아 기억합니다 (SEMOGWI_PUBLIC_URL이 없을 때).
    1) cloudflared 상태 주소(SEMOGWI_TUNNEL_METRICS)의 /quicktunnel  2) cloudflared 기록 파일(SEMOGWI_TUNNEL_LOG)의 마지막 주소.
    share.bat이 두 값을 정합니다. 없으면 아무것도 하지 않습니다."""
    if os.environ.get("SEMOGWI_PUBLIC_URL", "").strip():
        return
    metrics = os.environ.get("SEMOGWI_TUNNEL_METRICS", "").strip()
    if metrics:
        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                host = str((await client.get(f"http://{metrics}/quicktunnel")).json().get("hostname") or "")
            if QUICK_TUNNEL_RE.fullmatch(f"https://{host}"):
                learn_public_host(host)
                return
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
    log = os.environ.get("SEMOGWI_TUNNEL_LOG", "").strip()
    if log:
        try:
            with open(log, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 256 * 1024))
                found = QUICK_TUNNEL_RE.findall(f.read().decode("utf-8", errors="replace"))
        except OSError:
            found = []
        if found:
            learn_public_host(found[-1])


TUNNEL_PROBLEM_RE = re.compile(r"(quick tunnel provisioning failed[^\r\n]*|status 429[^\r\n]*|Tunnel not found|"
                               r"failed to (?:request|connect)[^\r\n]*|no recent network activity)", re.IGNORECASE)


def _tunnel_log_tail(size: int = 64 * 1024) -> str:
    path = os.environ.get("SEMOGWI_TUNNEL_LOG", "").strip()
    if not path:
        return ""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - size))
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def tunnel_watch_enabled() -> bool:
    """share.bat이 켠 서버(공유 모드 + cloudflared 기록 위치)에서만 감시합니다."""
    return os.environ.get("SEMOGWI_SHARE") == "1" and bool(
        os.environ.get("SEMOGWI_TUNNEL_LOG", "").strip() or os.environ.get("SEMOGWI_TUNNEL_METRICS", "").strip())


async def check_tunnel(url: str, tries: int = 20, delay: float = 3.0) -> bool:
    """공개 주소로 /ig-media/ping을 열어 봅니다 (새 터널은 DNS가 퍼질 때까지 몇 초 걸려 여러 번 시도)."""
    for n in range(tries):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(f"{url}/ig-media/ping")
            if response.status_code == 200 and response.text == "ok":
                return True
        except httpx.HTTPError:
            pass
        if n + 1 < tries:
            await asyncio.sleep(delay)
    return False


def _say(text: str) -> None:
    print(f"  [share] {text}", flush=True)


async def watch_tunnel(interval: float = 3.0) -> None:
    """share.bat으로 켠 서버 창에 터널 주소를 바로 보여 줍니다. 주소가 바뀌면(터널을 다시 켜면) 다시 출력하고,
    cloudflared 기록에 실패(요청 제한 429 등)가 보이면 그 줄을 알려 줍니다."""
    announced, last_problem, waited, warned = "", "", 0.0, False
    while True:
        try:
            await discover_public_url()
            url = public_url()
            if url and url != announced:
                announced, warned = url, False
                _say("=" * 60)
                _say(f"터널 공개 주소: {url}")
                _say(f"팀원 접속: {url}  (접속 코드 필요)")
                _say("=" * 60)
                ok = await check_tunnel(url)
                _say(f"/ig-media/ping: {'ok — 인스타그램이 이미지를 가져갈 수 있어요' if ok else '응답 없음 — 터널 창을 확인해 주세요'}")
            elif not url:
                problems = TUNNEL_PROBLEM_RE.findall(_tunnel_log_tail())
                if problems and problems[-1] != last_problem:
                    last_problem = problems[-1]
                    hint = " (Cloudflare 요청 제한 — 터널 창이 잠시 뒤 자동으로 다시 시도해요)" if "429" in last_problem else ""
                    _say(f"터널 문제: {last_problem.strip()[:200]}{hint}")
                waited += interval
                if waited >= 60 and not warned:
                    warned = True
                    _say("1분이 지나도 터널 주소가 없어요. 'semogwi tunnel' 창이나 data\\cloudflared.log를 확인해 주세요.")
        except asyncio.CancelledError:
            raise
        except Exception:  # 감시가 서버를 멈추게 하지 않음
            log.exception("터널 감시 오류")
        await asyncio.sleep(interval)


def job_reason(job: dict | None) -> str:
    if job is None:
        return "job_not_found"
    if job.get("demo"):
        return "demo_job"
    preview = job.get("preview") or {}
    if not (preview.get("approved") and preview.get("approvalHash")):
        return "not_approved"
    return ""


def status(job: dict | None = None, check_job: bool = False, now: datetime | None = None) -> dict:
    """{connected, username, canPublish, reason, tokenExpiresAt}. 토큰·시크릿은 돌려주지 않습니다."""
    now = now or datetime.now(timezone.utc)
    try:
        config = load_config()
    except InstagramError as exc:
        return {"connected": False, "username": "", "canPublish": False, "reason": exc.code, "tokenExpiresAt": None}
    expires = _expires(config)
    connected = bool(configured(config) and config.get("accessToken") and config.get("igUserId"))
    if not configured(config):
        reason = "not_configured"
    elif not connected:
        reason = "not_connected"
    elif expires and expires <= now:
        reason, connected = "token_expired", False
    elif check_job and job_reason(job):
        reason = job_reason(job)
    elif not public_url():
        reason = "no_public_url"
    else:
        reason = ""
    return {"connected": connected, "username": config.get("username", "") if connected else "",
            "canPublish": connected and not reason, "reason": reason,
            "tokenExpiresAt": config.get("tokenExpiresAt") if config.get("accessToken") else None}


# ---------- OAuth state (서버 메모리, 한 번만 사용) ----------
_states: dict[str, dict] = {}


def _prune(now: float) -> None:
    for key in [k for k, v in _states.items() if now - v["created"] > STATE_TTL]:
        del _states[key]


def new_state(return_origin: str) -> str:
    now = time.monotonic()
    _prune(now)
    state = secrets.token_urlsafe(24)
    _states[state] = {"created": now, "origin": return_origin}
    return state


def take_state(state: str) -> dict | None:
    """맞는 state면 꺼내서 지웁니다 (재사용 불가). 없거나 10분이 지났으면 None."""
    _prune(time.monotonic())
    return _states.pop(state, None) if state else None


def login_url(state: str) -> str:
    config = load_config()
    if not configured(config):
        raise InstagramError("not_configured", "web/data/instagram.json에 appId와 appSecret을 먼저 넣어 주세요.")
    app_id, _ = _app_keys(config)
    params = {"client_id": app_id, "redirect_uri": REDIRECT_URI, "state": state, "response_type": "code"}
    if config.get("configId"):
        params["config_id"] = str(config["configId"])
    else:
        params["scope"] = ",".join(SCOPES)
    version = graph_base(config).rsplit("/", 1)[1]
    return f"https://www.facebook.com/{version}/dialog/oauth?{urlencode(params)}"


# ---------- Graph API ----------
def _proof(token: str, secret: str) -> str:
    return hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()


RATE_LIMIT_CODES = {4, 17, 32, 613}
RATE_LIMIT_SUBCODES = {2207042}  # 24시간 게시 한도 초과
TOKEN_ERROR_CODES = {190}


META_ERROR_FIELDS = ("code", "error_subcode", "type", "is_transient", "error_user_title", "fbtrace_id")


def meta_details(data: dict, step: str, http_status: int | None = None) -> dict:
    """원인 확인용으로 남길 Meta 원본 오류 필드 (Meta가 돌려준 값만, 요청·토큰은 넣지 않음)."""
    error = data.get("error") if isinstance(data.get("error"), dict) else {}
    details = {"step": step, "httpStatus": http_status}
    details.update({k: error.get(k) for k in META_ERROR_FIELDS})
    details["message"] = str(error.get("message") or "")[:300] or None
    return {k: v for k, v in details.items() if v is not None}


def meta_error(data: dict, step: str, http_status: int | None = None) -> InstagramError:
    error = data.get("error") or {}
    message = (error.get("error_user_msg") or error.get("message") or "").strip()[:300]
    suffix = f" (Meta: {message})" if message else ""
    details = meta_details(data, step, http_status)
    log.warning("Meta API 오류: %s", json.dumps(details, ensure_ascii=False))
    if error.get("code") in TOKEN_ERROR_CODES:
        return InstagramError("token_expired", "인스타그램 연결이 만료됐어요. 호스트 컴퓨터에서 계정을 다시 연결해 주세요." + suffix, details)
    if error.get("code") in RATE_LIMIT_CODES or error.get("error_subcode") in RATE_LIMIT_SUBCODES:
        return InstagramError("rate_limited", "인스타그램 게시 한도에 걸렸어요. 잠시 뒤에 다시 시도해 주세요." + suffix, details)
    return InstagramError("meta_error", f"{step}에 실패했어요." + suffix, details)


async def _request(client: httpx.AsyncClient, method: str, url: str, params: dict, step: str) -> dict:
    """Meta에 요청합니다. 실패하면 Meta가 준 오류 문장만 꺼냅니다 (요청에 토큰이 있어 예외 문장을 그대로 쓰지 않음).
    POST는 토큰을 주소가 아니라 본문(form)으로 보냅니다."""
    try:
        if method == "POST":
            response = await client.post(url, data=params)
        else:
            response = await client.get(url, params=params)
    except httpx.HTTPError:
        raise InstagramError("meta_unreachable", f"{step} 중에 Meta 서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.")
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if response.status_code >= 400 or "error" in data:
        raise meta_error(data, step, response.status_code)
    return data


async def _get(client: httpx.AsyncClient, url: str, params: dict, step: str) -> dict:
    return await _request(client, "GET", url, params, step)


def auth_params(config: dict) -> dict:
    """게시 요청에 붙이는 토큰 + appsecret_proof (서버 안에서만 씀)."""
    token = str(config.get("accessToken") or "")
    _, secret = _app_keys(config)
    return {"access_token": token, "appsecret_proof": _proof(token, secret)}


async def connect_with_code(code: str, now: datetime | None = None) -> dict:
    """콜백에서 받은 code → 단기 토큰 → 장기 토큰 → 페이지에 연결된 인스타그램 계정 찾기 → instagram.json에 저장."""
    now = now or datetime.now(timezone.utc)
    config = load_config()
    if not configured(config):
        raise InstagramError("not_configured", "web/data/instagram.json에 appId와 appSecret을 먼저 넣어 주세요.")
    app_id, secret = _app_keys(config)
    base = graph_base(config)
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, transport=transport) as client:
        short = await _get(client, f"{base}/oauth/access_token",
                           {"client_id": app_id, "client_secret": secret, "redirect_uri": REDIRECT_URI, "code": code},
                           "로그인 코드 확인")
        long = await _get(client, f"{base}/oauth/access_token",
                          {"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": secret,
                           "fb_exchange_token": short.get("access_token", "")},
                          "장기 토큰 받기")
        token = long.get("access_token", "")
        if not token:
            raise InstagramError("meta_error", "장기 토큰을 받지 못했어요. 다시 연결해 주세요.")
        debug = (await _get(client, f"{base}/debug_token", {"input_token": token, "access_token": f"{app_id}|{secret}"},
                            "토큰 확인")).get("data") or {}
        missing = [s for s in REQUIRED_SCOPES if s not in (debug.get("scopes") or [])]
        if missing:
            raise InstagramError("missing_permission", f"허용되지 않은 권한이 있어요: {', '.join(missing)}. 연결할 때 모든 권한을 허용해 주세요.")
        pages = (await _get(client, f"{base}/me/accounts",
                            {"fields": "id,name,instagram_business_account{id,username}", "limit": 100,
                             "access_token": token, "appsecret_proof": _proof(token, secret)},
                            "페이지 목록 확인")).get("data") or []
    linked = [p for p in pages if (p.get("instagram_business_account") or {}).get("id")]
    if not linked:
        raise InstagramError("no_instagram_account",
                             "연결된 인스타그램 프로페셔널 계정을 찾지 못했어요. 로그인할 때 세모귀 페이지와 인스타그램 계정을 모두 선택해 주세요.")
    wanted = str(config.get("username") or "").lstrip("@").lower()  # 다시 연결할 때는 원래 계정을 우선
    page = next((p for p in linked if p["instagram_business_account"].get("username", "").lower() == wanted), linked[0])
    account = page["instagram_business_account"]
    expires_at = debug.get("expires_at") or 0
    if expires_at:
        expires = datetime.fromtimestamp(int(expires_at), timezone.utc)
    elif long.get("expires_in"):
        expires = now + timedelta(seconds=int(long["expires_in"]))
    else:
        expires = None  # 만료 없음 (Meta가 만료 시각을 주지 않음)
    config = load_config()  # 그사이 사람이 파일을 고쳤을 수 있어 다시 읽고 연결 값만 바꿉니다
    config.update({"accessToken": token, "tokenExpiresAt": expires.astimezone(KST).isoformat(timespec="seconds") if expires else None,
                   "igUserId": str(account["id"]), "username": account.get("username", ""),
                   "pageId": str(page.get("id", "")), "pageName": page.get("name", ""),
                   "connectedAt": now.astimezone(KST).isoformat(timespec="seconds")})
    save_config(config)
    return {"username": config["username"], "pageName": config["pageName"], "accounts": len(linked)}


# 콜백 두 번(새로고침 등)이 동시에 파일을 쓰지 않게 합니다
connect_lock = asyncio.Lock()
