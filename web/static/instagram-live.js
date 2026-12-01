// 인스타그램 게시 화면(instagram.js)의 실제 API 어댑터 (mode: "live", 2026-12-01).
// 서버 API는 app/instagram_routes.py (팀원 구현): 계정 상태 · Facebook 로그인 팝업 · 게시(multipart) · 진행 상태.
// - 토큰·앱 시크릿은 서버(web/data/instagram.json)에만 있고, 이 파일과 브라우저에는 오지 않습니다.
// - 데모 작업은 instagram.js가 이 어댑터 대신 Mock을 씁니다. 이 어댑터는 실패를 성공으로 바꾸지 않습니다.
// - 결과를 알 수 없는 경우(네트워크 오류, 서버 오류, 게시 단계 이후 실패, 오래 걸림)는 code "network_error"로 돌려줘
//   화면이 같은 requestId를 지켜 두고 '이전 게시 요청 다시 확인'으로만 이어 가게 합니다 (서버는 같은 requestId를 새로 게시하지 않음).
"use strict";

(() => {
  const FRAMES = ["card-01", "card-02", "card-03", "card-04", "card-05"];
  const POLL_MS = 3000;
  const POLL_LIMIT_MS = 6 * 60 * 1000; // 이보다 오래 걸리면 '처리 중'으로 두고 나중에 다시 확인
  const CONNECT_LIMIT_MS = 10 * 60 * 1000;
  const LOCAL_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]"]);
  const isLocalHost = () => LOCAL_HOSTS.has(location.hostname);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  // 계정·작업 상태(reason)별 안내 (서버 instagram.status / instagram_publish.check_ready와 같은 코드)
  const REASONS = {
    not_configured: "Meta 앱 설정이 아직 없어요. 호스트 컴퓨터의 web/data/instagram.json에 appId와 appSecret을 넣은 뒤 다시 열어 주세요.",
    bad_config: "web/data/instagram.json을 읽지 못했어요. 따옴표·쉼표를 확인해 주세요.",
    not_connected: "인스타그램 계정이 연결되지 않았어요. '인스타그램 계정 연결'을 눌러 주세요 (서버를 켠 컴퓨터에서만).",
    token_expired: "인스타그램 연결이 만료됐어요. 서버를 켠 컴퓨터에서 계정을 다시 연결해 주세요.",
    no_public_url: "인스타그램이 카드 이미지를 가져갈 공개 주소(Cloudflare 터널)가 없어요. 서버를 share.bat으로 켜 주세요.",
    demo_job: "데모 카드는 실제로 게시할 수 없어요. 실제 AI 모드로 만든 카드뉴스를 게시해 주세요.",
    not_approved: "디자인을 최종 승인한 뒤에 게시할 수 있어요.",
    job_not_found: "카드뉴스 작업을 찾지 못했어요. 화면을 새로 고쳐 주세요.",
  };
  // 게시 요청·진행 중 오류 코드별 덧붙임 안내 (서버 문장 뒤에 붙임)
  const ERROR_HINTS = {
    not_connected: "서버를 켠 컴퓨터에서 '인스타그램 계정 연결'을 먼저 해 주세요.",
    token_expired: "서버를 켠 컴퓨터에서 계정을 다시 연결한 뒤 게시해 주세요.",
    no_public_url: "share.bat으로 서버와 터널을 켠 뒤 다시 시도해 주세요.",
    rate_limited: "인스타그램 게시 한도예요. 시간이 지난 뒤 다시 시도해 주세요.",
    missing_permission: "계정을 다시 연결하면서 모든 권한을 허용해 주세요.",
    invalid_image: "카드뉴스를 새로 고친 뒤 다시 시도해 주세요.",
  };
  const STEPS = {
    queued: "게시 요청을 받았어요",
    converting: "카드 5장을 인스타그램용 JPEG로 바꾸는 중",
    uploading: "인스타그램에 이미지 5장을 올리는 중",
    publishing: "인스타그램에 게시하는 중 (이 단계부터는 다시 시도하지 않아요)",
  };

  function reasonText(state) {
    if (!state) return "";
    if (state.reason) return REASONS[state.reason] || `지금은 게시할 수 없어요 (${state.reason}).`;
    return state.canPublish ? "" : "지금은 게시할 수 없어요.";
  }

  // 서버 오류 응답: {"detail": {"code", "message"}} 또는 {"detail": "문장"}
  async function readError(response) {
    const body = await response.json().catch(() => ({}));
    const detail = body && body.detail;
    if (detail && typeof detail === "object") return { code: String(detail.code || ""), message: String(detail.message || "") };
    return { code: "", message: typeof detail === "string" ? detail : `서버 오류 (HTTP ${response.status})` };
  }

  const withHint = (code, message) => [message, ERROR_HINTS[code]].filter(Boolean).join(" ");

  async function status(jobId) {
    const response = await fetch(`/api/instagram/status${jobId ? `?jobId=${encodeURIComponent(jobId)}` : ""}`, { cache: "no-store" });
    if (!response.ok) throw new Error((await readError(response)).message);
    const state = await response.json();
    const configured = !["not_configured", "bad_config"].includes(state.reason);
    return {
      connected: Boolean(state.connected),
      username: String(state.username || ""),
      canPublish: Boolean(state.canPublish),
      reason: String(state.reason || ""),
      tokenExpiresAt: state.tokenExpiresAt || null,
      canConnect: configured && isLocalHost(), // 계정 연결은 서버를 켠 컴퓨터(localhost)에서만 (서버도 막음)
      connectNote: !configured ? REASONS[state.reason] : isLocalHost() ? "" : "계정 연결은 서버를 켠 컴퓨터에서만 할 수 있어요.",
      message: reasonText(state),
    };
  }

  // Facebook 로그인 팝업. 끝나면 팝업(/instagram-callback.js)이 이 창에 메시지를 보내고, 닫히거나 연결이 끊기면 상태를 다시 확인합니다
  async function connect(jobId) {
    if (!isLocalHost()) throw new Error("계정 연결은 서버를 켠 컴퓨터에서만 할 수 있어요.");
    const popup = window.open("/api/instagram/connect", "semogwi-instagram-connect", "width=620,height=760");
    if (!popup) throw new Error("팝업이 차단됐어요. 이 사이트의 팝업을 허용한 뒤 다시 눌러 주세요.");
    const result = await new Promise((resolve) => {
      const started = Date.now();
      const finish = (value) => { window.removeEventListener("message", onMessage); clearInterval(timer); resolve(value); };
      // 콜백은 localhost:8000으로 오므로 127.0.0.1에서 연 화면과 출처가 다를 수 있습니다. 같은 컴퓨터의 메시지만 신호로 받고, 결과는 서버 상태로 확인합니다
      const onMessage = (event) => {
        let host = "";
        try { host = new URL(event.origin).hostname; } catch { return; }
        if (!LOCAL_HOSTS.has(host) || !event.data || typeof event.data !== "object") return;
        if (event.data.type === "instagram-connected") finish({ ok: true });
        else if (event.data.type === "instagram-connect-failed") finish({ ok: false, message: String(event.data.message || "") });
      };
      const timer = setInterval(() => {
        if (popup.closed) finish({ closed: true });
        else if (Date.now() - started > CONNECT_LIMIT_MS) finish({ closed: true });
      }, 500);
      window.addEventListener("message", onMessage);
    });
    const state = await status(jobId);
    if (result.ok === false && !state.connected) throw new Error(result.message || "인스타그램 계정을 연결하지 못했어요.");
    if (!state.connected && !result.closed) throw new Error("연결 결과를 확인하지 못했어요. 다시 시도해 주세요.");
    return state;
  }

  // 게시: multipart(jobId, approvalHash, requestId, caption, card-01~05) → 202 queued(새 게시) / 200(같은 requestId, 처음 기록) → 진행 상태 확인
  async function publish({ jobId, approvalHash, requestId, images, caption, onProgress = () => {} }) {
    if (!Array.isArray(images) || images.length !== FRAMES.length) return { ok: false, code: "invalid_image", message: "카드 이미지 5장이 필요해요." };
    const form = new FormData();
    form.append("jobId", jobId);
    form.append("approvalHash", approvalHash);
    form.append("requestId", requestId);
    form.append("caption", caption || "");
    FRAMES.forEach((frame, i) => form.append(frame, images[i], `${frame}.png`));
    onProgress("카드 5장과 본문을 서버로 보내는 중");
    const response = await fetch("/api/instagram/publish", { method: "POST", body: form }); // 실패(throw)하면 화면이 '결과 모름'으로 처리
    if (!response.ok) {
      const { code, message } = await readError(response);
      if (response.status >= 500) return { ok: false, code: "network_error", message: message || "서버 오류로 게시 결과를 알 수 없어요." };
      if (code === "publish_in_progress") return { ok: false, code, message };
      return { ok: false, code: code || "rejected", message: withHint(code, message || "게시 요청을 받지 못했어요.") }; // HTTP 상태를 넘기지 않음 (409가 '게시 중'으로 읽히지 않게)
    }
    const started = await response.json();
    const reused = response.status === 200; // 같은 requestId: 새로 게시하지 않고 처음 기록을 이어서 확인
    if (reused) onProgress("같은 요청 ID의 기존 게시를 이어서 확인해요 (새로 게시하지 않아요)");
    return follow(started.publishId, started.status, reused, onProgress);
  }

  async function follow(publishId, firstStatus, reused, onProgress) {
    const began = Date.now();
    let last = "";
    let reachedPublish = firstStatus === "publishing";
    const note = (value) => {
      if (value === last) return;
      last = value;
      if (value === "publishing") reachedPublish = true;
      if (STEPS[value]) onProgress(STEPS[value]);
    };
    note(firstStatus);
    for (;;) {
      let record;
      try {
        const response = await fetch(`/api/instagram/publish/${encodeURIComponent(publishId)}`, { cache: "no-store" });
        if (!response.ok) {
          const { message } = await readError(response);
          return { ok: false, code: "network_error", message: message || "게시 진행 상태를 확인하지 못했어요." };
        }
        record = await response.json();
      } catch (error) {
        return { ok: false, code: "network_error", message: "게시 진행 상태를 확인하는 중에 연결이 끊겼어요." };
      }
      note(record.status);
      if (record.done && record.success) {
        return { ok: true, publishId, status: "published", url: record.permalink || "", reused,
          message: record.permalink ? "" : "게시는 됐지만 게시물 주소를 받지 못했어요. 인스타그램 앱에서 확인해 주세요." };
      }
      if (record.done) {
        const error = record.error || {};
        const code = String(error.code || "meta_error");
        const message = withHint(code, String(error.message || "게시하지 못했어요."));
        // 실제 게시 단계에 들어간 뒤 실패하면 올라갔는지 알 수 없습니다: 실패로 지우지 않고 '결과 모름'으로 (같은 requestId 유지)
        // 서버 기록의 실패 단계(error.stage)로 판단합니다. 진행 상태 확인 사이에 끝나 화면이 그 단계를 못 봤을 수 있어서
        if (reachedPublish || error.stage === "publishing" || !error.stage) return { ok: false, code: "network_error", message: `${message} 게시 단계에서 멈춰 실제로 올라갔는지 알 수 없어요. 인스타그램에서 먼저 확인해 주세요.` };
        return { ok: false, code, message };
      }
      if (Date.now() - began > POLL_LIMIT_MS) {
        return { ok: true, publishId, status: "processing", message: "게시가 오래 걸리고 있어요." };
      }
      await wait(POLL_MS);
    }
  }

  window.SemogwiInstagramApi = Object.freeze({ mode: "live", status, connect, publish, reasonText, _test: { REASONS, STEPS, ERROR_HINTS } });
})();
