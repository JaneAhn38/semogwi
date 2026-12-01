"""귀여운 소식 (코드 id: news). 팝업·굿즈·콜라보를 하나로 합친 유형입니다 (2026-11-27 결정).

- 사용자가 정보 종류(infoType)를 꼭 고릅니다: 실제 정보(real) / 가상 정보(fictional). 기본값 없음 (2026-11-27).
  - 가상 정보: 모든 카드 하단 고지 문구(DISCLAIMER), 표지·5장은 작은 띠 상자. 실제 브랜드 금지어(news_brands.txt) 경고.
  - 실제 정보: 고지 문구·브랜드 경고 없음. 공식 출처 표시 이름(officialName, 필수)을 카드 출처 칸에, 링크(officialUrl, 선택)는
    설정 자료와 JSON에만 둡니다.
- 두 경우 모두 웹 조사를 하지 않습니다. AI는 입력한 정보(newsSetting)에 적힌 내용만 씁니다.
- 한 번에 소식 하나. 종류(팝업·굿즈·콜라보)는 여러 개 고를 수 있고, 3장은 대표 종류(mainKind) 하나로 그립니다.
- 캐릭터는 주인공 1명(필수) + 친구 최대 4명. 이름·한 줄 소개·종족·성격·특징을 화면에서 직접 적고, 그림은
  '캐릭터 그림 올리기'로 올립니다 (작업 이미지로 저장되고 characters[i].assetId로 연결).
- 팀 캐릭터와 예시 설정은 web/fixtures에 두고 git으로 공유합니다. 그림이 없어도 됩니다.
- 내 캐릭터는 이 PC(web/data/characters)에만 저장하고, 다른 사람에게는 JSON(그림 포함)으로 건넵니다.
"""

import base64
import json
import os
import re
import shutil
import uuid
from pathlib import Path

TYPE_ID = "news"
LABEL = "귀여운 소식"
DISCLAIMER = "※ 본 콘텐츠는 프로젝트를 위해 제작한 가상의 캐릭터와 가상 정보입니다."
SOURCE_LINE = "출처: 세모귀 가상 설정 자료"  # 카드 출처 칸 (30자 이내, '출처: '로 시작). 고지 문구는 따로 그립니다
DEFAULT_CHANNEL = "@semogwi_613"  # 세모귀 공식 인스타그램 (5장 아이디는 템플릿의 고정 브랜드 정보)
ACCENT = "#D9CCF5"  # 귀여운 소식 포인트 색 (라벤더)
INFO_TYPES = {"real": "실제 정보", "fictional": "가상 정보"}  # 사용자가 꼭 고릅니다 (기본값 없음, 2026-11-27)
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
TEXT_MAX = {"title": 30, "period": 30, "hours": 30, "closed": 30, "entry": 40, "seller": 30, "channel": 30, "memo": 1000,
            "officialName": 26, "officialUrl": 500,  # 공식 출처 표시 이름: 카드 출처 칸('출처: ' + 이름)이 30자 안에 들어가게
            "fee": 30, "event": 60,  # 입장료·대표 이벤트(선택): 팝업 상세(3장)의 정보 상자와 SPECIAL EVENT 상자
            "what": 40,  # 무엇을(선택): 2장 '무엇을' 줄. 비우면 캐릭터·종류로 자동 작성 (what_line)
            "howToNote": 40}  # 예약·구매 방법 아래 추가 안내 (구매 제한 등, 선택)
CHARACTER_MAX = {"id": 40, "name": 12, "intro": 40, "species": 12, "personality": 40, "features": 80}
CHARACTER_LABELS = {"id": "id", "name": "이름", "intro": "한 줄 소개", "species": "종족", "personality": "성격", "features": "특징"}
CHARACTER_FIELDS = ("name", "intro", "species", "personality", "features")  # 사람이 적는 칸 (저장·내보내기 대상)
MAX_CHARACTERS = 5  # 주인공 1 + 친구 4
ASSET_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MY_PREFIX = "my-"  # 내 캐릭터 id 앞머리. 팀 캐릭터 폴더는 이 이름으로 시작하지 않습니다
MAX_IMAGE_BYTES = 10 * 1024 * 1024
EXPORT_FORMAT = "semogwi-character"
PLACE_MAX = {"name": 50, "address": 40, "station": 20, "exit": 12, "walk": 12}  # 장소: 건물명·지점명·층수까지 한 칸에 (주소는 화면에서 뺐고 예전 값은 보존)
GOODS_MAX = {"name": 20, "price": 15, "type": 20}
COLLAB_MAX = {"brand": 20, "benefit": 60}
LISTS = {"notices": (5, 40)}  # (최대 개수, 항목 글자 수). 방문 시 유의사항
# 4장 한정 특전: {증정 조건, 특전 이름} 최대 4개 / 예약·구매 방법: {제목, 세부 안내} 최대 4단계 (2026-11-30)
# 예전 형식(한 줄 글)도 받습니다: 특전은 특전 이름, 예약·구매 방법은 세부 안내로 옮깁니다 (내용을 잃지 않게)
PERK_MAX = {"condition": 24, "name": 40}
HOWTO_MAX = {"title": 12, "detail": 40}
PERK_ITEMS, HOWTO_ITEMS = 4, 4
HOWTO_MODES = {"steps": "차례대로 (화살표)", "choice": "골라서 (또는)"}  # 사전 예약 / 현장 입장처럼 대신할 수 있는 방법이면 choice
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
          "channel": "채널 안내", "memo": "메모", "perks": "한정 특전", "howTo": "예약·구매 방법", "notices": "방문 시 유의사항",
          "officialName": "공식 출처 표시 이름", "officialUrl": "공식 출처 링크", "fee": "입장료", "event": "대표 이벤트", "what": "무엇을", "howToNote": "예약·구매 추가 안내"}


def clean_setting(raw) -> dict:
    """화면 양식이나 JSON 불러오기로 받은 설정 자료를 정리합니다. 빈 값은 허용하고(저장 중인 초안), 형식과 길이만 검사합니다.
    알 수 없는 키는 버립니다 (JSON을 손으로 고쳐도 엉뚱한 값이 카드에 들어가지 않게)."""
    raw = _obj(raw, "설정 자료")
    out: dict = {k: _text(raw.get(k), limit, LABELS[k]) for k, limit in TEXT_MAX.items()}
    info = raw.get("infoType") or ""
    if info not in ("", *INFO_TYPES):
        raise SettingError("정보 종류는 실제 정보 또는 가상 정보로 골라 주세요")
    out["infoType"] = info
    if out["officialUrl"] and not re.match(r"^https?://\S+$", out["officialUrl"]):
        raise SettingError("공식 출처 링크는 http:// 또는 https://로 시작하는 주소로 적어 주세요")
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
    listed = raw.get("characters")
    if listed is None and raw.get("character") is not None:
        listed = [raw.get("character")]  # 예전 형식(캐릭터 한 명)도 받습니다
    listed = _list(listed, "캐릭터")
    if len(listed) > MAX_CHARACTERS:
        raise SettingError(f"캐릭터는 주인공 1명과 친구 {MAX_CHARACTERS - 1}명까지 적을 수 있어요")
    out["characters"] = [clean_character(c, "표지" if n == 0 else f"친구 {n}") for n, c in enumerate(listed)] or [clean_character({}, "표지")]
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
    out["perks"] = _pairs(raw.get("perks"), "perks", PERK_MAX, PERK_ITEMS, {"condition": "증정 조건", "name": "특전 이름"}, "name")
    out["howTo"] = _pairs(raw.get("howTo"), "howTo", HOWTO_MAX, HOWTO_ITEMS, {"title": "제목", "detail": "세부 안내"}, "detail")
    mode = raw.get("howToMode") or "steps"
    if mode not in HOWTO_MODES:
        raise SettingError("예약·구매 방법의 순서는 '차례대로' 또는 '골라서'로 골라 주세요")
    out["howToMode"] = mode
    return out


def _pairs(value, key: str, limits: dict, count: int, names: dict, legacy: str) -> list[dict]:
    """두 칸짜리 항목 목록 (특전: 조건·이름 / 예약·구매: 제목·안내). 예전 형식의 한 줄 글은 legacy 칸으로 옮깁니다. 빈 항목은 뺍니다."""
    label = LABELS[key]
    items = []
    for n, item in enumerate(_list(value, label), 1):
        if isinstance(item, (str, int, float)) and not isinstance(item, bool):
            item = {legacy: item}
        item = _obj(item, f"{label} {n}")
        entry = {k: _text(item.get(k), limit, f"{label} {n} {names[k]}") for k, limit in limits.items()}
        if any(entry.values()):
            items.append(entry)
    if len(items) > count:
        raise SettingError(f"{label}은(는) {count}개까지 적을 수 있어요")
    return items


OLD_NOTICES_TITLE = "주의사항 체크리스트"  # 2026-11-30 전 4장 기본 제목 (지금은 '방문 시 유의사항')


def upgrade_points_card(fields: dict) -> dict:
    """예전 4장 카드 값(특전·예약 방법이 한 줄 글 목록)을 지금 형식으로 옮깁니다. 내용은 그대로 (특전 이름 / 세부 안내 칸으로).
    기본 제목을 그대로 쓰던 카드는 새 기본 제목으로 바꿉니다 (사용자가 고친 제목은 그대로)."""
    out = dict(fields or {})
    if any(isinstance(v, str) for v in out.get("perks") or []):
        out["perks"] = [{"condition": p.get("condition", ""), "name": p.get("name", "")} for p in pair_items(out["perks"], "name")]
    if any(isinstance(v, str) for v in out.get("how_to") or []):
        out["how_to"] = [{"title": h.get("title", ""), "detail": h.get("detail", "")} for h in pair_items(out["how_to"], "detail")]
    if out.get("label_notices") == OLD_NOTICES_TITLE:
        out["label_notices"] = "방문 시 유의사항"
    return out


def pair_items(value, legacy: str) -> list[dict]:
    """저장된 특전·예약 목록을 {칸: 값} 형식으로 (예전 작업의 한 줄 글 목록도 그대로 읽음)."""
    return [{legacy: v} if isinstance(v, str) else dict(v) for v in (value or []) if v]


def clean_character(raw, role: str = "캐릭터") -> dict:
    """캐릭터 한 명. 빈 칸은 허용합니다 (친구 칸을 먼저 만들고 그림부터 올릴 수 있게)."""
    raw = _obj(raw, role)
    out = {k: _text(raw.get(k), limit, f"{role} {CHARACTER_LABELS[k]}") for k, limit in CHARACTER_MAX.items()}
    if out["id"] and not ID_RE.match(out["id"]):
        raise SettingError(f"{role}: 캐릭터 id 형식이 올바르지 않아요")
    asset = raw.get("assetId") or ""
    if asset and (not isinstance(asset, str) or not ASSET_ID_RE.match(asset)):
        raise SettingError(f"{role}: 그림 연결 값이 올바르지 않아요")
    out["assetId"] = asset
    return out


def empty_setting() -> dict:
    return clean_setting({})


def main_character(setting: dict) -> dict:
    return setting["characters"][0]


def friends(setting: dict) -> list[dict]:
    """친구 캐릭터. 2026-11-30부터 입력 화면이 표지 정보(이름·한 줄 소개·이미지) 하나뿐이라 카드·AI 자료에 쓰지 않습니다.
    예전에 적은 친구 칸은 저장 자료에 그대로 남지만(호환), 화면에서 볼 수도 고칠 수도 없으므로 결과에 넣지 않습니다."""
    return []


def visible_setting(setting: dict) -> dict:
    """입력 화면에 보이는 칸만 남긴 설정 자료 (브랜드 경고용). 표지 칸은 이름·한 줄 소개만, 친구 칸은 뺍니다."""
    s = dict(setting or {})
    main = main_character(s) if s.get("characters") else {}
    s["characters"] = [{"name": main.get("name", ""), "intro": main.get("intro", "")}]
    return s


def channel_of(setting: dict) -> str:
    return (setting or {}).get("channel") or DEFAULT_CHANNEL


def is_fictional(setting: dict | None) -> bool:
    """가상 정보인지. 실제 정보를 고른 경우만 False (정보 종류가 생기기 전의 예전 작업은 가상 정보로 만든 것)."""
    return (setting or {}).get("infoType") != "real"


def info_of(setting: dict | None) -> str:
    """카드 템플릿의 숨은 칸 info 값 (고지 문구·약도 이름을 고름)."""
    return "fictional" if is_fictional(setting) else "real"


def source_line(setting: dict | None) -> str:
    """카드 하단 출처 칸. 가상 정보는 설정 자료, 실제 정보는 공식 출처 표시 이름 (링크는 카드에 넣지 않음)."""
    if is_fictional(setting):
        return SOURCE_LINE
    name = (setting or {}).get("officialName") or ""
    return f"출처: {name}" if name else ""


def setting_warnings(setting: dict) -> list[dict]:
    """실제 브랜드 금지어 경고. 가상 정보일 때만 합니다 (실제 정보에는 실제 브랜드가 들어가는 게 맞음)."""
    return brand_warnings(visible_setting(setting)) if is_fictional(setting) else []


def missing(setting: dict | None) -> list[str]:
    """제작을 시작하려면 꼭 있어야 하는 칸. 나머지는 비어 있으면 카드에서 뺍니다 (지어내지 않음)."""
    s = setting or empty_setting()
    need = [("소식 제목", s["title"]), ("종류", s["kinds"]), ("캐릭터 또는 브랜드명", main_character(s)["name"]), ("기간", s["period"])]
    lacking = [label for label, value in need if not value]
    if not s.get("infoType"):
        lacking.insert(0, "정보 종류 (실제 정보 / 가상 정보)")
    elif s["infoType"] == "real" and not s.get("officialName"):
        lacking.append("공식 출처 표시 이름 (실제 정보)")
    main = s.get("mainKind")
    if main == "popup" and not s["place"]["name"]:
        lacking.append("장소 이름 (팝업)")
    if detail_template(s) == DETAIL_TEMPLATES["goods"] and not s["goods"]:
        lacking.append("상품 1개 이상 (굿즈)")  # 3장이 굿즈 소개인 경우 (대표 굿즈, 또는 팝업 + 굿즈)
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

    add("정보 종류", INFO_TYPES.get(s.get("infoType") or "", ""))
    if s.get("infoType") == "real":
        add("공식 출처", " ".join(filter(None, [s.get("officialName"), f"({s['officialUrl']})" if s.get("officialUrl") else ""])))
    add("소식 제목", s["title"])
    add("종류", ", ".join(KINDS[k] for k in s["kinds"]))
    add("대표 종류", KINDS.get(s["mainKind"], ""))
    # 표지 정보: 캐릭터 또는 브랜드명 · 한 줄 소개 (화면에 없는 종족·성격·특징·친구 칸은 AI 자료에 넣지 않음)
    main = main_character(s)
    add("캐릭터·브랜드", main["name"])
    add("한 줄 소개", main["intro"])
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
    add("입장료", s.get("fee", ""))
    add("대표 이벤트", s.get("event", ""))
    add("무엇을", s.get("what", ""))
    for n, item in enumerate(s["goods"], 1):
        add(f"상품 {n}", " / ".join(filter(None, [item["name"], item["type"], item["price"]])))
    add("판매처", s["seller"])
    add("콜라보 브랜드", s["collab"]["brand"])
    add("콜라보 혜택", s["collab"]["benefit"])
    add("콜라보 구성", ", ".join(s["collab"]["items"]))
    for p in pair_items(s.get("perks"), "name"):
        add(LABELS["perks"], " ".join(filter(None, [p.get("condition"), p.get("name")])))
    for h in pair_items(s.get("howTo"), "detail"):
        add(LABELS["howTo"], " - ".join(filter(None, [h.get("title"), h.get("detail")])))
    add(LABELS["howToNote"], s.get("howToNote", ""))
    for value in s["notices"]:
        add(LABELS["notices"], value)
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
        if path.lower().endswith("id") or path == "mainKind" or path.startswith("kinds"):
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


def my_dir() -> Path:
    """내 캐릭터 저장 위치 (이 PC에만. web/data는 git에 올라가지 않습니다). 테스트는 SEMOGWI_DATA_DIR로 바꿉니다."""
    return Path(os.environ.get("SEMOGWI_DATA_DIR", ROOT / "data")) / "characters"


def _is_mine(character_id: str) -> bool:
    return character_id.startswith(MY_PREFIX)


def _folder(character_id: str) -> Path | None:
    if not isinstance(character_id, str) or not ID_RE.match(character_id):
        return None
    return (my_dir() if _is_mine(character_id) else CHARACTER_DIR) / character_id


def _load_character(folder: Path, source: str) -> dict | None:
    """character.json을 읽습니다. 그림은 없어도 됩니다. 글자 수가 넘는 값은 잘라서 보여 줍니다 (팀 파일을 손으로 고친 경우)."""
    data = _read_json(folder / "character.json")
    if not data or not str(data.get("name") or "").strip():
        return None
    out = {"id": folder.name, "source": source}
    for key in CHARACTER_FIELDS:
        value = data.get(key)
        out[key] = " ".join(str(value).split())[:CHARACTER_MAX[key]] if isinstance(value, (str, int, float)) else ""
    out["images"] = [str(i) for i in data.get("images") or [] if isinstance(i, str) and _image_path(folder.name, i)]
    order = data.get("order")
    out["order"] = order if isinstance(order, int) and not isinstance(order, bool) else 999  # 팀 캐릭터 목록 순서 (없으면 뒤로)
    return out


def characters() -> list[dict]:
    """고를 수 있는 가상 캐릭터: 팀 캐릭터(fixtures, source=team) 다음에 내 캐릭터(web/data, source=mine)."""
    found = []
    for base, source in ((CHARACTER_DIR, "team"), (my_dir(), "mine")):
        if not base.is_dir():
            continue
        group = []
        for folder in base.iterdir():
            if folder.is_dir() and ID_RE.match(folder.name) and _is_mine(folder.name) == (source == "mine"):
                item = _load_character(folder, source)
                if item:
                    group.append(item)
        found += sorted(group, key=lambda c: (c["order"], c["id"]))
    return found


def character(character_id: str) -> dict | None:
    folder = _folder(character_id)
    if folder is None or not folder.is_dir():
        return None
    return _load_character(folder, "mine" if _is_mine(character_id) else "team")


def _image_path(character_id: str, name: str) -> Path | None:
    """캐릭터 폴더 안의 이미지 파일만 돌려줍니다 (경로 이동 방지)."""
    folder = _folder(character_id)
    if folder is None or not isinstance(name, str) or "/" in name or "\\" in name or name.startswith("."):
        return None
    path = folder / name
    if path.suffix.lower() not in IMAGE_EXTS or not path.is_file():
        return None
    return path


def _image_ext(data: bytes) -> str | None:
    """올린 파일이 실제 PNG·JPG·WebP인지 앞부분으로 확인합니다."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def save_my_character(fields: dict, image: bytes | None = None, character_id: str = "") -> dict:
    """내 캐릭터로 저장합니다. 이미 저장한 내 캐릭터(id가 my-…)면 덮어쓰고, 팀 캐릭터나 새 캐릭터면 새로 만듭니다.
    그림을 주지 않으면 원래 저장된 그림을 그대로 둡니다."""
    clean = clean_character(fields, "캐릭터")
    if not clean["name"]:
        raise SettingError("캐릭터 이름을 적은 뒤에 저장해 주세요")
    if image is not None and (len(image) > MAX_IMAGE_BYTES or _image_ext(image) is None):
        raise SettingError("그림은 10MB 이하의 PNG, JPG, WebP만 저장할 수 있어요")
    mine = character_id if character_id and _is_mine(character_id) and character(character_id) else ""
    cid = mine or f"{MY_PREFIX}{uuid.uuid4().hex[:12]}"
    folder = my_dir() / cid
    folder.mkdir(parents=True, exist_ok=True)
    old = (character(cid) or {}).get("images", []) if mine else []
    images = old
    if image is not None:
        for name in old:
            (folder / name).unlink(missing_ok=True)
        name = f"image{_image_ext(image)}"
        (folder / name).write_bytes(image)
        images = [name]
    data = {k: clean[k] for k in CHARACTER_FIELDS} | {"images": images}
    (folder / "character.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return character(cid)


def delete_my_character(character_id: str) -> None:
    if not _is_mine(character_id or "") or character(character_id) is None:
        raise SettingError("지울 수 있는 내 캐릭터가 아니에요 (팀 캐릭터는 지우지 않아요)")
    shutil.rmtree(my_dir() / character_id)


def export_character(character_id: str) -> dict | None:
    """다른 사람에게 건넬 JSON. 그림은 base64로 함께 넣습니다 (그림이 없으면 image는 null)."""
    found = character(character_id)
    if found is None:
        return None
    image = None
    if found["images"]:
        path = _image_path(character_id, found["images"][0])
        image = {"mime": IMAGE_EXTS[path.suffix.lower()], "data": base64.b64encode(path.read_bytes()).decode("ascii")}
    return {"format": EXPORT_FORMAT, "version": 1, "character": {k: found[k] for k in CHARACTER_FIELDS}, "image": image}


def import_character(data) -> dict:
    """내보낸 캐릭터 JSON을 내 캐릭터로 저장합니다 (항상 새 캐릭터로)."""
    data = _obj(data, "캐릭터 JSON")
    if data.get("format") != EXPORT_FORMAT:
        raise SettingError("세모귀 캐릭터 JSON이 아니에요. '내보내기'로 받은 파일인지 확인해 주세요")
    image = None
    raw = data.get("image")
    if raw:
        try:
            image = base64.b64decode(_obj(raw, "그림").get("data") or "", validate=True)
        except (ValueError, TypeError):
            raise SettingError("캐릭터 JSON의 그림을 읽지 못했어요")
    return save_my_character(_obj(data.get("character"), "캐릭터"), image)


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


# ---------- 고정 템플릿 (web/templates/news-*.json) ----------
# 카드의 사실 칸(날짜·장소·상품·가격 등)은 데모와 실제 AI 모두 서버가 설정 자료에서 그대로 옮깁니다 (AI가 바꾸지 않음).
# AI는 짧은 문구 칸(템플릿 필드의 copy: true, 예: 표지 한 줄·마무리 한 줄)만 씁니다.
DETAIL_TEMPLATES = {"popup": "news-03", "goods": "news-03-goods", "collab": "news-03-collab"}  # 3장: 대표 종류에 따라
# AI가 쓰는 짧은 문구 칸: (카드, 이름, 글자 수). 5장 마무리는 2026-11-30부터 고정 홍보 문구(promo, 사용자 수정 가능)라 AI가 쓰지 않습니다
COPY_KEYS = {"hook": ("card-01", "제목 위 한 줄", 28)}


def detail_template(setting: dict) -> str:
    """3장 템플릿. 팝업 + 굿즈는 대표 종류가 팝업이어도 굿즈 소개(news-03-goods)를 씁니다 (방문 정보는 2장에 모두 있음, 2026-11-30).
    팝업만 고른 소식은 지금처럼 팝업 상세(news-03), 콜라보는 콜라보 상세."""
    s = setting or {}
    main = s.get("mainKind") or "popup"
    if main == "popup" and "goods" in (s.get("kinds") or []):
        return DETAIL_TEMPLATES["goods"]
    return DETAIL_TEMPLATES.get(main, "news-03")


def template_set(setting: dict) -> list[str]:
    return ["news-01", "news-02", detail_template(setting), "news-04", "news-05"]


def _with_wa(name: str) -> str:
    """'세모와' / '다이아와' / '별빛곰과'처럼 받침에 맞춰 '와/과'를 붙입니다."""
    last = name[-1:] if name else ""
    has_final = "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0
    return f"{name}{'과' if has_final else '와'}"


def _norm(text: str) -> str:
    return re.sub(r"[\s·.,!~\-]", "", text or "")


def event_for_points(setting: dict, perks: list[dict]) -> str:
    """4장 한정 특전의 '특별 이벤트' 카드. 3장(팝업 상세)에 이미 나오거나 같은 특전이 있으면 빈 값 (같은 이벤트를 두 번 쓰지 않음)."""
    event = (setting or {}).get("event") or ""
    if not event or detail_template(setting) == "news-03":
        return ""
    same = {_norm(p.get("name", "")) for p in perks} | {_norm(" ".join(filter(None, [p.get("condition"), p.get("name")]))) for p in perks}
    return "" if _norm(event) in same else event


def what_line(setting: dict) -> str:
    s = setting
    name = main_character(s)["name"]
    kinds = "·".join(KINDS[k] for k in s["kinds"])
    who = f"{_with_wa(name)} 친구들" if friends(s) else name
    return f"{who}의 {kinds}".strip() if who else kinds


def copy_defaults(setting: dict) -> dict:
    """AI를 쓰지 않을 때(데모)의 짧은 문구. 설정 자료의 말만 씁니다."""
    main = main_character(setting)
    intro = main["intro"] if len(main["intro"]) <= 28 else ""
    return {"hook": intro or (f"{main['name']}의 새 소식" if main["name"] else "")}


EXTRA_LABELS = {"popup": "함께 열리는 팝업", "goods": "함께 나오는 굿즈", "collab": "함께하는 콜라보"}
EXTRA_LINE_MAX = 44
# 4장에 두 번째 종류 띠를 넣으면 아래 상자가 줄어듭니다. 줄인 배치에 다 들어갈 때만 넣습니다 (항목을 잘라 내지 않음)
EXTRA_FITS = {"perks": 3, "howTo": 3, "notices": 4}


def _pack(parts: list[str], limit: int = EXTRA_LINE_MAX, rows: int = 2) -> list[str]:
    """짧은 조각을 ' · '로 이어 최대 rows줄로 담습니다. 남는 조각이 있으면 마지막 줄 끝에 ' 등'을 붙입니다
    (조각을 자르지 않음. '외 N개'처럼 입력에 없는 숫자를 만들지 않음 — 숫자 검사에 걸림)."""
    lines: list[str] = []
    for part in filter(None, parts):
        if lines and len(f"{lines[-1]} · {part}") <= limit:
            lines[-1] = f"{lines[-1]} · {part}"
        elif len(lines) < rows and len(part) <= limit:
            lines.append(part)
        else:
            while lines and len(lines[-1]) + 2 > limit and " · " in lines[-1]:
                lines[-1] = lines[-1].rsplit(" · ", 1)[0]
            if lines and len(lines[-1]) + 2 <= limit:
                lines[-1] += " 등"
            break
    return lines


def extra_kind(setting: dict) -> tuple[str, list[str]]:
    """대표 종류가 아닌 두 번째 종류를 4장에 작게: (이름, 내용 1~2줄). 없거나 줄인 배치에 안 들어가면 ("", [])."""
    s = setting
    second = next((k for k in s["kinds"] if k != s["mainKind"]), "")
    if {"popup", "goods"} <= set(s["kinds"]):
        return "", []  # 팝업 + 굿즈: 방문 정보는 2장, 굿즈는 3장에 있어 4장에 다시 쓰지 않습니다 (2026-11-30)
    if not second or any(len(s.get(key) or []) > n for key, n in EXTRA_FITS.items()):
        return "", []
    if second == "goods":
        lines = _pack([" ".join(filter(None, [g["name"], g["price"]])) for g in s["goods"]])
    elif second == "popup":  # 보통 한 줄 (길면 두 줄)
        lines = _pack([s["period"], s["place"]["name"]])
    else:  # 콜라보: 브랜드 · 혜택 (혜택이 한 줄보다 길면 브랜드만)
        c = s["collab"]
        lines = _pack([c["brand"], c["benefit"] if len(c["benefit"]) <= EXTRA_LINE_MAX else ""])
    return (EXTRA_LABELS[second], lines) if lines else ("", [])


def template_fields(setting: dict, template_id: str, copy: dict | None = None) -> dict:
    s = setting
    main = main_character(s)
    place = s["place"]
    text = {**copy_defaults(s), **(copy or {})}
    common = {"period": s["period"], "place": place["name"], "hours": s["hours"]}
    if template_id == "news-01":
        return {"title": s["title"], "character_name": main["name"], "hook": text["hook"], "kinds": [KINDS[k] for k in s["kinds"]]}
    if template_id == "news-02":
        # 입장료는 3장(팝업 상세)과 같은 설정 자료(fee)를 씁니다. 비어 있으면 그 줄은 카드에서 빠집니다
        # 팝업스토어 방문 정보를 한 장에: 장소(건물·층수 포함)·운영 시간·휴무·입장료·입장 방식·무엇을 + 약도. 주소 줄은 두지 않습니다
        # 무엇을: 입력한 문구가 있으면 그대로, 없으면 지금처럼 '세모와 친구들의 팝업·굿즈' 식으로 자동 작성
        return {**common, "closed": s["closed"], "fee": s.get("fee", ""), "entry": s["entry"], "what": s.get("what") or what_line(s)[:40],
                "station": place["station"], "exit": place["exit"], "exit_side": place["exitSide"] or "right", "walk": place["walk"]}
    if template_id == "news-03":
        # 팝업 상세: 정보 상자(장소·주소·운영 기간·운영 시간·휴무·입장료) + 입장 방식 + SPECIAL EVENT. 빈 칸은 카드에서 빠집니다
        return {"place": place["name"], "address": place["address"], "period": s["period"], "hours": s["hours"], "closed": s["closed"],
                "fee": s.get("fee", ""), "entry": s["entry"], "event": s.get("event", "")}  # 예전 작업의 설정 자료에는 입장료·이벤트가 없음
    if template_id == "news-03-goods":
        return {"goods": [dict(g) for g in s["goods"]], "seller": s["seller"]}
    if template_id == "news-03-collab":
        c = s["collab"]
        return {"brand": c["brand"], "character_name": main["name"], "benefit": c["benefit"], "items": list(c["items"])}
    if template_id == "news-04":
        label, lines = extra_kind(s)
        perks = pair_items(s.get("perks"), "name")
        return {"perks": [{"condition": p.get("condition", ""), "name": p.get("name", "")} for p in perks],
                "event": event_for_points(s, perks),
                "how_to": [{"title": h.get("title", ""), "detail": h.get("detail", "")} for h in pair_items(s.get("howTo"), "detail")],
                "how_to_mode": s.get("howToMode") or "steps", "how_to_note": s.get("howToNote", ""),
                "notices": list(s["notices"]), "extra_label": label, "extra_lines": lines}
    if template_id == "news-05":
        # 마무리: 팝업 방문 정보(운영 기간·장소) + 저장·공유 안내 + 세모귀 계정 홍보. 운영 시간·친구 줄·캐릭터 그림은 두지 않습니다
        return {"period": s["period"], "place": place["name"], "channel": channel_of(s)}
    raise KeyError(template_id)


OLD_CLOSING_TITLE = "한 번에 정리"  # 2026-11-30 전 5장 기본 제목 (지금은 '우리 팝업에서 만나요!')


def upgrade_closing_card(fields: dict) -> dict:
    """예전 5장 카드: 기본 제목을 그대로 쓰던 카드만 새 기본 제목으로 (사용자가 고친 제목·내용은 그대로)."""
    out = dict(fields or {})
    if out.get("label_heading") == OLD_CLOSING_TITLE:
        out["label_heading"] = "우리 팝업에서 만나요!"
    return out


TEMPLATE_ROLES = {"news-01": "표지", "news-02": "한눈에 보기", "news-03": "자세히 보기", "news-03-goods": "자세히 보기",
                  "news-03-collab": "자세히 보기", "news-04": "포인트", "news-05": "정리"}


def template_cards(setting: dict, ids: list[str], copy: dict | None = None) -> list[dict]:
    """템플릿 작업의 구성안 5장. copy: {frame: {필드: 문구}} (AI가 쓴 짧은 문구, 없으면 기본 문구)."""
    cards = []
    for n, tid in enumerate(ids):
        frame = f"card-0{n + 1}"
        cards.append({"frame": frame, "template": tid, "role": TEMPLATE_ROLES[tid],
                      "fields": {**template_fields(setting, tid, (copy or {}).get(frame)), "info": info_of(setting)},
                      "source": "" if n == 0 else source_line(setting), "sourceIds": []})
    return cards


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
        return [f"{c['brand']} × {main_character(s)['name']}" if c["brand"] else "", c["benefit"], ", ".join(c["items"])]
    p = s["place"]
    return [p["name"], f"운영 {s['hours']}" if s["hours"] else "", f"입장 {s['entry']}" if s["entry"] else ""]


def demo_cards(setting: dict) -> list[dict]:
    """데모 모드: AI를 부르지 않고 설정 자료의 값을 그대로 카드에 옮깁니다. 새 사실을 만들지 않습니다."""
    s = setting
    place = s["place"]
    where = " ".join(filter(None, [place["name"], f"{place['station']} {place['exit']}".strip()]))
    main = main_character(s)
    crew = "·".join(c["name"] for c in friends(s))
    cover_body = _fit([main["intro"] or main["name"], " · ".join(KINDS[k] for k in s["kinds"])], 80)
    bodies = [
        _fit([s["period"], where, s["hours"]]),
        _fit(detail_lines(s)),
        _fit([*[" ".join(filter(None, [p.get("condition"), p.get("name")])) for p in pair_items(s["perks"], "name")][:1],
              *[" ".join(filter(None, [h.get("title"), h.get("detail")])) for h in pair_items(s["howTo"], "detail")][:1], *s["notices"][:1]]),
        _fit([s["period"], f"함께하는 친구 {crew}" if crew else "", f"채널 {channel_of(s)}", "저장해 두고 꺼내 보세요"]),
    ]
    roles = ["표지", "한눈에 보기", "자세히 보기", "포인트", "정리"]
    titles = [s["title"][:20]] + CARD_TITLES
    cards = []
    for n, (title, body) in enumerate(zip(titles, [cover_body] + bodies)):
        cards.append({"frame": f"card-0{n + 1}", "role": roles[n], "title": title, "body": body or "입력한 정보에 적힌 내용이 없어요",
                      "source": "" if n == 0 else source_line(s), "sourceIds": []})
    return cards
