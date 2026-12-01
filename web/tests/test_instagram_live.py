"""게시 화면의 실제 API 어댑터(static/instagram-live.js) 테스트 (2026-12-01). 실제 Meta 서버와 인스타그램에는 요청하지 않습니다.

1) 어댑터 동작: Node로 instagram-live.js를 불러와 가짜 fetch로 서버 응답(202·200·409·500, 진행 상태)을 흉내 냅니다 (Node가 없으면 건너뜀).
2) 서버 연동: 어댑터가 보내는 multipart 형식 그대로(UUID requestId, card-01~05) 서버 API에 보내고, Meta는 가짜 응답(MockTransport)으로 끝까지 게시합니다.
3) 화면 연결: 데모 작업은 Mock, 실제 작업은 live, 실패를 Mock 성공으로 바꾸지 않음.
"""

import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

from app import instagram, instagram_publish

STATIC = Path(__file__).resolve().parent.parent / "static"
NODE = shutil.which("node")

HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[2], "utf8");

function load(hostname, routes) {
  const calls = [];
  const sandbox = {
    location: { hostname }, URL, FormData, Blob, console,
    setTimeout: (fn) => { Promise.resolve().then(fn); return 0; },  // 진행 상태 확인을 기다리지 않음
    setInterval, clearInterval,
    fetch: async (url, init = {}) => {
      const method = (init.method || "GET").toUpperCase();
      calls.push({ method, url, form: init.body instanceof FormData ? [...init.body.keys()] : null,
        requestId: init.body instanceof FormData ? init.body.get("requestId") : null });
      const route = routes(method, url, calls);
      if (route === "throw") throw new TypeError("Failed to fetch");
      return new Response(JSON.stringify(route.body), { status: route.status, headers: { "Content-Type": "application/json" } });
    },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return { api: sandbox.window.SemogwiInstagramApi, calls };
}

const images = Array.from({ length: 5 }, () => new Blob([new Uint8Array([137, 80, 78, 71])], { type: "image/png" }));
const args = (extra = {}) => ({ jobId: "job1", approvalHash: "hash1", requestId: "3f2b9c1e-1111-4abc-8def-1234567890ab", images, caption: "본문 #세모귀", ...extra });

function progress(statuses, final) {
  let n = 0;
  return (method, url) => {
    if (method === "POST") return { status: 202, body: { publishId: "ig_0123456789abcdef", status: "queued" } };
    const status = statuses[Math.min(n++, statuses.length - 1)];
    if (status === "done") return { status: 200, body: { publishId: "ig_0123456789abcdef", status: "done", done: true, success: true, permalink: "https://www.instagram.com/p/ABC/", error: null } };
    if (status === "failed") return { status: 200, body: { publishId: "ig_0123456789abcdef", status: "failed", done: true, success: false, error: final } };
    return { status: 200, body: { publishId: "ig_0123456789abcdef", status, done: false, success: null } };
  };
}

(async () => {
  const out = {};
  const statusOf = async (body, host = "127.0.0.1") => load(host, () => ({ status: 200, body })).api.status("job1");
  out.notConfigured = await statusOf({ connected: false, username: "", canPublish: false, reason: "not_configured" });
  out.noTunnel = await statusOf({ connected: true, username: "semogwi", canPublish: false, reason: "no_public_url" });
  out.ready = await statusOf({ connected: true, username: "semogwi", canPublish: true, reason: "" });
  out.remote = await statusOf({ connected: false, username: "", canPublish: false, reason: "not_connected" }, "team.trycloudflare.com");

  const lines = [];
  let t = load("127.0.0.1", progress(["converting", "uploading", "publishing", "done"]));
  out.success = await t.api.publish(args({ onProgress: (x) => lines.push(x) }));
  out.successLines = lines;
  out.successPost = t.calls.find((c) => c.method === "POST");

  t = load("127.0.0.1", (method) => method === "POST" ? { status: 200, body: { publishId: "ig_0123456789abcdef", status: "done" } }
    : { status: 200, body: { status: "done", done: true, success: true, permalink: "https://www.instagram.com/p/ABC/" } });
  out.reused = await t.api.publish(args());

  const reject = async (status, code, message = "서버 문장") => load("127.0.0.1", () => ({ status, body: { detail: { code, message } } })).api.publish(args());
  out.notConnected = await reject(409, "not_connected");
  out.noPublicUrl = await reject(409, "no_public_url");
  out.inProgress = await reject(409, "publish_in_progress");
  out.stale = await reject(409, "stale_approval");
  out.serverError = await reject(500, "");
  try {
    await load("127.0.0.1", () => "throw").api.publish(args());
    out.thrown = "no";
  } catch (error) {
    out.thrown = { name: error.name, code: error.code || null };
  }
  out.failedEarly = await load("127.0.0.1", progress(["uploading", "failed"], { code: "meta_error", message: "1번째 이미지 올리기에 실패했어요.", stage: "uploading" })).api.publish(args());
  out.failedLate = await load("127.0.0.1", progress(["uploading", "publishing", "failed"], { code: "meta_unreachable", message: "게시 중에 Meta 서버에 연결하지 못했어요.", stage: "publishing" })).api.publish(args());
  // 진행 상태 확인 사이에 게시 단계가 지나가 화면은 못 봤지만, 서버 기록상 게시 단계에서 실패
  out.failedLateUnseen = await load("127.0.0.1", progress(["failed"], { code: "meta_unreachable", message: "게시 중에 Meta 서버에 연결하지 못했어요.", stage: "publishing" })).api.publish(args());
  out.failedNoStage = await load("127.0.0.1", progress(["failed"], { code: "meta_error", message: "알 수 없음" })).api.publish(args());
  out.rateLimited = await load("127.0.0.1", progress(["uploading", "failed"], { code: "rate_limited", message: "한도", stage: "uploading" })).api.publish(args());
  out.statusLost = await load("127.0.0.1", (method) => method === "POST" ? { status: 202, body: { publishId: "ig_0123456789abcdef", status: "queued" } } : "throw").api.publish(args());
  out.connectRemote = await load("team.trycloudflare.com", () => ({ status: 200, body: {} })).api.connect("job1").then(() => "ok", (e) => e.message);
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def adapter(tmp_path_factory):
    if not NODE:
        pytest.skip("node가 없어 브라우저 어댑터 테스트를 건너뜁니다")
    harness = tmp_path_factory.mktemp("live") / "harness.js"
    harness.write_text(HARNESS, encoding="utf-8")
    done = subprocess.run([NODE, str(harness), str(STATIC / "instagram-live.js")], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# ---------- 1) 어댑터 ----------
def test_status_explains_why_publishing_is_off(adapter):
    assert adapter["notConfigured"]["canPublish"] is False and adapter["notConfigured"]["canConnect"] is False
    assert "Meta 앱 설정" in adapter["notConfigured"]["message"] and "instagram.json" in adapter["notConfigured"]["connectNote"]
    assert adapter["noTunnel"]["canPublish"] is False and "share.bat" in adapter["noTunnel"]["message"]
    assert adapter["ready"] == {**adapter["ready"], "connected": True, "username": "semogwi", "canPublish": True, "canConnect": True, "message": ""}
    # 터널로 들어온 팀원 화면에서는 계정 연결 버튼을 끕니다 (서버도 막음)
    assert adapter["remote"]["canConnect"] is False and "서버를 켠 컴퓨터" in adapter["remote"]["connectNote"]
    assert adapter["connectRemote"] == "계정 연결은 서버를 켠 컴퓨터에서만 할 수 있어요."


def test_publish_sends_multipart_and_follows_progress_to_permalink(adapter):
    post = adapter["successPost"]
    assert post["url"] == "/api/instagram/publish"
    assert post["form"] == ["jobId", "approvalHash", "requestId", "caption", "card-01", "card-02", "card-03", "card-04", "card-05"]
    assert adapter["success"] == {"ok": True, "publishId": "ig_0123456789abcdef", "status": "published",
                                  "url": "https://www.instagram.com/p/ABC/", "reused": False, "message": ""}
    assert any("JPEG" in x for x in adapter["successLines"]) and any("게시하는 중" in x for x in adapter["successLines"])
    assert adapter["reused"]["ok"] and adapter["reused"]["reused"] is True  # 같은 requestId: 처음 기록 (새로 게시 안 함)


def test_rejections_do_not_look_like_in_progress_or_success(adapter):
    # 409라도 '게시 중'으로 읽히지 않게 HTTP 상태는 넘기지 않고 코드만 (화면 outcome: rejected)
    for key, code in (("notConnected", "not_connected"), ("noPublicUrl", "no_public_url")):
        result = adapter[key]
        assert result["ok"] is False and result["code"] == code and "status" not in result and "httpStatus" not in result
        assert result["message"].startswith("서버 문장")
    assert "share.bat" in adapter["noPublicUrl"]["message"]
    assert adapter["inProgress"] == {"ok": False, "code": "publish_in_progress", "message": "서버 문장"}
    assert adapter["stale"]["code"] == "stale_approval"
    assert adapter["rateLimited"]["code"] == "rate_limited" and "한도" in adapter["rateLimited"]["message"]


def test_unknown_results_keep_the_same_request(adapter):
    # 결과를 알 수 없음 → network_error (화면이 같은 requestId를 지켜 '이전 게시 요청 다시 확인'으로만 이어 감)
    assert adapter["serverError"]["code"] == "network_error"
    assert adapter["thrown"] == {"name": "TypeError", "code": None}  # 보내기 실패: 화면이 결과 모름으로 처리
    assert adapter["statusLost"]["code"] == "network_error"
    # 실제 게시 단계에 들어간 뒤 실패: 올라갔을 수 있어 실패로 지우지 않음
    assert adapter["failedLate"]["code"] == "network_error" and "인스타그램에서 먼저 확인" in adapter["failedLate"]["message"]
    assert adapter["failedLateUnseen"]["code"] == "network_error"  # 화면이 게시 단계를 못 봐도 서버 기록(stage)으로 판단
    assert adapter["failedNoStage"]["code"] == "network_error"  # 단계를 모르면 안전하게 결과 모름
    # 게시 단계 전 실패: 게시되지 않은 것이 분명 → 서버 코드 그대로 (고친 뒤 새 요청)
    assert adapter["failedEarly"] == {"ok": False, "code": "meta_error", "message": "1번째 이미지 올리기에 실패했어요."}


# ---------- 2) 서버 연동 (가짜 Meta) ----------
def test_adapter_format_publishes_end_to_end_with_fake_meta(monkeypatch, tmp_path):
    import httpx
    from test_instagram_publish import FakeMeta, PNG, client, setup as _setup, wait_done  # noqa: F401  (같은 가짜 Meta·작업)

    monkeypatch.setenv("SEMOGWI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SEMOGWI_PUBLIC_URL", "https://team.trycloudflare.com")
    monkeypatch.setattr(instagram, "_learned_public_url", "")
    monkeypatch.setattr(instagram_publish, "poll_seconds", 0)
    import test_instagram_publish as base
    monkeypatch.setattr(base.jobs, "load", lambda job_id: json.loads(json.dumps(base.JOBS[job_id])) if job_id in base.JOBS else None)
    (tmp_path / "instagram.json").write_text(json.dumps({"appId": "123", "appSecret": "s", "accessToken": "t", "igUserId": "1784",
                                                        "username": "semogwi_613", "tokenExpiresAt": "2099-01-01T00:00:00+09:00"}), encoding="utf-8")
    instagram_publish._tasks.clear()
    meta = FakeMeta()
    monkeypatch.setattr(instagram, "transport", httpx.MockTransport(meta))
    request_id = str(uuid.uuid4())  # 화면(newRequestId)이 만드는 형식
    files = {f: (f"{f}.png", PNG, "image/png") for f in instagram_publish.FRAMES}
    data = {"jobId": base.JOB_ID, "approvalHash": base.HASH, "requestId": request_id, "caption": "본문 #세모귀"}
    with client() as c:
        state = c.get("/api/instagram/status", params={"jobId": base.JOB_ID}).json()
        assert state["canPublish"] is True and state["reason"] == ""
        first = c.post("/api/instagram/publish", data=data, files=files)
        assert first.status_code == 202, first.text
        done, seen = wait_done(c, first.json()["publishId"])
        assert done["success"] and done["permalink"] == "https://www.instagram.com/p/ABC/"
        # 같은 requestId로 다시 보내도(네트워크 오류 뒤 다시 확인) 새로 게시하지 않음
        again = c.post("/api/instagram/publish", data=data, files=files)
        assert again.status_code == 200 and again.json()["publishId"] == first.json()["publishId"]
        # 실제 게시 단계에서 끊기면 실패 기록에 그 단계가 남음 (화면이 '결과 모름'으로 다룸)
        meta.fail = {"publish": (500, {"message": "temporary", "code": 2})}
        late = c.post("/api/instagram/publish", data={**data, "requestId": str(uuid.uuid4())}, files=files)
        assert late.status_code == 202, late.text
        failed, _ = wait_done(c, late.json()["publishId"])
        assert failed["success"] is False and failed["error"]["stage"] == "publishing"
        meta.fail = {"child": (400, {"message": "bad image", "code": 9004})}
        early = c.post("/api/instagram/publish", data={**data, "requestId": str(uuid.uuid4())}, files=files)
        failed, _ = wait_done(c, early.json()["publishId"])
        assert failed["error"]["stage"] == "uploading"  # 게시 전 실패: 게시되지 않은 것이 분명
        # 승인 불일치는 게시 전에 거절
        stale = c.post("/api/instagram/publish", data={**data, "requestId": str(uuid.uuid4()), "approvalHash": "old"}, files=files)
        assert stale.status_code == 409 and stale.json()["detail"]["code"] == "stale_approval"
    assert len(meta.publishes()) == 2  # 성공 1 + 게시 단계에서 끊긴 1 (같은 requestId 재전송·올리기 실패·승인 불일치는 게시 안 함)


def test_tunnel_or_config_missing_turns_publishing_off(monkeypatch, tmp_path):
    from test_instagram_publish import client
    monkeypatch.setenv("SEMOGWI_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SEMOGWI_PUBLIC_URL", raising=False)
    monkeypatch.setattr(instagram, "_learned_public_url", "")
    with client() as c:
        assert c.get("/api/instagram/status").json()["reason"] == "not_configured"  # instagram.json 없음
        (tmp_path / "instagram.json").write_text(json.dumps({"appId": "123", "appSecret": "s"}), encoding="utf-8")
        assert c.get("/api/instagram/status").json()["reason"] == "not_connected"
        (tmp_path / "instagram.json").write_text(json.dumps({"appId": "123", "appSecret": "s", "accessToken": "t", "igUserId": "1",
                                                            "username": "x", "tokenExpiresAt": "2099-01-01T00:00:00+09:00"}), encoding="utf-8")
        body = c.get("/api/instagram/status").json()
        assert body["reason"] == "no_public_url" and body["canPublish"] is False and "accessToken" not in json.dumps(body)


# ---------- 3) 화면 연결 ----------
def test_page_wiring_keeps_mock_for_demo_and_never_falls_back():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    page = (STATIC / "instagram.js").read_text(encoding="utf-8")
    live = (STATIC / "instagram-live.js").read_text(encoding="utf-8")
    assert html.index("/instagram-live.js") < html.index("/instagram.js")
    assert "current && current.demo ? MockInstagramApi : window.SemogwiInstagramApi || MockInstagramApi" in page  # 데모 = Mock, 실제 = live
    assert "ui.liveState.canPublish" in page  # 설정·터널이 없으면 실제 게시 버튼을 끄고 원인 안내
    assert "MockInstagramApi" not in live and "SemogwiInstagram." not in live  # live 어댑터는 Mock을 부르지 않음 (실패를 모의 성공으로 바꾸지 않음)
    assert "accessToken" not in live and "access_token" not in live  # 토큰을 다루지 않음 (서버만 가짐)
    # 실패 처리 코드(runPublish의 settle)는 live 결과를 Mock 어댑터로 다시 보내지 않음
    assert "const adapter = mock ? MockInstagramApi : api();" in page and "publish()" in page


def test_restart_marks_unfinished_publishes_interrupted_with_stage(monkeypatch, tmp_path):
    """서버가 다시 켜져 게시 작업이 사라지면, 기록을 읽을 때 interrupted로 끝내고 끊긴 단계를 남깁니다 (팀원 코드 + stage).
    게시 전 단계면 화면이 새 게시를 허용하고, 게시 단계면 '결과 모름'으로 다룹니다 (static/instagram-live.js)."""
    monkeypatch.setenv("SEMOGWI_DATA_DIR", str(tmp_path))
    folder = instagram_publish.records_dir()
    folder.mkdir(parents=True)
    for pid, job, status in (("ig_aaaaaaaaaaaaaaaa", "job-a", "uploading"), ("ig_bbbbbbbbbbbbbbbb", "job-b", "publishing")):
        (folder / f"{pid}.json").write_text(json.dumps({"publishId": pid, "requestId": f"req-{job}-1234", "jobId": job, "approvalHash": "h",
                                                        "status": status, "done": False, "success": None, "error": None}), encoding="utf-8")
    instagram_publish._tasks.clear()  # 재시작: 진행 중이던 작업이 메모리에 없음
    before, during = instagram_publish.get("ig_aaaaaaaaaaaaaaaa"), instagram_publish.get("ig_bbbbbbbbbbbbbbbb")
    assert before["done"] and before["error"]["code"] == "interrupted" and before["error"]["stage"] == "uploading"
    assert during["done"] and during["error"]["code"] == "interrupted" and during["error"]["stage"] == "publishing"
    # '게시 중'으로 영구히 막히지 않음: 같은 작업의 새 요청은 게시 중 검사를 통과해 다음 검사(계정 연결)로 감
    with pytest.raises(instagram_publish.PublishError) as caught:
        instagram_publish.start("job-a", "h", "req-new-after-restart", "본문", {})
    assert caught.value.code != "publish_in_progress"
