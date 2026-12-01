"""인스타그램 연결 1단계: status / connect / callback. Meta 서버에는 요청하지 않습니다 (httpx.MockTransport)."""

import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app import instagram
from app.main import app

TOKEN_SHORT = "short-token"
TOKEN_LONG = "long-token-secret"
SECRET = "app-secret-value"


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SEMOGWI_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SEMOGWI_PUBLIC_URL", raising=False)
    instagram._states.clear()
    yield tmp_path


def write_config(tmp_path, **values):
    (tmp_path / "instagram.json").write_text(json.dumps({"appId": "123", "appSecret": SECRET, **values}), encoding="utf-8")


def read_config(tmp_path):
    return json.loads((tmp_path / "instagram.json").read_text(encoding="utf-8"))


def client(host="127.0.0.1"):
    return TestClient(app, base_url=f"http://{host}:8000", follow_redirects=False)


def graph(scopes=None, pages=None, calls=None):
    """가짜 Meta Graph API."""
    scopes = scopes if scopes is not None else list(instagram.SCOPES)
    pages = pages if pages is not None else [
        {"id": "p1", "name": "다른 페이지"},
        {"id": "p2", "name": "세모귀", "instagram_business_account": {"id": "1784", "username": "semogwi_613"}},
    ]

    def handler(request: httpx.Request):
        q = parse_qs(request.url.query.decode())
        if calls is not None:
            calls.append((request.url.path, q))
        path = request.url.path
        if path.endswith("/oauth/access_token") and "code" in q:
            assert q["redirect_uri"] == [instagram.REDIRECT_URI] and q["client_secret"] == [SECRET]
            return httpx.Response(200, json={"access_token": TOKEN_SHORT, "expires_in": 3600})
        if path.endswith("/oauth/access_token"):
            assert q["grant_type"] == ["fb_exchange_token"] and q["fb_exchange_token"] == [TOKEN_SHORT]
            return httpx.Response(200, json={"access_token": TOKEN_LONG, "expires_in": 5184000})
        if path.endswith("/debug_token"):
            return httpx.Response(200, json={"data": {"is_valid": True, "scopes": scopes, "expires_at": 1801000000}})
        if path.endswith("/me/accounts"):
            assert q["access_token"] == [TOKEN_LONG] and q["appsecret_proof"]
            return httpx.Response(200, json={"data": pages})
        return httpx.Response(404, json={"error": {"message": "unknown"}})

    return httpx.MockTransport(handler)


def start_login(c):
    r = c.get("/api/instagram/connect")
    assert r.status_code == 303
    url = urlparse(r.headers["location"])
    q = parse_qs(url.query)
    assert url.netloc == "www.facebook.com" and url.path.endswith("/dialog/oauth")
    assert q["redirect_uri"] == [instagram.REDIRECT_URI] and q["client_id"] == ["123"]
    assert "instagram_content_publish" in q["scope"][0]
    return q["state"][0]


# ---------- status ----------
def test_status_not_configured_with_empty_template(data_dir):
    write_config(data_dir, appId="", appSecret="")
    body = client().get("/api/instagram/status").json()
    assert body == {"connected": False, "username": "", "canPublish": False, "reason": "not_configured", "tokenExpiresAt": None}


def test_status_not_connected_then_never_leaks_token(data_dir):
    write_config(data_dir)
    assert client().get("/api/instagram/status").json()["reason"] == "not_connected"
    write_config(data_dir, accessToken=TOKEN_LONG, igUserId="1784", username="semogwi_613", tokenExpiresAt="2099-01-01T00:00:00+09:00")
    r = client().get("/api/instagram/status")
    body = r.json()
    assert body["connected"] and body["username"] == "semogwi_613" and body["reason"] == "no_public_url"
    assert TOKEN_LONG not in r.text and SECRET not in r.text


def test_status_expired_and_job_checks(data_dir, monkeypatch):
    write_config(data_dir, accessToken=TOKEN_LONG, igUserId="1784", username="semogwi_613", tokenExpiresAt="2000-01-01T00:00:00+09:00")
    body = client().get("/api/instagram/status").json()
    assert body["reason"] == "token_expired" and not body["connected"]
    write_config(data_dir, accessToken=TOKEN_LONG, igUserId="1784", username="semogwi_613", tokenExpiresAt="2099-01-01T00:00:00+09:00")
    monkeypatch.setenv("SEMOGWI_PUBLIC_URL", "https://x.trycloudflare.com")
    assert client().get("/api/instagram/status").json()["canPublish"] is True
    assert client().get("/api/instagram/status?jobId=nope").json()["reason"] == "job_not_found"
    assert instagram.status({"demo": True}, check_job=True)["reason"] == "demo_job"
    assert instagram.status({"demo": False, "preview": {"approved": False}}, check_job=True)["reason"] == "not_approved"
    ok = instagram.status({"demo": False, "preview": {"approved": True, "approvalHash": "h"}}, check_job=True)
    assert ok["canPublish"] and ok["reason"] == ""


def test_status_bad_json(data_dir):
    (data_dir / "instagram.json").write_text("{appId: 1,}", encoding="utf-8")
    assert client().get("/api/instagram/status").json()["reason"] == "bad_config"


def test_config_with_notepad_bom(data_dir):
    (data_dir / "instagram.json").write_text(json.dumps({"appId": "123", "appSecret": SECRET}), encoding="utf-8-sig")
    assert client().get("/api/instagram/status").json()["reason"] == "not_connected"


# ---------- connect ----------
def test_connect_requires_app_keys(data_dir):
    write_config(data_dir, appSecret="")
    r = client().get("/api/instagram/connect")
    assert r.status_code == 400 and "appSecret" in r.text


def test_connect_blocked_through_tunnel(data_dir):
    write_config(data_dir)
    r = client().get("/api/instagram/connect", headers={"cf-ray": "abc"})
    assert r.status_code in (401, 403)  # 공유 모드가 꺼져 있으면 403(로컬 전용), 켜져 있어도 연결은 막힘
    assert "location" not in r.headers


def test_connect_blocked_for_teammate_with_access_code(data_dir, monkeypatch):
    """공유 모드에서 접속 코드를 넣은 팀원도 연결·콜백은 못 함 (게시는 다음 단계에서 허용)."""
    from app import access
    write_config(data_dir)
    monkeypatch.setattr(access, "SETTINGS", access.Settings(True, ("*.trycloudflare.com",), "share-code-123"))
    with TestClient(app, base_url="https://team.trycloudflare.com", follow_redirects=False) as c:
        c.cookies.set(access.COOKIE, access._token())
        headers = {"cf-ray": "abc"}
        r = c.get("/api/instagram/connect", headers=headers)
        assert r.status_code == 403 and "location" not in r.headers and "호스트 컴퓨터" in r.text
        assert c.get("/api/instagram/callback?code=a&state=b", headers=headers).status_code == 403
        assert c.get("/api/instagram/status", headers=headers).json()["reason"] == "not_connected"  # 상태는 볼 수 있음


def test_connect_uses_config_id_when_set(data_dir):
    write_config(data_dir, configId="999")
    q = parse_qs(urlparse(client().get("/api/instagram/connect").headers["location"]).query)
    assert q["config_id"] == ["999"] and "scope" not in q


# ---------- callback ----------
def test_full_flow_from_127_to_localhost(data_dir, monkeypatch):
    write_config(data_dir)
    calls = []
    monkeypatch.setattr(instagram, "transport", graph(calls=calls))
    state = start_login(client("127.0.0.1"))  # 웹앱은 127.0.0.1로 열려 있어도
    r = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}")  # 콜백은 localhost로 옴
    assert r.status_code == 200 and "@semogwi_613" in r.text
    assert 'data-origin="http://127.0.0.1:8000"' in r.text and "/instagram-callback.js" in r.text
    assert TOKEN_LONG not in r.text and SECRET not in r.text
    saved = read_config(data_dir)
    assert saved["appId"] == "123" and saved["appSecret"] == SECRET  # 사람이 넣은 값은 그대로
    assert saved["accessToken"] == TOKEN_LONG and saved["igUserId"] == "1784" and saved["username"] == "semogwi_613"
    assert saved["pageName"] == "세모귀" and saved["tokenExpiresAt"].endswith("+09:00")
    status = client().get("/api/instagram/status").json()
    assert status["connected"] and status["username"] == "semogwi_613"
    # state는 한 번만 쓸 수 있음
    again = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}")
    assert again.status_code == 400 and "다시" in again.text


def test_callback_rejects_unknown_state(data_dir, monkeypatch):
    write_config(data_dir)
    monkeypatch.setattr(instagram, "transport", graph())
    r = client("localhost").get("/api/instagram/callback?code=abc&state=forged")
    assert r.status_code == 400 and "accessToken" not in read_config(data_dir)


def test_callback_expired_state(data_dir, monkeypatch):
    write_config(data_dir)
    state = start_login(client())
    instagram._states[state]["created"] -= instagram.STATE_TTL + 1
    r = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}")
    assert r.status_code == 400


def test_callback_user_cancelled(data_dir):
    write_config(data_dir)
    state = start_login(client())
    r = client("localhost").get(f"/api/instagram/callback?error=access_denied&state={state}")
    assert r.status_code == 400 and "취소" in r.text and "accessToken" not in read_config(data_dir)


def test_callback_missing_permission(data_dir, monkeypatch):
    write_config(data_dir)
    monkeypatch.setattr(instagram, "transport", graph(scopes=["instagram_basic", "pages_show_list"]))
    state = start_login(client())
    r = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}")
    assert r.status_code == 400 and "instagram_content_publish" in r.text and "accessToken" not in read_config(data_dir)


def test_callback_no_linked_instagram(data_dir, monkeypatch):
    write_config(data_dir)
    monkeypatch.setattr(instagram, "transport", graph(pages=[{"id": "p1", "name": "세모귀"}]))
    state = start_login(client())
    r = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}")
    assert r.status_code == 400 and "프로페셔널" in r.text


def test_callback_meta_error_hides_token(data_dir, monkeypatch):
    write_config(data_dir)

    def handler(request):
        return httpx.Response(400, json={"error": {"message": "Invalid verification code format."}})

    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(handler))
    state = start_login(client())
    r = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}")
    assert r.status_code == 400 and "Invalid verification code" in r.text and SECRET not in r.text


def test_callback_network_error_hides_secret(data_dir, monkeypatch):
    write_config(data_dir)

    def handler(request):
        raise httpx.ConnectError(f"failed {request.url}")

    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(handler))
    state = start_login(client())
    r = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}")
    assert r.status_code == 400 and "인터넷" in r.text and SECRET not in r.text


def test_callback_blocked_through_tunnel(data_dir):
    write_config(data_dir)
    state = start_login(client())
    r = client("localhost").get(f"/api/instagram/callback?code=abc&state={state}", headers={"cf-ray": "abc"})
    assert r.status_code in (401, 403) and state in instagram._states  # state를 쓰지 않음
