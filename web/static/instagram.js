// 인스타그램 게시 화면 (모달). 카드뉴스 제작·최종 승인이 끝난 작업에서만 엽니다.
// - 카드 이미지는 app.js의 window.SemogwiCards에서 받습니다 (다운로드 PNG와 같은 최종 이미지).
// - 실제 계정 연결·게시는 window.SemogwiInstagramApi(실제 API 어댑터, instagram-live.js)가 맡습니다 (2026-12-01).
//   데모 작업은 실제로 게시할 수 없어 늘 Mock 어댑터를 씁니다. 실제 작업은 live 어댑터만 쓰고, 실패해도 Mock으로 바꾸지 않습니다.
// - 토큰·API 키는 이 파일에 두지 않고 브라우저에도 저장하지 않습니다. 브라우저에 저장하는 것은 작업별 본문·해시태그 초안과
//   게시 요청 기록(requestId·승인 해시·보낸 본문·상태, 중복 게시 방지용)뿐입니다.
"use strict";

(() => {
  const CAPTION_MAX = 2200; // 인스타그램 본문 최대 글자 수 (해시태그 포함)
  // 게시물 하나의 해시태그 수. 인스타그램이 2025년 12월부터 5개로 줄인다고 발표 (예전 30개) → 어느 쪽이든 통과하는 5개로 맞춤 (서버 instagram_caption.HASHTAG_LIMIT)
  const HASHTAG_MAX = 5;
  const DRAFT_PREFIX = "semogwi.instagram.draft."; // localStorage 키: 작업 id마다 따로 (다른 작업과 섞이지 않게)

  // ---------- 어댑터 약속 (파트너의 실제 API 연동이 같은 모양으로 구현) ----------
  // mode: "mock" | "live"
  // status(jobId) → { connected: boolean, username: string }
  // connect(jobId) → status 결과 (실제: 서버의 OAuth 흐름을 열고, 끝나면 연결 상태를 돌려줌. 토큰은 서버에만)
  // publish({ jobId, approvalHash, requestId, images: Blob[5], caption, onProgress(text) })
  //   → { ok: true, publishId, status?: "published" | "processing", url?, message? }   (status 없으면 published)
  //   → { ok: false, code, message, status?(HTTP) }  또는 같은 모양의 Error를 throw (code·status 속성)
  //   approvalHash: 최종 승인 상태 (SemogwiCards.current().approvalHash). 서버가 데모·preview.approved·해시·PNG 5장 1080×1350을 검사
  //   requestId: 게시 버튼을 누를 때 한 번 만든 UUID. 같은 요청을 다시 보낼 때(네트워크 오류 재시도 등)는 같은 값을 보냄
  //              서버는 같은 requestId에 기존 publishId를 돌려줌 (중복 게시 방지) → 화면은 그 게시를 이어서 확인
  //   오류 code: stale_approval(승인 내용 바뀜) · publish_in_progress(HTTP 409, 이미 게시 중) · 그 밖은 message로 안내
  //   code·HTTP 상태 없이 throw된 오류(fetch 실패 등)는 결과를 알 수 없는 네트워크 오류로 보고 같은 requestId로 다시 시도합니다
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  let mockConnected = false; // 모의 연결 상태 (메모리에만, 새로고침하면 처음으로)
  const mockPublished = new Map(); // requestId → publishId (서버의 '같은 requestId면 같은 게시'를 흉내, 메모리에만)
  const CARD_SIZE = [1080, 1350];

  async function pngSize(blob) {
    if (typeof createImageBitmap !== "function") return CARD_SIZE;
    const bitmap = await createImageBitmap(blob);
    const size = [bitmap.width, bitmap.height];
    bitmap.close();
    return size;
  }

  const MockInstagramApi = Object.freeze({
    mode: "mock",
    async status() {
      return { connected: mockConnected, username: mockConnected ? "mock_semogwi" : "" };
    },
    async connect() {
      await wait(500);
      mockConnected = true;
      return { connected: true, username: "mock_semogwi" };
    },
    async publish({ jobId, approvalHash, requestId, images, caption, onProgress }) {
      // 실제 업로드 없이 흐름만 흉내 냅니다. 파트너 서버가 할 검사(승인 해시·PNG 5장·크기)를 같은 모양으로 해 봅니다
      if (!jobId || !approvalHash) return { ok: false, code: "stale_approval", message: "최종 승인 정보가 없어요 (모의)" };
      if (!requestId) return { ok: false, code: "invalid_request", message: "게시 요청 ID가 없어요 (모의)" };
      const reused = mockPublished.get(requestId);
      if (reused) {
        onProgress(`같은 요청 ID를 다시 받아 기존 모의 게시(${reused})를 이어서 확인해요`);
        return { ok: true, publishId: reused, status: "published", reused: true, message: "같은 요청이라 새로 게시하지 않았어요 (모의)." };
      }
      if (!Array.isArray(images) || images.length !== 5 || images.some((b) => !b || b.type !== "image/png")) {
        return { ok: false, code: "invalid_images", message: "PNG 이미지 5장이 필요해요 (모의)" };
      }
      onProgress(`카드 ${images.length}장 · PNG 형식 확인 (모의)`);
      for (const blob of images) {
        const [w, h] = await pngSize(blob);
        if (w !== CARD_SIZE[0] || h !== CARD_SIZE[1]) return { ok: false, code: "invalid_images", message: `카드 크기가 ${w}×${h}예요. 1080×1350이어야 해요 (모의)` };
      }
      onProgress(`승인 해시 ${approvalHash.slice(0, 8)}… · 요청 ID ${requestId.slice(0, 8)}… 확인 (모의)`);
      await wait(300);
      onProgress("이미지 업로드 단계 (모의 · 실제로 올리지 않음)");
      await wait(400);
      onProgress(`게시 요청 단계 (모의 · 실제로 게시하지 않음 · 본문 ${String(caption || "").length}자)`);
      await wait(400);
      const publishId = `mock-${Date.now().toString(36)}`;
      mockPublished.set(requestId, publishId);
      return { ok: true, publishId, status: "published", message: "모의 게시 흐름을 끝까지 확인했어요." };
    },
  });
  // 데모 작업 = Mock, 실제 작업 = live (live 어댑터가 없으면 Mock: 실제로 게시되지 않음)
  const api = () => (current && current.demo ? MockInstagramApi : window.SemogwiInstagramApi || MockInstagramApi);
  const isLive = () => api().mode === "live";

  // ---------- 작은 도우미 ----------
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key === "class") node.className = value;
      else if (key === "dataset") Object.assign(node.dataset, value);
      else if (key.startsWith("aria-") || key === "role" || key === "for") node.setAttribute(key, value);
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node[key] = value;
    }
    node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
    return node;
  }

  const SVG_NS = "http://www.w3.org/2000/svg";
  function instagramIcon() {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "ig-icon");
    const add = (name, attrs) => {
      const node = document.createElementNS(SVG_NS, name);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
      svg.append(node);
    };
    add("rect", { x: 3, y: 3, width: 18, height: 18, rx: 5.5 });
    add("circle", { cx: 12, cy: 12, r: 4.2 });
    add("circle", { cx: 17.3, cy: 6.7, r: 1.1, class: "ig-icon-dot" });
    return svg;
  }

  // 해시태그: 띄어쓰기·쉼표·줄바꿈으로 나누고 '#'를 붙여 중복 없이
  function parseTags(text) {
    const seen = new Set();
    const tags = [];
    for (const raw of String(text || "").split(/[\s,]+/)) {
      const word = raw.replace(/^#+/, "").trim();
      if (!word || seen.has(word.toLowerCase())) continue;
      seen.add(word.toLowerCase());
      tags.push(`#${word}`);
    }
    return tags;
  }

  function fullCaption(caption, tagsText) {
    const tags = parseTags(tagsText).join(" ");
    return [String(caption || "").trim(), tags].filter(Boolean).join("\n\n");
  }

  // ---------- 작업별 초안 (본문·해시태그만, 민감 정보 없음) ----------
  function loadDraft(jobId) {
    try {
      const data = JSON.parse(localStorage.getItem(DRAFT_PREFIX + jobId) || "{}");
      return { caption: typeof data.caption === "string" ? data.caption : "", hashtags: typeof data.hashtags === "string" ? data.hashtags : "",
        generatedFor: typeof data.generatedFor === "string" ? data.generatedFor : "" }; // AI로 만들 때의 카드뉴스 승인 상태 (바뀌면 안내)
    } catch {
      return { caption: "", hashtags: "", generatedFor: "" };
    }
  }

  function saveDraft(jobId, draft) {
    try {
      localStorage.setItem(DRAFT_PREFIX + jobId, JSON.stringify({ caption: draft.caption, hashtags: draft.hashtags, generatedFor: draft.generatedFor || "",
        savedAt: new Date().toISOString() }));
    } catch {
      // 저장 공간이 없으면 이번 화면에서만 유지됩니다
    }
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {
        // 아래 방법으로 다시 시도
      }
    }
    const area = el("textarea", { value: text, readOnly: true, class: "ig-copy-buffer", "aria-hidden": "true" });
    document.body.append(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    area.remove();
    return ok;
  }

  // ---------- 화면 ----------
  let current = null; // 지금 연 작업 요약 (SemogwiCards.current())
  let previewUrls = [];
  let busy = false;
  const ui = {};

  function build() {
    ui.dialog = el("dialog", { class: "ig-modal", "aria-labelledby": "ig-title" });
    ui.close = el("button", { class: "ig-close", type: "button", "aria-label": "인스타그램 게시 창 닫기", textContent: "×", onclick: close });
    ui.modeBadge = el("span", { class: "ig-badge" });
    ui.demoNote = el("p", { class: "ig-note is-warning", hidden: true, textContent: "데모 카드예요. 'DEMO SAMPLE' 표시가 들어 있어 게시용이 아니에요." });
    ui.account = el("p", { class: "ig-account" });
    ui.connect = el("button", { class: "btn btn-ghost btn-small", type: "button", onclick: connect });
    ui.previews = el("ol", { class: "ig-previews", "aria-label": "게시할 카드뉴스 5장 (순서대로)" });
    ui.caption = el("textarea", { id: "ig-caption", class: "ig-textarea", rows: 6, maxLength: CAPTION_MAX, placeholder: "게시글 본문을 적어 주세요." });
    ui.hashtags = el("textarea", { id: "ig-hashtags", class: "ig-textarea is-tags", rows: 2, placeholder: "예: #세모귀 #팝업스토어 #굿즈 (띄어쓰기나 쉼표로 구분)" });
    ui.counter = el("small", { class: "hint ig-counter", "aria-live": "polite" });
    ui.aiGenerate = el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "AI 본문 생성", onclick: () => generate(false) });
    ui.aiRegenerate = el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "다시 생성", onclick: () => generate(true) });
    ui.aiNote = el("small", { class: "hint", textContent: "최종 카드뉴스와 입력한 정보로 본문과 해시태그를 함께 만들어요 (AI 1회). 데모 작업은 AI 없이 기본 문구로 만들어요." });
    ui.stale = el("p", { class: "ig-note is-warning", hidden: true, textContent: "카드뉴스 승인 내용이 바뀌었어요. 전에 만든 본문은 오래된 내용일 수 있으니 확인하거나 다시 생성해 주세요." });
    ui.copyCaption = el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "본문 복사", onclick: () => copy("caption") });
    ui.copyTags = el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "해시태그 복사", onclick: () => copy("tags") });
    ui.copyAll = el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "본문 + 해시태그 복사", onclick: () => copy("all") });
    ui.publish = el("button", { class: "btn btn-primary ig-publish", type: "button", onclick: publish }, instagramIcon(), el("span", { textContent: "인스타그램에 게시하기" }));
    ui.mockPublish = el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "모의 게시로 흐름 테스트", onclick: mockPublish });
    ui.publishNote = el("small", { class: "hint ig-publish-note" });
    ui.status = el("div", { class: "ig-status", role: "status", "aria-live": "polite", hidden: true });
    // 결과를 모르는 게시 요청 안내 (같은 requestId로 다시 확인 / 확인 후 버리기)
    ui.pendingText = el("span");
    ui.pending = el("div", { class: "ig-note is-warning ig-pending", hidden: true }, ui.pendingText,
      el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "이 요청 버리기", onclick: () => discardPending() }));

    for (const node of [ui.caption, ui.hashtags]) node.addEventListener("input", onInput);

    ui.dialog.append(
      el("div", { class: "ig-head" },
        el("h2", { id: "ig-title", class: "ig-title" }, instagramIcon(), el("span", { textContent: "인스타그램 게시" })),
        ui.close),
      el("div", { class: "ig-body" },
        el("section", { class: "ig-section ig-account-box", "aria-label": "인스타그램 계정 연결" },
          el("div", { class: "ig-account-row" }, ui.account, ui.modeBadge), ui.connect, ui.demoNote),
        el("section", { class: "ig-section", "aria-labelledby": "ig-preview-title" },
          el("h3", { id: "ig-preview-title", textContent: "게시할 카드뉴스" }),
          el("p", { class: "hint", textContent: "최종 승인한 5장 그대로, 이 순서로 올라가요 (1080×1350, 4:5)." }),
          ui.previews),
        el("section", { class: "ig-section" },
          el("label", { class: "ig-label", for: "ig-caption", textContent: "게시글 본문" }),
          ui.caption,
          el("div", { class: "ig-row" }, ui.aiGenerate, ui.aiRegenerate, ui.aiNote), ui.stale),
        el("section", { class: "ig-section" },
          el("label", { class: "ig-label", for: "ig-hashtags", textContent: "해시태그" }),
          ui.hashtags, ui.counter,
          el("div", { class: "ig-row" }, ui.copyCaption, ui.copyTags, ui.copyAll)),
        el("section", { class: "ig-section ig-publish-box" },
          ui.pending, ui.publish, ui.publishNote, ui.mockPublish, ui.status)),
    );
    ui.dialog.addEventListener("close", cleanupPreviews);
    ui.dialog.addEventListener("cancel", (e) => { if (busy) e.preventDefault(); }); // 게시 중에는 Esc로 닫지 않음
    document.body.append(ui.dialog);
  }

  let generatedFor = ""; // 지금 연 작업에서 AI로 만든 본문의 승인 상태 (approvalHash)
  let aiBusy = false;

  function currentDraft() {
    return { caption: ui.caption.value, hashtags: ui.hashtags.value, generatedFor };
  }

  function onInput() {
    if (!current) return;
    saveDraft(current.id, currentDraft());
    updateCounter();
  }

  function syncAi() {
    ui.aiGenerate.disabled = aiBusy;
    ui.aiRegenerate.disabled = aiBusy || !generatedFor;
    ui.aiGenerate.textContent = aiBusy ? "만드는 중…" : "AI 본문 생성";
    ui.stale.hidden = !generatedFor || !current || generatedFor === current.approvalHash;
  }

  // AI 본문·해시태그 생성 (서버 /api/jobs/{id}/instagram/caption, 한 번 호출로 함께). 실패하면 지금 적은 내용을 그대로 둡니다
  async function generate(again) {
    if (aiBusy || !current) return;
    const job = current;
    const filled = ui.caption.value.trim() || ui.hashtags.value.trim();
    if (filled && !confirm(again ? "지금 본문과 해시태그를 새로 만든 내용으로 바꿀까요?" : "지금 적은 본문과 해시태그를 AI가 만든 내용으로 바꿀까요?")) return;
    aiBusy = true;
    syncAi();
    setStatus("running", "게시글을 만드는 중이에요", ["최종 카드뉴스와 입력한 정보만 보고 써요. 창을 닫아도 이 작업에 저장돼요."]);
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(job.id)}/instagram/caption`, { method: "POST" });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "게시글을 만들지 못했어요.");
      const draft = { caption: body.caption || "", hashtags: (body.hashtags || []).join(" "), generatedFor: body.approvalHash || job.approvalHash };
      saveDraft(job.id, draft); // 창을 닫았거나 다른 작업으로 바뀌어도 그 작업의 초안에 남깁니다
      if (current && current.id === job.id && ui.dialog.open) {
        ui.caption.value = draft.caption;
        ui.hashtags.value = draft.hashtags;
        generatedFor = draft.generatedFor;
        updateCounter();
        if (body.source === "demo") setStatus("mock", "데모 문구를 넣었어요 · AI를 부르지 않았어요", [body.note || ""].filter(Boolean));
        else if (body.source === "fallback") setStatus("info", "기본 문구를 넣었어요", [body.note]);
        else setStatus("success", "AI가 게시글을 만들었어요", ["내용을 확인하고 필요하면 직접 고쳐 주세요."]);
      }
    } catch (error) {
      if (current && current.id === job.id) setStatus("error", "게시글을 만들지 못했어요 · 적어 둔 내용은 그대로예요", [error.message, "직접 입력하거나 복사해서 쓸 수 있어요."]);
    } finally {
      aiBusy = false;
      syncAi();
    }
  }

  function updateCounter() {
    const tags = parseTags(ui.hashtags.value);
    const total = fullCaption(ui.caption.value, ui.hashtags.value).length;
    const over = tags.length > HASHTAG_MAX || total > CAPTION_MAX;
    ui.counter.classList.toggle("is-over", over);
    ui.counter.textContent = `해시태그 ${tags.length} / ${HASHTAG_MAX}개 · 본문과 합쳐 ${total} / ${CAPTION_MAX}자`
      + (tags.length > HASHTAG_MAX ? " · 해시태그가 너무 많아요" : total > CAPTION_MAX ? " · 글자 수를 줄여 주세요" : "");
    updatePublish();
  }

  async function renderAccount() {
    const live = isLive();
    ui.modeBadge.textContent = live ? "실제 API" : "Mock · 실제 연결 아님";
    ui.modeBadge.classList.toggle("is-mock", !live);
    ui.account.textContent = "연결 상태를 확인하는 중…";
    ui.connect.disabled = true;
    let state = { connected: false, username: "" };
    try {
      state = await api().status(current.id);
    } catch (error) {
      ui.account.textContent = `연결 상태를 확인하지 못했어요: ${error.message}`;
    }
    ui.connected = Boolean(state.connected);
    ui.liveState = live ? state : null;
    if (live) {
      // 실제 API: 연결 상태와, 게시할 수 없으면 그 원인(Meta 설정 없음·연결 만료·터널 없음 등)을 함께 보여 줍니다
      ui.account.textContent = state.connected
        ? `연결된 계정: @${state.username}${state.message ? ` · ${state.message}` : ""}`
        : state.message || "인스타그램 계정이 연결되지 않았어요.";
      ui.connect.textContent = state.connected ? "다른 계정으로 연결" : "인스타그램 계정 연결";
      ui.connect.title = state.connectNote || "";
    } else {
      // Mock: 실제 계정 연결로 보이지 않게 '모의'를 분명히 적습니다
      const why = current.demo ? "데모 작업이라 실제 계정 대신 모의 계정으로 흐름만 확인해요." : "실제 인스타그램 API가 아직 연결되지 않았어요.";
      ui.account.textContent = state.connected ? `모의 계정에 연결됨 (@${state.username}) · 실제 인스타그램 계정이 아니에요` : why;
      ui.connect.textContent = state.connected ? "모의 연결됨" : "모의 계정 연결 (테스트)";
    }
    ui.connect.disabled = busy || (!live && ui.connected) || (live && !state.canConnect);
    syncPending();
    updatePublish();
  }

  function updatePublish() {
    if (!current) return;
    const live = isLive();
    const tagsOk = parseTags(ui.hashtags.value).length <= HASHTAG_MAX;
    const lengthOk = fullCaption(ui.caption.value, ui.hashtags.value).length <= CAPTION_MAX;
    const hasText = Boolean(ui.caption.value.trim());
    let reason = "";
    if (!live) reason = current.demo ? "데모 카드는 실제로 게시할 수 없어요. 아래 모의 게시로 흐름만 확인할 수 있어요."
      : "실제 인스타그램 API가 연결되기 전이라 실제로 게시할 수 없어요. 아래 모의 게시로 흐름만 확인할 수 있어요.";
    else if (current.demo) reason = "데모 카드는 게시할 수 없어요. 실제 AI 모드로 만든 카드뉴스를 게시해 주세요.";
    else if (!ui.liveState) reason = "인스타그램 연결 상태를 확인하고 있어요.";
    else if (!ui.liveState.canPublish) reason = ui.liveState.message || "지금은 게시할 수 없어요.";
    else if (!ui.connected) reason = "먼저 인스타그램 계정을 연결해 주세요.";
    else if (!hasText) reason = "게시글 본문을 적어 주세요.";
    else if (!tagsOk || !lengthOk) reason = "글자 수나 해시태그 수를 줄여 주세요.";
    ui.publish.disabled = busy || Boolean(reason);
    ui.publishNote.textContent = reason;
    ui.mockPublish.hidden = live;
    ui.mockPublish.disabled = busy || !ui.connected || !tagsOk || !lengthOk;
    ui.mockPublish.title = ui.connected ? "" : "먼저 모의 계정 연결을 눌러 주세요";
  }

  function cleanupPreviews() {
    for (const url of previewUrls) URL.revokeObjectURL(url);
    previewUrls = [];
  }

  async function renderPreviews() {
    cleanupPreviews();
    const cards = window.SemogwiCards;
    ui.previews.replaceChildren(...cards.frames.map((frame, i) => el("li", { class: "ig-preview is-loading", dataset: { frame } },
      el("span", { class: "ig-preview-no", textContent: String(i + 1) }))));
    for (const [i, frame] of cards.frames.entries()) {
      const item = ui.previews.children[i];
      try {
        const url = URL.createObjectURL(await cards.png(frame));
        previewUrls.push(url);
        item.classList.remove("is-loading");
        item.prepend(el("img", { src: url, alt: `${i + 1}번째 카드 (${frame})`, width: 216, height: 270 }));
      } catch (error) {
        item.classList.remove("is-loading");
        item.append(el("small", { class: "hint", textContent: "이미지를 불러오지 못했어요" }));
      }
    }
  }

  function setStatus(kind, title, lines = []) {
    ui.status.hidden = false;
    ui.status.className = `ig-status is-${kind}`;
    const item = (t) => (t && typeof t === "object" && t.href
      ? el("li", {}, `${t.label || ""}`, el("a", { href: t.href, target: "_blank", rel: "noopener noreferrer", textContent: t.text || t.href }))
      : el("li", { textContent: t }));
    ui.status.replaceChildren(el("b", { textContent: title }), ...(lines.length ? [el("ul", {}, ...lines.map(item))] : []));
  }

  async function connect() {
    busy = true;
    ui.connect.disabled = true;
    try {
      await api().connect(current.id);
    } catch (error) {
      setStatus("error", "계정을 연결하지 못했어요", [error.message]);
    } finally {
      busy = false;
      await renderAccount();
    }
  }

  // ---------- 게시 요청 기록 (중복 게시 방지) ----------
  // 작업·모드마다 하나: { mode, jobId, approvalHash, requestId, caption, status, publishId, url, sentAt, createdAt, updatedAt }
  // status: pending(보내는 중/보냈지만 응답 전) · unknown(네트워크 오류 등 결과 모름) · processing(서버가 게시 처리 중) · published · failed
  // 결과를 모르는 동안(pending·unknown·processing)에는 새 requestId를 만들지 않고 같은 요청으로만 다시 확인합니다
  const PUBLISH_PREFIX = "semogwi.instagram.publish.";
  const UNSETTLED = new Set(["pending", "unknown", "processing"]);
  const recordKey = (mode, jobId) => `${PUBLISH_PREFIX}${mode}.${jobId}`;
  const unsettled = (record) => Boolean(record && UNSETTLED.has(record.status));

  function newRequestId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") return window.crypto.randomUUID();
    const b = window.crypto.getRandomValues(new Uint8Array(16)); // randomUUID가 없는 브라우저 (같은 UUID v4 형식)
    b[6] = (b[6] & 15) | 64;
    b[8] = (b[8] & 63) | 128;
    const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
    return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
  }

  function loadRecord(mode, jobId) {
    try {
      const record = JSON.parse(localStorage.getItem(recordKey(mode, jobId)) || "null");
      return record && record.requestId && record.jobId === jobId ? record : null;
    } catch {
      return null;
    }
  }

  function saveRecord(record) {
    const next = { ...record, updatedAt: new Date().toISOString() };
    try {
      localStorage.setItem(recordKey(record.mode, record.jobId), JSON.stringify(next));
    } catch {
      // 저장 공간이 없으면 이번 화면에서만 (그래도 재시도는 같은 requestId)
    }
    return next;
  }

  function clearRecord(mode, jobId) {
    try {
      localStorage.removeItem(recordKey(mode, jobId));
    } catch {
      // 무시
    }
  }

  function codeError(code, message) {
    const error = new Error(message);
    error.code = code;
    return error;
  }

  // 어댑터 결과·오류를 한 모양으로: { kind: ok | processing | stale | in_progress | network | rejected, ... }
  function outcome(value, thrown) {
    const v = value || {};
    const code = v.code || "";
    const httpStatus = Number(thrown ? v.status || v.httpStatus || 0 : v.httpStatus || (v.ok === false ? v.status : 0) || 0);
    if (!thrown && v.ok) {
      const processing = ["processing", "pending", "in_progress"].includes(v.status);
      return { kind: processing ? "processing" : "ok", publishId: v.publishId || v.id || "", url: v.url || "", message: v.message || "", reused: Boolean(v.reused) };
    }
    if (code === "stale_approval") return { kind: "stale", message: v.message || "" };
    if (code === "publish_in_progress" || httpStatus === 409) return { kind: "in_progress", message: v.message || "", publishId: v.publishId || "" };
    if (thrown && !code && !httpStatus) return { kind: "network", message: v.message || "네트워크 오류" }; // fetch 실패 등: 결과를 알 수 없음
    if (code === "network_error" || httpStatus >= 500) return { kind: "network", message: v.message || "서버 응답 오류" };
    return { kind: "rejected", code, message: v.message || "알 수 없는 오류" }; // 서버가 분명히 거절 (게시 안 됨)
  }

  // 이미지를 뽑기 전후로 같은 작업·같은 최종 승인인지 확인합니다 (뽑는 동안 승인이 바뀌면 보내지 않음)
  async function collectImages(record) {
    const check = () => {
      const job = window.SemogwiCards.current();
      if (!job || job.id !== record.jobId || !job.approvalHash || job.approvalHash !== record.approvalHash) {
        throw codeError("stale_approval", "카드뉴스 승인 내용이 바뀌었어요.");
      }
    };
    check();
    const images = [];
    for (const frame of window.SemogwiCards.frames) images.push(await window.SemogwiCards.png(frame));
    check();
    return images;
  }

  function modeOf(mock) {
    return mock ? "mock" : "live";
  }

  async function runPublish(mock) {
    if (busy) return; // 중복 클릭 방지: 첫 클릭이 끝날 때까지 다음 클릭은 무시
    busy = true;
    updatePublish();
    ui.close.disabled = true;
    const mode = modeOf(mock);
    const adapter = mock ? MockInstagramApi : api();
    const lines = [];
    const title = mock ? "모의 게시 진행 중 · 실제로 게시되지 않아요" : "인스타그램에 게시하는 중";
    let record = null;
    try {
      const job = window.SemogwiCards && window.SemogwiCards.current();
      if (!job || !current || job.id !== current.id || !job.approvalHash) throw codeError("no_approval", "최종 승인 정보가 없어요. 카드뉴스를 최종 승인한 뒤 다시 시도해 주세요.");
      if (!mock && job.demo) throw codeError("demo_job", "데모 카드는 게시할 수 없어요.");
      const previous = loadRecord(mode, job.id);
      if (unsettled(previous)) {
        // 결과를 모르는 요청: 같은 requestId·같은 본문으로 다시 보내 서버의 기존 게시를 이어서 확인 (새 게시를 만들지 않음)
        record = previous;
        lines.push(`결과를 확인하지 못한 이전 요청(${record.requestId.slice(0, 8)}…)을 같은 요청 ID로 다시 확인해요`);
      } else {
        record = saveRecord({ mode, jobId: job.id, approvalHash: job.approvalHash, requestId: newRequestId(),
          caption: fullCaption(ui.caption.value, ui.hashtags.value), status: "pending", createdAt: new Date().toISOString() });
      }
      setStatus("running", title, lines);
      const images = await collectImages(record);
      record = saveRecord({ ...record, status: "pending", sentAt: record.sentAt || new Date().toISOString() });
      let result;
      let thrown = false;
      try {
        result = await adapter.publish({ jobId: record.jobId, approvalHash: record.approvalHash, requestId: record.requestId, images, caption: record.caption,
          onProgress: (text) => { lines.push(text); setStatus("running", title, lines); } });
      } catch (error) {
        result = error;
        thrown = true;
      }
      settle(record, outcome(result, thrown), mock, lines);
    } catch (error) {
      // 보내기 전에 멈춘 경우 (승인 정보 없음·바뀜, 이미지 오류): 아직 보내지 않은 새 요청이면 기록을 지웁니다
      if (record && !record.sentAt) clearRecord(record.mode, record.jobId);
      if (error.code === "stale_approval") staleMessage(lines);
      else setStatus("error", mock ? "모의 게시를 시작하지 못했어요" : "게시를 시작하지 못했어요", [...lines, error.message, "본문과 해시태그는 그대로예요."]);
    } finally {
      busy = false;
      ui.close.disabled = false;
      syncPending();
      updatePublish();
    }
  }

  function staleMessage(lines = []) {
    setStatus("error", "카드뉴스 승인 내용이 바뀌었어요", [...lines, "새로고침한 뒤 최종 카드뉴스를 다시 확인하고 게시해 주세요.", "본문과 해시태그는 그대로예요."]);
  }

  function settle(record, result, mock, lines) {
    const keep = ["본문과 해시태그는 그대로예요."];
    if (result.kind === "ok") {
      saveRecord({ ...record, status: "published", publishId: result.publishId, url: result.url });
      if (mock) {
        setStatus("mock", "모의 게시 완료 · 실제 인스타그램에는 올라가지 않았어요",
          [...lines, result.message, `모의 게시 id: ${result.publishId || "-"}`, `요청 ID: ${record.requestId}`].filter(Boolean));
      } else {
        const link = /^https:\/\/(www\.)?instagram\.com\//.test(result.url || "") ? { label: "게시물: ", href: result.url, text: result.url } : "";
        setStatus("success", result.reused ? "이미 게시된 요청이에요 · 새로 게시하지 않았어요" : "인스타그램에 게시했어요",
          [...lines, result.message, link, `게시 id: ${result.publishId || "-"}`].filter(Boolean));
      }
    } else if (result.kind === "processing") {
      saveRecord({ ...record, status: "processing", publishId: result.publishId });
      setStatus("info", "게시를 처리하고 있어요", [...lines, `게시 id: ${result.publishId || "-"}`, "잠시 뒤 '이전 게시 요청 다시 확인'을 눌러 결과를 확인해 주세요 (같은 요청이라 중복 게시되지 않아요)."]);
    } else if (result.kind === "in_progress") {
      saveRecord({ ...record, status: "processing", publishId: result.publishId || record.publishId });
      setStatus("info", "이미 게시 중인 작업이에요", [...lines, result.message, "잠시 뒤 '이전 게시 요청 다시 확인'으로 결과를 확인해 주세요.", ...keep].filter(Boolean));
    } else if (result.kind === "stale") {
      clearRecord(record.mode, record.jobId); // 서버가 승인 불일치로 거절 = 게시되지 않음
      staleMessage([...lines, result.message].filter(Boolean));
    } else if (result.kind === "network") {
      saveRecord({ ...record, status: "unknown" }); // 같은 requestId를 지켜 둡니다 (닫거나 새로고침해도 유지)
      setStatus("error", "네트워크 오류로 게시 결과를 확인하지 못했어요",
        [...lines, result.message, "'이전 게시 요청 다시 확인'을 누르면 같은 요청 ID로 다시 시도해요 (중복 게시되지 않아요).", ...keep].filter(Boolean));
    } else {
      clearRecord(record.mode, record.jobId); // 서버가 분명히 거절 = 게시되지 않음 → 고친 뒤 새 요청으로
      setStatus("error", mock ? "모의 게시를 하지 못했어요" : "게시하지 못했어요", [...lines, result.message, ...keep].filter(Boolean));
    }
  }

  // 결과를 모르는 요청이 있으면 알리고, 같은 요청으로 다시 확인하거나 (확인 후) 버릴 수 있게 합니다
  function syncPending() {
    if (!current || !ui.pending) return;
    const mock = !isLive();
    const record = loadRecord(modeOf(mock), current.id);
    const show = unsettled(record);
    ui.pending.hidden = !show;
    const label = show ? "이전 게시 요청 다시 확인" : "";
    ui.publish.querySelector("span").textContent = !mock && show ? label : "인스타그램에 게시하기";
    ui.mockPublish.textContent = mock && show ? `${label} (모의)` : "모의 게시로 흐름 테스트";
    if (show) {
      const when = (record.sentAt || record.createdAt || "").slice(0, 16).replace("T", " ");
      const changed = record.caption !== fullCaption(ui.caption.value, ui.hashtags.value);
      ui.pendingText.textContent = `${when}에 보낸 게시 요청(요청 ID ${record.requestId.slice(0, 8)}…)의 결과를 아직 확인하지 못했어요. `
        + "다시 확인하면 같은 요청 ID로 보내 중복 게시되지 않아요."
        + (changed ? " 그때 보낸 본문으로 확인해요 (지금 고친 본문은 이 요청이 끝난 뒤 새로 게시할 때 쓰여요)." : "")
        + (record.approvalHash !== current.approvalHash ? " 카드뉴스 승인 내용이 그 뒤로 바뀌었어요. 인스타그램에서 실제 게시 여부를 먼저 확인해 주세요." : "");
    }
  }

  function discardPending() {
    const mode = modeOf(!isLive());
    if (!confirm("이 게시 요청이 실제로 올라갔는지 인스타그램에서 먼저 확인해 주세요. 요청을 버리면 다음 게시는 새 요청으로 보내져 같은 카드뉴스가 두 번 올라갈 수 있어요. 버릴까요?")) return;
    clearRecord(mode, current.id);
    setStatus("info", "결과를 모르는 게시 요청을 버렸어요", ["다음에 게시하면 새 요청 ID로 보내요."]);
    syncPending();
    updatePublish();
  }

  function publish() {
    if (!isLive()) return; // 실제 API가 없으면 게시하지 않습니다 (버튼도 꺼져 있음)
    const record = loadRecord("live", current.id);
    if (unsettled(record)) {
      runPublish(false); // 같은 요청 다시 확인 (새 게시 아님)
      return;
    }
    const again = record && record.status === "published" && record.approvalHash === current.approvalHash;
    if (!confirm(again ? "이 카드뉴스는 이미 게시했어요. 한 번 더 새로 게시할까요?"
      : "최종 카드뉴스 5장과 본문을 인스타그램에 게시할까요? 게시 후에는 인스타그램에서 직접 고치거나 지워야 해요.")) return;
    runPublish(false);
  }

  function mockPublish() {
    runPublish(true);
  }

  async function copy(which) {
    const text = which === "caption" ? ui.caption.value.trim() : which === "tags" ? parseTags(ui.hashtags.value).join(" ") : fullCaption(ui.caption.value, ui.hashtags.value);
    if (!text) {
      setStatus("info", "복사할 내용이 없어요");
      return;
    }
    const ok = await copyText(text);
    const done = { caption: "본문을 복사했어요", tags: "해시태그를 복사했어요", all: "본문과 해시태그를 복사했어요" }[which];
    setStatus(ok ? "info" : "error", ok ? done : "복사하지 못했어요. 직접 선택해서 복사해 주세요.");
  }

  function open() {
    const job = window.SemogwiCards && window.SemogwiCards.current();
    if (!job) return;
    if (!ui.dialog) build();
    current = job;
    const draft = loadDraft(job.id); // 이 작업의 초안만 불러옵니다 (AI를 자동으로 부르지 않음)
    ui.caption.value = draft.caption;
    ui.hashtags.value = draft.hashtags;
    generatedFor = draft.generatedFor;
    if (!aiBusy) ui.status.hidden = true;
    syncAi();
    ui.demoNote.hidden = !job.demo;
    syncPending(); // 닫았다 열거나 새로고침해도 결과를 모르는 게시 요청을 그대로 이어서 보여 줌
    updateCounter();
    ui.dialog.showModal();
    renderAccount();
    renderPreviews();
  }

  function close() {
    if (busy) return;
    if (current) saveDraft(current.id, currentDraft());
    ui.dialog.close();
  }

  // ---------- 다운로드 화면의 '인스타그램 게시' 버튼 ----------
  function syncButton(job) {
    const button = document.getElementById("instagram-open");
    if (!button) return;
    button.disabled = !job;
    button.title = job ? "" : "카드뉴스 제작과 최종 승인이 끝나면 게시할 수 있어요";
    // 다른 작업으로 바뀌면 열려 있던 창을 닫습니다 (게시 정보가 섞이지 않게)
    if (ui.dialog && ui.dialog.open && (!job || !current || job.id !== current.id)) {
      busy = false;
      ui.dialog.close();
    }
  }

  function init() {
    const button = document.getElementById("instagram-open");
    if (!button) return;
    if (!button.querySelector("svg")) button.prepend(instagramIcon());
    button.addEventListener("click", open);
    document.addEventListener("semogwi:cards", (e) => syncButton(e.detail));
    syncButton(window.SemogwiCards ? window.SemogwiCards.current() : null);
  }

  window.SemogwiInstagram = Object.freeze({ parseTags, fullCaption, MockInstagramApi });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
