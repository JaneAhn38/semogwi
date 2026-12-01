// Layout Spec(JSON)을 1080x1350 캔버스에 그립니다. 미리보기와 PNG가 같은 그림을 씁니다.
// 규격 설명: docs/layout-spec.md
"use strict";

const SemogwiRenderer = (() => {
  const WIDTH = 1080;
  const HEIGHT = 1350;
  const DEFAULT_FONTS = { display: "Jua", body: "Gowun Dodum" };
  const LINE_HEIGHT = 1.35;
  const MIN_FONT_RATIO = 0.6; // 글자가 넘치면 이 비율까지 줄이고, 그래도 넘치면 경고합니다 (글자를 자르지 않음)

  function fontStack(theme, token) {
    const family = (theme.fonts && theme.fonts[token]) || DEFAULT_FONTS[token];
    return `"${family}", "Malgun Gothic", sans-serif`;
  }

  function fontsReady(theme) {
    if (!document.fonts) return Promise.resolve();
    const fonts = (theme && theme.fonts) || DEFAULT_FONTS;
    return Promise.allSettled([document.fonts.load(`40px "${fonts.display}"`, "가A"), document.fonts.load(`40px "${fonts.body}"`, "가A")]);
  }

  function loadImage(src) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("이미지를 불러오지 못했어요"));
      img.src = src;
    });
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2));
  }

  function wrapLines(ctx, text, maxWidth) {
    const lines = [];
    for (const paragraph of text.split("\n")) {
      let line = "";
      for (const word of paragraph.split(" ")) {
        const candidate = line ? `${line} ${word}` : word;
        if (ctx.measureText(candidate).width <= maxWidth) {
          line = candidate;
          continue;
        }
        if (line) lines.push(line);
        line = "";
        // 한 단어가 줄보다 길 때만 글자 단위로 나눕니다
        for (const ch of word) {
          if (ctx.measureText(line + ch).width > maxWidth && line) {
            lines.push(line);
            line = ch;
          } else {
            line += ch;
          }
        }
      }
      lines.push(line);
    }
    return lines;
  }

  function drawText(ctx, el, theme) {
    const { x, y, w, h } = el.box;
    const minSize = Math.ceil(el.size * MIN_FONT_RATIO);
    let size = el.size;
    let lines;
    for (;;) {
      ctx.font = `${size}px ${fontStack(theme, el.font)}`;
      lines = wrapLines(ctx, el.text, w);
      const fits = lines.length <= el.maxLines && lines.length * size * LINE_HEIGHT <= h;
      if (fits || size <= minSize) break;
      size -= 2;
    }
    const lineHeight = size * LINE_HEIGHT;
    const overflow = lines.length > el.maxLines || lines.length * lineHeight > h || lines.some((l) => ctx.measureText(l).width > w);

    ctx.fillStyle = theme[el.color];
    ctx.textBaseline = "middle";
    ctx.textAlign = el.align;
    const anchor = el.align === "center" ? x + w / 2 : el.align === "right" ? x + w : x;
    const blockHeight = lines.length * lineHeight;
    const top = el.valign === "bottom" ? y + h - blockHeight : el.valign === "middle" ? y + (h - blockHeight) / 2 : y;
    lines.forEach((line, i) => ctx.fillText(line, anchor, top + lineHeight * (i + 0.5)));
    return overflow;
  }

  function starPath(ctx, r) {
    ctx.beginPath();
    for (let i = 0; i < 10; i++) {
      const radius = i % 2 ? r * 0.48 : r;
      const angle = -Math.PI / 2 + (i * Math.PI) / 5;
      ctx.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
    }
    ctx.closePath();
  }

  function heartPath(ctx, r) {
    ctx.beginPath();
    ctx.moveTo(0, r * 0.85);
    ctx.bezierCurveTo(-r * 1.25, -r * 0.1, -r * 0.65, -r * 1.05, 0, -r * 0.35);
    ctx.bezierCurveTo(r * 0.65, -r * 1.05, r * 1.25, -r * 0.1, 0, r * 0.85);
    ctx.closePath();
  }

  function trianglePath(ctx, r) {
    // 세모귀의 둥근 세모
    const [a, b, c] = [[0, -r], [r, r * 0.8], [-r, r * 0.8]];
    const corner = r * 0.24;
    ctx.beginPath();
    ctx.moveTo((a[0] + c[0]) / 2, (a[1] + c[1]) / 2);
    ctx.arcTo(a[0], a[1], b[0], b[1], corner);
    ctx.arcTo(b[0], b[1], c[0], c[1], corner);
    ctx.arcTo(c[0], c[1], a[0], a[1], corner);
    ctx.closePath();
  }

  function drawShape(ctx, el, theme) {
    const { x, y, w, h } = el.box;
    const color = theme[el.color];
    ctx.save();
    ctx.globalAlpha = el.opacity;
    ctx.fillStyle = color;
    ctx.strokeStyle = color;

    if (el.kind === "panel") {
      roundRectPath(ctx, x, y, w, h, 56);
      ctx.fill();
      ctx.restore();
      return;
    }
    const r = Math.min(w, h) / 2;
    ctx.translate(x + w / 2, y + h / 2);
    ctx.rotate((el.rotate * Math.PI) / 180);
    if (el.kind === "circle") {
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, Math.PI * 2);
      ctx.fill();
    } else if (el.kind === "ring") {
      ctx.beginPath();
      ctx.lineWidth = r * 0.26;
      ctx.arc(0, 0, r * 0.86, 0, Math.PI * 2);
      ctx.stroke();
    } else if (el.kind === "star") {
      starPath(ctx, r);
      ctx.fill();
    } else if (el.kind === "heart") {
      heartPath(ctx, r);
      ctx.fill();
    } else if (el.kind === "triangle") {
      trianglePath(ctx, r);
      ctx.fill();
    } else if (el.kind === "blob") {
      ctx.scale(w / (2 * r), h / (2 * r));
      ctx.beginPath();
      ctx.moveTo(r * 0.1, -r);
      ctx.bezierCurveTo(r * 0.8, -r * 1.05, r * 1.05, -r * 0.3, r * 0.9, r * 0.25);
      ctx.bezierCurveTo(r * 0.78, r * 0.85, r * 0.15, r * 1.05, -r * 0.4, r * 0.88);
      ctx.bezierCurveTo(-r * 1.05, r * 0.68, -r * 1.05, -r * 0.2, -r * 0.72, -r * 0.62);
      ctx.bezierCurveTo(-r * 0.5, -r * 0.9, -r * 0.2, -r * 0.98, r * 0.1, -r);
      ctx.closePath();
      ctx.fill();
    } else if (el.kind === "sparkle") {
      ctx.beginPath();
      for (let i = 0; i < 8; i++) {
        const radius = i % 2 ? r * 0.22 : r;
        const angle = -Math.PI / 2 + (i * Math.PI) / 4;
        ctx.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
      }
      ctx.closePath();
      ctx.fill();
    } else if (el.kind === "pill") {
      roundRectPath(ctx, -w / 2, -h / 2, w, h, Math.min(w, h) / 2);
      ctx.fill();
    } else if (el.kind === "dots") {
      const gap = Math.max(22, Math.min(w, h) / 6);
      for (let dx = -w / 2 + gap / 2; dx < w / 2; dx += gap) {
        for (let dy = -h / 2 + gap / 2; dy < h / 2; dy += gap) {
          ctx.beginPath();
          ctx.arc(dx, dy, gap * 0.16, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    } else if (el.kind === "wave") {
      ctx.beginPath();
      ctx.lineCap = "round";
      ctx.lineWidth = Math.max(6, h * 0.16);
      const steps = 4;
      const part = w / steps;
      ctx.moveTo(-w / 2, 0);
      for (let i = 0; i < steps; i++) {
        const sign = i % 2 ? 1 : -1;
        ctx.quadraticCurveTo(-w / 2 + part * (i + 0.5), sign * h * 0.4, -w / 2 + part * (i + 1), 0);
      }
      ctx.stroke();
    }
    ctx.restore();
  }

  async function drawImageElement(ctx, el, theme, assetUrl) {
    const { x, y, w, h } = el.box;
    if (!el.assetId) {
      ctx.save();
      roundRectPath(ctx, x, y, w, h, el.radius);
      ctx.globalAlpha = 0.55;
      ctx.fillStyle = theme.panel;
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.setLineDash([18, 14]);
      ctx.lineWidth = 5;
      ctx.strokeStyle = theme.inkSoft;
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = theme.inkSoft;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = `44px ${fontStack(theme, "display")}`;
      ctx.fillText("이미지 자리", x + w / 2, y + h / 2 - 28);
      ctx.font = `30px ${fontStack(theme, "body")}`;
      ctx.fillText("이미지가 없어요", x + w / 2, y + h / 2 + 28);
      ctx.restore();
      return;
    }
    const img = await loadImage(assetUrl(el.assetId, el.variant));
    // contain: 원본 비율 그대로, 잘라 내지 않음
    const scale = Math.min(w / img.naturalWidth, h / img.naturalHeight);
    const dw = img.naturalWidth * scale;
    const dh = img.naturalHeight * scale;
    ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
  }

  function drawDemoMark(ctx, theme) {
    const label = "DEMO SAMPLE · 게시용 아님";
    ctx.save();
    ctx.font = `26px ${fontStack(theme, "body")}`;
    const textWidth = ctx.measureText(label).width;
    const w = textWidth + 48;
    const x = (WIDTH - w) / 2;
    const y = HEIGHT - 66;
    roundRectPath(ctx, x, y, w, 46, 23);
    ctx.fillStyle = theme.ink;
    ctx.fill();
    ctx.fillStyle = "#FFFFFF";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(label, WIDTH / 2, y + 24);
    ctx.restore();
  }

  // 그린 결과를 돌려줍니다. overflow가 true면 글자가 칸을 넘친 것입니다.
  async function render(canvas, spec, theme, options) {
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    const ctx = canvas.getContext("2d");
    const bg = spec.background || { start: "bgFrom", end: "bgTo", angle: null };
    let gradient;
    if (bg.angle === null || bg.angle === undefined) {
      gradient = ctx.createLinearGradient(0, 0, WIDTH, HEIGHT);
    } else {
      const radians = (bg.angle * Math.PI) / 180;
      const dx = Math.sin(radians) * Math.hypot(WIDTH, HEIGHT) * 0.5;
      const dy = -Math.cos(radians) * Math.hypot(WIDTH, HEIGHT) * 0.5;
      gradient = ctx.createLinearGradient(WIDTH / 2 - dx, HEIGHT / 2 - dy, WIDTH / 2 + dx, HEIGHT / 2 + dy);
    }
    gradient.addColorStop(0, theme[bg.start]);
    gradient.addColorStop(1, theme[bg.end]);
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, WIDTH, HEIGHT);

    let overflow = false;
    for (const el of spec.elements) {
      if (el.type === "shape") drawShape(ctx, el, theme);
      else if (el.type === "image") await drawImageElement(ctx, el, theme, options.assetUrl);
      else if (el.type === "text") overflow = drawText(ctx, el, theme) || overflow;
    }
    if (options.demo) drawDemoMark(ctx, theme);
    return { overflow };
  }

  // ---------- 고정 템플릿 (작업 형식 3). 규격: docs/template-spec.md ----------
  // 세모귀 로고: 팀 템플릿(semogwi-cardnews-templates)의 인라인 SVG를 그대로 꺼낸 벡터 파일입니다.
  const LOGO_SRC = "/brand/semogwi-logo.svg";
  const imageCache = new Map();

  function cachedImage(src) {
    if (!imageCache.has(src)) imageCache.set(src, loadImage(src).catch((error) => { imageCache.delete(src); throw error; }));
    return imageCache.get(src);
  }

  const pad2 = (n) => String(n).padStart(2, "0");
  const isEmpty = (value) => value === undefined || value === null || value === "" || value === false || (Array.isArray(value) && value.length === 0)
    || (typeof value === "object" && !Array.isArray(value) && Object.values(value).every(isEmpty));
  const tplColor = (tpl, value) => (tpl.palette && tpl.palette[value]) || value;
  const tplFont = (tpl, token, size) => `${size}px "${tpl.fonts[token]}", "Malgun Gothic", sans-serif`;
  // "traits.0.keyword"처럼 배열 항목의 값을 가리킵니다
  const getPath = (fields, path) => path.split(".").reduce((value, key) => (value === undefined || value === null ? undefined : value[key]), fields);
  const baseKey = (path) => path.split(".")[0];

  // 조건: "friends.0"(값이 있을 때), "category=family"(그 값일 때), 또는 둘 이상의 목록(모두 만족). 서버 templates.condition_met과 같습니다.
  // 저장된 값이 없으면 필드 기본값으로 봅니다 (예: 카테고리가 없던 예전 카드는 '친구')
  function conditionMet(tpl, fields, expr) {
    const list = Array.isArray(expr) ? expr : [expr];
    return list.every((cond) => {
      const negate = cond.startsWith("!"); // "!next_name": 값이 비어 있을 때
      const [path, expected] = (negate ? cond.slice(1) : cond).split("=");
      let value = getPath(fields || {}, path);
      if ((value === undefined || value === null || value === "") && !path.includes(".")) {
        const field = (tpl.fields || []).find((f) => f.key === path);
        value = field ? field.default : value;
      }
      if (expected === undefined) return negate ? isEmpty(value) : !isEmpty(value);
      return String(value ?? "") === expected;
    });
  }

  function fillTokens(spec, text) {
    return text.replace(/\{([\w.]+)\}/g, (_, key) => {
      if (key === "page") return pad2(spec.page);
      if (key === "total") return pad2(spec.total);
      if (key === "no") return spec.no || "";
      if (key === "source") return spec.source || "";
      if (key === "source_text") return (spec.source || "").replace(/^출처:\s*/, "");
      const value = getPath(spec.fields, key);
      return typeof value === "string" ? value : "";
    }).replace(/\s{2,}/g, " ").trim(); // 빈 값이 빠진 자리의 공백을 정리합니다
  }

  function setFont(ctx, tpl, token, size, spacing = 0) {
    ctx.font = tplFont(tpl, token, size);
    if ("letterSpacing" in ctx) ctx.letterSpacing = `${spacing}px`;
  }

  // 칸에 맞을 때까지 글자를 줄입니다. 최소 크기에서도 넘치면 overflow입니다 (글자를 자르지 않음).
  function fitLines(ctx, tpl, text, opt, w, h) {
    const maxLines = opt.maxLines || 1;
    const minSize = opt.minSize || Math.ceil(opt.size * MIN_FONT_RATIO);
    const lineHeight = opt.lineHeight || LINE_HEIGHT;
    let size = opt.size;
    let lines;
    for (;;) {
      setFont(ctx, tpl, opt.font, size, opt.letterSpacing || 0);
      lines = wrapLines(ctx, text, w);
      const fits = lines.length <= maxLines && lines.length * size * lineHeight <= h + size * 0.4 && lines.every((l) => ctx.measureText(l).width <= w);
      if (fits) return { lines, size, overflow: false };
      if (size <= minSize) return { lines, size, overflow: true };
      size = Math.max(minSize, size - 2);
    }
  }

  function drawTextBox(ctx, tpl, text, el) {
    const { x, y, w, h } = el.box;
    const fit = fitLines(ctx, tpl, text, el, w, h);
    const lineHeight = fit.size * (el.lineHeight || LINE_HEIGHT);
    ctx.fillStyle = tplColor(tpl, el.color || "ink");
    ctx.textBaseline = "middle";
    ctx.textAlign = el.align || "left";
    const anchor = el.align === "center" ? x + w / 2 : el.align === "right" ? x + w : x;
    const block = fit.lines.length * lineHeight;
    const top = el.valign === "bottom" ? y + h - block : el.valign === "top" ? y : y + (h - block) / 2;
    fit.lines.forEach((line, i) => ctx.fillText(line, anchor, top + lineHeight * (i + 0.5)));
    if ("letterSpacing" in ctx) ctx.letterSpacing = "0px";
    return fit.overflow;
  }

  function shapePath(ctx, el) {
    ctx.beginPath();
    if (el.type === "circle" || el.shape === "circle") {
      const cx = el.cx ?? el.box.x + el.box.w / 2;
      const cy = el.cy ?? el.box.y + el.box.h / 2;
      ctx.arc(cx, cy, el.r ?? Math.min(el.box.w, el.box.h) / 2, 0, Math.PI * 2);
    } else ctx.roundRect(el.box.x, el.box.y, el.box.w, el.box.h, el.radius || 0);
  }

  function paint(ctx, tpl, el) {
    ctx.save();
    shapePath(ctx, el);
    if (el.fill) {
      ctx.fillStyle = tplColor(tpl, el.fill);
      ctx.fill();
    }
    if (el.stroke) {
      ctx.lineWidth = el.lineWidth || 3;
      ctx.strokeStyle = tplColor(tpl, el.stroke);
      if (el.dash) ctx.setLineDash(el.dash);
      ctx.stroke();
    }
    ctx.restore();
  }

  async function drawLogo(ctx, x, y, w, h, alpha = 1) {
    ctx.save();
    ctx.globalAlpha = alpha;
    try {
      ctx.drawImage(await cachedImage(LOGO_SRC), x, y, w, h);
    } catch {
      ctx.translate(x + w / 2, y + h / 2);
      trianglePath(ctx, Math.min(w, h) / 2);
      ctx.fillStyle = "#FFB8CB";
      ctx.fill();
    }
    ctx.restore();
  }

  // 고정 문구를 바꾸는 편집 칸(tagField·leftField·labelField·prefixField)의 값. 비어 있으면 템플릿의 원래 문구를 씁니다
  const editedText = (spec, path, fallback) => {
    const value = path ? getPath(spec.fields || {}, path) : "";
    return typeof value === "string" && value.trim() ? value : fallback;
  };
  const HEADER_TAG_MAX = 560; // 머리 태그 상자 최대 너비 (왼쪽 '세모귀' 글자와 겹치지 않게)

  // 돌려주는 값: 머리 태그가 칸을 넘쳤는지 (편집한 태그만 검사합니다. 고정 태그는 지금 모양 그대로)
  async function drawHeader(ctx, tpl, el, spec) {
    await drawLogo(ctx, 72, 72, 84, 74);
    setFont(ctx, tpl, "display", 38);
    ctx.fillStyle = tplColor(tpl, "ink");
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    ctx.fillText("세모귀", 170, 108);
    const tag = el.tagField ? editedText(spec, el.tagField, el.tag) : el.tag;
    let size = 27;
    setFont(ctx, tpl, "display", size);
    while (el.tagField && ctx.measureText(tag).width + 54 > HEADER_TAG_MAX && size > 20) setFont(ctx, tpl, "display", --size);
    const width = ctx.measureText(tag).width + 54;
    ctx.beginPath();
    ctx.roundRect(1008 - width, 82, width, 54, 27);
    ctx.fillStyle = tplColor(tpl, el.tagFill || "accent");
    ctx.fill();
    ctx.fillStyle = tplColor(tpl, "ink");
    ctx.textAlign = "center";
    ctx.fillText(tag, 1008 - width / 2, 110);
    return Boolean(el.tagField) && width > HEADER_TAG_MAX;
  }

  function drawFooter(ctx, tpl, el, spec) {
    // parts는 빈 값을 빼고 " · "로 잇습니다 (예: 안내 문구 · 출처). leftField가 있으면 그 칸의 문구가 기본 문구 대신 들어갑니다
    const left = el.parts ? el.parts.map((p) => fillTokens(spec, p).trim()).filter(Boolean).join(" · ")
      : fillTokens(spec, el.leftField ? editedText(spec, el.leftField, el.left || "") : el.left || "");
    let overflow = false;
    const y = 1239 + (el.dy || 0);
    if (left) overflow = drawTextBox(ctx, tpl, left, { box: { x: 73, y, w: 780, h: 42 }, font: "body", size: 26, minSize: 18, color: "inkSoft", align: "left", valign: "middle", maxLines: 1 });
    drawTextBox(ctx, tpl, `${pad2(spec.page)} / ${pad2(spec.total)}`, { box: { x: 850, y, w: 157, h: 42 }, font: "body", size: 26, color: "inkSoft", align: "right", valign: "middle", maxLines: 1 });
    return overflow;
  }

  async function drawSlot(ctx, tpl, el, spec, options) {
    const { assetUrl, assetInfo, showEmpty } = options;
    if (el.rotate) {
      const { x, y, w, h } = el.box;
      ctx.save();
      ctx.translate(x + w / 2, y + h / 2);
      ctx.rotate((el.rotate * Math.PI) / 180);
      ctx.translate(-(x + w / 2), -(y + h / 2));
      const missing = await drawSlot(ctx, tpl, { ...el, rotate: 0 }, spec, options);
      ctx.restore();
      return missing;
    }
    const { x, y, w, h } = el.box;
    const image = spec.images && spec.images[el.slot];
    if (el.fill) paint(ctx, tpl, { ...el, type: "image", fill: el.fill, stroke: null });
    if (!image) {
      // 이미지가 없으면 템플릿의 빈 면만 둡니다. 세모귀 마스코트나 "이미지 자리" 글자를 PNG에 그리지 않습니다.
      if (el.emptyFill) paint(ctx, tpl, { ...el, type: "image", fill: el.emptyFill, stroke: null });
      // 구성안 편집 화면에서만 빈 자리를 점선으로 알려 줍니다 (내보내는 카드에는 그리지 않음)
      if (showEmpty) paint(ctx, tpl, { ...el, type: "image", fill: null, stroke: "rgba(60, 40, 50, 0.45)", dash: [14, 10], lineWidth: 4 });
      return true;
    }
    const img = await loadImage(assetUrl(image.assetId, image.variant));
    const inset = el.inset || 0;
    const bw = w - inset * 2;
    const bh = h - inset * 2;
    const src = subjectRect(img, image, assetInfo);
    // contain: 자르거나 늘리지 않음. 누끼는 투명 여백을 빼고 피사체 기준으로 맞춥니다
    const fill = image.variant === "cutout" && src.trimmed ? CUTOUT_FILL : 1;
    const user = clampNum(image.scale, 0.3, 3, 1);
    const scale = Math.min(bw / src.w, bh / src.h) * fill * user;
    const dw = src.w * scale;
    const dh = src.h * scale;
    const cx = x + inset + bw / 2 + clampNum(image.dx, -1, 1, 0) * bw;
    const cy = y + inset + bh / 2 + clampNum(image.dy, -1, 1, 0) * bh;
    const left = cx - dw / 2;
    const top = cy - dh / 2;
    ctx.save();
    if (el.clipBox) {
      // 이미지 자리 밖으로 나와도 되는 안전 영역 (예: 귀여운 소식 표지). 글자 영역은 이 범위 밖이라 침범하지 않습니다
      const c = el.clipBox;
      ctx.beginPath();
      ctx.rect(c.x, c.y, c.w, c.h);
      ctx.clip();
      const inside = left >= x - 0.5 && top >= y - 0.5 && left + dw <= x + w + 0.5 && top + dh <= y + h + 0.5;
      if (image.variant !== "cutout") {
        // 배경이 있는 원본 사진: 자리 안이면 지금처럼 자리 모양으로, 자리 밖으로 커지면 사진 자체의 둥근 모서리로 자릅니다
        if (inside) shapePath(ctx, { ...el, type: "image" });
        else {
          ctx.beginPath();
          ctx.roundRect(left, top, dw, dh, el.radius || 0);
        }
        ctx.clip();
      }
      // 누끼(투명 배경): 원형 배경·이미지 자리에 잘리지 않고 그대로 겹쳐 나옵니다
    } else {
      shapePath(ctx, { ...el, type: "image" });
      ctx.clip();
    }
    ctx.drawImage(img, src.x, src.y, src.w, src.h, left, top, dw, dh);
    ctx.restore();
    return false;
  }

  const CUTOUT_FILL = 0.9; // 누끼 피사체가 이미지 자리의 90%를 차지하도록 (테두리에 닿지 않게)
  const SUBJECT_PAD = 0.03; // 피사체 범위 바깥으로 남기는 여백 (가장자리의 부드러운 알파가 잘리지 않게)
  const clampNum = (value, lo, hi, fallback) => (Number.isFinite(value) ? Math.min(hi, Math.max(lo, value)) : fallback);

  // 그릴 원본 범위. 누끼는 alpha_check가 잰 피사체 범위(bbox)만 씁니다. 원본은 이미지 전체입니다.
  function subjectRect(img, image, assetInfo) {
    const full = { x: 0, y: 0, w: img.naturalWidth, h: img.naturalHeight, trimmed: false };
    const info = image.variant === "cutout" && assetInfo ? assetInfo(image.assetId) : null;
    if (!info || !Array.isArray(info.bbox) || !info.width || !info.height) return full;
    const rx = img.naturalWidth / info.width;
    const ry = img.naturalHeight / info.height;
    const [x0, y0, x1, y1] = info.bbox;
    if (!(x1 > x0 && y1 > y0)) return full;
    const pad = Math.max(x1 - x0, y1 - y0) * SUBJECT_PAD;
    const left = Math.max(0, (x0 - pad) * rx);
    const top = Math.max(0, (y0 - pad) * ry);
    const right = Math.min(img.naturalWidth, (x1 + pad) * rx);
    const bottom = Math.min(img.naturalHeight, (y1 + pad) * ry);
    return { x: left, y: top, w: right - left, h: bottom - top, trimmed: true };
  }

  // 항목 이름과 내용 줄. items(고정 이름 + 필드) 또는 field(pairs)를 받고, 빈 줄은 빼서 위로 당깁니다.
  function drawRows(ctx, tpl, el, spec) {
    const rows = el.items
      ? el.items.map((item) => ({ label: editedText(spec, item.labelField, item.label), value: getPath(spec.fields, item.field), key: baseKey(item.field),
        labelKey: item.labelField || baseKey(item.field) })).filter((r) => !isEmpty(r.value))
      : (getPath(spec.fields, el.field) || []).map((item) => ({ ...item, key: baseKey(el.field) }));
    const overflow = [];
    rows.slice(0, el.maxRows || 4).forEach((row, i) => {
      const top = el.y + el.rowHeight * i;
      if (drawTextBox(ctx, tpl, row.label, { ...el.label, box: { x: el.x, y: top + (el.labelDy || 0), w: el.labelWidth, h: el.rowHeight }, align: "left", valign: "middle", maxLines: 1, minSize: el.label.minSize || 20 })) overflow.push(row.labelKey || row.key);
      if (drawTextBox(ctx, tpl, row.value, { ...el.value, box: { x: el.valueX, y: top + (el.valueDy || 0), w: el.valueWidth, h: el.rowHeight }, align: "left", valign: "middle", maxLines: 1 })) overflow.push(row.key);
    });
    return overflow;
  }

  function drawChips(ctx, tpl, el, spec) {
    const items = (getPath(spec.fields, el.field) || []).slice(0, el.maxItems || 3).map((t) => `${el.prefix || ""}${t}`);
    if (!items.length) return false;
    let size = el.size;
    const widths = () => items.map((t) => ctx.measureText(t).width + el.padX * 2);
    const total = () => widths().reduce((a, b) => a + b, 0) + el.gap * (items.length - 1);
    setFont(ctx, tpl, el.font, size);
    while (total() > el.maxWidth && size > el.minSize) {
      size -= 1;
      setFont(ctx, tpl, el.font, size);
    }
    let cursor = el.x;
    for (const [i, width] of widths().entries()) {
      ctx.beginPath();
      ctx.roundRect(cursor, el.y, width, el.h, el.h / 2);
      ctx.fillStyle = tplColor(tpl, el.fill);
      ctx.fill();
      ctx.fillStyle = tplColor(tpl, el.color);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(items[i], cursor + width / 2, el.y + el.h / 2 + 1);
      cursor += width + el.gap;
    }
    return total() > el.maxWidth;
  }

  // 종류 배지 (귀여운 소식 표지): 목록의 글자마다 정해진 색(colors)의 알약을 나란히 그립니다. 여러 개를 고를 수 있습니다.
  function drawBadges(ctx, tpl, el, spec) {
    const items = (getPath(spec.fields, el.field) || []).filter((t) => typeof t === "string" && t).slice(0, el.maxItems || 3);
    if (!items.length) return false;
    let size = el.size;
    const widths = () => items.map((t) => ctx.measureText(t).width + el.padX * 2);
    const total = () => widths().reduce((a, b) => a + b, 0) + el.gap * (items.length - 1);
    setFont(ctx, tpl, el.font, size);
    while (el.maxWidth && total() > el.maxWidth && size > (el.minSize || size)) {
      size -= 1;
      setFont(ctx, tpl, el.font, size);
    }
    let cursor = el.align === "center" ? el.x - total() / 2 : el.x;
    for (const [i, width] of widths().entries()) {
      paint(ctx, tpl, { type: "rect", box: { x: cursor, y: el.y, w: width, h: el.h }, radius: el.h / 2, fill: (el.colors || {})[items[i]] || el.fill || "accent", stroke: el.stroke, lineWidth: el.lineWidth });
      setFont(ctx, tpl, el.font, size);
      ctx.fillStyle = tplColor(tpl, el.color || "ink");
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(items[i], cursor + width / 2, el.y + el.h / 2 + 1);
      cursor += width + el.gap;
    }
    return Boolean(el.maxWidth) && total() > el.maxWidth;
  }

  // 가상 약도 (귀여운 소식 2장): 실제 지도가 아니라 길 · 역 · 출구 · 핀만 그립니다.
  // 출구 방향(side)이 left면 역의 왼쪽 출구로 나가 왼쪽 끝의 핀까지, 아니면 오른쪽으로 갑니다. 역이 없으면 핀만 가운데에 둡니다.
  // ---------- panels: 내용 양에 맞춰 높이가 바뀌는 상자를 위에서부터 쌓습니다 (귀여운 소식 팝업 상세) ----------
  // 상자 종류: rows(이름표·내용 줄, 빈 줄은 빼고 길면 2줄) / text(제목 + 내용). 내용이 없는 상자는 통째로 숨깁니다.
  // 여유 → 기본 → 촘촘 순서로 간격을 정해 영역(y ~ bottom)에 들어가는 가장 넉넉한 배치를 씁니다. 촘촘해도 넘치면 넘침으로 알립니다.
  const PANEL_DENSITY = [
    { pitch: 1.25, pad: 1.2, gap: 1.2, size: 1 },
    { pitch: 1, pad: 1, gap: 1, size: 1 },
    { pitch: 0.84, pad: 0.75, gap: 0.7, size: 0.92 },
  ];

  // ---------- 아이콘: 이미지 파일 없이 캔버스 선으로 그립니다 (미리보기와 PNG가 같고, 외부 다운로드가 없음) ----------
  // 좌표는 가운데 (0, 0), 반지름 1 기준. s(모양, 면 채움 여부) · dot(점) · line(선)
  const ICONS = {
    gift: ({ c, s, line }) => {
      s(() => c.rect(-0.78, -0.12, 1.56, 0.97));
      s(() => c.rect(-0.9, -0.46, 1.8, 0.34));
      line(0, -0.46, 0, 0.85);
      s(() => c.ellipse(-0.27, -0.66, 0.27, 0.17, -0.45, 0, Math.PI * 2));
      s(() => c.ellipse(0.27, -0.66, 0.27, 0.17, 0.45, 0, Math.PI * 2));
    },
    sticker: ({ c, s, dot }) => {
      s(() => { c.moveTo(-0.8, -0.8); c.lineTo(0.8, -0.8); c.lineTo(0.8, 0.3); c.lineTo(0.3, 0.8); c.lineTo(-0.8, 0.8); c.closePath(); });
      s(() => { c.moveTo(0.8, 0.3); c.lineTo(0.3, 0.3); c.lineTo(0.3, 0.8); }, false);
      dot(-0.3, -0.25, 0.09); dot(0.2, -0.25, 0.09);
      s(() => c.arc(-0.05, -0.05, 0.32, 0.2 * Math.PI, 0.8 * Math.PI), false);
    },
    bag: ({ c, s }) => {
      s(() => c.arc(0, -0.28, 0.34, Math.PI, Math.PI * 2), false);
      s(() => { c.moveTo(-0.74, -0.28); c.lineTo(0.74, -0.28); c.lineTo(0.63, 0.86); c.lineTo(-0.63, 0.86); c.closePath(); });
    },
    letter: ({ c, s }) => {
      s(() => c.rect(-0.88, -0.58, 1.76, 1.16));
      s(() => { c.moveTo(-0.88, -0.58); c.lineTo(0, 0.1); c.lineTo(0.88, -0.58); }, false);
    },
    camera: ({ c, s, dot }) => {
      s(() => c.roundRect(-0.36, -0.76, 0.72, 0.34, 0.08));
      s(() => c.roundRect(-0.9, -0.48, 1.8, 1.25, 0.22));
      s(() => c.arc(0, 0.14, 0.36, 0, Math.PI * 2));
      dot(0.6, -0.22, 0.07);
    },
    badge: ({ c, s, dot }) => {
      s(() => { c.moveTo(-0.36, 0.1); c.lineTo(-0.52, 0.92); c.lineTo(-0.22, 0.76); c.lineTo(-0.06, 0.96); c.lineTo(0.04, 0.2); c.closePath(); });
      s(() => { c.moveTo(0.36, 0.1); c.lineTo(0.52, 0.92); c.lineTo(0.22, 0.76); c.lineTo(0.06, 0.96); c.lineTo(-0.04, 0.2); c.closePath(); });
      s(() => c.arc(0, -0.24, 0.56, 0, Math.PI * 2));
      dot(0, -0.24, 0.16);
    },
    ticket: ({ c, s, line }) => {
      s(() => {
        c.moveTo(-0.9, -0.55); c.lineTo(0.9, -0.55); c.lineTo(0.9, -0.18); c.arc(0.9, 0, 0.18, -Math.PI / 2, Math.PI / 2, true);
        c.lineTo(0.9, 0.55); c.lineTo(-0.9, 0.55); c.lineTo(-0.9, 0.18); c.arc(-0.9, 0, 0.18, Math.PI / 2, -Math.PI / 2, true); c.closePath();
      });
      c.setLineDash([0.13, 0.13]); line(0.3, -0.42, 0.3, 0.42); c.setLineDash([]);
    },
    star: ({ c, s }) => s(() => {
      for (let i = 0; i < 10; i++) {
        const r = i % 2 ? 0.42 : 0.94;
        const a = -Math.PI / 2 + (i * Math.PI) / 5;
        c.lineTo(Math.cos(a) * r, Math.sin(a) * r + 0.06);
      }
      c.closePath();
    }),
    calendar: ({ c, s, line, dot }) => {
      s(() => c.roundRect(-0.85, -0.62, 1.7, 1.47, 0.16));
      line(-0.85, -0.18, 0.85, -0.18);
      line(-0.42, -0.86, -0.42, -0.46); line(0.42, -0.86, 0.42, -0.46);
      for (const y of [0.14, 0.5]) for (const x of [-0.45, 0, 0.45]) dot(x, y, 0.08);
    },
    store: ({ c, s }) => {
      s(() => c.rect(-0.75, -0.3, 1.5, 1.15));
      s(() => { c.moveTo(-0.92, -0.3); c.lineTo(-0.74, -0.82); c.lineTo(0.74, -0.82); c.lineTo(0.92, -0.3); c.closePath(); });
      s(() => c.rect(-0.22, 0.28, 0.44, 0.57));
    },
    phone: ({ c, s, line, dot }) => {
      s(() => c.roundRect(-0.52, -0.92, 1.04, 1.84, 0.22));
      line(-0.2, -0.68, 0.2, -0.68);
      dot(0, 0.66, 0.08);
    },
    info: ({ c, s, line, dot }) => {
      s(() => c.arc(0, 0, 0.9, 0, Math.PI * 2));
      dot(0, -0.42, 0.11);
      line(0, -0.1, 0, 0.5);
    },
    check: ({ c, s }) => s(() => { c.moveTo(-0.6, 0.02); c.lineTo(-0.16, 0.44); c.lineTo(0.62, -0.42); }, false),
    pin: ({ c, s }) => {
      s(() => {
        c.moveTo(0, 0.95);
        c.bezierCurveTo(-0.5, 0.35, -0.72, 0.05, -0.72, -0.25);
        c.arc(0, -0.25, 0.72, Math.PI, 0);
        c.bezierCurveTo(0.72, 0.05, 0.5, 0.35, 0, 0.95);
        c.closePath();
      });
      s(() => c.arc(0, -0.27, 0.27, 0, Math.PI * 2));
    },
    bookmark: ({ c, s }) => s(() => { c.moveTo(-0.6, -0.9); c.lineTo(0.6, -0.9); c.lineTo(0.6, 0.92); c.lineTo(0, 0.45); c.lineTo(-0.6, 0.92); c.closePath(); }),
    share: ({ c, s, line }) => {
      line(-0.45, 0.02, 0.45, -0.5); line(-0.45, 0.02, 0.45, 0.54);
      s(() => c.arc(0.52, -0.55, 0.3, 0, Math.PI * 2));
      s(() => c.arc(0.52, 0.58, 0.3, 0, Math.PI * 2));
      s(() => c.arc(-0.52, 0.02, 0.3, 0, Math.PI * 2));
    },
    instagram: ({ c, s, dot }) => {
      s(() => c.roundRect(-0.86, -0.86, 1.72, 1.72, 0.45));
      s(() => c.arc(0, 0, 0.4, 0, Math.PI * 2));
      dot(0.48, -0.48, 0.1);
    },
  };

  // 아이콘 하나를 (cx, cy)에 반지름 r로 그립니다. opt: stroke(선 색), fill(면 색), lineWidth(px)
  function drawIcon(ctx, tpl, name, cx, cy, r, opt = {}) {
    const draw = ICONS[name] || ICONS.gift;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(r, r);
    ctx.lineWidth = (opt.lineWidth || Math.max(2.2, r * 0.13)) / r;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    const stroke = tplColor(tpl, opt.stroke || "ink");
    ctx.strokeStyle = stroke;
    const s = (build, filled = true) => {
      ctx.beginPath();
      build();
      if (filled) {
        ctx.fillStyle = tplColor(tpl, opt.fill || "white");
        ctx.fill();
      }
      ctx.stroke();
    };
    const dot = (x, y, radius) => { ctx.beginPath(); ctx.arc(x, y, radius, 0, Math.PI * 2); ctx.fillStyle = stroke; ctx.fill(); };
    const line = (x1, y1, x2, y2) => s(() => { ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); }, false);
    draw({ c: ctx, s, dot, line });
    ctx.restore();
  }

  // 입력한 글에 들어 있는 낱말로 아이콘을 고릅니다 (규칙 순서대로, 없으면 기본 아이콘)
  function pickIcon(rules, fallback, ...texts) {
    for (const text of texts) {
      if (!text) continue;
      const found = (rules || []).find((r) => r.words.some((w) => text.includes(w)));
      if (found) return found.icon;
    }
    return fallback || "gift";
  }

  // 영역 제목(아이콘 + 글자). 세 영역이 같은 모양을 씁니다
  // height·scale: 촘촘한 배치에서는 제목 줄도 조금 낮고 작게 (measurePanel이 정함)
  function drawHeading(ctx, tpl, el, panel, spec, top, height, scale) {
    const h = el.heading;
    const icon = Math.round(h.icon * scale);
    const size = Math.round(h.size * scale);
    drawIcon(ctx, tpl, panel.heading.icon, el.x + icon / 2 + 2, top + height / 2, (icon / 2) * 0.78, { fill: h.iconFill || "accent" });
    const text = editedText(spec, panel.heading.field, panel.heading.fallback);
    return drawTextBox(ctx, tpl, text, { font: h.font, size, minSize: Math.round(size * 0.75), color: h.color,
      box: { x: el.x + icon + 14, y: top, w: el.w - icon - 14, h: height }, align: "left", valign: "middle", maxLines: 1 });
  }

  const asPairs = (value, legacy) => (Array.isArray(value) ? value : [])
    .map((v) => (typeof v === "string" ? { [legacy]: v } : v || {}))
    .filter((v) => Object.values(v).some((x) => typeof x === "string" && x.trim()));

  // cards: 한정 특전 카드 격자 (아이콘 · 증정 조건 · 특전 이름). 특별 이벤트가 있으면 카드 하나를 더합니다
  function measureCards(ctx, tpl, el, p, spec, d) {
    const items = asPairs(getPath(spec.fields, p.field), "name").map((v) => ({ condition: v.condition || "", name: v.name || "" }));
    const event = p.event ? getPath(spec.fields, p.event.field) : "";
    if (!isEmpty(event)) items.push({ condition: editedText(spec, p.event.labelField, p.event.labelFallback), name: event, event: true });
    if (!items.length) return null;
    const c = p.card;
    const n = items.length;
    const cols = n <= 3 ? n : n === 4 ? 2 : 3;
    const gap = Math.round(c.gap * d.gap);
    const cardW = Math.min(n <= 2 ? c.maxWidth || Infinity : Infinity, (el.w - gap * (cols - 1)) / cols);
    const pad = Math.round(c.padY * d.pad);
    const iconD = Math.round(c.icon * Math.min(1, d.size));
    const cs = Math.round(p.condition.size * d.size);
    const ns = Math.round(p.name.size * d.size);
    const innerW = cardW - c.padX * 2;
    for (const it of items) {
      it.cond = it.condition ? fitLines(ctx, tpl, it.condition, { ...p.condition, size: cs, maxLines: 1 }, innerW, cs * 1.35) : null;
      const maxLines = it.event ? (p.eventName || {}).maxLines || p.name.maxLines : p.name.maxLines;
      it.nameFit = it.name ? fitLines(ctx, tpl, it.name, { ...p.name, size: ns, maxLines, lineHeight: 1.2 }, innerW, maxLines * ns * 1.2) : null;
      it.icon = pickIcon(p.iconRules, p.defaultIcon, it.name, it.condition);
      it.h = pad * 2 + iconD + Math.round(10 * d.pad) + (it.cond ? Math.round(cs * 1.35) + 4 : 0) + (it.nameFit ? it.nameFit.lines.length * it.nameFit.size * 1.2 : 0);
    }
    const rows = [];
    for (let i = 0; i < n; i += cols) rows.push(items.slice(i, i + cols));
    const rowH = rows.map((r) => Math.max(...r.map((it) => it.h)));
    return { panel: p, rows, rowH, cols, cardW, gap, pad, iconD, innerW, h: rowH.reduce((a, b) => a + b, 0) + gap * (rows.length - 1) };
  }

  function drawCards(ctx, tpl, el, m, top, overflow) {
    const p = m.panel;
    const c = p.card;
    let y = top;
    m.rows.forEach((row, r) => {
      const rowW = row.length * m.cardW + (row.length - 1) * m.gap;
      let x = el.x + (el.w - rowW) / 2;
      for (const it of row) {
        paint(ctx, tpl, { type: "rect", box: { x, y, w: m.cardW, h: m.rowH[r] }, radius: c.radius, fill: c.fill, stroke: c.stroke, lineWidth: c.lineWidth });
        let cy = y + (m.rowH[r] - it.h) / 2 + m.pad; // 카드 안 내용을 세로 가운데로
        const cx = x + m.cardW / 2;
        paint(ctx, tpl, { type: "circle", cx, cy: cy + m.iconD / 2, r: m.iconD / 2, fill: c.iconBg || "white" });
        drawIcon(ctx, tpl, it.icon, cx, cy + m.iconD / 2, m.iconD * 0.3, { fill: c.iconFill || "white" });
        cy += m.iconD + Math.round(10 * (m.pad / c.padY));
        if (it.cond) {
          const h = Math.round(it.cond.size * 1.35);
          drawTextBox(ctx, tpl, it.condition, { ...p.condition, size: it.cond.size, minSize: it.cond.size, maxLines: 1, box: { x: x + c.padX, y: cy, w: m.innerW, h }, align: "center", valign: "middle" });
          if (it.cond.overflow) overflow.push(it.event ? p.event.labelField : baseKey(p.field));
          cy += h + 4;
        }
        if (it.nameFit) {
          const h = it.nameFit.lines.length * it.nameFit.size * 1.2;
          drawTextBox(ctx, tpl, it.name, { ...p.name, size: it.nameFit.size, minSize: it.nameFit.size, maxLines: it.nameFit.lines.length, lineHeight: 1.2,
            box: { x: x + c.padX, y: cy, w: m.innerW, h }, align: "center", valign: "top" });
          if (it.nameFit.overflow) overflow.push(it.event ? p.event.field : baseKey(p.field));
        }
        x += m.cardW + m.gap;
      }
      y += m.rowH[r] + m.gap;
    });
  }

  // steps: 예약·구매 방법 가로 단계. 차례대로(steps)는 번호와 화살표, 골라서(choice)는 '또는'으로 잇습니다. 아래에 추가 안내
  function measureSteps(ctx, tpl, el, p, spec, d) {
    const items = asPairs(getPath(spec.fields, p.field), "detail").map((v) => ({ title: v.title || "", detail: v.detail || "" }));
    const note = getPath(spec.fields, p.note);
    if (!items.length && isEmpty(note)) return null;
    const modeField = (tpl.fields || []).find((f) => f.key === p.mode);
    const mode = getPath(spec.fields, p.mode) || (modeField && modeField.default) || "steps";
    const padX = p.padX ?? 22;
    const padY = Math.round((p.padY ?? 20) * d.pad);
    const innerW = el.w - padX * 2;
    const n = items.length;
    const colW = n ? (innerW - p.arrowSpace * (n - 1)) / n : 0;
    const iconD = Math.round(p.icon * Math.min(1, d.size));
    const ts = Math.round(p.title.size * d.size);
    const ds = Math.round(p.detail.size * d.size);
    for (const it of items) {
      it.titleFit = it.title ? fitLines(ctx, tpl, it.title, { ...p.title, size: ts, maxLines: 1 }, colW - 8, ts * 1.3) : null;
      it.detailFit = it.detail ? fitLines(ctx, tpl, it.detail, { ...p.detail, size: ds, lineHeight: 1.25 }, colW - 8, (p.detail.maxLines || 2) * ds * 1.25) : null;
      it.icon = pickIcon(p.iconRules, p.defaultIcon, it.title, it.detail);
      it.h = iconD + 10 + (it.titleFit ? Math.round(ts * 1.3) : 0) + (it.detailFit ? 4 + it.detailFit.lines.length * it.detailFit.size * 1.25 : 0);
    }
    const contentH = n ? Math.max(...items.map((it) => it.h)) : 0;
    const ns = Math.round(p.noteText.size * d.size);
    const noteFit = isEmpty(note) ? null : fitLines(ctx, tpl, note, { ...p.noteText, size: ns, maxLines: 1 }, innerW, ns * 1.4);
    const divGap = Math.round(14 * d.pad);
    const noteH = noteFit ? Math.round(ns * 1.4) + (n ? divGap * 2 : 0) : 0;
    return { panel: p, items, mode, padX, padY, innerW, colW, iconD, contentH, note, noteFit, divGap, noteH, h: padY * 2 + contentH + noteH };
  }

  function drawSteps(ctx, tpl, el, m, top, overflow) {
    const p = m.panel;
    const y0 = top + m.padY;
    m.items.forEach((it, i) => {
      const x = el.x + m.padX + i * (m.colW + p.arrowSpace);
      const cx = x + m.colW / 2;
      const iconCy = y0 + m.iconD / 2;
      paint(ctx, tpl, { type: "circle", cx, cy: iconCy, r: m.iconD / 2, fill: p.iconBg || "soft" });
      drawIcon(ctx, tpl, it.icon, cx, iconCy, m.iconD * 0.3, { fill: p.iconFill || "white" });
      if (m.mode === "steps" && m.items.length > 1) {
        // 차례대로: 아이콘 왼쪽 위에 번호
        const bx = cx - m.iconD / 2 + 4;
        const by = y0 + 6;
        paint(ctx, tpl, { type: "circle", cx: bx, cy: by, r: 14, fill: p.number.fill });
        drawTextBox(ctx, tpl, String(i + 1), { font: "display", size: 18, color: p.number.color, box: { x: bx - 14, y: by - 14, w: 28, h: 28 }, align: "center", valign: "middle", maxLines: 1 });
      }
      let y = y0 + m.iconD + 10;
      if (it.titleFit) {
        const h = Math.round(it.titleFit.size * 1.3);
        drawTextBox(ctx, tpl, it.title, { ...p.title, size: it.titleFit.size, minSize: it.titleFit.size, maxLines: 1, box: { x: x + 4, y, w: m.colW - 8, h }, align: "center", valign: "middle" });
        if (it.titleFit.overflow) overflow.push(baseKey(p.field));
        y += h;
      }
      if (it.detailFit) {
        y += 4;
        const h = it.detailFit.lines.length * it.detailFit.size * 1.25;
        drawTextBox(ctx, tpl, it.detail, { ...p.detail, size: it.detailFit.size, minSize: it.detailFit.size, maxLines: it.detailFit.lines.length, lineHeight: 1.25,
          box: { x: x + 4, y, w: m.colW - 8, h }, align: "center", valign: "top" });
        if (it.detailFit.overflow) overflow.push(baseKey(p.field));
      }
      if (i < m.items.length - 1) {
        // 단계 사이: 차례대로는 작은 화살표, 골라서는 '또는'
        const sx = x + m.colW + p.arrowSpace / 2;
        if (m.mode === "choice") {
          drawTextBox(ctx, tpl, p.choiceText || "또는", { font: "display", size: 18, minSize: 14, color: p.arrow || "muted", box: { x: sx - p.arrowSpace / 2, y: iconCy - 14, w: p.arrowSpace, h: 28 }, align: "center", valign: "middle", maxLines: 1 });
        } else {
          ctx.save();
          ctx.strokeStyle = tplColor(tpl, p.arrow || "muted");
          ctx.lineWidth = 3.5;
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.beginPath();
          ctx.moveTo(sx - 5, iconCy - 10);
          ctx.lineTo(sx + 5, iconCy);
          ctx.lineTo(sx - 5, iconCy + 10);
          ctx.stroke();
          ctx.restore();
        }
      }
    });
    if (m.noteFit) {
      let y = y0 + m.contentH;
      if (m.items.length) {
        y += m.divGap;
        ctx.save();
        ctx.strokeStyle = tplColor(tpl, p.divider || "soft");
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(el.x + m.padX, y);
        ctx.lineTo(el.x + el.w - m.padX, y);
        ctx.stroke();
        ctx.restore();
        y += m.divGap;
      }
      const h = Math.round(m.noteFit.size * 1.4);
      drawTextBox(ctx, tpl, m.note, { ...p.noteText, size: m.noteFit.size, minSize: m.noteFit.size, maxLines: 1, box: { x: el.x + m.padX, y, w: m.innerW, h }, align: "center", valign: "middle" });
      if (m.noteFit.overflow) overflow.push(baseKey(p.note));
    }
  }

  // checks: 체크 목록 (방문 시 유의사항). 문장 앞에 보라색 체크, 긴 문장은 2줄
  function measureChecks(ctx, tpl, el, p, spec, d) {
    const items = (getPath(spec.fields, p.field) || []).filter((v) => typeof v === "string" && v.trim());
    if (!items.length) return null;
    const padX = p.padX ?? 32;
    const padY = Math.round((p.padY ?? 16) * d.pad);
    const pitch = Math.round(p.rowHeight * d.pitch);
    const ts = Math.round(p.text.size * d.size);
    const textW = el.w - padX * 2 - 44;
    const rows = items.map((text) => {
      let fit = fitLines(ctx, tpl, text, { ...p.text, size: ts, minSize: Math.max(p.text.minSize || 18, Math.round(ts * 0.85)), maxLines: 1 }, textW, pitch);
      if (fit.overflow) fit = fitLines(ctx, tpl, text, { ...p.text, size: ts, maxLines: 2, lineHeight: 1.25 }, textW, ts * 2.5);
      return { text, fit, h: pitch + (fit.lines.length - 1) * fit.size * 1.25 };
    });
    return { panel: p, rows, padX, padY, pitch, textW, h: padY * 2 + rows.reduce((s, r) => s + r.h, 0) };
  }

  function drawChecks(ctx, tpl, el, m, top, overflow) {
    const p = m.panel;
    let y = top + m.padY;
    for (const row of m.rows) {
      drawIcon(ctx, tpl, "check", el.x + m.padX + 13, y + m.pitch / 2, 13, { stroke: p.check, lineWidth: 4.5 });
      const lh = row.fit.size * 1.25;
      const textTop = y + (m.pitch - (row.fit.lines.length > 1 ? lh : row.fit.size * 1.35)) / 2;
      drawTextBox(ctx, tpl, row.text, { ...p.text, size: row.fit.size, minSize: row.fit.size, maxLines: row.fit.lines.length, lineHeight: row.fit.lines.length > 1 ? 1.25 : 1.35,
        box: { x: el.x + m.padX + 44, y: textTop, w: m.textW, h: row.fit.lines.length > 1 ? row.fit.lines.length * lh : row.fit.size * 1.35 }, align: "left", valign: "top" });
      if (row.fit.overflow) overflow.push(baseKey(p.field));
      y += row.h;
    }
  }

  // iconrows: 아이콘 + 내용 줄 (상자 안 제목 한 줄). 빈 줄은 빼고, 긴 내용은 최대 2줄 (귀여운 소식 5장 팝업 방문 정보)
  function measureIconRows(ctx, tpl, el, p, spec, d) {
    const rows = p.items.map((item) => ({ item, value: getPath(spec.fields, item.field) })).filter((r) => !isEmpty(r.value));
    if (!rows.length) return null;
    const padX = p.padX ?? 40;
    const padY = Math.round((p.padY ?? 24) * d.pad);
    const pitch = Math.round(p.rowHeight * d.pitch);
    const vs = Math.round(p.value.size * d.size);
    const iconD = Math.round(p.icon * Math.min(1, d.size));
    const textW = el.w - padX * 2 - iconD - 18;
    const titleH = p.title ? Math.round(p.title.size * 1.45) : 0;
    const lh = 1.25;
    for (const r of rows) {
      r.fit = fitLines(ctx, tpl, r.value, { ...p.value, size: vs, minSize: Math.max(p.value.minSize || 20, Math.round(vs * 0.82)), maxLines: 1 }, textW, pitch);
      if (r.fit.overflow) r.fit = fitLines(ctx, tpl, r.value, { ...p.value, size: vs, maxLines: p.value.maxLines || 2, lineHeight: lh }, textW, (p.value.maxLines || 2) * vs * lh);
      r.h = pitch + (r.fit.lines.length - 1) * r.fit.size * lh;
    }
    return { panel: p, rows, padX, padY, pitch, iconD, textW, titleH, lh, h: padY * 2 + titleH + rows.reduce((s, r) => s + r.h, 0) };
  }

  function drawIconRows(ctx, tpl, el, m, top, overflow) {
    const p = m.panel;
    let y = top + m.padY;
    if (p.title) {
      drawTextBox(ctx, tpl, p.title.text, { ...p.title, box: { x: el.x + m.padX, y, w: el.w - m.padX * 2, h: m.titleH }, align: "left", valign: "middle", maxLines: 1 });
      y += m.titleH;
    }
    for (const r of m.rows) {
      const cy = y + m.pitch / 2; // 아이콘은 첫 줄 높이에 맞춥니다
      paint(ctx, tpl, { type: "circle", cx: el.x + m.padX + m.iconD / 2, cy, r: m.iconD / 2, fill: p.iconBg || "white" });
      drawIcon(ctx, tpl, r.item.icon, el.x + m.padX + m.iconD / 2, cy, m.iconD * 0.3, { fill: p.iconFill || "white" });
      const lines = r.fit.lines.length;
      const textH = lines > 1 ? lines * r.fit.size * m.lh : r.fit.size * 1.35;
      const textTop = lines > 1 ? y + (m.pitch - r.fit.size * m.lh) / 2 : y + (m.pitch - textH) / 2;
      drawTextBox(ctx, tpl, r.value, { ...p.value, size: r.fit.size, minSize: r.fit.size, maxLines: lines, lineHeight: lines > 1 ? m.lh : 1.35,
        box: { x: el.x + m.padX + m.iconD + 18, y: textTop, w: m.textW, h: textH }, align: "left", valign: "top" });
      if (r.fit.overflow) overflow.push(baseKey(r.item.field));
      y += r.h;
    }
  }

  // tiles: 가운데 제목 + 가로로 같은 너비의 칸(아이콘 · 제목 · 설명). 고정 안내 (귀여운 소식 5장 저장·공유)
  function measureTiles(ctx, tpl, el, p, spec, d) {
    const padY = Math.round((p.padY ?? 26) * d.pad);
    const padX = p.padX ?? 40;
    const titleH = p.title ? Math.round(p.title.size * 1.5) : 0;
    const titleGap = p.title ? Math.round(14 * d.pad) : 0;
    const iconD = Math.round(p.icon * Math.min(1, d.size));
    const n = p.items.length;
    const colW = (el.w - padX * 2 - p.gap * (n - 1)) / n;
    const ts = Math.round(p.itemTitle.size * d.size);
    const ds = Math.round(p.itemDetail.size * d.size);
    const tileH = iconD + 10 + Math.round(ts * 1.35) + Math.round(ds * 1.4);
    return { panel: p, padY, padX, titleH, titleGap, iconD, colW, ts, ds, tileH, h: padY * 2 + titleH + titleGap + tileH };
  }

  function drawTiles(ctx, tpl, el, m, top, overflow) {
    const p = m.panel;
    let y = top + m.padY;
    if (p.title) {
      if (drawTextBox(ctx, tpl, p.title.text, { ...p.title, minSize: Math.round(p.title.size * 0.75), box: { x: el.x + m.padX, y, w: el.w - m.padX * 2, h: m.titleH }, align: "center", valign: "middle", maxLines: 1 })) overflow.push("text");
      y += m.titleH + m.titleGap;
    }
    p.items.forEach((it, i) => {
      const x = el.x + m.padX + i * (m.colW + p.gap);
      const cx = x + m.colW / 2;
      if (i > 0 && p.divider) {
        ctx.save();
        ctx.strokeStyle = tplColor(tpl, p.divider);
        ctx.lineWidth = 2;
        ctx.setLineDash([6, 8]);
        ctx.beginPath();
        ctx.moveTo(x - p.gap / 2, y + 6);
        ctx.lineTo(x - p.gap / 2, y + m.tileH - 6);
        ctx.stroke();
        ctx.restore();
      }
      paint(ctx, tpl, { type: "circle", cx, cy: y + m.iconD / 2, r: m.iconD / 2, fill: p.iconBg || "white" });
      drawIcon(ctx, tpl, it.icon, cx, y + m.iconD / 2, m.iconD * 0.3, { fill: p.iconFill || "white" });
      let ty = y + m.iconD + 10;
      const th = Math.round(m.ts * 1.35);
      drawTextBox(ctx, tpl, it.title, { ...p.itemTitle, size: m.ts, minSize: Math.round(m.ts * 0.8), box: { x, y: ty, w: m.colW, h: th }, align: "center", valign: "middle", maxLines: 1 });
      ty += th;
      drawTextBox(ctx, tpl, it.detail, { ...p.itemDetail, size: m.ds, minSize: Math.round(m.ds * 0.8), box: { x, y: ty, w: m.colW, h: Math.round(m.ds * 1.4) }, align: "center", valign: "middle", maxLines: 1 });
    });
  }

  // lines: 가운데 정렬 글줄 묶음 (상자 없음). 줄마다 고정 문구(text) 또는 필드(+기본 문구), 아이콘 알약(pill) 선택 (귀여운 소식 5장 브랜드 홍보)
  function measureTextLines(ctx, tpl, el, p, spec, d) {
    const rows = p.items.map((it) => {
      const text = it.field ? editedText(spec, it.field, it.fallback || "") : it.text;
      if (!text) return null;
      const size = Math.round(it.size * d.size);
      const h = it.pill ? Math.round(it.pill.h * Math.min(1, d.size)) : Math.round(size * 1.35);
      return { it, text, size, h };
    }).filter(Boolean);
    if (!rows.length) return null;
    const gap = Math.round((p.lineGap ?? 10) * d.gap);
    return { panel: p, rows, gap, h: rows.reduce((s, r) => s + r.h, 0) + gap * (rows.length - 1) };
  }

  // 실제로 그려지는 글자의 외곽 (textBaseline middle 기준: 위로 asc, 아래로 desc, 왼쪽으로 left, 오른쪽으로 right)
  function inkOf(ctx, tpl, font, size, text) {
    setFont(ctx, tpl, font, size);
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    const m = ctx.measureText(text);
    return { asc: m.actualBoundingBoxAscent, desc: m.actualBoundingBoxDescent, left: m.actualBoundingBoxLeft, right: m.actualBoundingBoxRight };
  }

  // 브랜드 아이디 캡슐 (예: 인스타그램 아이콘 + @semogwi_613). 캐릭터 소개·귀여운 소식 5장이 같은 규격으로 씁니다.
  // 캡슐 크기는 아이콘 + 간격 + 실제 글자 폭 + 좌우 여백(padX)으로 정하고, 아이콘과 글자는 실제 외곽 기준으로 캡슐의 가로·세로 가운데에 둡니다.
  const PILL_ICON_GAP = 12;
  function drawBrandPill(ctx, tpl, it, text, baseSize, cx, top, h, maxW) {
    const iconR = h * 0.24;
    const padX = it.pill.padX;
    let size = baseSize;
    let ink = inkOf(ctx, tpl, it.font, size, text);
    const width = (k) => (it.icon ? iconR * 2 + PILL_ICON_GAP : 0) + k.left + k.right + padX * 2;
    while (width(ink) > maxW && size > Math.round(baseSize * 0.7)) ink = inkOf(ctx, tpl, it.font, --size, text);
    const w = Math.min(maxW, width(ink));
    const x = cx - w / 2;
    const midY = top + h / 2;
    paint(ctx, tpl, { type: "rect", box: { x, y: top, w, h }, radius: h / 2, fill: it.pill.fill, stroke: it.pill.stroke, lineWidth: it.pill.lineWidth });
    let textX = x + padX;
    if (it.icon) {
      drawIcon(ctx, tpl, it.icon, x + padX + iconR, midY, iconR, { fill: it.iconFill || "white" });
      textX += iconR * 2 + PILL_ICON_GAP;
    }
    setFont(ctx, tpl, it.font, size);
    ctx.fillStyle = tplColor(tpl, it.color || "ink");
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    // 글자 외곽의 세로 가운데 = 캡슐 세로 가운데 (기준선 middle은 글꼴마다 실제 글자와 어긋나서 외곽으로 맞춥니다)
    ctx.fillText(text, textX + ink.left, midY + (ink.asc - ink.desc) / 2);
    return width(ink) > maxW;
  }

  function drawTextLines(ctx, tpl, el, m, top, overflow) {
    // 줄 위치는 예전 그대로 위에서부터 쌓고, 캡슐 줄은 바로 위·아래 글줄의 '실제 글자 외곽' 사이 정가운데로 옮깁니다
    // (캡슐 위 여백 = 캡슐 아래 여백. 글꼴 기준선이 아니라 그려진 글자 기준)
    const tops = [];
    let y = top;
    for (const r of m.rows) {
      tops.push(y);
      y += r.h + m.gap;
    }
    const center = el.x + el.w / 2;
    m.rows.forEach((r, i) => {
      const it = r.it;
      if (it.pill) {
        let pillTop = tops[i];
        const prev = m.rows[i - 1], next = m.rows[i + 1];
        if (prev && next && !prev.it.pill && !next.it.pill) {
          const a = inkOf(ctx, tpl, prev.it.font, prev.size, prev.text);
          const b = inkOf(ctx, tpl, next.it.font, next.size, next.text);
          const inkBottom = tops[i - 1] + prev.h / 2 + a.desc;
          const inkTop = tops[i + 1] + next.h / 2 - b.asc;
          // 캡슐은 픽셀 경계에 맞추고(가장자리가 흐려지지 않게), 남는 반 픽셀은 아래 글줄을 옮겨 위·아래 여백을 똑같이 맞춥니다
          pillTop = Math.round((inkBottom + inkTop - r.h) / 2);
          const gap = pillTop - inkBottom;
          tops[i + 1] = pillTop + r.h + gap - (next.h / 2 - b.asc);
        }
        if (drawBrandPill(ctx, tpl, it, r.text, r.size, center, pillTop, r.h, el.w - 80)) overflow.push(it.field || "text");
      } else if (drawTextBox(ctx, tpl, r.text, { font: it.font, size: r.size, minSize: Math.round(r.size * 0.75), color: it.color, box: { x: el.x, y: tops[i], w: el.w, h: r.h }, align: "center", valign: "middle", maxLines: 1 })) {
        overflow.push(it.field || "text");
      }
    });
  }

  const PANEL_LIST = { cards: [measureCards, drawCards], steps: [measureSteps, drawSteps], checks: [measureChecks, drawChecks],
    iconrows: [measureIconRows, drawIconRows], tiles: [measureTiles, drawTiles], lines: [measureTextLines, drawTextLines] };

  function measurePanel(ctx, tpl, el, panel, spec, d) {
    const m = measurePanelBox(ctx, tpl, el, panel, spec, d);
    if (!m) return null;
    // 영역 제목(heading)이 있으면 상자 위에 한 줄을 더합니다
    m.boxH = m.h;
    m.headScale = Math.min(1, d.size);
    m.headH = panel.heading && el.heading ? Math.round(el.heading.height * Math.min(1, d.pitch)) : 0;
    m.hh = m.headH ? m.headH + Math.round((el.heading.gap ?? 8) * d.gap) : 0;
    m.h += m.hh;
    return m;
  }

  function measurePanelBox(ctx, tpl, el, panel, spec, d) {
    if (panel.if && !conditionMet(tpl, spec.fields, panel.if)) return null;
    if (PANEL_LIST[panel.kind]) return PANEL_LIST[panel.kind][0](ctx, tpl, el, panel, spec, d);
    if (panel.kind === "map") {
      // 약도 상자: 제목 줄(titleH) + 약도(mapHeight, 촘촘한 배치에서는 minMapHeight까지 줄임) + 아래 여백. 디자인은 drawMap 그대로
      const mapH = Math.round(Math.max(panel.minMapHeight || panel.mapHeight, Math.min(panel.mapHeight, panel.mapHeight * (d.map ?? 1))));
      const title = (panel.titles || []).find((t) => !t.if || conditionMet(tpl, spec.fields, t.if));
      return { panel, mapH, title: title ? title.text : "", h: panel.titleH + mapH + (panel.padBottom ?? 6) };
    }
    const padX = panel.padX ?? 40;
    const padY = Math.round((panel.padY ?? 28) * d.pad);
    const innerW = el.w - padX * 2;
    if (panel.kind === "rows") {
      const pitch = Math.round((panel.rowHeight || 72) * d.pitch);
      const vs = Math.round(panel.value.size * d.size);
      const valueW = innerW - panel.labelWidth;
      const lh = panel.value.lineHeight || 1.25;
      const rows = [];
      for (const item of panel.items) {
        const value = getPath(spec.fields, item.field);
        if (isEmpty(value)) continue;
        // 한 줄에 들어가면 한 줄(조금 줄이는 것까지), 아니면 최대 2줄로 감쌉니다
        let fit = fitLines(ctx, tpl, value, { ...panel.value, size: vs, minSize: Math.max(panel.value.minSize || 20, Math.round(vs * 0.82)), maxLines: 1 }, valueW, pitch);
        if (fit.overflow) fit = fitLines(ctx, tpl, value, { ...panel.value, size: vs, maxLines: 2, lineHeight: lh }, valueW, vs * lh * 2);
        const h = pitch + (fit.lines.length - 1) * fit.size * lh;
        rows.push({ item, value, fit, h, label: editedText(spec, item.labelField, item.label) });
      }
      if (!rows.length) return null;
      return { panel, padX, padY, rows, pitch, lh, valueW, h: padY * 2 + rows.reduce((s, r) => s + r.h, 0) };
    }
    const raw = getPath(spec.fields, panel.text.field);
    const value = Array.isArray(raw) ? raw.filter((v) => typeof v === "string" && v.trim()).join("\n") : raw; // 목록이면 줄마다 하나
    if (isEmpty(value)) return null;
    const t = panel.title;
    const titleH = Math.round(t.size * 1.45);
    const ts = Math.round(panel.text.size * d.size);
    const lh = panel.text.lineHeight || 1.3;
    const fit = fitLines(ctx, tpl, value, { ...panel.text, size: ts, lineHeight: lh }, innerW, (panel.text.maxLines || 2) * ts * lh);
    const textH = fit.lines.length * fit.size * lh;
    const gap = Math.round((panel.titleGap ?? 6) * d.pad);
    return { panel, padX, padY, fit, value, title: editedText(spec, t.field, t.fallback), titleH, textH, gap, lh, innerW,
      h: padY * 2 + titleH + gap + textH };
  }

  function drawPanels(ctx, tpl, el, spec) {
    const avail = el.bottom - el.y;
    let laid = null;
    for (const d of el.densities || PANEL_DENSITY) {
      const items = el.panels.map((p) => measurePanel(ctx, tpl, el, p, spec, d)).filter(Boolean);
      const gap = Math.round((el.gap ?? 22) * d.gap);
      const total = items.reduce((s, m) => s + m.h, 0) + gap * Math.max(0, items.length - 1);
      laid = { items, gap, total };
      if (total <= avail) break;
    }
    const overflow = [];
    if (laid.total > el.bottom - el.y && laid.items.length) {
      // 가장 아래 상자가 영역 밖으로 밀립니다: 그 상자의 내용 칸을 넘침으로 알립니다 (게시 전에 줄이도록)
      const last = laid.items[laid.items.length - 1];
      overflow.push(last.panel.kind === "rows" ? baseKey(last.rows[last.rows.length - 1].item.field)
        : last.panel.kind === "map" ? baseKey(last.panel.map.place)
        : PANEL_LIST[last.panel.kind] ? baseKey(last.panel.field) : baseKey(last.panel.text.field));
    }
    let top = el.y;
    if (el.spread && laid.total < avail && laid.items.length) {
      // spread: 내용이 적어 남는 공간은 상자 사이 간격에 나눠 주고(maxExtra까지), 그래도 남으면 묶음을 세로 가운데에 둡니다
      const n = laid.items.length;
      const extra = n > 1 ? Math.min((avail - laid.total) / (n - 1), el.spread.maxExtra || 0) : 0;
      laid.gap += extra;
      laid.total += extra * (n - 1);
      if (el.spread.center) top += (avail - laid.total) / 2;
    }
    for (const m of laid.items) {
      const p = m.panel;
      const next = top + m.h + laid.gap;
      if (m.hh) {
        if (drawHeading(ctx, tpl, el, p, spec, top, m.headH, m.headScale)) overflow.push(p.heading.field);
        top += m.hh; // 영역 제목 아래부터 상자
      }
      paint(ctx, tpl, { type: "rect", box: { x: el.x, y: top, w: el.w, h: m.boxH }, radius: p.radius ?? 32, fill: p.fill, stroke: p.stroke, lineWidth: p.lineWidth });
      if (PANEL_LIST[p.kind]) {
        PANEL_LIST[p.kind][1](ctx, tpl, el, m, top, overflow);
      } else if (p.kind === "map") {
        if (m.title) drawTextBox(ctx, tpl, m.title, { ...p.title, box: { x: el.x + (p.titleX ?? 32), y: top + (p.titleY ?? 16), w: 300, h: 40 }, align: "left", valign: "middle", maxLines: 1 });
        overflow.push(...drawMap(ctx, tpl, { ...p.map, box: { x: el.x, y: top + p.titleH, w: el.w, h: m.mapH } }, spec));
      } else if (p.kind === "rows") {
        let y = top + m.padY;
        m.rows.forEach((row, i) => {
          if (i > 0 && p.divider) {
            ctx.save();
            ctx.strokeStyle = tplColor(tpl, p.divider);
            ctx.lineWidth = 2;
            ctx.setLineDash([8, 8]);
            ctx.beginPath();
            ctx.moveTo(el.x + m.padX, y);
            ctx.lineTo(el.x + el.w - m.padX, y);
            ctx.stroke();
            ctx.restore();
          }
          // 이름표는 첫 줄 높이에 맞춥니다 (내용이 2줄이어도 이름표는 위쪽 줄과 나란히)
          if (drawTextBox(ctx, tpl, row.label, { ...p.label, box: { x: el.x + m.padX, y, w: p.labelWidth - 16, h: m.pitch }, align: "left", valign: "middle", maxLines: 1, minSize: p.label.minSize || 20 })) {
            overflow.push(row.item.labelField || baseKey(row.item.field));
          }
          const textTop = y + (m.pitch - row.fit.size * m.lh) / 2;
          const box = { x: el.x + m.padX + p.labelWidth, y: textTop, w: m.valueW, h: row.fit.lines.length * row.fit.size * m.lh };
          drawTextBox(ctx, tpl, row.value, { ...p.value, size: row.fit.size, minSize: row.fit.size, maxLines: row.fit.lines.length, lineHeight: m.lh, box, align: "left", valign: "top" });
          if (row.fit.overflow) overflow.push(baseKey(row.item.field));
          y += row.h;
        });
      } else {
        const t = p.title;
        const tx = el.x + m.padX;
        if (drawTextBox(ctx, tpl, m.title, { ...t, box: { x: tx, y: top + m.padY, w: m.innerW, h: m.titleH }, align: "left", valign: "middle", maxLines: 1, minSize: t.minSize || 20 })) {
          overflow.push(t.field);
        }
        const box = { x: tx, y: top + m.padY + m.titleH + m.gap, w: m.innerW, h: m.textH };
        drawTextBox(ctx, tpl, m.value, { ...p.text, size: m.fit.size, minSize: m.fit.size, maxLines: m.fit.lines.length, lineHeight: m.lh, box, align: "left", valign: "top" });
        if (m.fit.overflow) overflow.push(baseKey(p.text.field));
      }
      top = next;
    }
    return overflow;
  }

  function drawMap(ctx, tpl, el, spec) {
    const value = (key) => (key ? getPath(spec.fields, key) : "") || "";
    const station = value(el.station), exit = value(el.exit), walk = value(el.walk), place = value(el.place);
    const left = value(el.side) === "left";
    const { x, y, w, h } = el.box;
    const road = y + h * 0.62;
    const overflow = [];
    const label = (text, key, box, opt) => { if (text && drawTextBox(ctx, tpl, text, { maxLines: 1, valign: "middle", ...opt, box })) overflow.push(key); };
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineWidth = 34;
    ctx.strokeStyle = tplColor(tpl, el.roadColor || "soft");
    ctx.beginPath();
    ctx.moveTo(x + 40, road);
    ctx.lineTo(x + w - 40, road);
    ctx.stroke();
    ctx.restore();
    const pinX = station ? (left ? x + 130 : x + w - 130) : x + w / 2;
    if (station) {
      const sx = left ? x + w * 0.7 : x + w * 0.3;
      const bw = 230, bh = 84;
      paint(ctx, tpl, { type: "rect", box: { x: sx - bw / 2, y: road - bh / 2, w: bw, h: bh }, radius: 22, fill: "white", stroke: "ink", lineWidth: 4 });
      label(station, el.station, { x: sx - bw / 2 + 10, y: road - bh / 2, w: bw - 20, h: bh }, { font: "display", size: 34, minSize: 22, color: "ink", align: "center" });
      const ex = left ? sx - bw / 2 - 46 : sx + bw / 2 + 46;
      ctx.save();
      ctx.setLineDash([16, 14]);
      ctx.lineWidth = 5;
      ctx.strokeStyle = tplColor(tpl, "ink");
      ctx.beginPath();
      ctx.moveTo(ex, road);
      ctx.lineTo(pinX, road);
      ctx.stroke();
      ctx.restore();
      paint(ctx, tpl, { type: "circle", cx: ex, cy: road, r: 24, fill: "accent", stroke: "ink", lineWidth: 4 });
      label(exit, el.exit, { x: ex - 120, y: road - 96, w: 240, h: 40 }, { font: "display", size: 28, minSize: 20, color: "inkSoft", align: "center" });
      label(walk, el.walk, { x: (ex + pinX) / 2 - 130, y: road + 34, w: 260, h: 40 }, { font: "body", size: 28, minSize: 20, color: "inkSoft", align: "center" });
    } else {
      label(walk, el.walk, { x: pinX - 150, y: road + 34, w: 300, h: 40 }, { font: "body", size: 28, minSize: 20, color: "inkSoft", align: "center" });
    }
    // 핀: 채운 물방울 모양 + 가운데 구멍
    const r = 34, cy = road - 58;
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(pinX, cy + r * 1.6);
    ctx.bezierCurveTo(pinX - r * 1.3, cy + r * 0.3, pinX - r * 1.2, cy - r * 1.1, pinX, cy - r * 1.1);
    ctx.bezierCurveTo(pinX + r * 1.2, cy - r * 1.1, pinX + r * 1.3, cy + r * 0.3, pinX, cy + r * 1.6);
    ctx.fillStyle = tplColor(tpl, "accent");
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = tplColor(tpl, "ink");
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(pinX, cy - r * 0.15, r * 0.38, 0, Math.PI * 2);
    ctx.fillStyle = tplColor(tpl, "white");
    ctx.fill();
    ctx.stroke();
    ctx.restore();
    const pw = Math.min(380, w - 40);
    const px = Math.min(Math.max(pinX - pw / 2, x + 20), x + w - 20 - pw);
    const placeOpt = { font: "display", size: 32, minSize: 20, color: "ink", align: "center" };
    if (place && fitLines(ctx, tpl, place, { ...placeOpt, minSize: 26, maxLines: 1 }, pw, 44).overflow) {
      // 긴 장소명(건물·지점·층수를 함께 적은 경우): 26px 아래로 줄여야 하면 핀 위 한 줄을 약도 너비만큼 넓혀 씁니다 (짧은 이름은 지금 모양 그대로)
      label(place, el.place, { x: x + 20, y: cy - r * 1.1 - 52, w: w - 40, h: 44 }, { ...placeOpt, minSize: 18 });
    } else label(place, el.place, { x: px, y: cy - r * 1.1 - 52, w: pw, h: 44 }, placeOpt);
    return overflow;
  }

  // 글자 길이에 맞춰 너비가 정해지는 알약·배지. align이 center면 x가 가운데, left면 왼쪽 끝입니다.
  function drawPill(ctx, tpl, el, text) {
    let size = el.size;
    const minSize = el.minSize || Math.ceil(el.size * MIN_FONT_RATIO);
    setFont(ctx, tpl, el.font, size);
    const iconSpace = el.icon ? el.h * 0.62 : 0;
    const widthAt = () => Math.max(el.minWidth || 0, ctx.measureText(text).width + el.padX * 2 + iconSpace);
    while (el.maxWidth && widthAt() > el.maxWidth && size > minSize) {
      size -= 1;
      setFont(ctx, tpl, el.font, size);
    }
    const width = widthAt();
    const left = el.align === "center" ? el.x - width / 2 : el.align === "right" ? el.x - width : el.x;
    paint(ctx, tpl, { type: "rect", box: { x: left, y: el.y, w: width, h: el.h }, radius: el.radius ?? el.h / 2, fill: el.fill, stroke: el.stroke, lineWidth: el.lineWidth });
    setFont(ctx, tpl, el.font, size);
    ctx.fillStyle = tplColor(tpl, el.color || "ink");
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, left + (width + iconSpace) / 2, el.y + el.h / 2 + (el.textDy || 1));
    if (el.icon === "pin") drawPin(ctx, tpl, left + el.padX + iconSpace * 0.32, el.y + el.h / 2, el.h * 0.26, el.color || "ink");
    return Boolean(el.maxWidth) && width > el.maxWidth;
  }

  function drawPin(ctx, tpl, cx, cy, r, color) {
    ctx.save();
    ctx.strokeStyle = tplColor(tpl, color);
    ctx.lineWidth = Math.max(2.5, r * 0.22);
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(cx, cy + r * 1.25);
    ctx.bezierCurveTo(cx - r * 1.15, cy + r * 0.1, cx - r * 1.05, cy - r * 1.05, cx, cy - r * 1.05);
    ctx.bezierCurveTo(cx + r * 1.05, cy - r * 1.05, cx + r * 1.15, cy + r * 0.1, cx, cy + r * 1.25);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(cx, cy - r * 0.25, r * 0.36, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }

  function drawBullets(ctx, tpl, el, spec) {
    const items = (getPath(spec.fields, el.field) || []).slice(0, el.maxItems || 3);
    let overflow = false;
    items.forEach((item, i) => {
      const cy = el.y + el.pitch * i;
      setFont(ctx, tpl, el.font, el.size);
      ctx.fillStyle = tplColor(tpl, el.color || "ink");
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(el.bullet || "·", el.x, cy);
      overflow = drawTextBox(ctx, tpl, item, { ...el, box: { x: el.textX, y: cy - el.pitch / 2, w: el.width, h: el.pitch }, align: "left", valign: "middle", maxLines: 1 }) || overflow;
    });
    return overflow;
  }

  // 별 배지 (NEW, PICK 등). points개의 뾰족한 꼭짓점, 글자는 가운데에 둡니다
  function drawStar(ctx, tpl, el) {
    const points = el.points || 7;
    ctx.save();
    ctx.translate(el.cx, el.cy);
    ctx.rotate(((el.rotate || 0) * Math.PI) / 180);
    ctx.beginPath();
    for (let i = 0; i < points * 2; i++) {
      const radius = i % 2 ? el.r * (el.inner || 0.6) : el.r;
      const angle = -Math.PI / 2 + (i * Math.PI) / points;
      ctx.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
    }
    ctx.closePath();
    ctx.fillStyle = tplColor(tpl, el.fill);
    ctx.fill();
    ctx.lineJoin = "miter";
    ctx.lineWidth = el.lineWidth || 3;
    ctx.strokeStyle = tplColor(tpl, el.stroke || "ink");
    ctx.stroke();
    ctx.restore();
    if (el.text) {
      setFont(ctx, tpl, el.font || "display", el.size);
      ctx.fillStyle = tplColor(tpl, el.color || "ink");
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(el.text, el.cx + (el.textDx || 0), el.cy + (el.textDy || 0));
    }
  }

  function drawCheck(ctx, tpl, el) {
    paint(ctx, tpl, { type: "circle", cx: el.cx, cy: el.cy, r: el.r, fill: el.fill || "accent", stroke: el.stroke || "ink", lineWidth: el.lineWidth || 3 });
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(el.cx - el.r * 0.42, el.cy + el.r * 0.02);
    ctx.lineTo(el.cx - el.r * 0.1, el.cy + el.r * 0.32);
    ctx.lineTo(el.cx + el.r * 0.44, el.cy - el.r * 0.3);
    ctx.lineWidth = el.markWidth || el.r * 0.2;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = tplColor(tpl, el.stroke || "ink");
    ctx.stroke();
    ctx.restore();
  }

  // 자유 구성 카드의 본문 묶음. 소개 문장 · 정보 줄 상자 · 참고 사항 · 이미지를 내용 양에 맞춰 위에서부터 쌓습니다.
  // 내용이 적으면 묶음을 세로 가운데 쪽으로 옮겨 빈 상자나 큰 여백이 남지 않게 합니다. 비어 있는 부분은 그리지 않습니다.
  const STACK = { leadSize: 36, rowLabel: 30, rowValue: 34, noteSize: 28, rowPad: 26, minRow: 96, labelWidth: 170, iconSpace: 92 };

  function measureLines(ctx, tpl, text, font, size, width, maxLines) {
    setFont(ctx, tpl, font, size);
    const lines = wrapLines(ctx, text, width);
    return { lines: lines.slice(0, maxLines), overflow: lines.length > maxLines || lines.some((l) => ctx.measureText(l).width > width) };
  }

  async function drawStack(ctx, tpl, el, spec, options) {
    const lead = el.lead ? getPath(spec.fields, el.lead) || "" : "";
    const rows = el.rows ? (getPath(spec.fields, el.rows) || []).filter((r) => r.label && r.value) : [];
    const notes = el.notes ? (getPath(spec.fields, el.notes) || []).filter(Boolean) : [];
    const image = el.slot && spec.images ? spec.images[el.slot] : null;
    const overflow = [];
    const valueWidth = el.w - STACK.iconSpace - STACK.labelWidth - 40;
    const leadBlock = lead ? measureLines(ctx, tpl, lead, "body", STACK.leadSize, el.w, 2) : null;
    const rowBlocks = rows.map((row) => measureLines(ctx, tpl, row.value, "display", STACK.rowValue, valueWidth, 2));
    const noteBlocks = notes.map((note) => measureLines(ctx, tpl, `※ ${note}`, "body", STACK.noteSize, el.w - 20, 2));
    if (leadBlock && leadBlock.overflow) overflow.push(el.lead);
    if (rowBlocks.some((b) => b.overflow)) overflow.push(el.rows);
    if (noteBlocks.some((b) => b.overflow)) overflow.push(el.notes);

    const lh = (size) => size * 1.4;
    const rowHeights = rowBlocks.map((b) => Math.max(STACK.minRow, b.lines.length * lh(STACK.rowValue) + STACK.rowPad * 2));
    const parts = [];
    if (leadBlock) parts.push({ kind: "lead", h: leadBlock.lines.length * lh(STACK.leadSize) });
    if (rows.length) parts.push({ kind: "rows", h: rowHeights.reduce((a, b) => a + b, 0) });
    if (notes.length) parts.push({ kind: "notes", h: noteBlocks.reduce((a, b) => a + b.lines.length * lh(STACK.noteSize) + 10, 0) });
    const contentHeight = parts.reduce((a, p) => a + p.h, 0) + el.gap * Math.max(0, parts.length - 1);
    const space = el.bottom - el.top;
    let y = el.top;
    let imageBox = null;
    if (image) {
      const room = space - contentHeight - (parts.length ? el.gap : 0);
      const h = Math.max(200, Math.min(480, room));
      imageBox = { x: el.x, y: 0, w: el.w, h };
      y = el.top + Math.max(0, (space - contentHeight - h - (parts.length ? el.gap : 0)) * 0.4);
    } else {
      y = el.top + Math.max(0, (space - contentHeight) * 0.35); // 내용이 적으면 가운데 쪽으로
    }

    for (const part of parts) {
      if (part.kind === "lead") {
        setFont(ctx, tpl, "body", STACK.leadSize);
        ctx.fillStyle = tplColor(tpl, "inkSoft");
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        leadBlock.lines.forEach((line, i) => ctx.fillText(line, el.x, y + lh(STACK.leadSize) * (i + 0.5)));
      } else if (part.kind === "rows") {
        paint(ctx, tpl, { type: "rect", box: { x: el.x, y, w: el.w, h: part.h }, radius: 32, fill: "white" });
        let top = y;
        rows.forEach((row, i) => {
          const h = rowHeights[i];
          if (i) {
            ctx.beginPath();
            ctx.moveTo(el.x, top);
            ctx.lineTo(el.x + el.w, top);
            ctx.lineWidth = 3;
            ctx.strokeStyle = tplColor(tpl, "ink");
            ctx.stroke();
          }
          drawCheck(ctx, tpl, { cx: el.x + 60, cy: top + h / 2, r: 24, lineWidth: 3 });
          drawTextBox(ctx, tpl, row.label, { box: { x: el.x + STACK.iconSpace + 20, y: top, w: STACK.labelWidth, h }, font: "display", size: STACK.rowLabel, minSize: 22, color: "inkSoft", align: "left", valign: "middle", maxLines: 1 });
          setFont(ctx, tpl, "display", STACK.rowValue);
          ctx.fillStyle = tplColor(tpl, "ink");
          ctx.textAlign = "left";
          ctx.textBaseline = "middle";
          const lines = rowBlocks[i].lines;
          const startY = top + (h - lines.length * lh(STACK.rowValue)) / 2;
          lines.forEach((line, n) => ctx.fillText(line, el.x + STACK.iconSpace + STACK.labelWidth + 30, startY + lh(STACK.rowValue) * (n + 0.5)));
          top += h;
        });
        paint(ctx, tpl, { type: "rect", box: { x: el.x, y, w: el.w, h: part.h }, radius: 32, stroke: "ink", lineWidth: 4 });
      } else {
        let top = y;
        setFont(ctx, tpl, "body", STACK.noteSize);
        ctx.fillStyle = tplColor(tpl, "inkSoft");
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        for (const block of noteBlocks) {
          block.lines.forEach((line, n) => ctx.fillText(line, el.x + 10, top + lh(STACK.noteSize) * (n + 0.5)));
          top += block.lines.length * lh(STACK.noteSize) + 10;
        }
      }
      y += part.h + el.gap;
    }
    let missing = false;
    if (image) {
      imageBox.y = parts.length ? y : el.top + (space - imageBox.h) * 0.4;
      missing = await drawSlot(ctx, tpl, { type: "image", slot: el.slot, box: imageBox, radius: 28 }, spec, options);
    } else if (el.slot) {
      missing = true;
    }
    return { overflow, missing };
  }

  // 친구 캐릭터 묶음(원형 이미지 · 이름 · 관계 · 개별 TMI 상자)을 가로로 나열합니다. 인원(2~4명)에 맞춰 크기와 간격이 바뀝니다.
  // 가독성을 먼저 지킵니다: 글이 길면 이미지를 먼저 줄이고, 그래도 모자랄 때만 글자를 최소 크기(tmiMin)까지 줄입니다. 글자를 자르지 않습니다.
  const COLUMN_LAYOUTS = {
    2: { gap: 52, circle: 300, name: 42, rel: 28, relH: 52, tmi: 32, tmiMin: 26, pad: 30 },
    3: { gap: 32, circle: 236, name: 36, rel: 26, relH: 48, tmi: 30, tmiMin: 25, pad: 24 },
    4: { gap: 20, circle: 184, name: 31, rel: 23, relH: 44, tmi: 28, tmiMin: 24, pad: 18 },
  };
  const COLUMN_TMI_LINE = 1.45;
  const COLUMN_MIN_CIRCLE = 0.72; // 이미지는 원래 크기의 72%까지만 줄입니다

  function columnItems(spec, el) {
    return (getPath(spec.fields, el.field) || []).filter((f) => f && (f.name || f.relation || f.tmi)).slice(0, 4);
  }

  function measureColumns(ctx, tpl, items, L, colW, size, circle) {
    const inner = colW - L.pad * 2;
    const label = Math.round(size * 0.9);
    const blocks = items.map((f) => {
      if (!f.tmi) return null;
      setFont(ctx, tpl, "body", size);
      return wrapLines(ctx, f.tmi, inner);
    });
    const textH = Math.max(0, ...blocks.filter(Boolean).map((lines) => lines.length * size * COLUMN_TMI_LINE));
    const hasTmi = blocks.some(Boolean);
    // 상자 안: 위 여백 - 4 · TMI 표(label + 12) · 14 · 본문 · 아래 여백
    const box = hasTmi ? Math.max(170, L.pad - 4 + label + 12 + 14 + textH + L.pad) : 0;
    const hasRel = items.some((f) => f.relation);
    const nameH = Math.round(L.name * 1.3);
    const head = circle + 16 + nameH + (hasRel ? 10 + L.relH : 0);
    const total = head + (hasTmi ? 30 + box : 0);
    return { blocks, box, label, hasTmi, hasRel, nameH, head, total, size, circle, inner };
  }

  async function drawColumns(ctx, tpl, el, spec, options) {
    const items = columnItems(spec, el);
    const overflow = [];
    const missing = [];
    if (!items.length) return { overflow, missing };
    const L = COLUMN_LAYOUTS[Math.min(4, Math.max(2, items.length))];
    const slots = items.length === 1 ? 2 : items.length; // 한 명뿐이면(작성 중) 2열 크기로 가운데에 둡니다
    const colW = (el.w - L.gap * (slots - 1)) / slots;
    const space = el.bottom - el.top;
    const baseCircle = Math.min(L.circle, colW - 12);
    let m = measureColumns(ctx, tpl, items, L, colW, L.tmi, baseCircle);
    // 1) 이미지 줄이기 → 2) 글자 줄이기 (최소 크기까지)
    while (m.total > space && m.circle > baseCircle * COLUMN_MIN_CIRCLE) m = measureColumns(ctx, tpl, items, L, colW, m.size, Math.max(baseCircle * COLUMN_MIN_CIRCLE, m.circle - 8));
    while (m.total > space && m.size > L.tmiMin) m = measureColumns(ctx, tpl, items, L, colW, m.size - 1, m.circle);
    if (m.total > space) overflow.push(el.field);
    const lineW = (lines) => lines.some((l) => { setFont(ctx, tpl, "body", m.size); return ctx.measureText(l).width > m.inner; });
    if (m.blocks.some((b) => b && lineW(b))) overflow.push(el.field);

    const top = el.top + Math.max(0, (space - m.total) * 0.4);
    const startX = el.x + (items.length === 1 ? (el.w - colW) / 2 : 0);
    for (const [i, friend] of items.entries()) {
      const x = startX + i * (colW + L.gap);
      const cx = x + colW / 2;
      let y = top;
      const slotEl = { type: "image", slot: `${el.slotPrefix}${i + 1}`, shape: "circle", box: { x: cx - m.circle / 2, y, w: m.circle, h: m.circle }, fill: "accent", inset: Math.round(m.circle * 0.075) };
      if (await drawSlot(ctx, tpl, slotEl, spec, options)) missing.push(slotEl.slot);
      y += m.circle + 16;
      if (friend.name && drawTextBox(ctx, tpl, friend.name, { box: { x, y, w: colW, h: m.nameH }, font: "display", size: L.name, minSize: Math.round(L.name * 0.7), color: "ink", align: "center", valign: "middle", maxLines: 1 })) overflow.push(el.field);
      y += m.nameH;
      if (m.hasRel) {
        y += 10;
        if (friend.relation && drawPill(ctx, tpl, { x: cx, y, h: L.relH, align: "center", padX: 16, maxWidth: colW, stroke: "ink", lineWidth: 3, fill: "white", font: "body", size: L.rel, minSize: 18, color: "ink" }, friend.relation)) overflow.push(el.field);
        y += L.relH;
      }
      if (!m.hasTmi) continue;
      y += 30;
      const lines = m.blocks[i];
      if (!lines) continue; // 이 친구의 TMI가 없으면 상자를 그리지 않습니다 (빈 상자나 자리표시를 남기지 않음)
      // 말풍선 모양 TMI 상자: 흰 바탕 · 둥근 모서리 · 위쪽 꼬리
      paint(ctx, tpl, { type: "rect", box: { x, y, w: colW, h: m.box }, radius: 30, fill: "white", stroke: "ink", lineWidth: 3 });
      const tail = Math.min(16, colW * 0.07);
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(cx - tail, y + 1.5);
      ctx.lineTo(cx, y - tail);
      ctx.lineTo(cx + tail, y + 1.5);
      ctx.closePath();
      ctx.fillStyle = tplColor(tpl, "white");
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(cx - tail, y);
      ctx.lineTo(cx, y - tail);
      ctx.lineTo(cx + tail, y);
      ctx.lineWidth = 3;
      ctx.lineJoin = "round";
      ctx.strokeStyle = tplColor(tpl, "ink");
      ctx.stroke();
      ctx.restore();
      drawPill(ctx, tpl, { x: x + L.pad, y: y + L.pad - 4, h: m.label + 12, align: "left", padX: 12, radius: (m.label + 12) / 2, fill: "accent", font: "display", size: m.label, color: "ink" }, "TMI");
      setFont(ctx, tpl, "body", m.size);
      ctx.fillStyle = tplColor(tpl, "ink");
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const lh = m.size * COLUMN_TMI_LINE;
      const textTop = y + L.pad - 4 + m.label + 12 + 14;
      lines.forEach((line, n) => ctx.fillText(line, x + L.pad, textTop + lh * (n + 0.5)));
    }
    return { overflow, missing };
  }

  // 프로필(캐릭터 소개 2페이지): 이름 + 프로필 줄 0~3개 + 소개 문장. 빈 줄을 만들지 않고, 줄 수·이미지 유무·태그 유무에 따라
  // 이미지 크기와 줄 간격을 정한 뒤 영역 안에서 세로 가운데에 둡니다. 이름만 있으면 이름을 크게 쓰고 소개 문장을 아래에 둡니다.
  async function drawProfile(ctx, tpl, el, spec, options) {
    const overflow = [];
    const missing = [];
    const name = String(getPath(spec.fields, el.name) || "");
    const rows = (getPath(spec.fields, el.rows) || []).filter((r) => r && r.label && r.value).slice(0, 3);
    const intro = el.intro ? String(getPath(spec.fields, el.intro) || "") : "";
    const hasTags = el.tags && !isEmpty(getPath(spec.fields, el.tags));
    const top = el.top;
    const space = (hasTags ? el.bottom : el.bottomNoTags || el.bottom) - top;
    const lines = [...(name ? [{ label: "이름", value: name, key: el.name }] : []), ...rows.map((r) => ({ ...r, key: el.rows }))];
    const count = Math.max(1, Math.min(4, lines.length));
    const image = spec.images && spec.images[el.slot];
    const I = el.image;
    const size = image ? Math.min(space, I.sizes[String(count)] || I.sizes["4"]) : 0;
    if (image) {
      const box = { x: el.x, y: top + (space - size) / 2, w: size, h: size };
      await drawSlot(ctx, tpl, { type: "image", slot: el.slot, box, radius: I.radius, fill: I.fill, inset: I.inset }, spec, options);
    } else missing.push(el.slot); // 이미지가 없으면 빈 자리를 그리지 않고 글을 상자 너비 전체로 넓힙니다
    const textX = image ? el.x + size + I.gap : el.x;
    const textW = el.x + el.w - textX;
    const introOpt = { ...el.introText, align: image || lines.length > 1 ? "left" : "center", valign: "top" };
    const measureIntro = (h) => fitLines(ctx, tpl, intro, introOpt, textW, h);

    if (lines.length >= 2) {
      // 줄 모드: 왼쪽 항목명(가장 긴 이름에 맞춘 너비) + 오른쪽 내용. 줄이 적을수록 줄 간격을 넓힙니다
      const rowH = el.rowHeights[String(count)] || el.rowHeights["4"];
      setFont(ctx, tpl, el.label.font, el.label.size);
      const labelW = Math.min(210, Math.max(120, ...lines.map((l) => ctx.measureText(l.label).width + 24)));
      const rowsH = rowH * lines.length;
      const introFit = intro ? measureIntro(Math.max(0, space - rowsH - 18)) : null;
      const introH = introFit ? introFit.lines.length * introFit.size * LINE_HEIGHT : 0;
      const block = rowsH + (introFit ? 18 + introH : 0);
      // 이미지가 없으면 줄 묶음을 상자 가운데에 둡니다 (왼쪽에 몰려 오른쪽이 비지 않게). 소개 문장이 있으면 그 너비까지 맞춥니다
      setFont(ctx, tpl, el.value.font, el.value.size);
      const valueW = Math.max(...lines.map((l) => ctx.measureText(l.value).width));
      const introW = introFit ? Math.max(...introFit.lines.map((l) => { setFont(ctx, tpl, el.introText.font, introFit.size); return ctx.measureText(l).width; })) : 0;
      const blockW = Math.min(textW, Math.max(labelW + valueW + 8, introW));
      const left = image ? textX : textX + (textW - blockW) / 2;
      const width = image ? textW : textW - (left - textX);
      let y = top + Math.max(0, (space - block) / 2);
      // 항목명(Jua)과 내용(고운돋움)은 글꼴이 달라 같은 middle 기준이어도 높이가 미묘하게 다릅니다.
      // 두 글꼴 모두 한글 '가'의 실제 잉크 중심을 줄 가운데에 맞추고, 글자 크기는 모든 줄이 같게 씁니다
      const labelFits = lines.map((l) => fitLines(ctx, tpl, l.label, { ...el.label, maxLines: 1 }, labelW - 8, rowH));
      const valueFits = lines.map((l) => fitLines(ctx, tpl, l.value, { ...el.value, maxLines: 1 }, width - labelW, rowH));
      const labelSize = Math.min(...labelFits.map((f) => f.size));
      const valueSize = Math.min(...valueFits.map((f) => f.size));
      const rowText = (text, opt, size, x, cy) => {
        setFont(ctx, tpl, opt.font, size, opt.letterSpacing || 0);
        ctx.textBaseline = "alphabetic";
        ctx.textAlign = "left";
        ctx.fillStyle = tplColor(tpl, opt.color || "ink");
        const ref = ctx.measureText("가");
        ctx.fillText(text, x, cy + (ref.actualBoundingBoxAscent - ref.actualBoundingBoxDescent) / 2);
        if ("letterSpacing" in ctx) ctx.letterSpacing = "0px";
      };
      lines.forEach((line, i) => {
        if (labelFits[i].overflow || valueFits[i].overflow) overflow.push(line.key);
        const cy = y + rowH / 2;
        rowText(line.label, el.label, labelSize, left, cy);
        rowText(line.value, el.value, valueSize, left + labelW, cy);
        y += rowH;
      });
      if (introFit) {
        if (introFit.overflow) overflow.push(el.intro);
        drawTextBox(ctx, tpl, intro, { ...introOpt, box: { x: left, y: y + 18, w: width, h: introH } });
      }
      return { overflow, missing };
    }

    // 이름만 있는 경우: 이름을 크게 쓰고 그 아래에 소개 문장 (이미지가 없으면 가운데 정렬)
    const align = image ? "left" : "center";
    const nameFit = fitLines(ctx, tpl, name, { ...el.nameLarge, maxLines: 1 }, textW, el.nameLarge.size * LINE_HEIGHT);
    const nameH = nameFit.size * LINE_HEIGHT;
    const introFit = intro ? measureIntro(Math.max(0, space - nameH - 20)) : null;
    const introH = introFit ? introFit.lines.length * introFit.size * LINE_HEIGHT : 0;
    const block = nameH + (introFit ? 20 + introH : 0);
    const y = top + Math.max(0, (space - block) / 2);
    if (name && drawTextBox(ctx, tpl, name, { ...el.nameLarge, box: { x: textX, y, w: textW, h: nameH }, align, valign: "middle", maxLines: 1 })) overflow.push(el.name);
    if (introFit) {
      if (introFit.overflow) overflow.push(el.intro);
      drawTextBox(ctx, tpl, intro, { ...introOpt, align, box: { x: textX, y: y + nameH + 20, w: textW, h: introH } });
    }
    return { overflow, missing };
  }

  // 결과: overflow(글자가 칸을 넘침), overflowFields(넘친 필드), missingImages(비어 있는 이미지 자리)
  async function renderTemplate(canvas, spec, tpl, options) {
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = tplColor(tpl, "bg");
    ctx.fillRect(0, 0, WIDTH, HEIGHT);
    const overflowFields = [];
    const missingImages = [];
    const mark = (overflow, name) => {
      for (const key of Array.isArray(overflow) ? overflow : overflow ? [name] : []) if (!overflowFields.includes(key)) overflowFields.push(key);
    };
    for (const el of tpl.elements) {
      if (el.if && !conditionMet(tpl, spec.fields, el.if)) continue;
      if (el.ifNoImage && spec.images && spec.images[el.ifNoImage]) continue; // 예: 다음 캐릭터 이미지가 있으면 '?'를 그리지 않음
      if (el.type === "header") mark(await drawHeader(ctx, tpl, el, spec), el.tagField);
      else if (el.type === "footer") mark(drawFooter(ctx, tpl, el, spec), el.leftField || "source");
      else if (el.type === "rect" || el.type === "circle") paint(ctx, tpl, el);
      else if (el.type === "line") {
        ctx.beginPath();
        ctx.moveTo(el.x1, el.y1);
        ctx.lineTo(el.x2, el.y2);
        ctx.lineWidth = el.lineWidth || 3;
        ctx.strokeStyle = tplColor(tpl, el.color || "ink");
        ctx.setLineDash(el.dash || []);
        ctx.stroke();
        ctx.setLineDash([]);
      } else if (el.type === "image") {
        if (await drawSlot(ctx, tpl, el, spec, options)) missingImages.push(el.slot);
      } else if (el.type === "stack") {
        const result = await drawStack(ctx, tpl, el, spec, options);
        mark(result.overflow, "");
        if (result.missing) missingImages.push(el.slot);
      } else if (el.type === "columns") {
        const result = await drawColumns(ctx, tpl, el, spec, options);
        mark(result.overflow, "");
        missingImages.push(...result.missing);
      } else if (el.type === "profile") {
        const result = await drawProfile(ctx, tpl, el, spec, options);
        mark(result.overflow, "");
        missingImages.push(...result.missing);
      } else if (el.type === "asset") await drawLogo(ctx, el.box.x, el.box.y, el.box.w, el.box.h);
      else if (el.type === "check") drawCheck(ctx, tpl, el);
      else if (el.type === "star") drawStar(ctx, tpl, el);
      else if (el.type === "rows") mark(drawRows(ctx, tpl, el, spec), el.field);
      else if (el.type === "chips") mark(drawChips(ctx, tpl, el, spec), baseKey(el.field));
      else if (el.type === "badges") mark(drawBadges(ctx, tpl, el, spec), baseKey(el.field));
      else if (el.type === "map") mark(drawMap(ctx, tpl, el, spec), "");
      else if (el.type === "panels") mark(drawPanels(ctx, tpl, el, spec), "");
      else if (el.type === "lines") {
        // 상자 없는 가운데 글줄 묶음 (캐릭터 소개 5장 하단: 안내 문구 + 인스타그램 아이디 캡슐 + 안내 문구)
        const m = measureTextLines(ctx, tpl, el, el, spec, { size: 1, gap: 1 });
        const over = [];
        if (m) drawTextLines(ctx, tpl, el, m, el.y, over);
        mark(over, "");
      }
      else if (el.type === "bullets") mark(drawBullets(ctx, tpl, el, spec), baseKey(el.field));
      else if (el.type === "pill" || el.type === "text") {
        let value = el.field ? getPath(spec.fields, el.field) : fillTokens(spec, el.text);
        // fallback: 값이 비면 템플릿이 정한 기본 안내 문구를 그립니다 (예: 다음 캐릭터 미정 → '???')
        if (isEmpty(value) && el.fallback) value = el.fallback;
        if (isEmpty(value)) continue;
        // 예: 'No. ' + 회차. prefixField가 있으면 그 칸의 이름표 + prefixJoin (예: '판매처' + ' · ')
        const prefix = el.prefixField && editedText(spec, el.prefixField, "") ? `${editedText(spec, el.prefixField, "")}${el.prefixJoin ?? ""}` : el.prefix;
        if (prefix && typeof value === "string") value = `${prefix}${value}`;
        const name = el.field ? baseKey(el.field) : "text";
        const over = el.type === "pill" ? drawPill(ctx, tpl, el, value) : drawTextBox(ctx, tpl, value, el);
        mark(over && el.prefixField ? [name, el.prefixField] : over, name);
      }
    }
    if (options.demo) drawDemoMark(ctx, { ...tpl.palette, fonts: tpl.fonts });
    return { overflow: overflowFields.length > 0, overflowFields, missingImages };
  }

  return { render, renderTemplate, fontsReady, conditionMet, WIDTH, HEIGHT };
})();
