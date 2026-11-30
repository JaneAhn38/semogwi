// 귀여운 소식: 소식 정보 입력 양식 (2026-11-27)
// - 맨 위에서 정보 종류(실제 정보 / 가상 정보)를 꼭 고릅니다. 실제 정보면 공식 출처(표시 이름 필수, 링크 선택)를 받습니다.
// - 화면 양식으로만 입력합니다 (예시·JSON 불러오기 없음. 예시 설정은 web/fixtures/news에 테스트용으로만 둠). 형식은 서버의 app/news.py와 같습니다.
// - 저장·검사는 서버가 합니다. 여기서는 값을 모아 onChange로 넘기고, 꼭 필요한 칸과 (가상 정보일 때) 브랜드 경고를 보여 줍니다.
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

  const LIST_LABELS = { notices: "방문 시 유의사항" };
  // 4장 두 칸짜리 목록 (서버 news.PERK_MAX·HOWTO_MAX). 예전 한 줄 글은 legacy 칸으로 옮깁니다 (내용을 잃지 않게)
  const PAIRS = { perks: { keys: ["condition", "name"], legacy: "name" }, howTo: { keys: ["title", "detail"], legacy: "detail" } };
  const FIELD_LABELS = { title: "소식 제목", kinds: "종류", "characters.0.name": "캐릭터 또는 브랜드명", period: "기간" };
  // 표지 정보 칸 (2026-11-30부터 이름·한 줄 소개만). 예전에 적은 종족·성격·특징·친구 칸은 화면에 없지만 저장 자료에 그대로 둡니다 (read()가 보존)
  const CHAR_FIELDS = [["name", "캐릭터 또는 브랜드명"], ["intro", "한 줄 소개"]];
  const CHAR_PLACEHOLDER = { name: "예: 세모귀 프렌즈", intro: "예: 겨울을 여는 귀여운 팝업" };
  const blankChar = () => ({ id: "", name: "", intro: "", species: "", personality: "", features: "", assetId: "" });

  function blank() {
    return {
      infoType: "", officialName: "", officialUrl: "",
      title: "", kinds: [], mainKind: "", period: "", hours: "", closed: "", entry: "", fee: "", what: "", event: "", seller: "", channel: "", memo: "",
      howToMode: "steps", howToNote: "",
      characters: [blankChar()],
      place: { name: "", address: "", station: "", exit: "", exitSide: "", walk: "" },
      goods: [], collab: { brand: "", benefit: "", items: [] }, perks: [], howTo: [], notices: [],
    };
  }

  // 불러온 JSON을 양식이 아는 모양으로 맞춥니다. 모르는 키는 버리고, 검사는 서버가 합니다.
  function normalize(raw) {
    const base = blank();
    const src = raw && typeof raw === "object" ? raw : {};
    const text = (v) => (typeof v === "string" || typeof v === "number" ? String(v) : "");
    for (const key of ["title", "mainKind", "period", "hours", "closed", "entry", "fee", "what", "event", "seller", "channel", "memo", "officialName", "officialUrl", "howToNote"]) base[key] = text(src[key]);
    base.howToMode = src.howToMode === "choice" ? "choice" : "steps";
    base.infoType = ["real", "fictional"].includes(src.infoType) ? src.infoType : "";
    base.kinds = Array.isArray(src.kinds) ? src.kinds.filter((k) => typeof k === "string") : [];
    const place = src.place && typeof src.place === "object" ? src.place : {};
    for (const key of Object.keys(base.place)) base.place[key] = text(place[key]);
    // 예전 형식(character 한 명)도 주인공으로 받습니다
    const chars = Array.isArray(src.characters) ? src.characters : src.character ? [src.character] : [];
    base.characters = chars.slice(0, 5).map((c) => {
      const obj = c && typeof c === "object" ? c : {};
      return Object.fromEntries(Object.keys(blankChar()).map((k) => [k, text(obj[k])]));
    });
    if (!base.characters.length) base.characters = [blankChar()];
    base.goods = (Array.isArray(src.goods) ? src.goods : []).slice(0, 4).map((g) => ({ name: text(g && g.name), type: text(g && g.type), price: text(g && g.price) }));
    const collab = src.collab && typeof src.collab === "object" ? src.collab : {};
    base.collab = { brand: text(collab.brand), benefit: text(collab.benefit), items: (Array.isArray(collab.items) ? collab.items : []).map(text).slice(0, 4) };
    for (const key of Object.keys(LIST_LABELS)) base[key] = (Array.isArray(src[key]) ? src[key] : []).map(text);
    for (const [key, def] of Object.entries(PAIRS)) {
      base[key] = (Array.isArray(src[key]) ? src[key] : []).slice(0, 4).map((v) => (typeof v === "string" ? { [def.legacy]: v } : v && typeof v === "object" ? v : {}))
        .map((v) => Object.fromEntries(def.keys.map((k) => [k, text(v[k])]))).filter((v) => def.keys.some((k) => v[k]));
    }
    return base;
  }

  // 서버의 news.missing과 같은 기준 (안내용. 시작할 때 서버가 다시 검사합니다)
  function missingOf(s) {
    const lacking = [];
    if (!s.infoType) lacking.push("정보 종류 (실제 정보 / 가상 정보)");
    if (!s.title.trim()) lacking.push("소식 제목");
    if (!s.kinds.length) lacking.push("종류");
    if (!s.characters[0].name.trim()) lacking.push("캐릭터 또는 브랜드명");
    if (!s.period.trim()) lacking.push("기간");
    const main = s.mainKind || s.kinds[0];
    if (main === "popup" && !s.place.name.trim()) lacking.push("장소 이름 (팝업)");
    // 3장이 굿즈 소개인 경우: 대표 굿즈, 또는 팝업 + 굿즈 (서버 news.detail_template과 같은 기준)
    const goodsPage = main === "goods" || (main === "popup" && s.kinds.includes("goods"));
    if (goodsPage && !s.goods.some((g) => g.name.trim() || g.price.trim())) lacking.push("상품 1개 이상 (굿즈)");
    if (main === "collab" && !s.collab.brand.trim()) lacking.push("콜라보 브랜드 (콜라보)");
    if (s.infoType === "real" && !s.officialName.trim()) lacking.push("공식 출처 표시 이름 (실제 정보)");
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
      syncInfo();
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

    // ---------- 표지 정보: 표지 이미지 · 캐릭터 또는 브랜드명 · 한 줄 소개 (첫 번째 칸 하나만 보여 줌) ----------
    const charLimits = limits.character || {};
    const charInputs = []; // 칸마다 { field: input }
    const charBox = el("div", { class: "news-char-list is-wide" });
    const btn = (label, onclick, extra = {}) => el("button", { type: "button", class: "btn btn-ghost btn-small", textContent: label, onclick, ...extra });

    function introCounter(node, nameNode) {
      const max = cfg.hookMax || 28;
      const note = el("small", { class: "hint news-counter" });
      const update = () => {
        const left = max - node.value.trim().length;
        const name = (nameNode && nameNode.value.trim()) || "캐릭터";
        note.classList.toggle("is-over", left < 0);
        note.textContent = left >= 0
          ? `표지 제목 위에 그대로 들어가요 · ${left}자 남음 (${max}자까지)`
          : `${-left}자 넘었어요. ${max}자를 넘으면 표지에는 기본 문구 '${name}의 새 소식'이 들어가요`;
      };
      node.addEventListener("input", update);
      if (nameNode) nameNode.addEventListener("input", update);
      update();
      return note;
    }

    function characterCard(c, i) {
      const fields = {};
      const grid = el("div", { class: "news-grid" }, ...CHAR_FIELDS.map(([key, label]) => {
        const id = `news-char-${i}-${key}`;
        // 한 줄 소개는 표지 제목 위 한 줄 글자 수(hookMax, 28자)까지
        const max = key === "intro" ? cfg.hookMax || 28 : charLimits[key] || 40;
        const node = el("input", { id, type: "text", maxLength: max, placeholder: CHAR_PLACEHOLDER[key] || "", autocomplete: "off", value: c[key] || "" });
        node.addEventListener("change", changed);
        fields[key] = node;
        // 한 줄 소개는 표지 제목 위 한 줄에 그대로 들어갑니다 (hookMax자 이내일 때만)
        const counter = key === "intro" ? introCounter(node, fields.name) : null;
        return el("div", { class: "news-input is-wide" },
          el("label", { htmlFor: id }, label, key === "name" ? el("span", { class: "req", textContent: "필수" }) : null), node, counter);
      }));
      charInputs[i] = fields;
      const upload = el("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true });
      upload.addEventListener("change", () => {
        const file = upload.files[0];
        upload.value = "";
        if (file && !disabled) opts.onUploadImage(i, file);
      });
      const url = c.assetId && opts.assetUrl ? opts.assetUrl(c.assetId) : "";
      const thumb = url ? el("img", { class: "news-char-thumb", src: url, alt: `${c.name || "표지"} 이미지` })
        : el("span", { class: "news-char-thumb is-empty", textContent: "이미지 없음" });
      // 끌어다 놓기: 캐릭터 소개 이미지 업로드와 같은 모양(.dropzone)·같은 코드(dropzone.js). 눌러도 파일을 고를 수 있어요
      const dropNote = el("small", { class: "news-drop-note", role: "alert", hidden: true });
      const drop = el("div", { class: "dropzone news-char-drop", role: "button", tabIndex: 0,
        "aria-label": "표지 이미지를 끌어다 놓거나 눌러서 고르기", onclick: () => { if (!disabled) upload.click(); },
        onkeydown: (e) => { if ((e.key === "Enter" || e.key === " ") && !disabled) { e.preventDefault(); upload.click(); } } },
        thumb,
        el("span", { class: "dropzone-title", textContent: url ? "새 이미지를 끌어다 놓아 바꾸기" : "이미지를 끌어다 놓거나 눌러서 고르세요" }),
        el("small", { textContent: "PNG, JPG, WebP · 10MB까지" }));
      if (window.SemogwiDropzone) {
        window.SemogwiDropzone.bind(drop, (files) => {
          const image = files.find(window.SemogwiDropzone.isImage);
          dropNote.hidden = Boolean(image);
          dropNote.textContent = image ? "" : "이미지 파일(PNG, JPG, WebP)만 올릴 수 있어요.";
          if (image) opts.onUploadImage(i, image);
        }, { enabled: () => !disabled });
      }
      return el("div", { class: `news-char${i === 0 ? " is-main" : ""}`, dataset: { index: i } },
        el("div", { class: "news-char-head" },
          el("div", { class: "news-char-dropbox" }, drop, dropNote),
          el("div", { class: "news-char-title" },
            el("small", { class: "hint", textContent: "표지에 들어갈 이미지를 첨부해 주세요" }),
            el("small", { class: "hint", textContent: "캐릭터 사진, 단체 이미지 모두 좋아요" })),
          el("div", { class: "news-char-actions" },
            btn(url ? "이미지 바꾸기" : "이미지 올리기", () => upload.click()),
            upload)),
        grid);
    }

    function renderCharacters() {
      charInputs.length = 0;
      // 표지 정보 카드 하나 (친구 추가·빼기 없음). 예전 자료의 친구 칸은 화면에 그리지 않고 저장 자료에만 남습니다
      charBox.replaceChildren(characterCard(value.characters[0] || blankChar(), 0));
      applyDisabled(charBox);
    }

    function applyDisabled(box) {
      if (!disabled) return;
      for (const node of box.querySelectorAll("input, select, textarea, button")) node.disabled = true;
    }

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
    // 4장 한정 특전·예약·구매 방법: 한 줄에 두 칸 (빈 줄은 저장할 때 뺍니다)
    const pairRows = (key, count, [a, b]) => el("div", { class: "news-rows is-wide" },
      ...Array.from({ length: count }, (_, n) => el("div", { class: "news-row is-pair" },
        el("span", { class: "news-row-no", textContent: `${n + 1}` }),
        input(`${key}.${n}.${a.key}`, a.label, { max: a.max, placeholder: n === 0 ? a.example : "" }),
        input(`${key}.${n}.${b.key}`, b.label, { max: b.max, placeholder: n === 0 ? b.example : "" }))));
    const perkLimits = limits.perk || {};
    const howToLimits = limits.howTo || {};
    const perkRows = pairRows("perks", limits.perkItems || 4, [
      { key: "condition", label: "증정 조건", max: perkLimits.condition, example: "예: 3만 원 이상 구매" },
      { key: "name", label: "특전 이름", max: perkLimits.name, example: "예: 크리스마스 스티커" }]);
    const howToRows = pairRows("howTo", limits.howToItems || 4, [
      { key: "title", label: "제목", max: howToLimits.title, example: "예: 사전 예약" },
      { key: "detail", label: "세부 안내", max: howToLimits.detail, example: "예: 네이버 예약" }]);
    const collabItems = el("div", { class: "news-rows is-wide" },
      ...Array.from({ length: limits.collabItems || 4 }, (_, n) => input(`collab.items.${n}`, `구성 ${n + 1}`, { max: limits.collabItemMax })));

    const text = limits.text || {};
    const place = limits.place || {};
    const lists = limits.lists || {};
    const status = { error: "", warnings: [], serverMissing: null };
    const statusBox = el("div", { class: "news-status", role: "status" });

    // ---------- 정보 종류: 실제 정보 / 가상 정보 (기본값 없음, 꼭 골라야 시작) ----------
    const infoBox = el("div", { class: "news-kinds", role: "radiogroup", "aria-label": "이 소식은 어떤 정보인가요?" },
      ...[["real", "실제 정보"], ["fictional", "가상 정보"]].map(([v, t]) => {
        const radio = el("input", { type: "radio", name: "news-infoType", value: v });
        radio.addEventListener("change", changed);
        return el("label", { class: "news-kind" }, radio, ` ${t}`);
      }));
    const infoHint = el("p", { class: "hint" });
    const INFO_HINTS = {
      "": "고르면 그에 맞게 안내 문구와 카드 하단이 바뀌어요.",
      fictional: `팀이 만든 가상 캐릭터·행사로 만들어요. 모든 카드 하단에 고지 문구가 들어가요: ${cfg.disclaimer || ""}`,
      real: "공식 출처에서 확인한 내용만 적어 주세요. 카드 하단 출처 칸에 공식 출처 표시 이름이 들어가요.",
    };
    const officialBox = section("official", "공식 출처", "표시 이름은 카드 하단 출처 칸에 나와요. 링크는 설정과 JSON에만 저장돼요.",
      input("officialName", "공식 출처 표시 이름", { max: text.officialName, required: true, placeholder: "예: 산리오코리아 공식 인스타그램" }),
      input("officialUrl", "공식 출처 링크 (선택)", { max: text.officialUrl, type: "url", wide: true, placeholder: "https://…" }));
    // 가상 정보일 때만 붙는 이름표 '(가상)'
    const fictionLabels = [];
    const fictionLabel = (path, base) => {
      const label = root.querySelector(`label[for="news-${path.replace(/\./g, "-")}"]`);
      if (label) fictionLabels.push([label, base]);
    };

    const MAP_HINT = "2장 약도에 들어가요. 약도는 실제 지도가 아니라 역·출구·핀만 그린 그림이에요.";

    function syncInfo() {
      const info = value.infoType || "";
      for (const radio of infoBox.querySelectorAll("input")) radio.checked = radio.value === info;
      infoHint.textContent = INFO_HINTS[info];
      officialBox.hidden = info !== "real";
      for (const [label, base] of fictionLabels) label.firstChild.textContent = info === "fictional" ? `${base} (가상)` : base;
      sections.map.querySelector("h3").textContent = info === "fictional" ? "가상 약도 정보" : "약도 정보";
      sections.map.querySelector(".hint").textContent = info === "real"
        ? MAP_HINT + " 공식 안내와 같은 역·출구를 적어 주세요."
        : MAP_HINT;
      sections.collab.querySelector(".hint").textContent = info === "fictional" ? "콜라보 브랜드도 지어낸 이름만 써요." : "브랜드 이름은 공식 표기 그대로 적어 주세요.";
    }

    root.replaceChildren(
      el("div", { class: "news-section", dataset: { section: "info" } },
        el("h3", {}, "이 소식은 어떤 정보인가요?", el("span", { class: "req", textContent: "필수" })), infoBox, infoHint,
        el("p", { class: "hint", textContent: "어느 쪽이든 웹 조사는 하지 않고, 여기 입력한 정보로만 카드를 만들어요." })),
      officialBox,
      section("character", "표지 정보", "", charBox),
      section("basic", "소식", "", input("title", "소식 제목 (표지 제목)", { max: text.title, required: true, wide: true }),
        el("div", { class: "news-input is-wide" }, el("span", { class: "news-label" }, "종류 (여러 개 가능)", el("span", { class: "req", textContent: "필수" })), kindBox),
        el("div", { class: "news-input" }, el("label", { htmlFor: "news-mainKind", textContent: "대표 종류 (3장 자세히 보기)" }), mainSelect)),
      // 2장 '한눈에 보기'와 같은 순서: 운영 기간 → 장소 → 운영 시간 → 휴무 → 입장료 → 입장 방식 → 무엇을
      section("visit", "팝업 방문 정보", "2장 '한눈에 보기'에 이 순서대로 들어가요. 장소에는 건물명·지점명·층수까지 함께 적어 주세요 (길면 2줄로 보여요). 비운 선택 항목은 카드에서 빠져요.",
        input("period", "운영 기간", { max: text.period, required: true, wide: true, placeholder: "예: 2026.12.05 ~ 12.28" }),
        // 장소 한 칸에 건물명·지점명·층수까지 (별도 주소 칸 없음. 예전에 저장한 주소는 read()가 그대로 보존)
        input("place.name", "장소 (건물명·지점·층수)", { max: place.name, wide: true, placeholder: "예: 솜사탕몰 본관 3층 구름홀" }),
        input("hours", "운영 시간", { max: text.hours, placeholder: "예: 11:00 ~ 20:00" }),
        input("closed", "휴무", { max: text.closed, placeholder: "예: 매주 월요일" }),
        input("fee", "입장료 (선택)", { max: text.fee, placeholder: "예: 무료 / 5,000원" }),
        input("entry", "입장 방식", { max: text.entry, placeholder: "예: 사전 예약 + 현장 대기" }),
        input("what", "무엇을 (선택, 비우면 캐릭터·종류로 자동 작성)", { max: text.what, wide: true, placeholder: "예: 세모와 친구들의 팝업·굿즈" })),
      section("map", "약도 정보", MAP_HINT,
        input("place.station", "가까운 역", { max: place.station }), input("place.exit", "출구", { max: place.exit, placeholder: "예: 2번 출구" }),
        select("place.exitSide", "역에서 출구 방향", [["", "고르지 않음"], ...(cfg.exitSides || []).map((s) => [s.id, s.label])]),
        input("place.walk", "걸리는 시간", { max: place.walk, placeholder: "예: 도보 3분" })),
      // SPECIAL EVENT: 4장 한정 특전의 '특별 이벤트' 카드 (팝업만 고른 소식은 3장 팝업 상세의 핑크 상자). 비우면 숨깁니다
      section("event", "SPECIAL EVENT (선택)", "4장 '놓치면 안 될 포인트'의 한정 특전에 '특별 이벤트' 카드로 들어가요. 대표 이벤트 하나만 짧게 적어 주세요 (특전과 같은 내용이면 한 번만 보여요). 비우면 카드를 숨겨요.",
        input("event", "대표 이벤트", { max: text.event, wide: true, placeholder: "예: 첫 방문 고객 세모 스티커 증정" })),
      section("goods", "굿즈", "상품은 4개까지 (3장에 2×2로 들어가요). 상품 사진은 아래 이미지에서 올려 주세요.", goodsRows,
        input("seller", "판매처", { max: text.seller, wide: true })),
      section("collab", "콜라보", "콜라보 브랜드도 지어낸 이름만 써요.",
        input("collab.brand", "브랜드", { max: (limits.collab || {}).brand }),
        input("collab.benefit", "혜택", { max: (limits.collab || {}).benefit, wide: true }), collabItems),
      // 4장: 한정 특전(카드) · 예약·구매 방법(가로 단계) · 방문 시 유의사항(체크 목록). 아이콘은 적은 글에 맞춰 자동으로 골라요
      section("points", "놓치면 안 될 포인트", "4장에 들어가요. 아이콘은 적은 내용(예: 스티커·쇼핑백·엽서·포토존, 예약·방문·구매)에 맞춰 자동으로 골라요. 빈 칸은 카드에서 빠져요.",
        el("span", { class: "news-label is-wide" }, "한정 특전 (4개까지, 증정 조건 · 특전 이름)"), perkRows,
        el("span", { class: "news-label is-wide" }, "예약·구매 방법 (4단계까지, 제목 · 세부 안내)"), howToRows,
        select("howToMode", "예약·구매 순서", (cfg.howToModes || [{ id: "steps", label: "차례대로 (화살표)" }, { id: "choice", label: "골라서 (또는)" }]).map((m) => [m.id, m.label])),
        input("howToNote", "추가 안내 (선택, 구매 제한 등)", { max: text.howToNote, placeholder: "예: 일부 한정 상품 1인당 최대 2개" }),
        ...Object.entries(LIST_LABELS).map(([key, label]) => lines(key, label, (lists[key] || {}).count || 5, (lists[key] || {}).max || 40))),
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
    fictionLabel("place.name", "장소 (건물명·지점·층수)");
    fictionLabel("seller", "판매처");
    fictionLabel("collab.brand", "브랜드");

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
      // 캐릭터 id(고른 팀·내 캐릭터)와 assetId(연결된 그림)는 목록 고르기·그림 올리기로만 정해집니다
      out.characters = value.characters.map((c, i) => {
        const fields = charInputs[i] || {};
        return { ...c, ...Object.fromEntries(CHAR_FIELDS.map(([key]) => [key, fields[key] ? fields[key].value.trim() : c[key]])) };
      });
      for (const [path, node] of inputs) {
        if (node.dataset.lines) setPath(out, path, node.value.split("\n").map((l) => l.trim()).filter(Boolean));
        else setPath(out, path, node.value.trim());
      }
      const info = infoBox.querySelector("input:checked");
      out.infoType = info ? info.value : "";
      out.kinds = [...kindBox.querySelectorAll("input:checked")].map((b) => b.value);
      out.mainKind = out.kinds.includes(mainSelect.value) ? mainSelect.value : out.kinds[0] || "";
      out.goods = (out.goods || []).filter((g) => g && (g.name || g.type || g.price)).map((g) => ({ name: g.name || "", type: g.type || "", price: g.price || "" }));
      out.collab.items = (out.collab.items || []).filter(Boolean);
      for (const [key, def] of Object.entries(PAIRS)) {
        out[key] = (out[key] || []).filter((v) => v && def.keys.some((k) => v[k])).map((v) => Object.fromEntries(def.keys.map((k) => [k, v[k] || ""])));
      }
      out.place.address = value.place.address || ""; // 화면에서 뺀 주소 칸: 예전에 저장한 값을 지우지 않고 그대로 보냅니다
      return out;
    }

    function fill() {
      for (const [path, node] of inputs) {
        const v = getPath(value, path);
        node.value = node.dataset.lines ? (v || []).join("\n") : v || "";
      }
      for (const box of kindBox.querySelectorAll("input")) box.checked = value.kinds.includes(box.value);
      renderCharacters();
      syncKinds();
      syncInfo();
      renderStatus();
    }

    function renderStatus() {
      const lacking = status.serverMissing || missingOf(value);
      const items = [];
      if (status.error) items.push(el("p", { class: "error", textContent: status.error }));
      if (lacking.length) items.push(el("p", { class: "news-missing", textContent: `시작하려면 채워 주세요: ${lacking.join(", ")}` }));
      if (status.warnings.length && value.infoType !== "real") {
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
        if (Boolean(flag) === disabled) return;
        disabled = Boolean(flag);
        for (const node of root.querySelectorAll("input, select, textarea, button")) node.disabled = disabled;
        if (!disabled) {
          value = read();
          renderCharacters(); // '친구로 추가' 같은 조건부 버튼을 원래대로
          syncKinds();
        }
      },
      refresh() {
        value = read();
        renderCharacters();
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
