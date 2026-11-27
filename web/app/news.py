"""귀여운 소식 (코드 id: news). 팝업·굿즈·콜라보를 하나로 합친 유형입니다 (2026-11-27 결정).

- 실제 정보가 아니라 팀이 만든 **가상 캐릭터와 가상 설정 자료**로만 만듭니다 (저작권 문제를 피하기 위해).
- 웹 조사를 하지 않습니다. AI는 설정 자료(newsSetting)에 적힌 내용만 씁니다. 자료에 없는 내용은 만들지 않습니다.
- 실제 브랜드 이름·로고는 쓰지 않습니다. AI 규칙으로 막고, 금지어 목록(news_brands.txt)에 걸리면 화면에 경고합니다.
- 모든 카드 하단에 고지 문구(DISCLAIMER)를 넣습니다. 표지·5장은 작은 띠 상자로 조금 더 눈에 띄게.
- 한 번에 소식 하나. 종류(팝업·굿즈·콜라보)는 여러 개 고를 수 있고, 3장은 대표 종류(mainKind) 하나로 그립니다.
- 가상 캐릭터와 예시 설정은 web/fixtures에 두고 팀이 git으로 공유합니다.
"""

import json
import re
from pathlib import Path

TYPE_ID = "news"
LABEL = "귀여운 소식"
DISCLAIMER = "※ 본 콘텐츠는 프로젝트를 위해 제작한 가상의 캐릭터와 가상 정보입니다."
SOURCE_LINE = "출처: 세모귀 가상 설정 자료"  # 카드 출처 칸 (30자 이내, '출처: '로 시작). 고지 문구는 따로 그립니다
DEFAULT_CHANNEL = "@semogwi"
ACCENT = "#D9CCF5"  # 귀여운 소식 포인트 색 (라벤더)
KINDS = {"popup": "팝업", "goods": "굿즈", "collab": "콜라보"}
KIND_COLORS = {"popup": "#BFE6D5", "goods": "#FDE7A6", "collab": "#C9D8F5"}  # 기존 팝업·굿즈·콜라보 템플릿의 포인트 색
EXIT_SIDES = {"left": "왼쪽", "right": "오른쪽"}

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = ROOT / "fixtures"
CHARACTER_DIR = FIXTURE_DIR / "characters"
EXAMPLE_DIR = FIXTURE_DIR / "news"
BRANDS_FILE = Path(__file__).resolve().parent / "news_brands.txt"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
IMAGE_EXTS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

# 글자 수 제한 (카드에 들어갈 길이보다 조금 넉넉하게. 카드 칸의 제한은 템플릿이 검사합니다)
TEXT_MAX = {"title": 30, "period": 30, "hours": 30, "closed": 30, "entry": 40, "seller": 30, "channel": 30, "memo": 1000}
CHARACTER_MAX = {"id": 40, "name": 12, "intro": 40}
PLACE_MAX = {"name": 30, "address": 40, "station": 20, "exit": 12, "walk": 12}
GOODS_MAX = {"name": 20, "price": 15, "type": 20}
COLLAB_MAX = {"brand": 20, "benefit": 60}
LISTS = {"perks": (4, 40), "howTo": (4, 40), "notices": (5, 40)}  # (최대 개수, 항목 글자 수)
GOODS_ITEMS, COLLAB_ITEMS, COLLAB_ITEM_MAX = 4, 4, 30


class SettingError(ValueError):
    """설정 자료 형식이 잘못된 경우. 화면에 그대로 보여 줍니다."""


def _text(value, limit: int, label: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise SettingError(f"{label}: 글자로 적어 주세요")
    text = " ".join(str(value).split()) if label != "메모" else str(value).strip()
    if len(text) > limit:
        raise SettingError(f"{label}: {limit}자 이내로 적어 주세요 (현재 {len(text)}자)")
    return text


def _obj(value, label: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise SettingError(f"{label}: 형식이 올바르지 않아요")
    return value


def _list(value, label: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise SettingError(f"{label}: 목록으로 적어 주세요")
    return value


LABELS = {"title": "소식 제목", "period": "기간", "hours": "운영 시간", "closed": "휴무", "entry": "입장 방식", "seller": "판매처",
          "channel": "채널 안내", "memo": "메모", "perks": "한정 특전", "howTo": "예약·구매 방법", "notices": "주의사항"}


def clean_setting(raw) -> dict:
    """화면 양식이나 JSON 불러오기로 받은 설정 자료를 정리합니다. 빈 값은 허용하고(저장 중인 초안), 형식과 길이만 검사합니다.
    알 수 없는 키는 버립니다 (JSON을 손으로 고쳐도 엉뚱한 값이 카드에 들어가지 않게)."""
    raw = _obj(raw, "설정 자료")
    out: dict = {k: _text(raw.get(k), limit, LABELS[k]) for k, limit in TEXT_MAX.items()}
    kinds = []
    for kind in _list(raw.get("kinds"), "종류"):
        if kind not in KINDS:
            raise SettingError(f"종류는 {', '.join(KINDS.values())} 중에서 골라 주세요")
        if kind not in kinds:
            kinds.append(kind)
    out["kinds"] = kinds
    main = raw.get("mainKind") or ""
    if main and main not in kinds:
        raise SettingError("대표 종류는 고른 종류 중 하나여야 해요")
    out["mainKind"] = main or (kinds[0] if kinds else "")
    character = _obj(raw.get("character"), "캐릭터")
    out["character"] = {k: _text(character.get(k), limit, f"캐릭터 {k}") for k, limit in CHARACTER_MAX.items()}
    if out["character"]["id"] and not ID_RE.match(out["character"]["id"]):
        raise SettingError("캐릭터 id 형식이 올바르지 않아요")
    place = _obj(raw.get("place"), "장소")
    out["place"] = {k: _text(place.get(k), limit, f"장소 {k}") for k, limit in PLACE_MAX.items()}
    side = place.get("exitSide") or ""
    if side not in ("", *EXIT_SIDES):
        raise SettingError("출구 방향은 왼쪽 또는 오른쪽으로 골라 주세요")
    out["place"]["exitSide"] = side
    goods = []
    for n, item in enumerate(_list(raw.get("goods"), "상품"), 1):
        item = {k: _text(_obj(item, f"상품 {n}").get(k), limit, f"상품 {n} {k}") for k, limit in GOODS_MAX.items()}
        if any(item.values()):
            goods.append(item)
    if len(goods) > GOODS_ITEMS:
        raise SettingError(f"상품은 {GOODS_ITEMS}개까지 적을 수 있어요")
    out["goods"] = goods
    collab = _obj(raw.get("collab"), "콜라보")
    out["collab"] = {k: _text(collab.get(k), limit, f"콜라보 {k}") for k, limit in COLLAB_MAX.items()}
    items = [_text(v, COLLAB_ITEM_MAX, "콜라보 구성") for v in _list(collab.get("items"), "콜라보 구성")]
    items = [v for v in items if v]
    if len(items) > COLLAB_ITEMS:
        raise SettingError(f"콜라보 구성은 {COLLAB_ITEMS}개까지 적을 수 있어요")
    out["collab"]["items"] = items
    for key, (count, limit) in LISTS.items():
        values = [v for v in (_text(v, limit, LABELS[key]) for v in _list(raw.get(key), LABELS[key])) if v]
        if len(values) > count:
            raise SettingError(f"{LABELS[key]}은(는) {count}개까지 적을 수 있어요")
        out[key] = values
    return out


def empty_setting() -> dict:
    return clean_setting({})


def channel_of(setting: dict) -> str:
    return (setting or {}).get("channel") or DEFAULT_CHANNEL


def missing(setting: dict | None) -> list[str]:
    """제작을 시작하려면 꼭 있어야 하는 칸. 나머지는 비어 있으면 카드에서 뺍니다 (지어내지 않음)."""
    s = setting or empty_setting()
    need = [("소식 제목", s["title"]), ("종류", s["kinds"]), ("캐릭터 이름", s["character"]["name"]), ("기간", s["period"])]
    lacking = [label for label, value in need if not value]
    main = s.get("mainKind")
    if main == "popup" and not s["place"]["name"]:
        lacking.append("장소 이름 (팝업)")
    if main == "goods" and not s["goods"]:
        lacking.append("상품 1개 이상 (굿즈)")
    if main == "collab" and not s["collab"]["brand"]:
        lacking.append("콜라보 브랜드 (콜라보)")
    return lacking


def setting_lines(setting: dict) -> list[str]:
    """AI에게 주는 사실 목록이자, 카드 문구의 숫자·날짜를 대조하는 근거입니다. 빈 칸은 넣지 않습니다."""
    s = setting
    lines = []

    def add(label: str, value) -> None:
        if value:
            lines.append(f"{label}: {value}")

    add("소식 제목", s["title"])
    add("종류", ", ".join(KINDS[k] for k in s["kinds"]))
    add("대표 종류", KINDS.get(s["mainKind"], ""))
    add("캐릭터", s["character"]["name"])
    add("캐릭터 한 줄 소개", s["character"]["intro"])
    add("기간", s["period"])
    add("운영 시간", s["hours"])
    add("휴무", s["closed"])
    place = s["place"]
    add("장소", place["name"])
    add("주소", place["address"])
    add("가까운 역", place["station"])
    add("출구", " ".join(filter(None, [place["exit"], f"(역에서 {EXIT_SIDES[place['exitSide']]})" if place["exitSide"] else ""])))
    add("역에서 걸리는 시간", place["walk"])
    add("입장 방식", s["entry"])
    for n, item in enumerate(s["goods"], 1):
        add(f"상품 {n}", " / ".join(filter(None, [item["name"], item["type"], item["price"]])))
    add("판매처", s["seller"])
    add("콜라보 브랜드(가상)", s["collab"]["brand"])
    add("콜라보 혜택", s["collab"]["benefit"])
    add("콜라보 구성", ", ".join(s["collab"]["items"]))
    for key in ("perks", "howTo", "notices"):
        for value in s[key]:
            add(LABELS[key], value)
    add("채널 안내", channel_of(s))
    add("메모", s["memo"])
    return lines


def setting_text(setting: dict) -> str:
    return "\n".join(setting_lines(setting))


# ---------- 실제 브랜드 금지어 ----------
_brand_cache: list[str] | None = None


def brand_words() -> list[str]:
    """news_brands.txt의 금지어 (한 줄에 하나, #은 주석). 팀이 파일만 고쳐 늘릴 수 있습니다."""
    global _brand_cache
    if _brand_cache is None:
        words = []
        if BRANDS_FILE.is_file():
            for line in BRANDS_FILE.read_text(encoding="utf-8").splitlines():
                word = line.split("#", 1)[0].strip()
                if word and word not in words:
                    words.append(word)
        _brand_cache = words
    return _brand_cache


def _hits(text: str, words: list[str]) -> list[str]:
    found = []
    lowered = text.lower()
    for word in words:
        w = word.lower()
        if re.fullmatch(r"[a-z0-9&.+ -]+", w):
            # 영문 금지어는 단어 경계로만 찾습니다 (예: 'CU'가 'cute' 안에서 걸리지 않게)
            if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", lowered):
                found.append(word)
        elif w in lowered:
            found.append(word)
    return found


def _texts(value, path: str):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _texts(v, f"{path}.{k}" if path else k)
    elif isinstance(value, list):
        for n, v in enumerate(value):
            yield from _texts(v, f"{path}.{n}")


def brand_warnings(value, words: list[str] | None = None) -> list[dict]:
    """설정 자료나 카드 문구에서 실제 브랜드 금지어를 찾습니다. 막지 않고 화면에 경고만 합니다 (가상 이름이 우연히 겹칠 수 있음)."""
    words = brand_words() if words is None else words
    warnings = []
    for path, text in _texts(value, ""):
        if path.endswith("id") or path == "mainKind" or path.startswith("kinds"):
            continue
        for word in _hits(text, words):
            warnings.append({"field": path, "word": word})
    return warnings


# ---------- 가상 캐릭터와 예시 설정 (web/fixtures) ----------
def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def characters() -> list[dict]:
    """팀이 등록한 가상 캐릭터 목록. fixtures/characters/<id>/character.json + 이미지."""
    found = []
    if not CHARACTER_DIR.is_dir():
        return found
    for folder in sorted(p for p in CHARACTER_DIR.iterdir() if p.is_dir() and ID_RE.match(p.name)):
        data = _read_json(folder / "character.json")
        if not data or not str(data.get("name") or "").strip():
            continue
        images = [str(i) for i in data.get("images") or [] if isinstance(i, str) and _image_path(folder.name, i)]
        found.append({"id": folder.name, "name": str(data["name"])[:CHARACTER_MAX["name"]], "intro": str(data.get("intro") or "")[:CHARACTER_MAX["intro"]],
                      "personality": str(data.get("personality") or "")[:200], "images": images})
    return found


def character(character_id: str) -> dict | None:
    return next((c for c in characters() if c["id"] == character_id), None)


def _image_path(character_id: str, name: str) -> Path | None:
    """캐릭터 폴더 안의 이미지 파일만 돌려줍니다 (경로 이동 방지)."""
    if not ID_RE.match(character_id) or "/" in name or "\\" in name or name.startswith("."):
        return None
    path = CHARACTER_DIR / character_id / name
    if path.suffix.lower() not in IMAGE_EXTS or not path.is_file():
        return None
    return path


def character_image(character_id: str, name: str) -> tuple[Path, str] | None:
    path = _image_path(character_id, name)
    return (path, IMAGE_EXTS[path.suffix.lower()]) if path else None


def examples() -> list[dict]:
    """예시 설정 자료 (fixtures/news/*.json). 데모와 테스트에도 씁니다. 형식이 틀린 파일은 건너뜁니다."""
    found = []
    if not EXAMPLE_DIR.is_dir():
        return found
    for path in sorted(EXAMPLE_DIR.glob("*.json")):
        data = _read_json(path)
        if not data:
            continue
        try:
            setting = clean_setting(data.get("setting"))
        except SettingError:
            continue
        found.append({"id": path.stem, "name": str(data.get("name") or setting["title"])[:40], "setting": setting})
    return found


# ---------- 데모 구성안 (AI 없이 설정 자료를 그대로 옮김) ----------
CARD_TITLES = ["한눈에 보기", "자세히 보기", "놓치면 안 될 포인트", "정리"]


def _fit(parts: list[str], limit: int = 80) -> str:
    """앞에서부터 글자 수 안에 들어가는 줄만 남깁니다 (문장을 자르지 않음)."""
    out = []
    for part in filter(None, parts):
        if len("\n".join(out + [part])) <= limit:
            out.append(part)
    return "\n".join(out)


def detail_lines(setting: dict) -> list[str]:
    """3장 '자세히 보기'의 내용. 대표 종류에 따라 바뀝니다."""
    s = setting
    main = s["mainKind"]
    if main == "goods":
        lines = [" ".join(filter(None, [g["name"], g["price"]])) for g in s["goods"]]
        return lines + ([f"판매처 {s['seller']}"] if s["seller"] else [])
    if main == "collab":
        c = s["collab"]
        return [f"{c['brand']} × {s['character']['name']}" if c["brand"] else "", c["benefit"], ", ".join(c["items"])]
    p = s["place"]
    return [p["name"], f"운영 {s['hours']}" if s["hours"] else "", f"입장 {s['entry']}" if s["entry"] else ""]


def demo_cards(setting: dict) -> list[dict]:
    """데모 모드: AI를 부르지 않고 설정 자료의 값을 그대로 카드에 옮깁니다. 새 사실을 만들지 않습니다."""
    s = setting
    place = s["place"]
    where = " ".join(filter(None, [place["name"], f"{place['station']} {place['exit']}".strip()]))
    cover_body = _fit([s["character"]["intro"], " · ".join(KINDS[k] for k in s["kinds"])], 80)
    bodies = [
        _fit([s["period"], where, s["hours"]]),
        _fit(detail_lines(s)),
        _fit([*s["perks"][:1], *s["howTo"][:1], *s["notices"][:1]]),
        _fit([s["period"], f"채널 {channel_of(s)}", "저장해 두고 꺼내 보세요"]),
    ]
    roles = ["표지", "한눈에 보기", "자세히 보기", "포인트", "정리"]
    titles = [s["title"][:20]] + CARD_TITLES
    cards = []
    for n, (title, body) in enumerate(zip(titles, [cover_body] + bodies)):
        cards.append({"frame": f"card-0{n + 1}", "role": roles[n], "title": title, "body": body or "설정 자료에 적힌 내용이 없어요",
                      "source": "" if n == 0 else SOURCE_LINE, "sourceIds": []})
    return cards
