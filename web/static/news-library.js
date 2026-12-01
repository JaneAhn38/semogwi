// 귀여운 소식 설정 자료 보관함 (입력 화면 위쪽). 캐릭터 소개의 조사 자료 보관함과 같은 방식·모양(.library-*)을 씁니다.
// - 서버: /api/news-library (app/news_library_api.py). 저장 위치는 data/news-settings (조사 자료 data/research와 따로)
// - 지금 입력 내용과 첨부 이미지(표지·굿즈 등)를 이름을 붙여 저장·덮어쓰기·다른 이름으로 저장하고, 불러오기·이름 변경·삭제합니다
// - 자료 이름은 카드뉴스 제목과 따로입니다. AI를 부르지 않습니다. 필수 칸이 비어 있어도 초안으로 저장합니다
// - 팀 예시 설정(web/fixtures/news)은 '예시'로 함께 보여 주고 불러오기만 합니다
"use strict";

(() => {
  const LOADED_PREFIX = "semogwi.newsLibrary.loaded."; // 작업마다 '지금 불러온(덮어쓸) 자료' id
  const state = { items: [], loading: false, busy: false, renaming: "", message: "", error: "" };
  let root = null;

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key === "class") node.className = value;
      else if (key === "dataset") Object.assign(node.dataset, value);
      else if (key.startsWith("aria-") || key === "role" || key === "for") node.setAttribute(key, value);
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node[key] = value;
    }
    node.append(...children.filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
    return node;
  }

  async function request(path, init) {
    let response;
    try {
      response = await fetch(path, init);
    } catch {
      throw new Error("서버에 연결하지 못했어요. run.bat이 실행 중인지 확인해 주세요.");
    }
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(typeof body.detail === "string" ? body.detail : "요청을 처리하지 못했어요.");
    }
    return response.json();
  }
  const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

  const draft = () => window.SemogwiNewsDraft;
  const jobId = () => (draft() && draft().current() ? draft().current().id : "");
  const loadedId = () => (jobId() ? localStorage.getItem(LOADED_PREFIX + jobId()) || "" : "");
  function setLoaded(id, saveId) {
    try {
      if (saveId) localStorage.setItem(LOADED_PREFIX + id, saveId);
      else localStorage.removeItem(LOADED_PREFIX + id);
    } catch {
      // 저장 공간이 없으면 이번 화면에서만
    }
  }

  const when = (iso) => (iso ? iso.slice(0, 16).replace("T", " ").replace(/-/g, ".") : "");
  const nameOf = (item) => item.name || item.title || "이름 없는 설정 자료";

  async function refresh() {
    state.loading = true;
    render();
    try {
      state.items = (await request("/api/news-library")).items;
      state.error = "";
    } catch (error) {
      state.error = error.message;
    } finally {
      state.loading = false;
      render();
    }
  }

  // 화면 입력을 먼저 서버 작업에 저장한 뒤 보관함에 복사합니다
  async function run(task, done) {
    if (state.busy) return;
    state.busy = true;
    state.error = "";
    state.message = "";
    render();
    try {
      await task();
      state.message = done;
    } catch (error) {
      state.error = error.message;
    } finally {
      state.busy = false;
      render();
    }
  }

  function saveNew() {
    const input = root.querySelector("[data-library-name]");
    const name = input.value.trim();
    run(async () => {
      const job = await draft().prepare();
      if (!job) throw new Error("입력 화면을 아직 준비하지 못했어요. 잠시 뒤 다시 눌러 주세요.");
      const result = await request(`/api/jobs/${job.id}/news-library`, json("POST", { name }));
      state.items = result.items;
      setLoaded(job.id, result.item.id); // 이어서 고친 뒤 '덮어쓰기'로 같은 자료에 저장할 수 있게
      input.value = "";
    }, "새 자료로 저장했어요. 첨부 이미지도 함께 저장했어요.");
  }

  function overwrite(item) {
    if (!confirm(`'${nameOf(item)}' 자료를 지금 입력 내용과 이미지로 덮어쓸까요? 예전 내용은 되돌릴 수 없어요.`)) return;
    run(async () => {
      const job = await draft().prepare();
      const result = await request(`/api/jobs/${job.id}/news-library/${item.id}`, { method: "PUT" });
      state.items = result.items;
      setLoaded(job.id, item.id);
    }, `'${nameOf(item)}' 자료에 덮어썼어요.`);
  }

  function load(item) {
    const current = draft() && draft().current();
    if (current && current.state !== "draft") {
      state.error = "이미 시작한 작업에는 불러올 수 없어요. '새 카드뉴스'에서 불러와 주세요.";
      render();
      return;
    }
    if (!confirm(`지금 입력한 내용과 첨부 이미지가 '${nameOf(item)}' 자료로 바뀌어요. 불러올까요?`)) return;
    run(async () => {
      const ok = await draft().load(`news-library/${encodeURIComponent(item.id)}/load`);
      if (!ok) throw new Error("불러오지 못했어요. 위쪽 안내를 확인해 주세요.");
      setLoaded(jobId(), item.source === "saved" ? item.id : ""); // 예시는 덮어쓰지 않음
    }, `'${nameOf(item)}' 자료를 불러왔어요.`);
  }

  function rename(item, value) {
    const name = value.trim();
    if (!name) {
      state.error = "자료 이름을 적어 주세요.";
      render();
      return;
    }
    run(async () => {
      state.items = (await request(`/api/news-library/${item.id}`, json("PATCH", { name }))).items;
      state.renaming = "";
    }, "자료 이름을 바꿨어요. 카드뉴스 제목은 그대로예요.");
  }

  function remove(item) {
    if (!confirm(`'${nameOf(item)}' 자료를 삭제할까요? 저장한 이미지도 함께 지워지고 되돌릴 수 없어요. (이 자료로 이미 만든 카드뉴스는 그대로예요)`)) return;
    run(async () => {
      state.items = (await request(`/api/news-library/${item.id}`, { method: "DELETE" })).items;
      if (loadedId() === item.id) setLoaded(jobId(), "");
    }, "자료를 삭제했어요.");
  }

  function itemRow(item) {
    const saved = item.source === "saved";
    const isLoaded = saved && item.id === loadedId();
    const facts = [
      item.title ? `카드뉴스 제목: ${item.title}` : "카드뉴스 제목 없음",
      item.infoType === "real" ? "실제 정보" : item.infoType === "fictional" ? "가상 정보" : "",
      item.imageCount ? `이미지 ${item.imageCount}장${item.hasCover ? " (표지 포함)" : ""}` : "",
    ].filter(Boolean).join(" · ");
    const dates = saved ? `저장 ${when(item.createdAt)}${item.updatedAt && item.updatedAt !== item.createdAt ? ` · 수정 ${when(item.updatedAt)}` : ""}` : "팀 예시 (불러오기만 할 수 있어요)";
    const draftNote = item.missing && item.missing.length ? `초안 · 비어 있는 필수 칸 ${item.missing.length}개` : "";
    const body = state.renaming === item.id
      ? el("form", { class: "library-rename", onsubmit: (e) => { e.preventDefault(); rename(item, e.target.elements.name.value); } },
        el("input", { name: "name", type: "text", maxLength: 40, value: item.name, "aria-label": "새 자료 이름", autocomplete: "off" }),
        el("div", { class: "library-actions" },
          el("button", { class: "btn btn-primary btn-small", type: "submit", textContent: "이름 저장", disabled: state.busy }),
          el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "취소", onclick: () => { state.renaming = ""; render(); } })),
        el("p", { class: "hint", textContent: "자료 이름만 바뀌어요. 카드뉴스 제목과 이미지는 그대로예요." }))
      : el("div", { class: "library-actions" },
        el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "불러오기", disabled: state.busy, onclick: () => load(item) }),
        saved ? el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "덮어쓰기", disabled: state.busy, onclick: () => overwrite(item) }) : "",
        saved ? el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "이름 바꾸기", disabled: state.busy, onclick: () => { state.renaming = item.id; render(); } }) : "",
        saved ? el("button", { class: "btn btn-ghost btn-small", type: "button", textContent: "삭제", disabled: state.busy, onclick: () => remove(item) }) : "");
    return el("li", { class: `news-library-item${isLoaded ? " is-loaded" : ""}${saved ? "" : " is-example"}`, dataset: { libraryItem: item.id } },
      el("div", { class: "news-library-head" },
        el("b", { textContent: nameOf(item) }),
        saved ? "" : el("span", { class: "news-library-badge", textContent: "예시" }),
        isLoaded ? el("span", { class: "news-library-badge is-loaded", textContent: "불러온 자료" }) : ""),
      el("small", { class: "hint", textContent: facts }),
      el("small", { class: "hint", textContent: dates }),
      draftNote ? el("small", { class: "hint news-library-draft", textContent: draftNote }) : "",
      body);
  }

  function render() {
    if (!root) return;
    const saved = state.items.filter((i) => i.source === "saved");
    const examples = state.items.filter((i) => i.source !== "saved");
    const loaded = saved.find((i) => i.id === loadedId());
    root.replaceChildren(
      el("div", { class: "news-library-top" },
        el("h3", { textContent: "저장한 설정 자료" }),
        el("p", { class: "hint", textContent: "입력한 내용과 첨부 이미지(표지·굿즈)를 이름을 붙여 저장해요. 필수 칸이 비어 있어도 초안으로 저장돼요. AI를 쓰지 않아요." })),
      el("div", { class: "news-library-save" },
        el("input", { type: "text", maxLength: 40, placeholder: "자료 이름 (비우면 소식 제목)", "aria-label": "저장할 자료 이름", autocomplete: "off", dataset: { libraryName: "" } }),
        el("button", { class: "btn btn-primary btn-small", type: "button", disabled: state.busy, textContent: loaded ? "다른 이름으로 저장" : "새로 저장", onclick: saveNew }),
        loaded ? el("button", { class: "btn btn-ghost btn-small", type: "button", disabled: state.busy, textContent: `'${nameOf(loaded)}'에 덮어쓰기`, onclick: () => overwrite(loaded) }) : ""),
      state.error ? el("p", { class: "library-error", role: "alert", textContent: state.error }) : "",
      state.message ? el("p", { class: "hint news-library-message", role: "status", textContent: state.message }) : "",
      state.loading ? el("p", { class: "hint", textContent: "목록을 불러오는 중…" }) : "",
      saved.length ? el("ul", { class: "news-library-list", "aria-label": "저장한 설정 자료" }, ...saved.map(itemRow))
        : state.loading ? "" : el("p", { class: "hint", textContent: "아직 저장한 자료가 없어요." }),
      examples.length ? el("details", { class: "news-library-examples" },
        el("summary", { textContent: `팀 예시 설정 ${examples.length}개` }),
        el("ul", { class: "news-library-list" }, ...examples.map(itemRow))) : "");
  }

  function init() {
    root = document.getElementById("news-library");
    if (!root) return;
    refresh();
  }

  window.SemogwiNewsLibrary = Object.freeze({ refresh });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
