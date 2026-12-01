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
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx

ROOT = Path(__file__).resolve().parent.parent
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

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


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


def public_url() -> str:
    """Instagram이 이미지를 내려받을 공개 주소 (Cloudflare Tunnel). 게시 단계에서 씁니다."""
    return os.environ.get("SEMOGWI_PUBLIC_URL", "").strip().rstrip("/")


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


async def _get(client: httpx.AsyncClient, url: str, params: dict, step: str) -> dict:
    """GET 요청. 실패하면 Meta가 준 오류 문장만 꺼냅니다 (요청 주소에 토큰이 있어 예외 문장을 그대로 쓰지 않음)."""
    try:
        response = await client.get(url, params=params)
    except httpx.HTTPError:
        raise InstagramError("meta_unreachable", f"{step} 중에 Meta 서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.")
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code >= 400 or "error" in data:
        message = ((data.get("error") or {}).get("message") or "").strip()[:300]
        raise InstagramError("meta_error", f"{step}에 실패했어요." + (f" (Meta: {message})" if message else ""))
    return data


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
