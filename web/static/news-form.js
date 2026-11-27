// 귀여운 소식: 가상 설정 자료 입력 양식 (2026-11-27)
// - 화면 양식으로 입력하거나 JSON으로 불러오기/내보내기 합니다. 형식은 서버의 app/news.py와 같습니다.
// - 팀이 등록한 가상 캐릭터(web/fixtures/characters)를 고를 수 있습니다.
// - 저장·검사는 서버가 합니다. 여기서는 값을 모아 onChange로 넘기고, 꼭 필요한 칸과 브랜드 경고를 보여 줍니다.
(() => {
  "use strict";

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key === "class") node.className = value;
      else if (key === "dataset") Object.assign(node.dataset, value);
      else if (key.startsWith("aria-")) node.setAttribute(key, value);
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node[key] = value;
    }
    node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
    return node;
  }

  const LIST_LABELS = { perks: "한정 특전", howTo: "예약·구매 방법", notices: "주의사항" };
  const FIELD_LABELS = { title: "소식 제목", kinds: "종류", "character.name": "캐릭터 이름", period: "기간" };

  function blank() {
    return {
      title: "", kinds: [], mainKind: "", period: "", hours: "", closed: "", entry: "", seller: "", channel: "", memo: "",
      character: { id: "", name: "", intro: "" },
      place: { name: "", address: "", station: "", exit: "", exitSide: "", walk: "" },
      goods: [], collab: { brand: "", benefit: "", items: [] }, perks: [], howTo: [], notices: [],
    };
  }

  // 불러온 JSON을 양식이 아는 모양으로 맞춥니다. 모르는 키는 버리고, 검사는 서버가 합니다.
  function normalize(raw) {
    const base = blank();
    const src = raw && typeof raw === "object" ? raw : {};
    const text = (v) => (typeof v === "string" || typeof v === "number" ? String(v) : "");
    for (const key of ["title", "mainKind", "period", "hours", "closed", "entry", "seller", "channel", "memo"]) base[key] = text(src[key]);
    base.kinds = Array.isArray(src.kinds) ? src.kinds.filter((k) => typeof k === "string") : [];
    for (const part of ["character", "place"]) {
      const obj = src[part] && typeof src[part] === "object" ? src[part] : {};
      for (const key of Object.keys(base[part])) base[part][key] = text(obj[key]);
    }
    base.goods = (Array.isArray(src.goods) ? src.goods : []).slice(0, 4).map((g) => ({ name: text(g && g.name), type: text(g && g.type), price: text(g && g.price) }));
    const collab = src.collab && typeof src.collab === "object" ? src.collab : {};
    base.collab = { brand: text(collab.brand), benefit: text(collab.benefit), items: (Array.isArray(collab.items) ? collab.items : []).map(text).slice(0, 4) };
    for (const key of Object.keys(LIST_LABELS)) base[key] = (Array.isArray(src[key]) ? src[key] : []).map(text);
    return base;
  }

  // 서버의 news.missing과 같은 기준 (안내용. 시작할 때 서버가 다시 검사합니다)
  function missingOf(s) {
    const lacking = [];
    if (!s.title.trim()) lacking.push("소식 제목");
    if (!s.kinds.length) lacking.push("종류");
    if (!s.character.name.trim()) lacking.push("캐릭터 이름");
    if (!s.period.trim()) lacking.push("기간");
    const main = s.mainKind || s.kinds[0];
    if (main === "popup" && !s.place.name.trim()) lacking.push("장소 이름 (팝업)");
    if (main === "goods" && !s.goods.some((g) => g.name.trim() || g.price.trim())) lacking.push("상품 1개 이상 (굿즈)");
    if (main === "collab" && !s.collab.brand.trim()) lacking.push("콜라보 브랜드 (콜라보)");
    return lacking;
  }

  function create(root, opts) {
    const cfg = opts.news || {};
    const limits = cfg.limits || {};
    let value = blank();
    let disabled = false;
    const inputs = new Map(); // path -> input
    const sections = {};

    const changed = () => {
      value = read();
      syncKinds();
      renderStatus();
      if (!disabled) opts.onChange(clone(value));
    };

    function input(path, label, { max, placeholder = "", required = false, type = "text", wide = false } = {}) {
      const id = `news-${path.replace(/\./g, "-")}`;
      const node = el("input", { id, type, maxLength: max || 200, placeholder, autocomplete: "off", dataset: { path } });
      node.addEventListener("change", changed);
      inputs.set(path, node);
      return el("div", { class: `news-input${wide ? " is-wide" : ""}` },
        el("label", { htmlFor: id }, label, required ? el("span", { class: "req", textContent: "필수" }) : null), node);
    }

    function select(path, label, choices) {
      const id = `news-${path.replace(/\./g, "-")}`;
      const node = el("select", { id, dataset: { path } }, ...choices.map(([v, t]) => el("option", { value: v, textContent: t })));
      node.addEventListener("change", changed);
      inputs.set(path, node);
      return el("div", { class: "news-input" }, el("label", { htmlFor: id, textContent: label }), node);
    }

    function lines(path, label, count, max) {
      const id = `news-${path}`;
      const node = el("textarea", { id, rows: Math.min(count, 4), placeholder: `한 줄에 하나씩 (${count}개까지, 줄마다 ${max}자)`, dataset: { path, lines: count } });
      node.addEventListener("change", changed);
      inputs.set(path, node);
      return el("div", { class: "news-input is-wide" }, el("label", { htmlFor: id, textContent: label }), node);
    }

    function section(key, title, hint, ...children) {
      const node = el("div", { class: "news-section", dataset: { section: key } },
        el("h3", { textContent: title }), hint ? el("p", { class: "hint", textContent: hint }) : null, el("div", { class: "news-grid" }, ...children));
      sections[key] = node;
      return node;
    }

    // ---------- 불러오기 / 내보내기 ----------
    const exampleSelect = el("select", { "aria-label": "예시 설정 자료" }, el("option", { value: "", textContent: "예시 고르기" }),
      ...(opts.examples || []).map((e) => el("option", { value: e.id, textContent: e.name })));
    const fileInput = el("input", { type: "file", accept: "application/json,.json", hidden: true });
    fileInput.addEventListener("change", async () => {
      const file = fileInput.files[0];
      fileInput.value = "";
      if (!file) return;
      try {
        const data = JSON.parse(await file.text());
        load(data && data.setting ? data.setting : data);
        status.error = "";
      } catch {
        status.error = "JSON 파일을 읽지 못했어요. 내보내기로 받은 파일 형식인지 확인해 주세요.";
      }
      renderStatus();
    });
    const tools = el("div", { class: "news-tools" },
      exampleSelect,
      el("button", { type: "button", class: "btn btn-ghost btn-small", textContent: "예시 불러오기", onclick: () => {
        const found = (opts.examples || []).find((e) => e.id === exampleSelect.value);
        if (found && confirmReplace()) load(found.setting);
      } }),
      el("button", { type: "button", class: "btn btn-ghost btn-small", textContent: "JSON 불러오기", onclick: () => { if (confirmReplace()) fileInput.click(); } }),
      el("button", { type: "button", class: "btn btn-ghost btn-small", textContent: "JSON 내보내기", onclick: exportJson }),
      fileInput);

    function confirmReplace() {
      const filled = value.title || value.period || value.character.name;
      return !filled || confirm("지금 입력한 설정 자료를 불러온 내용으로 바꿀까요?");
    }

    function exportJson() {
      const data = { name: value.title || "귀여운 소식 설정", setting: read() };
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const link = el("a", { href: URL.createObjectURL(blob), download: `${(value.title || "귀여운소식").replace(/[\\/:*?"<>|\s]+/g, "-")}.json` });
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }

    // ---------- 가상 캐릭터 ----------
    const characterList = el("div", { class: "news-characters" },
      ...(opts.characters || []).map((c) => el("div", { class: "news-character" },
        c.images[0] ? el("img", { src: `/api/news/characters/${encodeURIComponent(c.id)}/images/${encodeURIComponent(c.images[0])}`, alt: "", width: 56, height: 56 }) : null,
        el("div", { class: "news-character-text" }, el("b", { textContent: c.name }), el("small", { textContent: c.intro })),
        el("button", { type: "button", class: "btn btn-ghost btn-small", textContent: "이 캐릭터 쓰기", dataset: { character: c.id },
          onclick: () => { if (!disabled) opts.onUseCharacter(c.id); } }))));
    if (!(opts.characters || []).length) characterList.append(el("p", { class: "hint", textContent: "등록된 가상 캐릭터가 없어요. web/fixtures/characters에 추가할 수 있어요." }));

    // ---------- 종류 ----------
    const kindBox = el("div", { class: "chip-group news-kinds" },
      ...(cfg.kinds || []).map((k) => {
        const box = el("input", { type: "checkbox", value: k.id, dataset: { kind: k.id } });
        box.addEventListener("change", changed);
        return el("label", { class: "chip news-kind", style: `--kind:${k.color}` }, box, el("span", { textContent: k.label }));
      }));
    const mainSelect = el("select", { id: "news-mainKind", dataset: { path: "mainKind" } });
    mainSelect.addEventListener("change", changed);

    function syncKinds() {
      const labels = Object.fromEntries((cfg.kinds || []).map((k) => [k.id, k.label]));
      const current = value.mainKind && value.kinds.includes(value.mainKind) ? value.mainKind : value.kinds[0] || "";
      mainSelect.replaceChildren(...(value.kinds.length ? value.kinds : [""]).map((k) => el("option", { value: k, textContent: k ? labels[k] : "종류를 먼저 골라 주세요", selected: k === current })));
      mainSelect.disabled = disabled || value.kinds.length < 2;
      value.mainKind = current;
      for (const [key, node] of Object.entries(sections)) {
        if (["goods", "collab"].includes(key)) node.hidden = !value.kinds.includes(key);
      }
    }

    const goodsRows = el("div", { class: "news-rows is-wide" },
      ...Array.from({ length: limits.goodsItems || 4 }, (_, n) => el("div", { class: "news-row" },
        el("span", { class: "news-row-no", textContent: `${n + 1}` }),
        input(`goods.${n}.name`, "상품 이름", { max: (limits.goods || {}).name }),
        input(`goods.${n}.type`, "종류·크기", { max: (limits.goods || {}).type }),
        input(`goods.${n}.price`, "가격", { max: (limits.goods || {}).price, placeholder: "예: 15,000원" }))));
    const collabItems = el("div", { class: "news-rows is-wide" },
      ...Array.from({ length: limits.collabItems || 4 }, (_, n) => input(`collab.items.${n}`, `구성 ${n + 1}`, { max: limits.collabItemMax })));

    const text = limits.text || {};
    const place = limits.place || {};
    const lists = limits.lists || {};
    const status = { error: "", warnings: [], serverMissing: null };
    const statusBox = el("div", { class: "news-status", role: "status" });

    root.replaceChildren(
      el("p", { class: "news-notice" }, el("b", { textContent: "가상 정보로 만들어요. " }),
        "팀이 만든 가상 캐릭터와 지어낸 행사·상품·브랜드만 적어 주세요. 실제 브랜드 이름은 쓰지 않아요. AI는 여기 적힌 내용만 쓰고, 웹 조사는 하지 않아요.",
        el("br"), el("small", { textContent: `모든 카드 하단: ${cfg.disclaimer || ""}` })),
      tools,
      section("character", "가상 캐릭터", "등록된 캐릭터를 고르면 이름·소개와 그림이 함께 들어가요.", characterList,
        input("character.name", "캐릭터 이름", { max: (limits.character || {}).name, required: true }),
        input("character.intro", "한 줄 소개", { max: (limits.character || {}).intro })),
      section("basic", "소식", "", input("title", "소식 제목 (표지 제목)", { max: text.title, required: true, wide: true }),
        el("div", { class: "news-input is-wide" }, el("span", { class: "news-label" }, "종류 (여러 개 가능)", el("span", { class: "req", textContent: "필수" })), kindBox),
        el("div", { class: "news-input" }, el("label", { htmlFor: "news-mainKind", textContent: "대표 종류 (3장 자세히 보기)" }), mainSelect),
        input("period", "기간", { max: text.period, required: true, placeholder: "예: 2026.12.05 ~ 12.28" }),
        input("hours", "운영 시간", { max: text.hours, placeholder: "예: 11:00 ~ 20:00" }),
        input("closed", "휴무", { max: text.closed })),
      section("place", "장소와 가상 약도", "약도는 실제 지도가 아니라 역·출구·핀만 그린 그림이에요.",
        input("place.name", "장소 이름", { max: place.name }), input("place.address", "주소 (가상)", { max: place.address }),
        input("place.station", "가까운 역", { max: place.station }), input("place.exit", "출구", { max: place.exit, placeholder: "예: 2번 출구" }),
        select("place.exitSide", "역에서 출구 방향", [["", "고르지 않음"], ...(cfg.exitSides || []).map((s) => [s.id, s.label])]),
        input("place.walk", "걸리는 시간", { max: place.walk, placeholder: "예: 도보 3분" }),
        input("entry", "입장 방식", { max: text.entry, wide: true, placeholder: "예: 사전 예약 + 현장 대기" })),
      section("goods", "굿즈", "상품은 4개까지 (3장에 2×2로 들어가요). 상품 사진은 아래 이미지에서 올려 주세요.", goodsRows,
        input("seller", "판매처 (가상)", { max: text.seller, wide: true })),
      section("collab", "콜라보", "콜라보 브랜드도 지어낸 이름만 써요.",
        input("collab.brand", "브랜드 (가상)", { max: (limits.collab || {}).brand }),
        input("collab.benefit", "혜택", { max: (limits.collab || {}).benefit, wide: true }), collabItems),
      section("points", "놓치면 안 될 포인트", "",
        ...Object.entries(LIST_LABELS).map(([key, label]) => lines(key, label, (lists[key] || {}).count || 4, (lists[key] || {}).max || 40))),
      section("wrap", "정리", "",
        input("channel", "채널 안내", { max: text.channel, placeholder: cfg.defaultChannel ? `비우면 ${cfg.defaultChannel}` : "" }),
        el("div", { class: "news-input is-wide" }, el("label", { htmlFor: "news-memo", textContent: "메모 (AI에게 줄 추가 설정, 선택)" }),
          (() => {
            const memo = el("textarea", { id: "news-memo", rows: 2, maxLength: text.memo || 1000, dataset: { path: "memo" } });
            memo.addEventListener("change", changed);
            inputs.set("memo", memo);
            return memo;
          })())),
      statusBox);

    function setPath(obj, path, v) {
      const parts = path.split(".");
      let cur = obj;
      parts.slice(0, -1).forEach((p, i) => {
        const nextIsIndex = /^\d+$/.test(parts[i + 1]);
        if (cur[p] === undefined) cur[p] = nextIsIndex ? [] : {};
        cur = cur[p];
      });
      cur[parts[parts.length - 1]] = v;
    }

    function getPath(obj, path) {
      return path.split(".").reduce((cur, p) => (cur === undefined || cur === null ? undefined : cur[p]), obj);
    }

    function read() {
      const out = blank();
      out.character.id = value.character.id; // 등록 캐릭터 id는 '이 캐릭터 쓰기'로만 정해집니다
      for (const [path, node] of inputs) {
        if (node.dataset.lines) setPath(out, path, node.value.split("\n").map((l) => l.trim()).filter(Boolean));
        else setPath(out, path, node.value.trim());
      }
      out.kinds = [...kindBox.querySelectorAll("input:checked")].map((b) => b.value);
      out.mainKind = out.kinds.includes(mainSelect.value) ? mainSelect.value : out.kinds[0] || "";
      out.goods = (out.goods || []).filter((g) => g && (g.name || g.type || g.price)).map((g) => ({ name: g.name || "", type: g.type || "", price: g.price || "" }));
      out.collab.items = (out.collab.items || []).filter(Boolean);
      if (out.character.name !== value.character.name) out.character.id = ""; // 이름을 직접 바꾸면 등록 캐릭터와의 연결을 끊습니다
      return out;
    }

    function fill() {
      for (const [path, node] of inputs) {
        const v = getPath(value, path);
        node.value = node.dataset.lines ? (v || []).join("\n") : v || "";
      }
      for (const box of kindBox.querySelectorAll("input")) box.checked = value.kinds.includes(box.value);
      syncKinds();
      renderStatus();
    }

    function load(raw) {
      value = normalize(raw);
      fill();
      if (!disabled) opts.onChange(clone(value));
    }

    function renderStatus() {
      const lacking = status.serverMissing || missingOf(value);
      const items = [];
      if (status.error) items.push(el("p", { class: "error", textContent: status.error }));
      if (lacking.length) items.push(el("p", { class: "news-missing", textContent: `시작하려면 채워 주세요: ${lacking.join(", ")}` }));
      if (status.warnings.length) {
        const words = [...new Set(status.warnings.map((w) => w.word))];
        items.push(el("p", { class: "news-warning", textContent: `실제 브랜드·캐릭터 이름처럼 보여요: ${words.join(", ")}. 가상 이름으로 바꿔 주세요.` }));
      }
      statusBox.replaceChildren(...items);
      statusBox.hidden = !items.length;
    }

    const clone = (v) => JSON.parse(JSON.stringify(v));
    fill();

    return {
      get: () => clone(read()),
      set(raw) {
        value = normalize(raw);
        fill();
      },
      reset() {
        value = blank();
        status.error = "";
        status.warnings = [];
        status.serverMissing = null;
        fill();
      },
      setDisabled(flag) {
        disabled = Boolean(flag);
        for (const node of root.querySelectorAll("input, select, textarea, button")) node.disabled = disabled;
        if (!disabled) syncKinds();
      },
      setStatus({ warnings, error } = {}) {
        if (warnings !== undefined) status.warnings = warnings || [];
        if (error !== undefined) status.error = error || "";
        renderStatus();
      },
      missing: () => missingOf(read()),
    };
  }

  window.SemogwiNewsForm = { create, normalize, missingOf, FIELD_LABELS };
})();
