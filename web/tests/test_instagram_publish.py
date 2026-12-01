"""인스타그램 게시 2단계: publish / 진행 상태 / /ig-media/. Meta 서버에는 요청하지 않습니다 (httpx.MockTransport)."""

import io
import json
import time
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import access, instagram, instagram_publish, jobs
from app.main import app

TOKEN = "long-token-secret"
SECRET = "app-secret-value"
PUBLIC = "https://team.trycloudflare.com"
JOB_ID = "job-ok"
HASH = "approved-hash"


def png(w=1080, h=1350, mode="RGBA"):
    out = io.BytesIO()
    Image.new(mode, (w, h), (255, 200, 220, 255) if mode == "RGBA" else (255, 200, 220)).save(out, format="PNG")
    return out.getvalue()


PNG = png()
JOBS = {
    JOB_ID: {"demo": False, "preview": {"approved": True, "approvalHash": HASH}},
    "job-demo": {"demo": True, "preview": {"approved": True, "approvalHash": HASH}},
    "job-draft": {"demo": False, "preview": {"approved": False, "approvalHash": None}},
}


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SEMOGWI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SEMOGWI_PUBLIC_URL", PUBLIC)
    monkeypatch.setattr(instagram, "_learned_public_url", "")
    monkeypatch.setattr(instagram_publish, "poll_seconds", 0)
    monkeypatch.setattr(jobs, "load", lambda job_id: json.loads(json.dumps(JOBS[job_id])) if job_id in JOBS else None)
    (tmp_path / "instagram.json").write_text(json.dumps({
        "appId": "123", "appSecret": SECRET, "accessToken": TOKEN, "igUserId": "1784",
        "username": "semogwi_613", "tokenExpiresAt": "2099-01-01T00:00:00+09:00"}), encoding="utf-8")
    instagram_publish._tasks.clear()
    yield tmp_path


class FakeMeta:
    """가짜 Graph API. fail={"step": (status, error)}로 단계별 실패를 흉내 냅니다."""

    def __init__(self, fail=None, container_status="FINISHED", quota=(0, 100)):
        self.calls = []
        self.fail = fail or {}
        self.container_status = container_status
        self.quota = quota
        self.served = []
        self.n = 0

    def _err(self, step):
        status, error = self.fail[step]
        return httpx.Response(status, json={"error": error})

    def __call__(self, request: httpx.Request):
        path = request.url.path
        body = parse_qs(request.content.decode()) if request.method == "POST" else {}
        query = parse_qs(request.url.query.decode())
        self.calls.append((request.method, path, body, query))
        if request.url.host == "team.trycloudflare.com" and path == "/ig-media/ping":
            return httpx.Response(200, text="ok")
        if path.endswith("/content_publishing_limit"):
            return httpx.Response(200, json={"data": [{"quota_usage": self.quota[0], "config": {"quota_total": self.quota[1]}}]})
        if request.method == "POST" and path.endswith("/1784/media") and "is_carousel_item" in body:
            if "child" in self.fail:
                return self._err("child")
            name = body["image_url"][0].rsplit("/", 1)[1]
            path_on_disk = instagram_publish.media_path(name)
            assert path_on_disk is not None and path_on_disk.read_bytes()[:2] == b"\xff\xd8"  # 실제 JPEG가 공개 경로에 있음
            self.served.append(body["image_url"][0])
            self.n += 1
            return httpx.Response(200, json={"id": f"c{self.n}"})
        if request.method == "POST" and path.endswith("/1784/media"):
            return httpx.Response(200, json={"id": "carousel1"})
        if request.method == "POST" and path.endswith("/1784/media_publish"):
            if "publish" in self.fail:
                return self._err("publish")
            return httpx.Response(200, json={"id": "media99"})
        if path.endswith("/media99"):
            return httpx.Response(200, json={"permalink": "https://www.instagram.com/p/ABC/"})
        if request.method == "GET":  # 컨테이너 상태
            return httpx.Response(200, json={"status_code": self.container_status, "status": "Error: bad image" if self.container_status == "ERROR" else ""})
        return httpx.Response(404, json={"error": {"message": "unknown"}})

    def publishes(self):
        return [c for c in self.calls if c[1].endswith("/media_publish")]


def client():
    return TestClient(app, base_url="http://127.0.0.1:8000")


def form(job_id=JOB_ID, approval=HASH, request_id="req-12345678", caption="겨울 팝업 소식 #세모귀 #팝업", images=None):
    images = images if images is not None else {f: PNG for f in instagram_publish.FRAMES}
    data = {"jobId": job_id, "approvalHash": approval, "requestId": request_id, "caption": caption}
    files = {k: (f"{k}.png", v, "image/png") for k, v in images.items()}
    return {"data": data, "files": files}


def wait_done(c, publish_id):
    seen = []
    for _ in range(200):
        body = c.get(f"/api/instagram/publish/{publish_id}").json()
        if not seen or seen[-1] != body["status"]:
            seen.append(body["status"])
        if body["done"]:
            return body, seen
        time.sleep(0.02)
    raise AssertionError(f"게시가 끝나지 않음: {seen}")


def test_publish_success(setup, monkeypatch):
    meta = FakeMeta()
    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(meta))
    with client() as c:
        r = c.post("/api/instagram/publish", **form())
        assert r.status_code == 202
        body = r.json()
        assert body["status"] == "queued" and body["publishId"].startswith("ig_")
        result, _ = wait_done(c, body["publishId"])
    assert result["success"] is True and result["status"] == "done" and result["error"] is None
    assert result["mediaId"] == "media99" and result["permalink"] == "https://www.instagram.com/p/ABC/"
    # 5장 → 캐러셀 → 게시 1번
    assert len(meta.served) == 5 and all(u.startswith(f"{PUBLIC}/ig-media/") for u in meta.served)
    carousel = next(c for c in meta.calls if c[0] == "POST" and c[1].endswith("/1784/media") and "media_type" in c[2])
    assert carousel[2]["media_type"] == ["CAROUSEL"] and carousel[2]["children"] == ["c1,c2,c3,c4,c5"]
    assert carousel[2]["caption"] == ["겨울 팝업 소식 #세모귀 #팝업"]
    assert len(meta.publishes()) == 1 and meta.publishes()[0][2]["creation_id"] == ["carousel1"]
    # POST는 토큰을 주소가 아니라 본문으로
    assert all(TOKEN not in str(q) for m, _, _, q in meta.calls if m == "POST")
    # 임시 JPEG는 지워짐, 기록에 토큰 없음
    assert list(instagram_publish.media_dir().glob("*.jpg")) == []
    for path in instagram_publish.records_dir().glob("*.json"):
        assert TOKEN not in path.read_text(encoding="utf-8") and SECRET not in path.read_text(encoding="utf-8")


def test_same_request_id_does_not_post_twice(setup, monkeypatch):
    meta = FakeMeta()
    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(meta))
    with client() as c:
        first = c.post("/api/instagram/publish", **form()).json()
        wait_done(c, first["publishId"])
        again = c.post("/api/instagram/publish", **form())
        assert again.status_code == 200 and again.json()["publishId"] == first["publishId"]
        assert again.json()["status"] == "done"
        other_job = c.post("/api/instagram/publish", **form(job_id="job-draft"))
        assert other_job.status_code == 400 and other_job.json()["detail"]["code"] == "bad_request"
    assert len(meta.publishes()) == 1


def test_publish_in_progress(setup):
    instagram_publish._write({"publishId": "ig_0000000000000001", "requestId": "req-other-1", "jobId": JOB_ID,
                              "status": "uploading", "done": False, "success": None, "mediaId": None, "permalink": None, "error": None})
    instagram_publish._tasks["ig_0000000000000001"] = object()
    with client() as c:
        r = c.post("/api/instagram/publish", **form())
    assert r.status_code == 409 and r.json()["detail"]["code"] == "publish_in_progress"


@pytest.mark.parametrize("kwargs, status, code", [
    ({"job_id": "job-demo"}, 403, "demo_job"),
    ({"job_id": "job-draft"}, 409, "not_approved"),
    ({"job_id": "nope"}, 404, "job_not_found"),
    ({"approval": "old-hash"}, 409, "stale_approval"),
    ({"request_id": "x"}, 400, "bad_request"),
    ({"caption": "가" * 2201}, 400, "caption_too_long"),
    ({"caption": " ".join(f"#태그{i}" for i in range(31))}, 400, "too_many_hashtags"),
])
def test_publish_rejects(setup, kwargs, status, code):
    with client() as c:
        r = c.post("/api/instagram/publish", **form(**kwargs))
    assert r.status_code == status and r.json()["detail"]["code"] == code and r.json()["detail"]["message"]
    assert not instagram_publish.records_dir().exists() or not list(instagram_publish.records_dir().glob("*.json"))


@pytest.mark.parametrize("images, words", [
    ({f: PNG for f in instagram_publish.FRAMES[:4]}, "card-05"),
    ({**{f: PNG for f in instagram_publish.FRAMES}, "card-03": png(1080, 1080)}, "1080×1080"),
    ({**{f: PNG for f in instagram_publish.FRAMES}, "card-02": b"not a png"}, "PNG가 아니"),
])
def test_publish_rejects_bad_images(setup, images, words):
    with client() as c:
        r = c.post("/api/instagram/publish", **form(images=images))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "invalid_image" and words in r.json()["detail"]["message"]


def test_publish_needs_connection_and_public_url(setup, monkeypatch):
    with client() as c:
        monkeypatch.delenv("SEMOGWI_PUBLIC_URL")
        r = c.post("/api/instagram/publish", **form())
        assert r.status_code == 409 and r.json()["detail"]["code"] == "no_public_url"
        (setup / "instagram.json").write_text(json.dumps({"appId": "123", "appSecret": SECRET}), encoding="utf-8")
        r = c.post("/api/instagram/publish", **form())
        assert r.status_code == 409 and r.json()["detail"]["code"] == "not_connected"


@pytest.mark.parametrize("meta, code", [
    (FakeMeta(container_status="ERROR"), "meta_error"),
    (FakeMeta(fail={"child": (400, {"code": 190, "message": "Error validating access token"})}), "token_expired"),
    (FakeMeta(fail={"publish": (400, {"code": 4, "error_subcode": 2207042, "message": "limit"})}), "rate_limited"),
    (FakeMeta(quota=(100, 100)), "rate_limited"),
])
def test_publish_failures_are_recorded(setup, monkeypatch, meta, code):
    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(meta))
    with client() as c:
        body = c.post("/api/instagram/publish", **form()).json()
        result, _ = wait_done(c, body["publishId"])
    assert result["status"] == "failed" and result["success"] is False and result["error"]["code"] == code
    assert TOKEN not in json.dumps(result)
    assert list(instagram_publish.media_dir().glob("*.jpg")) == []  # 실패해도 임시 JPEG는 지움


def test_meta_raw_error_fields_are_recorded(setup, monkeypatch, caplog):
    blocked = {"message": "API access blocked.", "type": "OAuthException", "code": 200, "error_subcode": 2207050,
               "is_transient": False, "fbtrace_id": "AbC123trace"}
    meta = FakeMeta(fail={"child": (400, blocked)})
    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(meta))
    with caplog.at_level("WARNING", logger="semogwi.instagram"), client() as c:
        result, _ = wait_done(c, c.post("/api/instagram/publish", **form()).json()["publishId"])
    raw = result["error"]["meta"]
    assert result["error"]["code"] == "meta_error"
    assert raw == {"step": "1번째 이미지 올리기", "httpStatus": 400, "code": 200, "error_subcode": 2207050,
                   "type": "OAuthException", "is_transient": False, "fbtrace_id": "AbC123trace", "message": "API access blocked."}
    assert "AbC123trace" in caplog.text and TOKEN not in caplog.text and SECRET not in caplog.text
    saved = next(instagram_publish.records_dir().glob("*.json")).read_text(encoding="utf-8")
    assert f"{PUBLIC}" in saved and TOKEN not in saved and SECRET not in saved


def test_unreachable_tunnel_fails_before_upload(setup, monkeypatch):
    meta = FakeMeta()

    def handler(request):
        if request.url.path == "/ig-media/ping":
            return httpx.Response(502, text="bad gateway")
        return meta(request)

    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(handler))
    with client() as c:
        result, _ = wait_done(c, c.post("/api/instagram/publish", **form()).json()["publishId"])
    assert result["error"]["code"] == "no_public_url" and meta.served == []


def test_interrupted_record_reports_failed(setup):
    instagram_publish._write({"publishId": "ig_00000000000000aa", "requestId": "req-old-123", "jobId": JOB_ID,
                              "status": "publishing", "done": False, "success": None, "mediaId": None, "permalink": None, "error": None})
    with client() as c:
        body = c.get("/api/instagram/publish/ig_00000000000000aa").json()
        assert body["status"] == "failed" and body["error"]["code"] == "interrupted"
        assert c.get("/api/instagram/publish/ig_nope").status_code == 404


def test_jpeg_conversion_flattens_alpha():
    jpeg = instagram_publish._to_jpeg(png())
    with Image.open(io.BytesIO(jpeg)) as img:
        assert img.format == "JPEG" and img.mode == "RGB" and img.size == (1080, 1350)


# ---------- /ig-media/ 와 터널 ----------
@pytest.fixture
def share_on(monkeypatch):
    monkeypatch.setattr(access, "SETTINGS", access.Settings(True, ("*.trycloudflare.com",), "share-code-123"))


def test_ig_media_open_through_tunnel_without_code(setup, share_on):
    folder = instagram_publish.media_dir()
    folder.mkdir(parents=True)
    name = "A" * 43 + ".jpg"
    (folder / name).write_bytes(b"\xff\xd8jpeg")
    headers = {"cf-ray": "abc"}
    with TestClient(app, base_url=PUBLIC, follow_redirects=False) as c:  # 접속 코드 쿠키 없음
        r = c.get(f"/ig-media/{name}", headers=headers)
        assert r.status_code == 200 and r.content == b"\xff\xd8jpeg" and r.headers["content-type"] == "image/jpeg"
        assert c.get("/ig-media/ping", headers=headers).text == "ok"
        assert c.get("/ig-media/" + "B" * 43 + ".jpg", headers=headers).status_code == 404
        for sneaky in ("/ig-media/../instagram.json", "/ig-media/%2e%2e%2finstagram.json", "/ig-media/..%5cinstagram.json"):
            r = c.get(sneaky, headers=headers)
            assert r.status_code in (303, 404) and SECRET not in r.text  # 설정 파일은 절대 안 나감
        # 나머지는 그대로 접속 코드가 필요함
        assert c.get("/api/instagram/status", headers=headers).status_code == 401
        assert c.post("/ig-media/" + name, headers=headers).status_code in (401, 405)
        assert c.get("/", headers=headers).status_code == 303


def test_public_url_found_from_cloudflared_log(setup, monkeypatch):
    """share.bat이 켠 cloudflared: 상태 주소가 안 되면 기록 파일의 마지막 주소를 씁니다."""
    monkeypatch.delenv("SEMOGWI_PUBLIC_URL")
    log = setup / "cloudflared.log"
    log.write_text("INF Requesting new quick Tunnel on trycloudflare.com...\n"
                   "INF |  https://old-one.trycloudflare.com  |\n"
                   "INF |  https://new-two-three.trycloudflare.com  |\n"
                   "INF see https://evil.example.com/x\n", encoding="utf-8")
    monkeypatch.setenv("SEMOGWI_TUNNEL_METRICS", "127.0.0.1:1")  # 닫힌 포트 → 기록 파일로
    monkeypatch.setenv("SEMOGWI_TUNNEL_LOG", str(log))
    with client() as c:
        body = c.get("/api/instagram/status").json()
    assert instagram.public_url() == "https://new-two-three.trycloudflare.com" and body["reason"] == ""


def test_watch_tunnel_prints_address_and_problems(setup, monkeypatch, capsys):
    """share.bat 서버 창: 429 같은 실패 줄을 알리고, 주소가 생기면 바로 출력하고 ping을 확인합니다."""
    import asyncio
    monkeypatch.delenv("SEMOGWI_PUBLIC_URL")
    log = setup / "cloudflared.log"
    log.write_text("INF Requesting new quick Tunnel on trycloudflare.com...\n"
                   "quick tunnel provisioning failed with status 429: [10000] Tunnelstore request failed\n", encoding="utf-8")
    monkeypatch.setenv("SEMOGWI_SHARE", "1")
    monkeypatch.delenv("SEMOGWI_TUNNEL_METRICS", raising=False)  # Windows는 닫힌 포트 응답이 느려 기록 파일만 씀
    monkeypatch.setenv("SEMOGWI_TUNNEL_LOG", str(log))
    assert instagram.tunnel_watch_enabled()
    pinged = []

    async def fake_check(url, *a, **k):
        pinged.append(url)
        return True

    monkeypatch.setattr(instagram, "check_tunnel", fake_check)

    async def run():
        task = asyncio.create_task(instagram.watch_tunnel(interval=0.01))
        await asyncio.sleep(0.2)
        with log.open("a", encoding="utf-8") as f:
            f.write("INF |  https://fresh-tunnel-name.trycloudflare.com  |\n")
        await asyncio.sleep(0.3)
        task.cancel()

    asyncio.run(run())
    out = capsys.readouterr().out
    assert "status 429" in out and "요청 제한" in out
    assert "터널 공개 주소: https://fresh-tunnel-name.trycloudflare.com" in out and "/ig-media/ping: ok" in out
    assert out.count("터널 공개 주소") == 1 and pinged == ["https://fresh-tunnel-name.trycloudflare.com"]


def test_public_url_env_wins_over_tunnel_log(setup, monkeypatch):
    log = setup / "cloudflared.log"
    log.write_text("https://other.trycloudflare.com\n", encoding="utf-8")
    monkeypatch.setenv("SEMOGWI_TUNNEL_LOG", str(log))
    with client() as c:
        c.get("/api/instagram/status")
    assert instagram.public_url() == PUBLIC


def test_public_url_learned_from_tunnel(setup, share_on, monkeypatch):
    monkeypatch.delenv("SEMOGWI_PUBLIC_URL")
    assert instagram.status()["reason"] == "no_public_url"
    with TestClient(app, base_url="https://abc-def.trycloudflare.com") as c:
        c.cookies.set(access.COOKIE, access._token())
        c.get("/api/instagram/status", headers={"cf-ray": "abc"})
    assert instagram.public_url() == "https://abc-def.trycloudflare.com"
    assert instagram.status()["reason"] == ""
