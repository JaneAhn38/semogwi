"""고정 템플릿 (작업 형식 3). 규격: docs/template-spec.md

팀이 만든 디자인(templates/reference/*.png)을 템플릿 JSON(web/templates/*.json)으로 옮겼습니다.
- 유형마다 card-01 ~ card-05의 템플릿이 따로 있습니다 (<유형>-01.json ~ -05.json).
- 서버는 필드 정의로 구성안을 검사하고, AI 출력 형식과 규칙을 만듭니다.
- 브라우저(static/renderer.js)가 같은 JSON으로 카드를 그립니다. 미리보기와 PNG는 같은 그림입니다.
- AI는 좌표를 만들지 않습니다. 문구와 사실만 씁니다.

예전 형식 3 작업(표지 1종 + 본문 1종 반복)은 legacy 템플릿으로 그대로 엽니다.
"""

import json
import re
from pathlib import Path

from . import research
from .outline import ROLE_MAX, SOURCE_MAX, SOURCE_PREFIX
from .provider import FRAMES

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
FORMAT = 3
ENABLED_TYPES = {"character", "goods", "collab", "popup", "news"}  # 템플릿을 쓰는 유형. 테스트에서 비워 기존 방식을 검사할 수 있습니다
# 렌더러(renderer.js ICONS)가 직접 그리는 아이콘 (이미지 파일·외부 다운로드 없음)
ICONS = {"gift", "sticker", "bag", "letter", "camera", "badge", "ticket", "star", "calendar", "store", "phone", "info", "check",
         "pin", "bookmark", "share", "instagram"}
PANEL_LIST_KINDS = {"cards": {"type": "items", "subs": {"condition", "name"}}, "steps": {"type": "items", "subs": {"title", "detail"}},
                    "checks": {"type": "list", "subs": set()}}
FIELD_TYPES = {"text", "multiline", "list", "items", "pairs", "flag", "choice"}  # choice: 정해진 선택지 중 하나
ITEM_FIELD_TYPES = {"text", "multiline"}
ELEMENT_TYPES = {"header", "footer", "rect", "circle", "line", "text", "image", "rows", "chips", "pill", "bullets", "check", "asset", "star", "stack", "columns",
                 "profile", "badges", "map", "panels", "lines"}  # badges·map·panels: 귀여운 소식 (종류 배지, 가상 약도, 높이가 바뀌는 정보 상자 묶음)
# lines: 상자 없는 가운데 글줄 묶음 (캐릭터 소개 5장 하단의 안내 문구 + 인스타그램 아이디 캡슐)
FREE = "free"  # 자유 구성 카드 (<유형>-free.json). card-02 ~ card-05에서 확보된 자료에 맞춰 AI가 고릅니다
MULTILINE_MAX_LINES = 2
DEMO_SOURCE = "출처: 데모 (실제 출처 아님)"
LEGACY_SET = {"character": ["character-cover"] + ["character-body"] * 4}  # 예전 형식 3 작업
# 디자인을 바꾼 템플릿의 예전 판. 저장된 작업이 예전 필드(old_key)를 갖고 있으면 예전 판으로 엽니다 (내용을 옮기거나 버리지 않음)
OLD_VERSIONS = {"character-02": {"id": "character-02-v1", "old_key": "birthday"},  # 고정 4줄(이름·생일·좋아하는 것·작가) 프로필
                "character-04": {"id": "character-04-v1", "old_key": "tmi_items"},
                "character-05": {"id": "character-05-v1", "old_key": "recommend_for"}}

# PNG에 자리표시 문구가 남지 않게 합니다: [캐릭터 이름], MM월 DD일, YYYY.MM.DD 같은 틀.
# 한글이 바로 붙어도 잡히도록 \b 대신 영문자 경계를 씁니다 ("MM월"). 실제 시각일 수 있는 00:00은 대괄호 안일 때만 잡습니다.
PLACEHOLDER_RE = re.compile(r"\[[^\[\]\n]{1,40}\]|(?<![A-Za-z])(?:YYYY|MM|DD)(?![A-Za-z])")
_TOKEN_RE = re.compile(r"\{([\w.]+)\}")
_RESERVED_TOKENS = {"page", "total", "no", "source", "source_text"}


class TemplateError(ValueError):
    """템플릿 파일 자체가 잘못된 경우. 서버 시작 때 드러나도록 합니다."""


def has_source(tpl: dict) -> bool:
    """출처를 표시하는 카드인지. 표지와, 조사한 사실을 담지 않는 카드(showSource: false, 예: 다음 편 예고)에는 출처를 두지 않습니다."""
    return tpl["kind"] != "cover" and tpl.get("showSource", True)


def _path_ok(path: str, fields: dict[str, dict]) -> bool:
    """필드 경로(traits.0.keyword)가 정의와 맞는지 확인합니다."""
    parts = path.split(".")
    field = fields.get(parts[0])
    if not field:
        return False
    if len(parts) == 1:
        return True
    if field["type"] not in ("items", "list") or not parts[1].isdigit() or int(parts[1]) >= field["maxItems"]:
        return False
    if field["type"] == "list":
        return len(parts) == 2
    return len(parts) == 2 or (len(parts) == 3 and parts[2] in {f["key"] for f in field["fields"]})


def _conditions(expr) -> list[str]:
    """조건은 문자열 하나 또는 목록(모두 만족)입니다. 'friends.0'은 값이 있을 때, 'category=x'는 그 값일 때,
    '!next_name'은 값이 비어 있을 때."""
    if not expr:
        return []
    return [expr] if isinstance(expr, str) else list(expr)


def _condition_ok(expr, fields: dict[str, dict]) -> bool:
    for cond in _conditions(expr):
        negate = cond.startswith("!")
        path, eq, value = cond.removeprefix("!").partition("=")
        if not _path_ok(path, fields) or (negate and eq):
            return False
        field = fields[path.split(".")[0]]
        if eq and (field["type"] != "choice" or value not in {o["value"] for o in field["options"]}):
            return False
    return True


def condition_met(tpl: dict, values: dict, expr) -> bool:
    """카드 값에서 조건이 맞는지. 저장된 값이 없으면 필드 기본값으로 봅니다 (예: 예전 카드의 카테고리는 '친구')."""
    defaults = {f["key"]: f.get("default") for f in tpl["fields"]}
    for cond in _conditions(expr):
        negate = cond.startswith("!")
        path, eq, expected = cond.removeprefix("!").partition("=")
        value = _get_path(values or {}, path)
        if value in (None, "") and "." not in path:
            value = defaults.get(path)
        if eq:
            if str(value or "") != expected:
                return False
        elif bool(value) == negate:
            return False
    return True


def field_active(tpl: dict, field: dict, values: dict) -> bool:
    """카드에 보이는 필드인지 (예: 조건이 맞지 않는 목록은 보관만 하고 그리지 않음)."""
    return condition_met(tpl, values, field.get("if"))


def _preset_texts(preset) -> list[str]:
    """preset은 문구 하나 또는 {조건: 문구} (예: {"info=fictional": "가상 약도", "info=real": "찾아가는 길"})."""
    texts = list(preset.values()) if isinstance(preset, dict) else [preset]
    return texts if texts and all(isinstance(t, str) and t.strip() for t in texts) else []


def with_presets(tpl: dict, fields: dict) -> dict:
    """비어 있는 고정 문구 칸(preset)에 기본 문구를 넣습니다. 편집 화면에서 바로 고칠 수 있게 처음 만들 때 씁니다.
    조건별 문구는 카드 값(예: 정보 종류)에 맞는 것을 고릅니다."""
    out = dict(fields)
    for field in tpl["fields"]:
        preset = field.get("preset")
        if preset is None or out.get(field["key"]):
            continue
        if isinstance(preset, dict):
            preset = next((text for cond, text in preset.items() if condition_met(tpl, out, cond)), "")
        out[field["key"]] = preset
    return out


def cards_with_presets(raw_cards: list[dict]) -> list[dict]:
    """카드 필드를 템플릿 형식으로 정리하고, 카드 제목·이름표 같은 고정 문구 칸(preset)을 기본 문구로 채웁니다 (귀여운 소식)."""
    out = []
    for raw in raw_cards:
        tpl = TEMPLATES[raw["template"]]
        out.append({**raw, "fields": with_presets(tpl, clean_fields(tpl, raw["fields"]))})
    return out


def _check_template(tpl: dict, name: str) -> None:
    for key in ("id", "contentType", "kind", "label", "fonts", "palette", "fields", "images", "elements"):
        if key not in tpl:
            raise TemplateError(f"{name}: '{key}'가 없어요")
    if tpl["kind"] not in ("cover", "body"):
        raise TemplateError(f"{name}: kind는 cover 또는 body예요")
    fields = {}
    for field in tpl["fields"]:
        if field.get("type") not in FIELD_TYPES:
            raise TemplateError(f"{name}: 알 수 없는 필드 형식 {field.get('type')}")
        if field["key"] in fields or field["key"] in _RESERVED_TOKENS:
            raise TemplateError(f"{name}: 필드 이름이 겹쳐요 ({field['key']})")
        if field.get("item") and field["item"] not in research.keys_of(tpl["contentType"]):
            raise TemplateError(f"{name}: {field['key']}의 조사 항목 {field['item']}이 없어요")
        if field["type"] == "items" and not all(f.get("type") in ITEM_FIELD_TYPES for f in field.get("fields", [])):
            raise TemplateError(f"{name}: {field['key']} 항목의 하위 필드는 text, multiline만 쓸 수 있어요")
        if field.get("minItems") and not (field["type"] == "items" and 1 <= field["minItems"] <= field.get("defaultItems", field["minItems"]) <= field["maxItems"]):
            raise TemplateError(f"{name}: {field['key']}의 minItems·defaultItems·maxItems가 맞지 않아요")
        if field["type"] == "choice" and (not field.get("options") or field.get("default") not in {o["value"] for o in field["options"]}):
            raise TemplateError(f"{name}: {field['key']} 선택지와 기본값이 맞지 않아요")
        # preset: 카드를 처음 만들 때 넣는 고정 문구 (사용자가 고칠 수 있는 제목·이름표). 사용자만 고치는 text 칸이어야 합니다
        if "preset" in field and not (field["type"] == "text" and field.get("userOnly") and _preset_texts(field["preset"])
                                      and all(len(t) <= field["max"] for t in _preset_texts(field["preset"]))):
            raise TemplateError(f"{name}: {field['key']}의 preset은 글자 수 안의 문구이고, 사용자만 고치는 text 칸이어야 해요")
        # editor: list → 구성안에서 항목을 추가·삭제하는 편집기 (0개부터). verifyItems → 줄마다 조사 값과 대조할 조사 항목
        if field.get("editor") == "list" and not (field["type"] == "items" and field.get("maxItems", 0) >= 1):
            raise TemplateError(f"{name}: {field['key']}의 목록 편집기는 items 필드에만 쓸 수 있어요")
        if field.get("verifyItems") and (field["type"] != "items" or {f["key"] for f in field.get("fields", [])} != {"label", "value"}
                                         or not set(field["verifyItems"]) <= set(research.keys_of(tpl["contentType"]))):
            raise TemplateError(f"{name}: {field['key']}의 verifyItems는 label·value 항목과 있는 조사 항목만 쓸 수 있어요")
        fields[field["key"]] = field
    for field in tpl["fields"]:
        if field.get("if") and not _condition_ok(field["if"], fields):
            raise TemplateError(f"{name}: {field['key']}의 조건이 잘못됐어요 ({field['if']})")
        if isinstance(field.get("preset"), dict) and not all(_condition_ok(c, fields) for c in field["preset"]):
            raise TemplateError(f"{name}: {field['key']}의 preset 조건이 잘못됐어요")
    # nextTeaser: 다음 캐릭터 예고 카드. 이름·힌트·공개 문구 칸은 사용자 입력 칸이고, 힌트·공개 문구에는 기본 문구가 있어야 합니다
    teaser = tpl.get("nextTeaser")
    if teaser and not (all(fields.get(teaser.get(k), {}).get("userOnly") for k in ("name", "hint", "reveal"))
                       and all(fields[teaser[k]].get("placeholder") for k in ("hint", "reveal"))):
        raise TemplateError(f"{name}: nextTeaser의 칸은 사용자 입력 칸이어야 하고 힌트·공개 문구에 기본 문구가 있어야 해요")
    # inherit: 표지(card-01)의 값을 그대로 보여 주는 필드 (예: 브랜드명). 이 카드에서는 고치지 않습니다
    for key in tpl.get("inherit", []):
        if key in fields:
            raise TemplateError(f"{name}: {key}는 물려받는 필드라 직접 정의할 수 없어요")
        fields[key] = {"key": key, "type": "text"}
    slots = {image["key"] for image in tpl["images"]}
    for image in tpl["images"]:
        target = fields.get(image.get("identify")) if image.get("identify") else None
        if image.get("identify") and not (target and target["type"] == "items" and target.get("linkedName")
                                          and target.get("slotPrefix") and image["key"].startswith(target["slotPrefix"])):
            raise TemplateError(f"{name}: {image['key']}가 잇는 {image['identify']}에 linkedName과 그 자리 이름의 slotPrefix가 없어요")
        if image.get("if") and not _condition_ok(image["if"], fields):
            raise TemplateError(f"{name}: 이미지 자리 {image['key']}의 조건 필드가 없어요 ({image['if']})")
    for el in tpl["elements"]:
        kind = el.get("type")
        if kind not in ELEMENT_TYPES:
            raise TemplateError(f"{name}: 알 수 없는 요소 {kind}")
        # tagField(머리 태그)·leftField(하단 안내)·prefixField(앞머리)·labelField(줄 이름표): 고정 문구를 바꾸는 편집 칸. 비면 원래 문구
        paths = ([el.get("field"), el.get("tagField"), el.get("leftField"), el.get("prefixField")]
                 + [p for item in el.get("items", []) for p in (item.get("field"), item.get("labelField"))])
        if el.get("prefixField") and not (el.get("field") and el.get("prefix")):
            raise TemplateError(f"{name}: prefixField는 field와 기본 prefix가 있는 글자 요소에만 쓸 수 있어요")
        for path in filter(None, paths):
            if not _path_ok(path, fields):
                raise TemplateError(f"{name}: 없는 필드를 써요 ({path})")
        if el.get("if") and not _condition_ok(el["if"], fields):
            raise TemplateError(f"{name}: 없는 필드를 써요 ({el['if']})")
        if kind == "image" and el.get("slot") not in slots:
            raise TemplateError(f"{name}: 없는 이미지 자리를 그려요 ({el.get('slot')})")
        # clipBox: 확대한 이미지가 자리 밖으로 나와도 되는 안전 영역. 이미지 자리를 감싸야 하고, 그 밖은 잘립니다
        if el.get("clipBox"):
            box, clip = el.get("box") or {}, el["clipBox"]
            if (kind != "image" or not all(isinstance(clip.get(k), (int, float)) for k in ("x", "y", "w", "h"))
                    or not (clip["x"] <= box.get("x", 0) and clip["y"] <= box.get("y", 0)
                            and box.get("x", 0) + box.get("w", 0) <= clip["x"] + clip["w"] and box.get("y", 0) + box.get("h", 0) <= clip["y"] + clip["h"])):
                raise TemplateError(f"{name}: clipBox는 이미지 요소에만 쓰고 이미지 자리를 감싸야 해요")
        # ifNoImage: 그 이미지 자리가 비어 있을 때만 그립니다 (예: 다음 캐릭터 이미지가 없으면 '?')
        if el.get("ifNoImage") and el["ifNoImage"] not in slots:
            raise TemplateError(f"{name}: 없는 이미지 자리를 조건으로 써요 ({el['ifNoImage']})")
        if kind == "stack":
            # 내용 양에 맞춰 높이가 바뀌는 묶음: 소개 문장(multiline) · 정보 줄(pairs) · 참고 사항(list) · 이미지 자리
            expected = {"lead": "multiline", "rows": "pairs", "notes": "list"}
            for part, field_type in expected.items():
                if el.get(part) and (fields.get(el[part]) or {}).get("type") != field_type:
                    raise TemplateError(f"{name}: stack의 {part}는 {field_type} 필드여야 해요")
            if el.get("slot") and el["slot"] not in slots:
                raise TemplateError(f"{name}: 없는 이미지 자리를 그려요 ({el['slot']})")
        if kind == "columns":
            # 캐릭터 묶음을 가로로 나열: 항목(items)마다 원형 이미지 · 이름 · 관계 · 개별 TMI
            field = fields.get(el.get("field"), {})
            if field.get("type") != "items" or not {"name", "relation", "tmi"} <= {f["key"] for f in field["fields"]}:
                raise TemplateError(f"{name}: columns는 name·relation·tmi가 있는 items 필드여야 해요")
            if any(f"{el.get('slotPrefix')}{i}" not in slots for i in range(1, field["maxItems"] + 1)):
                raise TemplateError(f"{name}: columns의 이미지 자리가 인원 수만큼 있어야 해요")
        if kind == "profile":
            # 프로필: 이름(필수) + 프로필 줄 0~3개 + 소개 문장. 줄 수와 이미지 유무에 따라 이미지 크기·줄 간격·배치를 정합니다
            expected = {"name": "text", "rows": "items", "intro": "multiline", "tags": "list"}
            for part, field_type in expected.items():
                if el.get(part) and (fields.get(el[part]) or {}).get("type") != field_type:
                    raise TemplateError(f"{name}: profile의 {part}는 {field_type} 필드여야 해요")
            if not el.get("name") or not el.get("rows") or el.get("slot") not in slots:
                raise TemplateError(f"{name}: profile에는 name·rows 필드와 이미지 자리가 있어야 해요")
        if kind == "lines" and not (all(isinstance(el.get(k), (int, float)) for k in ("x", "y", "w")) and el.get("items")
                                    and all((it.get("text") or (it.get("field") and it.get("fallback"))) and it.get("font") and it.get("size")
                                            and it.get("icon", "gift") in ICONS for it in el["items"])):
            raise TemplateError(f"{name}: lines에는 x·y·w와 글줄(text 또는 field+fallback, font, size)이 있어야 해요")
        if kind == "panels":
            # 정보 상자 묶음: rows(이름표·내용 줄) / text(제목 + 내용) 상자를 위에서부터 쌓고, 내용이 없는 상자는 숨깁니다
            if not all(isinstance(el.get(k), (int, float)) for k in ("x", "y", "w", "bottom")) or el["bottom"] <= el["y"] or not el.get("panels"):
                raise TemplateError(f"{name}: panels에는 x·y·w·bottom과 상자 목록이 있어야 해요")
            # densities(선택): 여유 → 촘촘 순서의 간격 비율 목록. 없으면 렌더러 기본값
            if el.get("densities") is not None and not (isinstance(el["densities"], list) and el["densities"] and all(
                    isinstance(d, dict) and all(isinstance(d.get(k), (int, float)) and d[k] > 0 for k in ("pitch", "pad", "gap", "size")) for d in el["densities"])):
                raise TemplateError(f"{name}: panels의 densities는 pitch·pad·gap·size 비율 목록이어야 해요")
            if el.get("spread") is not None and not (isinstance(el["spread"], dict) and isinstance(el["spread"].get("maxExtra", 0), (int, float))):
                raise TemplateError(f"{name}: panels의 spread는 {{maxExtra, center}} 형식이어야 해요")
            for panel in el["panels"]:
                if panel.get("if") and not _condition_ok(panel["if"], fields):
                    raise TemplateError(f"{name}: panels 상자의 조건이 잘못됐어요 ({panel['if']})")
                if panel.get("kind") == "rows":
                    used = [p for item in panel.get("items", []) for p in (item.get("field"), item.get("labelField"))]
                    ok = panel.get("items") and all(item.get("field") and item.get("label") for item in panel["items"]) and panel.get("labelWidth") and panel.get("label") and panel.get("value")
                elif panel.get("kind") == "text":
                    # 제목은 편집 칸(field) 또는 고정 문구(fallback만). 내용(text.field)은 꼭 있어야 합니다
                    used = [(panel.get("title") or {}).get("field"), (panel.get("text") or {}).get("field")]
                    ok = used[1] and (panel.get("title") or {}).get("fallback")
                elif panel.get("kind") == "map":
                    # 약도 상자: 제목(정보 종류별 고정 문구) + 약도. 약도 칸은 map 요소와 같은 규칙
                    m = panel.get("map") or {}
                    used = [m.get(k) for k in ("station", "exit", "side", "walk", "place")]
                    ok = (all((fields.get(m[k]) or {}).get("type") in ("text", "choice") for k in ("station", "exit", "side", "walk", "place") if m.get(k))
                          and isinstance(panel.get("mapHeight"), (int, float)) and isinstance(panel.get("titleH"), (int, float))
                          and all(t.get("text") and (not t.get("if") or _condition_ok(t["if"], fields)) for t in panel.get("titles", [])))
                elif panel.get("kind") in PANEL_LIST_KINDS:
                    # cards(아이콘 카드 격자) / steps(가로 단계) / checks(체크 목록): field는 정해진 하위 칸이 있는 목록
                    kind_def = PANEL_LIST_KINDS[panel["kind"]]
                    target = fields.get(panel.get("field")) or {}
                    subs = {f["key"] for f in target.get("fields", [])}
                    used = [panel.get("field"), (panel.get("heading") or {}).get("field"), panel.get("note"), panel.get("mode"),
                            (panel.get("event") or {}).get("field"), (panel.get("event") or {}).get("labelField")]
                    ok = (target.get("type") == kind_def["type"] and kind_def["subs"] <= subs
                          and (not panel.get("mode") or (fields.get(panel["mode"]) or {}).get("type") == "choice")
                          and all(r.get("icon") in ICONS and r.get("words") for r in panel.get("iconRules", []))
                          and panel.get("defaultIcon", "gift") in ICONS and (panel.get("heading") or {}).get("icon", "gift") in ICONS)
                elif panel.get("kind") == "iconrows":
                    # 아이콘 + 내용 줄: 줄마다 아이콘과 필드
                    used = [item.get("field") for item in panel.get("items", [])]
                    ok = panel.get("items") and all(item.get("field") and item.get("icon") in ICONS for item in panel["items"]) and panel.get("value") and panel.get("rowHeight")
                elif panel.get("kind") == "tiles":
                    # 고정 안내 칸 (아이콘 · 제목 · 설명). 필드를 쓰지 않습니다
                    used = []
                    ok = panel.get("items") and all(it.get("icon") in ICONS and it.get("title") for it in panel["items"]) and panel.get("itemTitle") and panel.get("itemDetail")
                elif panel.get("kind") == "lines":
                    # 가운데 글줄: 고정 문구(text) 또는 필드(+기본 문구 fallback). 아이콘은 정해진 것만
                    used = [it.get("field") for it in panel.get("items", [])]
                    ok = panel.get("items") and all((it.get("text") or (it.get("field") and it.get("fallback"))) and it.get("font") and it.get("size")
                                                    and it.get("icon", "gift") in ICONS for it in panel["items"])
                else:
                    raise TemplateError(f"{name}: panels 상자 종류는 rows, text, map, cards, steps, checks, iconrows, tiles, lines예요")
                if panel.get("heading") and not panel["heading"].get("fallback"):
                    raise TemplateError(f"{name}: panels 영역 제목에는 기본 문구(fallback)가 있어야 해요")
                if not ok:
                    raise TemplateError(f"{name}: panels {panel['kind']} 상자에 필요한 값이 없어요")
                for path in filter(None, used):
                    if not _path_ok(path, fields):
                        raise TemplateError(f"{name}: 없는 필드를 써요 ({path})")
        if kind == "badges" and (fields.get(el.get("field")) or {}).get("type") != "list":
            raise TemplateError(f"{name}: badges는 list 필드여야 해요")
        if kind == "map":
            # 가상 약도: 역·출구·출구 방향·걸리는 시간·장소 칸 (모두 선택). 출구 방향은 left 또는 right
            for part in ("station", "exit", "side", "walk", "place"):
                if el.get(part) and (fields.get(el[part]) or {}).get("type") not in ("text", "choice"):
                    raise TemplateError(f"{name}: map의 {part}는 text 또는 choice 필드여야 해요")
            if not el.get("box"):
                raise TemplateError(f"{name}: map에는 box가 있어야 해요")
        if (el.get("fallback") or el.get("prefix")) and not el.get("field"):
            raise TemplateError(f"{name}: fallback·prefix는 field가 있는 글자 요소에만 쓸 수 있어요")
        # fallback: 값이 비었을 때 보여 줄 기본 안내 문구. 고정 문구처럼 자리표시를 쓰면 안 됩니다
        for text in [el.get("text"), el.get("left"), el.get("tag"), el.get("fallback"), el.get("prefix")] + el.get("parts", []):
            if not text:
                continue
            for token in _TOKEN_RE.findall(text):
                if token not in _RESERVED_TOKENS and not _path_ok(token, fields):
                    raise TemplateError(f"{name}: 알 수 없는 치환 {{{token}}}")
            if PLACEHOLDER_RE.search(_TOKEN_RE.sub("", text)):
                raise TemplateError(f"{name}: 고정 문구에 자리표시가 있어요 ({text})")


def _check_set(content_type: str, ids: list[str], templates: dict) -> None:
    """한 세트 안에서 같은 이름의 필드는 같은 형식이어야 합니다 (AI 출력 형식을 하나로 만들기 때문)."""
    seen = {}
    for tid in ids:
        for field in templates[tid]["fields"]:
            shape = json.dumps({k: field.get(k) for k in ("type", "fields")}, sort_keys=True)
            if seen.setdefault(field["key"], shape) != shape:
                raise TemplateError(f"{content_type}: {field['key']} 필드 형식이 카드마다 달라요")


def load_all(directory: Path = TEMPLATE_DIR) -> dict[str, dict]:
    templates = {}
    for path in sorted(directory.glob("*.json")):
        tpl = json.loads(path.read_text(encoding="utf-8"))
        _check_template(tpl, path.name)
        templates[tpl["id"]] = tpl
    for content_type in {t["contentType"] for t in templates.values()}:
        ids = [f"{content_type}-0{i}" for i in range(1, 6)]
        if all(i in templates for i in ids):
            _check_set(content_type, ids + ([f"{content_type}-{FREE}"] if f"{content_type}-{FREE}" in templates else []), templates)
            cover_keys = {f["key"] for f in templates[ids[0]]["fields"]}
            for tid in ids[1:]:
                missing = set(templates[tid].get("inherit", [])) - cover_keys
                if missing:
                    raise TemplateError(f"{tid}: 표지에 없는 필드를 물려받아요 ({', '.join(sorted(missing))})")
    return templates


TEMPLATES = load_all()
CHOICE_KEYS = {f["key"] for t in TEMPLATES.values() for f in t["fields"] if f["type"] == "choice"}  # 내용이 아니라 표시 방식을 고르는 필드
USER_ONLY_KEYS = {f["key"] for t in TEMPLATES.values() for f in t["fields"] if f.get("userOnly")}  # 사용자만 입력하는 필드 (AI는 쓰지 않음)


def template_set(content_type: str) -> list[str] | None:
    """card-01 ~ card-05에 쓸 템플릿 id. 다섯 장이 모두 있어야 씁니다."""
    ids = [f"{content_type}-0{i}" for i in range(1, 6)]
    return ids if all(i in TEMPLATES for i in ids) else None


def body_choices(content_type: str) -> list[str]:
    """card-02 ~ card-05에 쓸 수 있는 템플릿. 유형의 본문 템플릿 4종과 자유 구성입니다 (같은 유형이라 디자인이 통일됩니다)."""
    ids = [f"{content_type}-0{i}" for i in range(2, 6)] + [f"{content_type}-{FREE}"]
    return [i for i in ids if i in TEMPLATES]


def is_flexible(job: dict) -> bool:
    """카드마다 템플릿을 고르는 작업인지. 예전 형식 3 작업(templateSet 없음)은 그대로 둡니다."""
    return bool(job.get("templateSet")) and f"{job['contentType']}-{FREE}" in TEMPLATES


def free_id(content_type: str) -> str:
    return f"{content_type}-{FREE}"


def enabled(content_type: str) -> bool:
    return content_type in ENABLED_TYPES and template_set(content_type) is not None


def is_template_job(job: dict) -> bool:
    return job.get("format") == FORMAT


def set_of(job: dict) -> list[str]:
    return job.get("templateSet") or LEGACY_SET[job["contentType"]]


def template_for(job: dict, frame: str) -> dict:
    return TEMPLATES[set_of(job)[FRAMES.index(frame)]]


# ---------- 필드 정리와 검사 ----------
def _text(value) -> str:
    return str(value or "").replace("\r", "").strip()


def _clean_value(field: dict, value):
    kind = field["type"]
    if kind == "flag":
        return value is True
    if kind == "choice":
        return value if value in {o["value"] for o in field["options"]} else field["default"]
    if kind == "text":
        return " ".join(_text(value).split())
    if kind == "multiline":
        lines = [" ".join(line.split()) for line in _text(value).split("\n")]
        return "\n".join(line for line in lines if line)
    if kind == "list":
        items = value if isinstance(value, list) else []
        return [t for t in (" ".join(_text(i).lstrip("#").split()) for i in items) if t]
    if kind == "items":
        cleaned = []
        for item in value if isinstance(value, list) else []:
            if not isinstance(item, dict):
                continue
            entry = {sub["key"]: _clean_value(sub, item.get(sub["key"])) for sub in field["fields"]}
            if any(entry.values()):
                cleaned.append(entry)
        return cleaned
    cleaned = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict):
            label, val = " ".join(_text(item.get("label")).split()), " ".join(_text(item.get("value")).split())
            if label or val:
                cleaned.append({"label": label, "value": val})
    return cleaned


def clean_fields(tpl: dict, raw: dict | None, *, strict: bool = False) -> dict:
    """필드 값을 정해진 형식으로 정리합니다. strict이면 정의에 없는 필드를 거부합니다(사용자 수정)."""
    raw = raw if isinstance(raw, dict) else {}
    unknown = set(raw) - {f["key"] for f in tpl["fields"]}
    if strict and unknown:
        raise ValueError(f"알 수 없는 항목이에요: {', '.join(sorted(unknown))}")
    return {field["key"]: _clean_value(field, raw.get(field["key"])) for field in tpl["fields"]}


def _placeholders(text: str) -> list[str]:
    return [m.group(0) for m in PLACEHOLDER_RE.finditer(text)]


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    return []


def card_text(card: dict) -> str:
    """숫자 대조와 검색에 쓰는 카드의 모든 문구 (출처 제외)."""
    return " ".join(_strings(card.get("fields") or {}))


def _check_text(field: dict, value: str, label: str) -> list[str]:
    errors = []
    length = len(value.replace("\n", ""))
    if length > field["max"]:
        errors.append(f"{label}: {field['max']}자 이내로 줄여 주세요 (현재 {length}자)")
    if field["type"] == "multiline" and value.count("\n") >= MULTILINE_MAX_LINES:
        errors.append(f"{label}: {MULTILINE_MAX_LINES}줄 이하로 써 주세요")
    return errors


def check_fields(tpl: dict, fields: dict) -> dict:
    errors, warnings = [], []
    for field in tpl["fields"]:
        key, label, kind = field["key"], field["label"], field["type"]
        value = fields.get(key)
        active = field_active(tpl, field, fields)  # 카드에 보이지 않는 목록(다른 카테고리)은 필수·최소 인원을 따지지 않습니다
        if field.get("required") and active and not value:
            errors.append(f"{label}: 꼭 필요한 항목이에요. 확인된 내용을 입력해 주세요")
            continue
        if not value or kind in ("flag", "choice"):
            continue
        if kind in ("text", "multiline"):
            errors += _check_text(field, value, label)
        elif kind == "list":
            if len(value) > field["maxItems"]:
                errors.append(f"{label}: {field['maxItems']}개까지 넣을 수 있어요")
            for item in value:
                if len(item) > field["itemMax"]:
                    errors.append(f"{label}: '{item}'은 {field['itemMax']}자 이내로 줄여 주세요")
        elif kind == "items":
            if len(value) > field["maxItems"]:
                errors.append(f"{label}: {field['maxItems']}개까지 넣을 수 있어요")
            if active and len(value) < field.get("minItems", 0):
                errors.append(f"{label}: {field['minItems']}개 이상 필요해요 (현재 {len(value)}개). 확인된 항목이 부족하면 카드 구성을 '자유 구성'으로 바꿔 주세요")
            for n, item in enumerate(value, 1):
                for sub in field["fields"]:
                    name = f"{label} {n} {sub['label']}"
                    if sub.get("required") and not item.get(sub["key"]):
                        errors.append(f"{name}: 꼭 필요한 항목이에요. 확인된 내용을 입력하거나 이 항목을 지워 주세요")
                    elif item.get(sub["key"]):
                        errors += _check_text(sub, item[sub["key"]], name)
        elif kind == "pairs":
            if len(value) > field["maxItems"]:
                errors.append(f"{label}: {field['maxItems']}줄까지 넣을 수 있어요")
            for item in value:
                if not item["label"] or not item["value"]:
                    errors.append(f"{label}: 항목 이름과 내용을 함께 적어 주세요")
                elif len(item["label"]) > field["labelMax"]:
                    errors.append(f"{label}: 항목 이름 '{item['label']}'은 {field['labelMax']}자 이내로 줄여 주세요")
                elif len(item["value"]) > field["valueMax"]:
                    errors.append(f"{label}: '{item['label']}' 내용은 {field['valueMax']}자 이내로 줄여 주세요")
    found = [p for s in _strings(fields) for p in _placeholders(s)]
    if found:
        errors.append(f"자리표시 문구가 남아 있어요: {', '.join(dict.fromkeys(found))}. 실제 내용으로 바꾸거나 지워 주세요")
    return {"errors": errors, "warnings": warnings}


def check_card(card: dict, tpl: dict) -> dict:
    """구성안 카드 한 장의 {errors, warnings}. errors가 있으면 승인할 수 없습니다."""
    result = check_fields(tpl, card.get("fields") or {})
    errors, warnings = result["errors"], result["warnings"]
    role = card.get("role", "")
    if not role:
        errors.insert(0, "역할을 입력해 주세요")
    elif len(role) > ROLE_MAX:
        errors.insert(0, f"역할은 {ROLE_MAX}자 이내로 입력해 주세요 (현재 {len(role)}자)")
    source = card.get("source", "")
    if has_source(tpl):
        if not source:
            warnings.append("출처가 비어 있어요. 카드에 표시할 출처를 적어 주세요")
        elif "\n" in source:
            errors.append("출처에는 줄바꿈을 넣을 수 없어요")
        elif len(source) > SOURCE_MAX:
            errors.append(f"출처는 {SOURCE_MAX}자 이내로 입력해 주세요 (현재 {len(source)}자)")
        elif not source.startswith(SOURCE_PREFIX):
            errors.append(f"출처는 '{SOURCE_PREFIX}'로 시작해 주세요")
        elif _placeholders(source):
            errors.append("출처에 자리표시 문구가 남아 있어요")
    return {"errors": errors, "warnings": warnings}


def issues_of(job: dict, cards: list[dict]) -> dict:
    issues = {c["frame"]: check_card(c, template_for(job, c["frame"])) for c in cards}
    if not is_flexible(job):
        return issues
    # 유연한 구성: 비거나 겹치는 카드는 알리기만 하고 승인을 막지 않습니다 (사실 확인 문제가 아니기 때문)
    repeated = repeated_values(cards)
    # 캐릭터 소개(AI): 친구 가로형 카드가 없으면 이유와 바꾸는 방법을 알립니다
    friends_id = PEOPLE_TEMPLATE
    people = research.people_of((job.get("research") or {}).get("items")) if job["contentType"] == "character" else {}
    if (job["contentType"] == "character" and job.get("mode") == "ai" and friends_id in TEMPLATES
            and not any(c.get("template") in (friends_id, OLD_VERSIONS[friends_id]["id"]) for c in cards)):
        target = next((c for c in cards[1:] if c.get("template") == free_id(job["contentType"])), None)
        enough = [(CATEGORY_LABELS[k], v) for k, v in people.items() if len(v) >= 2]
        if target is not None:
            issues[target["frame"]]["warnings"].append(
                (f"조사에서 {enough[0][0]} 캐릭터 {len(enough[0][1])}명({', '.join(p['name'] for p in enough[0][1])})이 확인됐어요. " if enough else
                 "출처로 확인된 크루원이 2명 미만이라 캐릭터별 사진·TMI 가로형 카드 대신 자유 구성으로 만들었어요. 캐릭터를 지어내지 않았어요. ")
                + "'카드 구성'에서 '크루와 TMI'를 고르면 크루원 2~4명의 이름·관계·TMI를 직접 입력할 수 있어요")
    for card in cards[1:]:
        if card.get("template") == friends_id:
            issues[card["frame"]]["warnings"] += tmi_notes(card, job.get("mode") == "ai")
    for card in cards[1:]:
        notes = issues[card["frame"]]["warnings"]
        if card.get("convertedFrom"):
            original = TEMPLATES[card["convertedFrom"]]
            lacking = [f["label"] for f in original["fields"] if f.get("required")]
            notes.append(f"{', '.join(lacking)} 정보가 확인되지 않아 '{original['label']}' 대신 자유 구성 카드로 만들었어요. 확인된 정보만 담았어요")
        if is_empty_card(card):
            notes.append("이 카드에 담을 확인된 정보가 없어요. 내용을 직접 입력하거나 다른 카드와 겹치지 않는 확인된 정보로 바꿔 주세요")
        if repeated.get(card["frame"]):
            notes.append(f"앞 카드와 같은 내용이 반복돼요: {', '.join(repeated[card['frame']][:2])}")
    return issues


PEOPLE_TEMPLATE = "character-04"  # 친구 가로형 카드 (가족 카드는 2026-11-23에 없앰)
CATEGORY_LABELS = {"friends": "친구"}


def tmi_notes(card: dict, ai: bool) -> list[str]:
    """카드에 보이는 친구 목록의 TMI 안내: 비어 있는 캐릭터, 관계만 반복했거나 다른 캐릭터와 같은 TMI (승인은 막지 않음)."""
    tpl = TEMPLATES.get(card.get("template"))
    notes = []
    for field in (tpl or {}).get("fields", []):
        if field.get("type") != "items" or field["key"] not in CATEGORY_LABELS or not field_active(tpl, field, card["fields"]):
            continue
        items = card["fields"].get(field["key"]) or []
        empty = [i["name"] for i in items if i.get("name") and not i.get("tmi")]
        seen: set[str] = set()
        weak = []
        for item in items:
            if item.get("tmi"):
                problem = research.tmi_problem(item["name"], item.get("relation", ""), item["tmi"], seen)
                if problem:
                    weak.append(f"{item['name']}({problem})")
                seen.add(research._norm(item["tmi"]))
        if empty and ai:
            notes.append(f"출처에서 TMI를 확인하지 못한 캐릭터: {', '.join(empty)}. 확인한 내용이 있으면 직접 입력해 주세요 (없는 내용은 만들지 않았어요)")
        if weak:
            notes.append(f"TMI로 보기 어려운 내용이 있어요: {', '.join(weak)}. 관계 대신 그 캐릭터만의 성격·취미·특징을 써 주세요")
    return notes


def _missing_required(tpl: dict, fields: dict) -> list[dict]:
    """카드에 보이는 필수 필드 중 비었거나 최소 개수가 모자란 것."""
    return [f for f in tpl["fields"] if f.get("required") and field_active(tpl, f, fields)
            and len(fields.get(f["key"]) or []) < max(1, f.get("minItems", 0))]


def _fit_choice(tpl: dict, fields: dict) -> dict | None:
    """선택 필드를 다른 값으로 바꾸면 필수 항목이 채워지는 경우 그 값으로 바꾼 필드를 돌려줍니다."""
    for field in tpl["fields"]:
        if field["type"] != "choice":
            continue
        for option in field["options"]:
            candidate = {**fields, field["key"]: option["value"]}
            if option["value"] != fields.get(field["key"]) and not _missing_required(tpl, candidate):
                return candidate
    return None


def move_fields(job: dict, card: dict, template_id: str) -> dict:
    """카드 구성을 바꿀 때 값을 옮깁니다. {"fields", "missing"(새 구성의 비는 필수 항목 이름)}

    자유 구성으로 바꾸면 기존 값을 정보 줄로 옮기고, 전용 템플릿으로 바꾸면 같은 이름의 필드와
    이름이 같은 정보 줄(예: '가격')만 옮깁니다. 새 값은 만들지 않습니다.
    """
    current = TEMPLATES[card["template"]]
    target = TEMPLATES[template_id]
    if template_id.endswith(f"-{FREE}"):
        # 카드에 보이던 값만 옮깁니다 (다른 카테고리로 보관 중인 목록은 섞지 않음)
        rows = [row for field in current["fields"] if card["fields"].get(field["key"]) and field["key"] not in ("heading", "page_title")
                and field_active(current, field, card["fields"]) for row in _rows_of(field, card["fields"][field["key"]])]
        heading = card["fields"].get("heading") or card["fields"].get("page_title")  # 페이지 제목은 자유 구성의 카드 제목으로
        fields = _free_fields(target, heading or (card.get("role") or current["label"])[:16], rows,
                              card["fields"].get("lead", ""), card["fields"].get("notes", []))
        return {"fields": fields, "missing": []}
    by_label = {r["label"]: r["value"] for r in card["fields"].get("points") or []}
    raw = {}
    if card.get("convertedFrom") == template_id:
        raw.update(_items_from_rows(target, card["fields"]))
    for field in target["fields"]:
        if card["fields"].get(field["key"]):
            raw[field["key"]] = card["fields"][field["key"]]
        elif field["type"] in ("text", "multiline") and field["label"][:8] in by_label:
            raw[field["key"]] = by_label[field["label"][:8]]
    fields = clean_fields(target, raw)
    fields = fields if not _missing_required(target, fields) else (_fit_choice(target, fields) or fields)
    missing = [f["label"] + (f" {f['minItems']}개 이상" if f.get("minItems") else "") for f in _missing_required(target, fields)]
    if target.get("pickWithoutData"):
        missing = []  # 사용자가 직접 입력할 카드: 빈 칸으로 열고, 필수 항목을 채우기 전에는 승인할 수 없습니다
    return {"fields": fields, "missing": missing}


def _items_from_rows(target: dict, free_fields: dict) -> dict:
    """자유 구성으로 바뀌었던 친구 카드를 되돌릴 때: 정보 줄(이름 · 관계)과 소개 문장(TMI)을 친구 항목으로 다시 옮깁니다."""
    result = {}
    for field in target["fields"]:
        if field.get("type") != "items" or not field.get("slotPrefix") or not field_active(target, field, {}):
            continue  # 기본 카테고리(친구) 목록으로만 되돌립니다
        rows = [r for r in free_fields.get("points") or [] if r.get("label")]
        items = [{"name": r["label"], "relation": r["value"] if r["value"] != r["label"] else "", "tmi": ""} for r in rows[: field["maxItems"]]]
        if len(items) == 1 and free_fields.get("lead"):
            items[0]["tmi"] = free_fields["lead"]
        result[field["key"]] = items
    return result


def clean_card(job: dict, raw: dict, source_ids: set[str]) -> dict:
    frame = raw["frame"]
    tpl = template_for(job, frame)
    if is_flexible(job) and frame != FRAMES[0] and raw.get("template") in body_choices(job["contentType"]):
        tpl = TEMPLATES[raw["template"]]  # card-01(표지)은 고정, card-02 ~ card-05는 AI가 자료에 맞춰 고른 템플릿
    card = {
        "frame": frame, "template": tpl["id"], "role": _text(raw.get("role")),
        # 사용자만 입력하는 칸(userOnly, 예: 다음 편 캐릭터)은 AI가 쓴 값을 받지 않습니다 (조사로 알 수 없는 계획이라 지어내지 않게)
        "fields": clean_fields(tpl, {k: v for k, v in (raw.get("fields") or {}).items() if k not in USER_ONLY_KEYS}),
        "source": _text(raw.get("source")) if has_source(tpl) else "",
        "sourceIds": [i for i in raw.get("sourceIds", []) if i in source_ids],
    }
    return fit_template(job, card) if is_flexible(job) and frame != FRAMES[0] else card


def _rows_of(field: dict, value) -> list[dict]:
    """전용 템플릿 필드 값을 자유 구성의 정보 줄로 옮깁니다. 값을 새로 만들지 않고 있는 값만 옮깁니다."""
    label = field["label"][:8]
    if field["type"] in ("text", "multiline"):
        return [{"label": label, "value": " ".join(value.split())}]
    if field["type"] == "list":
        return [{"label": label, "value": " · ".join(value)}]
    if field["type"] == "pairs":
        return [{"label": p["label"][:8], "value": p["value"]} for p in value]
    if field["type"] == "items" and {f["key"] for f in field["fields"]} == {"label", "value"}:
        return [{"label": p["label"][:8], "value": p["value"]} for p in value if p.get("label") and p.get("value")]  # 프로필 줄은 그대로
    if field["type"] == "items":
        rows = []
        for item in value:
            # 짧은 값(이름·관계 등)은 한 줄로 잇고, 여러 줄 글(TMI·설명)은 같은 이름으로 따로 둡니다 (긴 글은 _free_fields가 소개 문장으로 옮김)
            short = [item.get(sub["key"], "") for sub in field["fields"] if sub["type"] == "text" and item.get(sub["key"])]
            long = [item.get(sub["key"], "") for sub in field["fields"] if sub["type"] == "multiline" and item.get(sub["key"])]
            if not short and not long:
                continue
            name = (short or long)[0][:8]
            rest = short[1:] if short else []
            if rest or not long:
                rows.append({"label": name, "value": " · ".join(rest) or name})
            rows += [{"label": name, "value": " ".join(text.split())} for text in long]
        return rows
    return []


def _free_fields(free: dict, heading: str, rows: list[dict], lead: str = "", notes: list | None = None) -> dict:
    """자유 구성 카드 값을 만듭니다. 정보 줄 칸보다 긴 글(예: 60자 TMI)은 비어 있는 소개 문장으로 옮기고, 자르거나 지어내지 않습니다."""
    points = next(f for f in free["fields"] if f["key"] == "points")
    lead_max = next((f["max"] for f in free["fields"] if f["key"] == "lead"), 0)
    rows = [r for r in rows if r["label"] and r["value"]]
    kept = []
    for row in rows:
        if len(row["value"]) > points["valueMax"] and not lead and len(row["value"]) <= lead_max:
            lead = row["value"]
        else:
            kept.append(row)
    return clean_fields(free, {"heading": heading, "lead": lead, "points": kept[:points["maxItems"]], "notes": notes or []})


def fit_template(job: dict, card: dict) -> dict:
    """본문 카드의 전용 템플릿에서 필수 칸이 비면 자유 구성 카드로 바꿉니다.

    빈 필수 칸 때문에 제작이 멈추거나, 빈 칸·자리표시가 카드에 남지 않게 합니다. 있는 값만 정보 줄로 옮기고 새 사실은 만들지 않습니다.
    """
    tpl = TEMPLATES[card["template"]]
    if tpl["id"].endswith(f"-{FREE}"):
        if not card["fields"].get("heading"):
            card["fields"]["heading"] = (card.get("role") or "한눈에 보기")[:16]
        return card
    if not _missing_required(tpl, card["fields"]):
        return card
    # 선택 필드가 있는 템플릿이면, 다른 선택지로 바꿔 필수 항목이 채워질 때 그쪽으로 바꿉니다 (자료를 섞지 않음)
    switched = _fit_choice(tpl, card["fields"])
    if switched is not None:
        return {**card, "fields": switched}
    free = TEMPLATES[free_id(job["contentType"])]
    rows = [row for field in tpl["fields"] if card["fields"].get(field["key"]) and field_active(tpl, field, card["fields"])
            for row in _rows_of(field, card["fields"][field["key"]])]
    fields = _free_fields(free, (card.get("role") or tpl["label"])[:16], rows)
    return {**card, "template": free["id"], "fields": fields, "convertedFrom": tpl["id"]}


def is_empty_card(card: dict) -> bool:
    """제목 말고는 내용이 없는 카드. 비어도 기본 안내 문구로 완성되는 카드(allowEmpty, 예: 다음 편 예고)는 빈 카드가 아닙니다."""
    if (TEMPLATES.get(card.get("template")) or {}).get("allowEmpty"):
        return False
    return not any(v for k, v in (card.get("fields") or {}).items() if k != "heading" and k not in CHOICE_KEYS and not isinstance(v, bool))


def _values_of(fields: dict) -> list[str]:
    """카드가 전하는 값들. 제목과 정보 줄의 항목 이름(가격, 판매처 등)은 빼고 값만 봅니다."""
    values = []
    for key, value in fields.items():
        if key == "heading" or key in CHOICE_KEYS or isinstance(value, bool):
            continue
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, dict):
                    values += [entry["value"]] if set(entry) == {"label", "value"} else [v for v in entry.values() if v]
                elif entry:
                    values.append(entry)
        elif value:
            values.append(value)
    return [v for v in values if len(re.sub(r"\s+", "", v)) >= 2]


def repeated_values(cards: list[dict]) -> dict[str, list[str]]:
    """본문 카드가 앞 카드의 정보를 되풀이하는지. 카드 값의 절반이 넘게 앞 카드에 이미 나온 값이면 표시합니다. {frame: [반복된 값]}

    상품명처럼 여러 카드에 자연스럽게 나오는 값 하나로는 표시하지 않고, 새 정보 없이 같은 정보만 다시 담은 카드를 찾습니다.
    """
    seen: set[str] = set()
    result: dict[str, list[str]] = {}
    for card in cards[1:]:
        values = _values_of(card.get("fields") or {})
        keys = [re.sub(r"\s+", "", v) for v in values]
        repeated = [v for v, k in zip(values, keys) if k in seen]
        if values and len(repeated) * 2 > len(values):
            result[card["frame"]] = repeated
        seen.update(keys)
    return result


# ---------- 이미지 자리 ----------
def slots_of(job: dict, frame: str) -> list[dict]:
    return template_for(job, frame)["images"]


def identify_slots(tpl: dict) -> list[dict]:
    """사진 속 캐릭터 이름을 확인해 항목(friends)과 잇는 이미지 자리.

    항목과 사진은 자리 번호로 잇습니다: 항목의 slotPrefix + 번호(friend_image_1 …)가 그 번호째 항목의 사진입니다.
    """
    return [image for image in tpl["images"] if image.get("identify")]


def _get_path(fields: dict, path: str):
    value = fields
    for part in path.split("."):
        if isinstance(value, list) and part.isdigit():
            value = value[int(part)] if int(part) < len(value) else None
        elif isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


def active_slots(job: dict, frame: str) -> list[dict]:
    """카드에 실제로 그려지는 이미지 자리. 친구가 2명이면 친구 3·4 이미지 자리는 빼서 추천이나 기본 배치에 쓰지 않습니다."""
    card = next((c for c in (job.get("outline") or {}).get("cards", []) if c.get("frame") == frame), None)
    tpl = template_for(job, frame)
    if card is None:
        return tpl["images"]
    return [s for s in tpl["images"] if condition_met(tpl, card.get("fields") or {}, s.get("if"))]


def remap_item_slots(tpl: dict, slots: dict, orders: dict) -> dict:
    """항목을 지우거나 순서를 바꿨을 때 항목별 이미지(친구 1 이미지 …)가 그 항목을 따라가게 합니다.

    orders: {필드 이름: [저장 전 항목 번호(0부터) 또는 -1(새 항목)]}
    """
    result = dict(slots)
    for field in tpl["fields"]:
        prefix, order = field.get("slotPrefix"), orders.get(field["key"])
        if not prefix or order is None:
            continue
        old = {i: slots.get(f"{prefix}{i + 1}") for i in range(field["maxItems"])}
        for j in range(field["maxItems"]):
            source = order[j] if j < len(order) else -1
            result[f"{prefix}{j + 1}"] = old.get(source) if source >= 0 else None
    return result


def default_slot_images(job: dict, permitted: list[dict]) -> dict:
    """이미지를 앞 카드부터 이미지 자리마다 한 장씩 넣습니다. 같은 이미지를 반복하지 않습니다."""
    images = {frame: {slot["key"]: None for slot in slots_of(job, frame)} for frame in FRAMES}
    queue = list(permitted)
    for frame in FRAMES:
        for slot in active_slots(job, frame):
            if queue and not slot.get("userOnly"):  # 사용자만 넣는 자리(예: 다음 캐릭터 이미지)는 채우지 않습니다
                images[frame][slot["key"]] = queue.pop(0)
    return images


def keep_user_fields(old: dict | None, new: dict) -> dict:
    """AI나 데모가 카드를 다시 써도 사용자만 입력하는 칸(userOnly, 예: 다음 캐릭터 이름·힌트·회차)은 그대로 둡니다."""
    if not old or old.get("template") != new.get("template") or new.get("template") not in TEMPLATES:
        return new
    keys = [f["key"] for f in TEMPLATES[new["template"]]["fields"] if f.get("userOnly")]
    if not keys:
        return new
    kept = {k: (old.get("fields") or {}).get(k, (new.get("fields") or {}).get(k)) for k in keys}
    return {**new, "fields": {**(new.get("fields") or {}), **kept}}


def next_teaser(tpl: dict) -> dict | None:
    """다음 캐릭터 예고 카드의 칸 이름과 기본 문구. {"name", "hint", "reveal", "hintDefault", "revealDefault"}"""
    spec = tpl.get("nextTeaser")
    if not spec:
        return None
    fields = {f["key"]: f for f in tpl["fields"]}
    return {**spec, "hintDefault": fields[spec["hint"]]["placeholder"], "revealDefault": fields[spec["reveal"]]["placeholder"]}


def upgrade_card(card: dict) -> str | None:
    """예전 판으로 열어야 하는 카드면 그 템플릿 id를 돌려줍니다 (예: 공통 TMI가 있는 친구와 TMI 카드)."""
    old = OLD_VERSIONS.get(card.get("template"))
    if old and old["old_key"] in (card.get("fields") or {}) and old["id"] in TEMPLATES:
        return old["id"]
    return None


def build_spec(job: dict, card: dict, images: dict | None) -> dict:
    """렌더러에 넘길 카드 명세. 디자인은 템플릿이 정하고, 바뀌는 것은 문구와 이미지뿐입니다."""
    index = FRAMES.index(card["frame"])
    tpl = template_for(job, card["frame"])
    legacy = tpl.get("legacy", False)
    cover = next((c for c in (job.get("outline") or {}).get("cards", []) if c["frame"] == FRAMES[0]), None)
    inherited = {key: ((cover or {}).get("fields") or {}).get(key, "") for key in tpl.get("inherit", [])}
    return {
        "version": FORMAT, "frame": card["frame"], "template": tpl["id"], "page": index + 1, "total": len(FRAMES),
        "no": f"{index:02d}" if legacy and tpl["kind"] == "body" else "",
        "fields": {**inherited, **card["fields"]}, "source": card.get("source", ""),
        "images": {slot["key"]: (images or {}).get(slot["key"]) for slot in tpl["images"]},
    }


def missing_required_images(job: dict) -> list[str]:
    missing = []
    for frame in FRAMES:
        for slot in slots_of(job, frame):
            if slot.get("required") and not ((job.get("slotImages") or {}).get(frame) or {}).get(slot["key"]):
                missing.append(f"{frame} {slot['label']}")
    return missing


# ---------- AI 출력 형식과 규칙 ----------
def _field_schema(field: dict) -> dict:
    if field["type"] == "flag":
        return {"type": "boolean"}
    if field["type"] == "choice":
        return {"type": "string", "enum": [o["value"] for o in field["options"]]}
    if field["type"] in ("text", "multiline"):
        return {"type": "string"}
    if field["type"] == "list":
        return {"type": "array", "items": {"type": "string"}}
    if field["type"] == "items":
        props = {sub["key"]: {"type": "string"} for sub in field["fields"]}
        return {"type": "array", "items": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}}
    return {"type": "array", "items": {"type": "object", "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
                                       "required": ["label", "value"], "additionalProperties": False}}


def _set_templates(content_type: str, ids: list[str] | None = None) -> list[dict]:
    return [TEMPLATES[i] for i in (ids or template_set(content_type) or LEGACY_SET[content_type])]


def ai_card_schema(content_type: str, ids: list[str] | None = None) -> dict:
    props = {}
    chosen = [TEMPLATES[f"{content_type}-01"]] + [TEMPLATES[i] for i in body_choices(content_type)] if _flexible_ids(content_type, ids) else _set_templates(content_type, ids)
    for tpl in chosen:
        for field in tpl["fields"]:
            if not field.get("userOnly"):
                props.setdefault(field["key"], _field_schema(field))
    return {
        "type": "object",
        "properties": {
            "frame": {"type": "string", "enum": FRAMES}, "role": {"type": "string"}, "template": {"type": "string"},
            "fields": {"type": "object", "properties": props, "additionalProperties": False},
            "source": {"type": "string"}, "sourceIds": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["frame", "role", "template", "fields", "source", "sourceIds"],
        "additionalProperties": False,
    }


def _describe(field: dict) -> str:
    kind = field["type"]
    if kind == "flag":
        return f"  - {field['key']} ({field['label']}): true 또는 false. 출처로 확인된 경우에만 true{'. ' + field['hint'] if field.get('hint') else ''}"
    if kind == "choice":
        options = ", ".join(f"{o['value']}({o['label']})" for o in field["options"])
        return f"  - {field['key']} ({field['label']}): {options} 중 하나. 기본값 {field['default']}{'. ' + field['hint'] if field.get('hint') else ''}"
    when = ""
    if field.get("if"):
        when = " 카드에는 " + " 그리고 ".join(_conditions(field["if"])) + "일 때만 보인다."
    if kind == "text":
        rule = f"문자열, {field['max']}자 이내, 줄바꿈 없음"
    elif kind == "multiline":
        rule = f"문자열, {field['max']}자 이내, 최대 {MULTILINE_MAX_LINES}줄"
    elif kind == "list":
        rule = f"문자열 배열, 최대 {field['maxItems']}개, 각 {field['itemMax']}자 이내"
    elif kind == "items":
        subs = ", ".join(f"{s['key']}({s['label']}, {s['max']}자{', 필수' if s.get('required') else ''}"
                         f"{', 기본값 ' + s['default'] if s.get('default') else ''})" for s in field["fields"])
        count = f"{field['minItems']}~{field['maxItems']}개" if field.get("minItems") else f"최대 {field['maxItems']}개"
        rule = f"객체 배열, {count}: {subs}"
    else:
        labels = ", ".join(field.get("defaultLabels", []))
        rule = (f"[{{label, value}}] 최대 {field['maxItems']}개, label {field['labelMax']}자·value {field['valueMax']}자 이내"
                + (f". 기본 label: {labels}" if labels else ""))
    need = "필수" if field.get("required") else "선택, 확인되지 않으면 비운다"
    default = f". 기본값: {field['default']}" if field.get("default") else ""
    hint = f". {field['hint']}" if field.get("hint") else ""
    return f"  - {field['key']} ({field['label']}): {rule}. {need}{default}{hint}{when}"


def _flexible_ids(content_type: str, ids: list[str] | None) -> bool:
    """새 형식(유형별 5장) 작업이면 카드마다 템플릿을 고릅니다. 예전 형식 3(표지 + 본문 반복)은 그대로입니다."""
    return bool(ids) and ids[0] == f"{content_type}-01" and free_id(content_type) in TEMPLATES


def ai_flexible_rules(content_type: str) -> str:
    """card-01은 표지로 고정하고, card-02 ~ card-05는 확보된 자료에 맞춰 템플릿과 주제를 고르게 합니다."""
    cover = TEMPLATES[f"{content_type}-01"]
    lines = ["[카드 형식: 고정 디자인, 유연한 구성]",
             "디자인은 템플릿이 정한다. 카드마다 template에 템플릿 id를 적고 그 템플릿의 fields만 채운다. 글자 수는 공백 포함이며 직접 세어 확인한다.",
             f"card-01 (표지, template은 {cover['id']}로 고정) fields, source는 빈 문자열:"]
    lines += [_describe(f) for f in cover["fields"]]
    lines.append("card-02 ~ card-05: 아래 템플릿 중 확인된 자료에 가장 맞는 것을 고른다. source는 30자 이내, 반드시 '출처: '로 시작 (서버가 sourceIds의 실제 출처 이름으로 다시 적으니 꾸며 쓰지 않는다).")
    for tid in body_choices(content_type):
        tpl = TEMPLATES[tid]
        required = [f["label"] for f in tpl["fields"] if f.get("required")]
        purpose = tpl.get("purpose") or f"{tpl['label']} 카드"
        need = f" 필수: {', '.join(required)}가 확인될 때만 고른다." if required and not tid.endswith(f"-{FREE}") else ""
        minimum = [f"{f['label']} {f['minItems']}개" for f in tpl["fields"] if f.get("minItems")]
        if minimum and not tid.endswith(f"-{FREE}"):
            # 조건(if)이 붙은 목록끼리는 그중 하나만 채워져도 됩니다
            joined = " 또는 ".join(minimum) if all(f.get("if") for f in tpl["fields"] if f.get("minItems")) else ", ".join(minimum)
            need += f" 확인된 {joined} 이상일 때만 고르고, 부족하면 자유 구성을 쓴다."
        lines.append(f"- {tid} ({tpl['label']}): {purpose}{need}")
        lines += ["  " + _describe(f) for f in tpl["fields"] if not f.get("userOnly")]
        if any(f.get("userOnly") for f in tpl["fields"]):
            lines.append("    (이 카드의 다음 편 정보는 사용자가 구성안에서 직접 입력한다. fields는 빈 객체로 두고 role과 template만 쓴다)")
    lines += [
        "- 확보된 자료에 따라 카드별 주제를 정한다. 예: 굿즈라면 라인업, 상품별 특징과 구성, 가격과 구매 방법, 구매 전 참고 사항.",
        "- 출시일, 판매 시작 시각, 크기, 소재 같은 선택 정보가 없다는 이유로 status를 insufficient로 하지 않는다. 그 칸은 비우거나 다른 확인된 정보로 카드를 구성한다.",
        "- 전용 템플릿의 필수 정보가 없으면 그 템플릿 대신 자유 구성(free)을 쓴다. 자유 구성은 여러 장에 써도 된다.",
        "- 같은 정보를 표현만 바꿔 여러 카드에 반복하지 않는다. 카드마다 다른 확인된 정보를 담는다.",
        "- 확인되지 않은 가격, 날짜, 판매 기간, 특징을 만들지 않는다. 채울 정보가 없는 칸은 빈 문자열이나 빈 배열로 둔다.",
        "- 대괄호 자리표시([이름] 등), MM·DD·YYYY 같은 틀 문자는 쓰지 않는다.",
        "- role: 10자 이내로 그 카드의 주제를 적는다 (예: 표지, 라인업, 가격·구매).",
    ]
    return "\n".join(lines)


def ai_field_rules(content_type: str, ids: list[str] | None = None) -> str:
    if _flexible_ids(content_type, ids):
        return ai_flexible_rules(content_type)
    lines = ["[카드 형식: 고정 템플릿]", "디자인은 정해져 있다. 각 카드의 fields만 채운다. 글자 수는 공백 포함이며 직접 세어 확인한다."]
    for frame, tpl in zip(FRAMES, _set_templates(content_type, ids)):
        source = "source는 빈 문자열" if not has_source(tpl) else "source는 30자 이내, 반드시 '출처: '로 시작 (서버가 sourceIds의 실제 출처 이름으로 다시 적음)"
        lines.append(f"{frame} ({tpl['label']}) fields, {source}:")
        lines += [_describe(f) for f in tpl["fields"] if not f.get("userOnly")] or ["  - 채울 필드 없음 (사용자가 구성안에서 입력하는 카드)"]
    lines += ["- 대괄호 자리표시([이름] 등), MM·DD·YYYY 같은 틀 문자는 쓰지 않는다. 모르는 값은 빈 문자열이나 빈 배열로 둔다.",
              "- role: 10자 이내 (예: 표지, 프로필, 마무리)."]
    return "\n".join(lines)


# ---------- 데모 ----------
def _demo_text(field: dict, variant: int) -> str:
    """예시임을 밝히는 문구. 사실 정보(이름, 날짜, 가격 등)를 만들지 않습니다."""
    if "demo" in field:
        return field["demo"]
    if field.get("default"):
        return field["default"]
    options = [f"예시 {field['label']}", "데모 문구예요", "실제 정보 아님"]
    text = options[variant % len(options)]
    return text[: field["max"]] if len(text) > field["max"] else text


def _demo_value(field: dict, variant: int):
    kind = field["type"]
    if field.get("userOnly"):
        return ""  # 사용자가 입력하는 칸: 비워 두면 카드에 기본 안내 문구가 나옵니다
    if kind == "flag":
        return False  # 데모는 신상품 같은 사실을 주장하지 않습니다
    if kind == "choice":
        return field["default"]
    if kind in ("text", "multiline"):
        return _demo_text(field, variant)
    if kind == "list":
        return ["예시", "데모"][: field["maxItems"]]
    if kind == "items":
        count = field.get("defaultItems") or min(field["maxItems"], 2 + variant % 2)
        return [{sub["key"]: _demo_text(sub, variant + n) for sub in field["fields"]} for n in range(count)]
    return [{"label": label, "value": "예시 값"} for label in field.get("defaultLabels", [])[:2]]


def demo_card(job: dict, frame: str, variant: int) -> dict:
    tpl = template_for(job, frame)
    fields = {f["key"]: _demo_value(f, variant) for f in tpl["fields"]}
    # 카드에 보이지 않는 목록(다른 카테고리)은 예시로 채우지 않습니다
    fields = {k: (v if field_active(tpl, f, fields) else ([] if isinstance(v, list) else v)) for f in tpl["fields"] for k, v in [(f["key"], fields[f["key"]])]}
    return {"frame": frame, "template": tpl["id"], "role": tpl["label"][:10], "fields": clean_fields(tpl, fields),
            "source": DEMO_SOURCE if has_source(tpl) else "", "sourceIds": []}


def public_templates() -> dict:
    """화면에 보내는 템플릿 정의 (참고 이미지 경로와 비교용 예시 제외)."""
    return {tid: {k: v for k, v in tpl.items() if k not in ("reference", "sample")} for tid, tpl in TEMPLATES.items()}
