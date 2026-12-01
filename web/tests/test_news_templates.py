"""귀여운 소식(news) 3단계: 고정 템플릿 5장 (2026-11-27). Claude와 외부 사이트에 접속하지 않습니다.

- 사실 칸(날짜·장소·상품·가격 등)은 데모와 실제 AI 모두 서버가 설정 자료에서 그대로 옮깁니다.
- 실제 AI는 짧은 문구 칸(표지 한 줄·마무리 한 줄)만 한 번의 호출로 씁니다.
- 3장은 대표 종류(팝업·굿즈·콜라보)에 따라 템플릿이 바뀝니다. 모든 카드 하단에 고지 문구가 들어갑니다.
"""

import copy
import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from app import claude_cli, news, templates
from app.claude_cli import CliRun
from app.main import app

USE_TEMPLATES = True
EXAMPLES = {e["id"]: e["setting"] for e in news.examples()}
POPUP = EXAMPLES["semogwi-winter-popup"]  # 팝업 + 굿즈, 대표 팝업, 주인공 세모 + 친구 4
COLLAB = EXAMPLES["semogwi-cocoa-collab"]
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
NEWS_IDS = ["news-01", "news-02", "news-03", "news-03-goods", "news-03-collab", "news-04", "news-05"]


class Fake:
    def __init__(self):
        self.calls = []
        self.reply = {"hook": "세모와 친구들이 겨울을 열어요", "wrap": "겨울엔 세모귀 프렌즈와 함께"}

    def __call__(self, prompt, system, schema, *, tools=(), disallowed=(), **kwargs):
        self.calls.append({"prompt": prompt, "system": system, "schema": schema, "tools": tools})
        run = CliRun(model="fake", turns=1)
        run.structured = dict(self.reply)
        return run


@pytest.fixture
def fake(monkeypatch):
    claude = Fake()
    monkeypatch.setattr(claude_cli, "run", claude)
    monkeypatch.setattr(claude_cli, "status", lambda force=False: {"available": True, "reason": "", "plan": "pro"})
    return claude


@pytest.fixture
def client(fake, monkeypatch, tmp_path):
    monkeypatch.setenv("SEMOGWI_DATA_DIR", str(tmp_path))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


def api(client, job_id, method, path, **kwargs):
    return client.request(method, f"/api/jobs/{job_id}{path}", **kwargs)


def wait(client, job_id, *states):
    for _ in range(600):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in states and not job["aiTask"]:
            return job
        time.sleep(0.01)
    raise AssertionError(f"{states}: {job['state']} {job.get('error')}")


def run(client, setting, mode="demo", image=False):
    job_id = client.post("/api/jobs/draft").json()["id"]
    assert api(client, job_id, "PUT", "/news/setting", json={"setting": setting}).status_code == 200
    if image:
        assert api(client, job_id, "POST", "/news/characters/0/image", files={"image": ("semo.png", PNG, "image/png")}).status_code == 200
    r = api(client, job_id, "POST", "/start", json={"topic": "", "contentType": "news", "url": "", "mode": mode})
    assert r.status_code == 200, r.text
    return wait(client, job_id, "waiting_outline")


def fields(job, frame):
    return next(c for c in job["outline"]["cards"] if c["frame"] == frame)["fields"]


# ---------- 템플릿 파일 ----------
REAL = {**POPUP, "infoType": "real", "officialName": "세모귀 공식 인스타그램", "officialUrl": "https://example.com/semogwi"}


def test_news_templates_load_with_lavender_and_disclaimer():
    assert templates.enabled("news") and all(t in templates.TEMPLATES for t in NEWS_IDS)
    for tid in NEWS_IDS:
        tpl = templates.TEMPLATES[tid]
        assert tpl["palette"]["accent"] == news.ACCENT and tpl["fonts"] == {"display": "Jua", "body": "Gowun Dodum"}
        disc = [el for el in tpl["elements"] if el.get("text") == news.DISCLAIMER]
        assert disc and all(el["if"] == "info=fictional" for el in disc), tid  # 가상 정보일 때만 모든 카드 하단에 고지 문구
        assert next(f for f in tpl["fields"] if f["key"] == "info")["hidden"] is True
        # 로고·머리말 자리는 다른 유형과 같음 (태그 문구는 편집 칸 label_tag로 고칠 수 있음. 2장은 기본 문구로 고정)
        header = {"type": "header", "tag": "귀여운 소식", "tagFill": "accent"}
        assert tpl["elements"][0] == (header if tid in ("news-02", "news-05") else {**header, "tagField": "label_tag"}), tid
        assert any(el["type"] == "footer" for el in tpl["elements"])  # 하단 쪽수 자리
    for tid in ("news-01", "news-05"):  # 표지와 5장은 작은 띠 상자
        assert any(el["type"] == "rect" and el["box"]["y"] == 1166 for el in templates.TEMPLATES[tid]["elements"])
    assert any(el["type"] == "badges" for el in templates.TEMPLATES["news-01"]["elements"])
    # 2장 약도: 높이가 바뀌는 상자 묶음(panels)의 마지막 상자 (약도 그림은 map 요소와 같은 규칙)
    panels = next(el for el in templates.TEMPLATES["news-02"]["elements"] if el["type"] == "panels")
    assert panels["panels"][-1]["kind"] == "map"


def test_cover_image_can_grow_out_of_its_box_but_not_over_text():
    """표지 주인공 그림: 확대해도 이미지 자리(440×440)·원형 배경에 잘리지 않고, 안전 영역(clipBox) 밖의 글자는 덮지 않습니다."""
    tpl = templates.TEMPLATES["news-01"]
    image = next(el for el in tpl["elements"] if el["type"] == "image")
    clip, box = image["clipBox"], image["box"]
    assert clip["x"] <= box["x"] and clip["y"] <= box["y"] and box["x"] + box["w"] <= clip["x"] + clip["w"] and box["y"] + box["h"] <= clip["y"] + clip["h"]
    circle = next(el for el in tpl["elements"] if el["type"] == "circle")
    assert clip["y"] <= circle["cy"] - circle["r"] and circle["cy"] + circle["r"] <= clip["y"] + clip["h"]  # 원 전체가 안전 영역 안
    badges = next(el for el in tpl["elements"] if el["type"] == "badges")
    assert badges["y"] + badges["h"] <= clip["y"]  # 종류 배지와 머리띠는 위쪽 밖
    texts = [el for el in tpl["elements"] if el["type"] == "text"]
    assert all(clip["y"] + clip["h"] <= el["box"]["y"] for el in texts)  # 한 줄 문구·제목·고지 문구는 아래쪽 밖
    # 다른 템플릿(캐릭터 소개·귀여운 소식 2~5장)은 지금처럼 이미지 자리 안에서만 그립니다
    assert [t for t, v in templates.TEMPLATES.items() if any(el.get("clipBox") for el in v["elements"])] == ["news-01"]
    bad = copy.deepcopy(tpl)
    next(el for el in bad["elements"] if el["type"] == "image")["clipBox"] = {"x": 400, "y": 400, "w": 100, "h": 100}
    with pytest.raises(templates.TemplateError, match="clipBox"):
        templates._check_template(bad, "bad.json")


def test_detail_card_follows_main_kind():
    # 팝업 + 굿즈: 대표가 팝업이어도 3장은 굿즈 소개 (방문 정보는 2장에 모두 있음)
    assert POPUP["kinds"] == ["popup", "goods"] and POPUP["mainKind"] == "popup"
    assert news.template_set(POPUP) == ["news-01", "news-02", "news-03-goods", "news-04", "news-05"]
    assert news.template_set({**POPUP, "mainKind": "goods"})[2] == "news-03-goods"
    assert news.template_set({**POPUP, "kinds": ["popup"]})[2] == "news-03"  # 팝업만: 팝업 상세는 보존돼 그대로 씀
    assert news.template_set(COLLAB)[2] == "news-03-collab"
    assert news.template_set({**COLLAB, "kinds": ["collab", "goods"], "mainKind": "collab"})[2] == "news-03-collab"  # 다른 유형은 그대로
    assert "news-03" in templates.TEMPLATES  # 템플릿 파일은 지우지 않음


def test_popup_goods_needs_goods_to_start(client):
    job_id = client.post("/api/jobs/draft").json()["id"]
    assert api(client, job_id, "PUT", "/news/setting", json={"setting": {**POPUP, "goods": []}}).status_code == 200
    r = api(client, job_id, "POST", "/start", json={"topic": "", "contentType": "news", "url": "", "mode": "demo"})
    assert r.status_code == 409 and "상품 1개 이상" in r.text  # 3장 굿즈 소개가 비지 않게
    assert news.missing({**news.clean_setting(POPUP), "kinds": ["popup"], "goods": []}) == []  # 팝업만이면 상품 없어도 됨


def test_old_popup_job_with_popup_detail_still_opens(client):
    """예전에 시작한 팝업 + 굿즈 작업(3장 = 팝업 상세)은 저장된 구성 그대로 열리고 고칠 수 있습니다."""
    job = run(client, POPUP)
    from app import jobs as job_store
    saved = job_store._read(job["id"])
    saved["templateSet"] = ["news-01", "news-02", "news-03", "news-04", "news-05"]
    card = next(c for c in saved["outline"]["cards"] if c["frame"] == "card-03")
    card.update(template="news-03", fields=templates.with_presets(templates.TEMPLATES["news-03"], templates.clean_fields(
        templates.TEMPLATES["news-03"], news.template_fields(news.clean_setting(POPUP), "news-03"))))
    job_store.save(saved)
    job = client.get(f"/api/jobs/{job['id']}").json()
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-03")
    assert card["template"] == "news-03" and card["fields"]["place"] == "솜사탕몰 3층 구름홀"
    r = api(client, job["id"], "PUT", "/outline/cards/card-03", json={"fields": {**card["fields"], "fee": "1,000원"}, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200, r.text
    r = api(client, job["id"], "POST", "/outline/cards/card-03/regenerate")
    assert r.status_code == 200 and fields(r.json(), "card-03")["fee"] == "무료"


def test_bad_map_or_badges_element_is_rejected():
    tpl = copy.deepcopy(templates.TEMPLATES["news-01"])
    next(el for el in tpl["elements"] if el["type"] == "badges")["field"] = "title"
    with pytest.raises(templates.TemplateError, match="badges"):
        templates._check_template(tpl, "bad.json")


# ---------- 데모: 설정 자료 그대로 ----------
def test_demo_popup_cards_copy_setting_values(client):
    job = run(client, POPUP)
    assert job["format"] == templates.FORMAT and job["templateSet"] == ["news-01", "news-02", "news-03-goods", "news-04", "news-05"]
    cover = fields(job, "card-01")
    assert cover["title"] == "세모귀 프렌즈 겨울 팝업" and cover["kinds"] == ["팝업", "굿즈"] and cover["character_name"] == "세모"
    glance = fields(job, "card-02")
    assert glance["period"] == "2026.12.05 ~ 12.28" and glance["station"] == "별빛역" and glance["exit"] == "2번 출구"
    assert glance["exit_side"] == "right" and glance["walk"] == "도보 3분" and glance["what"] == "세모의 팝업·굿즈"  # 친구 캐릭터는 더 쓰지 않음
    # 2장에 팝업 방문 정보 통합 (예전 3장 팝업 상세의 휴무·입장료·입장 방식. 주소 줄은 없음)
    assert glance["place"] == "솜사탕몰 3층 구름홀" and glance["closed"] == "매주 월요일" and glance["fee"] == "무료" and glance["entry"] == "사전 예약 + 현장 대기"
    assert "address" not in glance
    detail = fields(job, "card-03")  # 3장: 굿즈 소개
    assert [g["name"] for g in detail["goods"]][:2] == ["세모 인형 키링", "프렌즈 머그컵"] and detail["seller"] == POPUP["seller"]
    points = fields(job, "card-04")
    assert points["perks"] == POPUP["perks"] and points["how_to"] == POPUP["howTo"] and len(points["notices"]) == 3
    wrap = fields(job, "card-05")
    assert wrap["period"] == "2026.12.05 ~ 12.28" and wrap["place"] == "솜사탕몰 3층 구름홀" and wrap["channel"] == "@semogwi"
    assert wrap["label_heading"] == "우리 팝업에서 만나요!" and wrap["promo"] == "더 많은 귀여운 소식이 궁금하다면?"
    assert not {"hours", "friends_line", "wrap"} & set(wrap)  # 운영 시간·친구 줄·AI 마무리 문구는 5장에서 뺌
    cards = job["outline"]["cards"]
    assert cards[0]["source"] == "" and all(c["source"] == news.SOURCE_LINE for c in cards[1:])
    assert all(not v["errors"] for v in job["outline"]["issues"].values()), job["outline"]["issues"]
    assert {s["key"]: s["status"] for s in job["steps"]}["research"] == "skipped"


def test_demo_goods_and_collab_detail_cards(client):
    goods = run(client, {**POPUP, "mainKind": "goods"})
    assert goods["templateSet"][2] == "news-03-goods"
    detail = fields(goods, "card-03")
    assert [g["name"] for g in detail["goods"]] == ["세모 인형 키링", "프렌즈 머그컵", "도형 스티커 팩", "별이 담요 쿠션"]
    assert detail["goods"][0]["price"] == "15,000원" and detail["seller"] == POPUP["seller"]
    collab = run(client, COLLAB)
    detail = fields(collab, "card-03")
    assert collab["templateSet"][2] == "news-03-collab"
    assert detail["brand"] == "포근카페" and detail["character_name"] == "동그랭" and detail["items"][0] == "동그랭 코코아 6,500원"
    assert fields(collab, "card-02")["exit_side"] == "left"
    assert all(not v["errors"] for v in collab["outline"]["issues"].values())


def test_main_character_image_goes_to_cover_only(client):
    job = run(client, POPUP, image=True)
    asset = job["newsSetting"]["characters"][0]["assetId"]
    assert job["slotImages"]["card-01"]["character_image"]["assetId"] == asset
    assert job["slotImages"]["card-05"] == {} and templates.TEMPLATES["news-05"]["images"] == []  # 마지막 장에는 캐릭터 그림을 넣지 않음


def test_card_without_image_still_works(client):
    job = run(client, COLLAB)
    assert job["slotImages"]["card-01"]["character_image"] is None  # 그림을 안 올려도 만들 수 있음 (빈 자리는 흰 면)


# ---------- 4장: 두 번째 종류를 작게 ----------
def test_second_kind_strip_on_points_card(client):
    # 팝업 + 굿즈: 방문 정보는 2장, 굿즈는 3장에 있어 4장 '함께 나오는 굿즈' 띠를 두지 않습니다 (대표가 어느 쪽이든)
    for setting in (POPUP, {**POPUP, "mainKind": "goods"}):
        job = run(client, setting)
        assert fields(job, "card-04")["extra_label"] == "" and fields(job, "card-04")["extra_lines"] == []
        assert not job["outline"]["issues"]["card-04"]["errors"]
    # 다른 조합(콜라보 + 팝업 등)은 지금처럼 두 번째 종류를 작게
    goods_lines = news._pack(["세모 인형 키링 15,000원", "프렌즈 머그컵 18,000원", "도형 스티커 팩 4,000원", "별이 담요 쿠션 32,000원"])
    assert goods_lines == ["세모 인형 키링 15,000원 · 프렌즈 머그컵 18,000원", "도형 스티커 팩 4,000원 · 별이 담요 쿠션 32,000원"]
    collab = news.clean_setting({**COLLAB, "kinds": ["collab", "popup"]})
    assert news.extra_kind(collab)[0] == "함께 열리는 팝업"
    assert news.extra_kind(news.clean_setting({**COLLAB, "kinds": ["popup", "collab"], "mainKind": "popup"}))[1][0].startswith("포근카페 · ")


def test_second_kind_strip_skipped_when_one_kind_or_too_many_items():
    assert news.extra_kind(COLLAB) == ("", [])  # 종류 하나
    full = news.clean_setting({**COLLAB, "kinds": ["collab", "popup"], "notices": ["가", "나", "다", "라", "마"]})
    assert news.extra_kind(full) == ("", [])  # 줄인 배치에 주의사항 5개는 안 들어감 → 원래 배치
    many = news._pack([f"상품{'가' * 15}" for _ in range(6)])
    assert len(many) == 2 and many[-1].endswith(" 등") and all(len(line) <= news.EXTRA_LINE_MAX for line in many)


def test_short_intro_goes_on_cover_as_is(client):
    job = run(client, POPUP)
    assert fields(job, "card-01")["hook"] == "귀여운 것을 보면 가장 먼저 달려가는 안내자"


# ---------- 정보 종류: 실제 정보 / 가상 정보 ----------
def test_info_type_must_be_chosen(client):
    job_id = client.post("/api/jobs/draft").json()["id"]
    setting = {k: v for k, v in POPUP.items() if k != "infoType"}
    assert api(client, job_id, "PUT", "/news/setting", json={"setting": setting}).status_code == 200
    r = api(client, job_id, "POST", "/start", json={"topic": "", "contentType": "news", "url": "", "mode": "demo"})
    assert r.status_code == 409 and "정보 종류" in r.text
    r = api(client, job_id, "PUT", "/news/setting", json={"setting": {**setting, "infoType": "maybe"}})
    assert r.status_code == 409


def test_real_info_needs_official_name(client):
    job_id = client.post("/api/jobs/draft").json()["id"]
    assert api(client, job_id, "PUT", "/news/setting", json={"setting": {**REAL, "officialName": ""}}).status_code == 200
    r = api(client, job_id, "POST", "/start", json={"topic": "", "contentType": "news", "url": "", "mode": "demo"})
    assert r.status_code == 409 and "공식 출처 표시 이름" in r.text
    r = api(client, job_id, "PUT", "/news/setting", json={"setting": {**REAL, "officialUrl": "javascript:alert(1)"}})
    assert r.status_code == 409


def test_fictional_cards_have_disclaimer_and_brand_warning(client):
    job = run(client, {**POPUP, "mainKind": "goods", "seller": "스타벅스 팝업 현장"})  # 판매처는 굿즈 3장에 나옴
    assert all(c["fields"]["info"] == "fictional" for c in job["outline"]["cards"])
    assert job["newsWarnings"]  # 가상 정보: 실제 브랜드 경고
    assert any("실제 브랜드" in w for v in job["outline"]["issues"].values() for w in v["warnings"])


def test_real_cards_show_official_source_without_disclaimer(client):
    job = run(client, {**REAL, "mainKind": "goods", "seller": "스타벅스 팝업 현장"})
    cards = job["outline"]["cards"]
    assert all(c["fields"]["info"] == "real" for c in cards)
    assert cards[0]["source"] == "" and all(c["source"] == "출처: 세모귀 공식 인스타그램" for c in cards[1:])
    assert job["newsSetting"]["officialUrl"] == "https://example.com/semogwi"  # 링크는 설정에만 (카드에는 안 나옴)
    assert not job["newsWarnings"]  # 실제 정보: 브랜드 경고 끔
    assert not any("실제 브랜드" in w for v in job["outline"]["issues"].values() for w in v["warnings"])
    # 숨은 칸은 편집으로 바꿀 수 없음 (설정 자료를 따름)
    edited = {**fields(job, "card-02"), "info": "fictional"}
    r = api(client, job["id"], "PUT", "/outline/cards/card-02", json={"fields": edited, "role": "한눈에 보기", "source": cards[1]["source"]})
    assert r.status_code == 200 and fields(r.json(), "card-02")["info"] == "real"


def test_character_image_rights_follow_info_type(client):
    for setting, rights in ((POPUP, "허가됨"), (REAL, "확인 필요")):
        job_id = client.post("/api/jobs/draft").json()["id"]
        api(client, job_id, "PUT", "/news/setting", json={"setting": setting})
        job = api(client, job_id, "POST", "/news/characters/0/image", files={"image": ("c.png", PNG, "image/png")}).json()
        asset = job["assets"][-1]
        assert asset["rights"] == rights
        if setting is REAL:
            assert "세모귀 공식 인스타그램" in asset["source"]


def test_ai_rules_follow_info_type(client, fake):
    run(client, POPUP, mode="ai")
    run(client, REAL, mode="ai")
    fictional, real = fake.calls[0]["system"], fake.calls[1]["system"]
    assert "[정보 종류: 가상 정보]" in fictional and "[정보 종류: 실제 정보]" not in fictional
    assert "[정보 종류: 실제 정보]" in real and "가상 브랜드" not in real and "웹 조사는 하지 않는다" in real
    assert "공식 출처: 세모귀 공식 인스타그램 (https://example.com/semogwi)" in fake.calls[1]["prompt"]


# ---------- 실제 AI: 짧은 문구만 ----------
def test_ai_writes_only_copy_lines_in_one_call(client, fake):
    job = run(client, POPUP, mode="ai")
    assert len(fake.calls) == 1 and fake.calls[0]["tools"] == ()
    assert set(fake.calls[0]["schema"]["properties"]) == {"hook"}  # 5장 마무리는 고정 홍보 문구 (AI가 쓰지 않음)
    assert "캐릭터·브랜드: 세모" in fake.calls[0]["prompt"] and "한 줄 소개: 귀여운 것을 보면 가장 먼저 달려가는 안내자" in fake.calls[0]["prompt"]
    assert fields(job, "card-01")["hook"] == "세모와 친구들이 겨울을 열어요"
    assert fields(job, "card-05")["promo"] == "더 많은 귀여운 소식이 궁금하다면?" and "wrap" not in fields(job, "card-05")
    assert fields(job, "card-02")["period"] == "2026.12.05 ~ 12.28"  # 사실 칸은 설정 자료 그대로


def test_ai_copy_with_numbers_or_too_long_falls_back(client, fake):
    fake.reply = {"hook": "12월 31일까지 열려요", "wrap": "가" * 31}
    job = run(client, POPUP, mode="ai")
    defaults = news.copy_defaults(job["newsSetting"])
    assert fields(job, "card-01")["hook"] == defaults["hook"]


def test_regenerate_card_restores_setting_values(client):
    job = run(client, POPUP)
    job_id = job["id"]
    edited = {**fields(job, "card-02"), "period": "2026.12.06 ~ 12.28"}
    r = api(client, job_id, "PUT", "/outline/cards/card-02", json={"fields": edited, "role": "한눈에 보기", "source": news.SOURCE_LINE})
    assert r.status_code == 200, r.text
    assert fields(r.json(), "card-02")["period"] == "2026.12.06 ~ 12.28"
    r = api(client, job_id, "POST", "/outline/cards/card-02/regenerate")
    assert r.status_code == 200, r.text
    assert fields(r.json(), "card-02")["period"] == "2026.12.05 ~ 12.28"


# ---------- 고정 문구 편집 (카드 제목·이름표·안내 문구) ----------
LABEL_DEFAULTS = {
    "news-01": {"label_tag": "귀여운 소식", "label_footer": "넘겨서 알아보기 →"},
    "news-02": {"label_heading": "한눈에 보기"},  # 2장은 카드 제목만 편집 (나머지 이름표·약도 제목·머리 태그는 기본 문구로 고정)
    "news-03": {"label_heading": "자세히 보기", "label_kind": "팝업", "label_place": "장소", "label_address": "주소", "label_period": "운영 기간",
                "label_hours": "운영 시간", "label_closed": "휴무", "label_fee": "입장료", "label_entry": "입장 방식", "label_event": "SPECIAL EVENT"},
    "news-03-goods": {"label_kind": "굿즈", "label_seller": "판매처"},
    "news-03-collab": {"label_kind": "콜라보", "label_join": "×", "label_benefit": "혜택", "label_items": "구성"},
    "news-04": {"label_heading": "놓치면 안 될 포인트", "label_perks": "한정 특전", "label_how_to": "예약·구매 방법", "label_notices": "방문 시 유의사항",
                "label_event": "특별 이벤트"},
    "news-05": {"label_heading": "우리 팝업에서 만나요!", "promo": "더 많은 귀여운 소식이 궁금하다면?"},  # 5장: 카드 제목·홍보 문구만 편집
}


def test_fixed_texts_are_edit_fields_with_same_default_look():
    """템플릿에 고정돼 있던 문구는 모두 편집 칸이고, 비어 있으면 원래 문구로 그립니다 (디자인 값은 그대로)."""
    for tid in NEWS_IDS:
        tpl = templates.TEMPLATES[tid]
        presets = {f["key"]: f["preset"] for f in tpl["fields"] if "preset" in f}
        if tid not in ("news-02", "news-05"):
            assert presets["label_tag"] == "귀여운 소식", tid
        assert LABEL_DEFAULTS[tid].items() <= presets.items(), tid
        assert all(f.get("userOnly") and f["type"] == "text" for f in tpl["fields"] if "preset" in f)  # AI는 쓰지 않음
        # 남은 고정 글자는 필수 고지 문구뿐 (실제/가상 정보 규칙 그대로). 2장의 이름표·약도 제목은 panels 안의 고정 문구
        assert {el["text"] for el in tpl["elements"] if el.get("text")} == {news.DISCLAIMER}, tid
        for el in tpl["elements"]:
            if el.get("field", "").startswith("label_"):
                assert el["fallback"] in _preset_texts(presets[el["field"]]), (tid, el)


def _page2():
    els = templates.TEMPLATES["news-02"]["elements"]
    period, rows, map_panel = next(el for el in els if el["type"] == "panels")["panels"]
    return els, period, rows, map_panel


def test_page2_keeps_only_card_title_as_editable_fixed_text():
    tpl = templates.TEMPLATES["news-02"]
    # 편집 화면에 나오는 칸: 실제 내용(날짜·장소·운영 시간·휴무·입장료·입장 방식·무엇을·약도 정보) + 카드 제목
    assert [f["key"] for f in tpl["fields"] if not f.get("hidden")] == [
        "period", "place", "hours", "closed", "fee", "entry", "what", "station", "exit", "exit_side", "walk", "label_heading"]
    els, period, rows, map_panel = _page2()
    assert els[0] == {"type": "header", "tag": "귀여운 소식", "tagFill": "accent"}  # 머리 태그: 편집 칸 없이 기본 문구
    assert period["title"] == {"fallback": "운영 기간", "font": "display", "size": 30, "color": "inkSoft"}  # '언제' → '운영 기간', 고정
    assert [(i["label"], i["field"]) for i in rows["items"]] == [
        ("장소", "place"), ("운영 시간", "hours"), ("휴무", "closed"), ("입장료", "fee"), ("입장 방식", "entry"), ("무엇을", "what")]
    assert not any(i.get("labelField") for i in rows["items"])  # 이름표는 고정 문구 (주소 줄 없음)
    assert map_panel["titles"] == [{"if": "info=fictional", "text": "가상 약도"}, {"if": "info=real", "text": "찾아가는 길"}]
    assert map_panel["if"] == "place" and map_panel["map"] == {"station": "station", "exit": "exit", "side": "exit_side", "walk": "walk", "place": "place"}


def _preset_texts(preset):
    return list(preset.values()) if isinstance(preset, dict) else [preset]


def test_bad_preset_is_rejected():
    tpl = copy.deepcopy(templates.TEMPLATES["news-03"])
    next(f for f in tpl["fields"] if f["key"] == "label_period")["preset"] = "가" * 7  # 6자 칸
    with pytest.raises(templates.TemplateError, match="preset"):
        templates._check_template(tpl, "bad.json")
    tpl = copy.deepcopy(templates.TEMPLATES["news-03"])
    next(el for el in tpl["elements"] if el["type"] == "panels")["panels"][0]["items"][0]["labelField"] = "nope"
    with pytest.raises(templates.TemplateError, match="없는 필드"):
        templates._check_template(tpl, "bad.json")


def test_cards_start_with_default_labels(client):
    job = run(client, POPUP)
    for card in job["outline"]["cards"]:
        assert LABEL_DEFAULTS[card["template"]].items() <= card["fields"].items(), card["frame"]
    assert not {"label_map", "label_when", "label_tag"} & set(fields(job, "card-02"))  # 2장은 고정 문구 칸 없음
    real = run(client, REAL)
    assert all(not v["errors"] for v in real["outline"]["issues"].values())
    ai = run(client, POPUP, mode="ai")  # 실제 AI도 짧은 문구만 쓰고, 고정 문구 칸은 기본 문구로
    assert fields(ai, "card-04")["label_perks"] == "한정 특전" and fields(ai, "card-01")["label_footer"] == "넘겨서 알아보기 →"


def test_edited_labels_are_saved_kept_on_regenerate_and_sent_to_preview(client):
    job = run(client, POPUP)
    job_id = job["id"]
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-04")
    edited = {**card["fields"], "label_heading": "꼭 챙길 포인트", "label_tag": "세모귀 소식", "label_perks": "오늘만 특전"}
    r = api(client, job_id, "PUT", "/outline/cards/card-04", json={"fields": edited, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200, r.text
    saved = fields(r.json(), "card-04")
    assert saved["label_heading"] == "꼭 챙길 포인트" and saved["label_tag"] == "세모귀 소식" and saved["label_perks"] == "오늘만 특전"
    # '되돌리기'는 사실 칸만 설정 자료로 되돌리고, 고친 제목·이름표는 그대로 둡니다
    r = api(client, job_id, "POST", "/outline/cards/card-04/regenerate")
    assert r.status_code == 200, r.text
    assert fields(r.json(), "card-04")["label_heading"] == "꼭 챙길 포인트"
    # 다시 불러와도 저장돼 있고, 미리보기·PNG에 쓰는 카드 명세에 그대로 들어갑니다
    job = client.get(f"/api/jobs/{job_id}").json()
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-04")
    spec = templates.build_spec(job, card, {})
    assert spec["fields"]["label_heading"] == "꼭 챙길 포인트" and spec["fields"]["label_tag"] == "세모귀 소식"
    assert spec["fields"]["info"] == "fictional"  # 정보 종류(고지 문구)는 설정 자료를 따름


def test_page2_card_title_and_fee_edit_and_old_label_keys_are_ignored(client):
    job = run(client, POPUP)
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-02")
    assert card["fields"]["fee"] == "무료"  # 3장과 같은 설정 자료(fee), 따로 입력하지 않음
    # 예전 화면이 없앤 이름표 칸을 함께 보내도 저장되고, 그 칸은 버립니다 (카드는 기본 문구)
    edited = {**card["fields"], "label_heading": "이번 팝업 한눈에", "fee": "1인 5,000원", "label_when": "언제 열려요", "label_map": "오시는 길"}
    r = api(client, job["id"], "PUT", "/outline/cards/card-02", json={"fields": edited, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200, r.text
    saved = fields(r.json(), "card-02")
    assert saved["label_heading"] == "이번 팝업 한눈에" and saved["fee"] == "1인 5,000원"
    assert "label_when" not in saved and "label_map" not in saved
    assert any("숫자" in w for w in r.json()["outline"]["issues"]["card-02"]["warnings"])  # 입력한 정보에 없는 가격은 경고 (고친 카드)
    # 템플릿에 없는 다른 칸은 그대로 거부
    r = api(client, job["id"], "PUT", "/outline/cards/card-02", json={"fields": {**saved, "nope": "x"}, "role": card["role"], "source": card["source"]})
    assert r.status_code == 409
    # 입장료가 없으면 비어 있어 그 줄은 숨겨집니다
    assert fields(run(client, {**POPUP, "fee": ""}), "card-02")["fee"] == ""


def test_page2_period_box_and_layout_area():
    els, period, rows, map_panel = _page2()
    assert period["fill"] == "accent" and period["text"]["font"] == "display"  # 라벤더 배경·글꼴 그대로
    assert period["text"]["size"] == 44 and period["text"]["minSize"] == 40 and period["text"]["maxLines"] == 1  # 48 → 44, 최소 40 그대로
    panels = next(el for el in els if el["type"] == "panels")
    disclaimer = next(el for el in els if el.get("text") == news.DISCLAIMER)
    assert panels["y"] >= 262 and panels["bottom"] <= disclaimer["box"]["y"]  # 카드 제목 아래 ~ 고지 문구 위
    assert map_panel["mapHeight"] == 300 and map_panel["minMapHeight"] >= 260  # 약도: 기본 크기 그대로, 촘촘할 때만 조금 줄임
    place = next(f for f in templates.TEMPLATES["news-02"]["fields"] if f["key"] == "place")
    assert place["max"] == 50 and news.PLACE_MAX["name"] == 50
    for tid in ("news-03", "news-05"):  # 같은 장소 값을 받는 다른 장도 50자까지 (디자인은 그대로)
        assert next(f for f in templates.TEMPLATES[tid]["fields"] if f["key"] == "place")["max"] == 50


def test_page2_merges_visit_info_and_address_is_kept_internally(client):
    long_place = "솜사탕몰 본관 3층 구름홀 (가상시 구름구 별빛로 12)"
    setting = {**POPUP, "place": {**POPUP["place"], "name": long_place}}
    assert len(long_place) <= 50 and news.clean_setting(setting)["place"]["name"] == long_place
    with pytest.raises(news.SettingError):
        news.clean_setting({**POPUP, "place": {**POPUP["place"], "name": "가" * 51}})
    job = run(client, setting)
    glance = fields(job, "card-02")
    assert glance["place"] == long_place and fields(job, "card-05")["place"] == long_place
    assert all(not v["errors"] for v in job["outline"]["issues"].values()), job["outline"]["issues"]
    assert job["newsSetting"]["place"]["address"] == POPUP["place"]["address"]  # 주소는 화면에서 뺐어도 설정 자료에 그대로
    # 휴무·입장료·입장 방식이 없으면 비어 있어 그 줄은 숨겨집니다 (따로 입력하는 칸 없음)
    bare = fields(run(client, {**POPUP, "closed": "", "fee": "", "entry": ""}), "card-02")
    assert bare["closed"] == "" and bare["fee"] == "" and bare["entry"] == ""
    # 실제 내용은 편집 가능
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-02")
    edited = {**card["fields"], "closed": "연중무휴", "entry": "현장 대기만"}
    r = api(client, job["id"], "PUT", "/outline/cards/card-02", json={"fields": edited, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200 and fields(r.json(), "card-02")["closed"] == "연중무휴"


def test_label_length_limits_and_brand_check_still_apply(client):
    job = run(client, POPUP)
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-02")
    too_long = {**card["fields"], "label_heading": "가" * 15}  # 14자 칸
    r = api(client, job["id"], "PUT", "/outline/cards/card-02", json={"fields": too_long, "role": card["role"], "source": card["source"]})
    assert r.status_code == 409 and "카드 제목" in r.json()["detail"]
    branded = {**card["fields"], "label_heading": "스타벅스 소식"}  # 가상 정보: 실제 브랜드 경고는 고정 문구 칸에도
    r = api(client, job["id"], "PUT", "/outline/cards/card-02", json={"fields": branded, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200
    assert any("실제 브랜드" in w for w in r.json()["outline"]["issues"]["card-02"]["warnings"])


# ---------- 3장 팝업 상세: 정보 상자 6줄 + 입장 방식 + SPECIAL EVENT ----------
def test_popup_detail_layout_is_adaptive_panels():
    tpl = templates.TEMPLATES["news-03"]
    panels = next(el for el in tpl["elements"] if el["type"] == "panels")
    rows, entry, event = panels["panels"]
    assert [i["field"] for i in rows["items"]] == ["place", "address", "period", "hours", "closed", "fee"]
    assert [i["label"] for i in rows["items"]] == ["장소", "주소", "운영 기간", "운영 시간", "휴무", "입장료"]
    assert all(i["labelField"] for i in rows["items"])  # 항목 이름도 편집 칸
    assert entry["fill"] == "ink" and entry["text"]["color"] == "paper" and entry["if"] == "entry"  # 검은 상자, 밝은 글씨
    assert event["if"] == "event" and event["title"]["fallback"] == "SPECIAL EVENT" and event["fill"].upper() == "#FFE7EE"  # 연한 핑크, 비우면 숨김
    assert panels["bottom"] <= next(el for el in tpl["elements"] if el.get("text") == news.DISCLAIMER)["box"]["y"]  # 고지 문구 위에서 끝남
    # 상단(로고·태그·팝업 배지·카드 제목)과 고지·하단은 그대로
    types = [el["type"] for el in tpl["elements"]]
    assert types == ["header", "text", "pill", "panels", "text", "footer"]
    # panels는 귀여운 소식 2장(방문 정보)·팝업 상세·4장(포인트)만 씀
    assert sorted(t for t, v in templates.TEMPLATES.items() if any(el["type"] == "panels" for el in v["elements"])) == ["news-02", "news-03", "news-04", "news-05"]


def test_popup_detail_takes_period_fee_and_event_from_setting(client):
    job = run(client, {**POPUP, "kinds": ["popup"]})  # 팝업 상세는 팝업만 고른 소식에서 씀
    detail = fields(job, "card-03")
    assert detail["period"] == POPUP["period"] and detail["fee"] == "무료" and detail["event"] == POPUP["event"]
    assert detail["label_event"] == "SPECIAL EVENT" and detail["label_fee"] == "입장료" and detail["label_period"] == "운영 기간"
    assert not job["outline"]["issues"]["card-03"]["errors"]
    # 선택 항목을 비우면 카드 값도 비어 상자·줄이 숨겨집니다
    bare = run(client, {**POPUP, "kinds": ["popup"], "fee": "", "event": ""})
    assert fields(bare, "card-03")["fee"] == "" and fields(bare, "card-03")["event"] == ""
    # 제목과 내용 모두 편집 가능, 글자 수 제한 유지
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-03")
    edited = {**card["fields"], "label_event": "오늘의 이벤트", "event": "포토존 인증 시 스티커 증정"}
    r = api(client, job["id"], "PUT", "/outline/cards/card-03", json={"fields": edited, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200, r.text
    assert fields(r.json(), "card-03")["label_event"] == "오늘의 이벤트"
    too_long = {**card["fields"], "event": "가" * 61}
    r = api(client, job["id"], "PUT", "/outline/cards/card-03", json={"fields": too_long, "role": card["role"], "source": card["source"]})
    assert r.status_code == 409


def test_fee_and_event_are_optional_checked_and_given_to_ai(client, fake):
    assert news.missing({**news.clean_setting(POPUP), "fee": "", "event": ""}) == []  # 선택 입력
    with pytest.raises(news.SettingError, match="입장료"):
        news.clean_setting({**POPUP, "fee": "가" * 31})
    with pytest.raises(news.SettingError, match="대표 이벤트"):
        news.clean_setting({**POPUP, "event": "가" * 61})
    lines = news.setting_lines(news.clean_setting(POPUP))
    assert "입장료: 무료" in lines and f"대표 이벤트: {POPUP['event']}" in lines  # 숫자 검사·AI 근거에 포함
    # 입장료·이벤트가 생기기 전에 저장된 설정 자료로도 3장을 만들 수 있음
    old = {k: v for k, v in news.clean_setting(POPUP).items() if k not in ("fee", "event")}
    assert news.template_fields(old, "news-03")["fee"] == "" and news.template_fields(old, "news-03")["event"] == ""


def test_bad_panels_element_is_rejected():
    tpl = copy.deepcopy(templates.TEMPLATES["news-03"])
    next(el for el in tpl["elements"] if el["type"] == "panels")["panels"][0]["items"][0]["field"] = "nope"
    with pytest.raises(templates.TemplateError, match="없는 필드"):
        templates._check_template(tpl, "bad.json")
    tpl = copy.deepcopy(templates.TEMPLATES["news-03"])
    next(el for el in tpl["elements"] if el["type"] == "panels")["panels"][2]["kind"] = "grid"
    with pytest.raises(templates.TemplateError, match="panels"):
        templates._check_template(tpl, "bad.json")


# ---------- 최초 입력: '무엇을' (선택) ----------
def test_what_line_typed_or_auto(client):
    # 직접 입력하면 2장에 그대로, 비우면 지금처럼 자동 작성
    typed = run(client, {**POPUP, "what": "겨울 한정 굿즈와 포토존"})
    assert fields(typed, "card-02")["what"] == "겨울 한정 굿즈와 포토존"
    assert "무엇을: 겨울 한정 굿즈와 포토존" in news.setting_lines(typed["newsSetting"])  # AI 근거·숫자 검사에도 포함
    auto = run(client, POPUP)
    assert auto["newsSetting"]["what"] == "" and fields(auto, "card-02")["what"] == "세모의 팝업·굿즈"
    # 40자 제한 (선택 항목이라 비어도 시작 가능)
    with pytest.raises(news.SettingError, match="무엇을"):
        news.clean_setting({**POPUP, "what": "가" * 41})
    assert news.missing(news.clean_setting({**POPUP, "what": ""})) == []
    # 설정 자료 저장 → 다시 불러오기
    job_id = client.post("/api/jobs/draft").json()["id"]
    assert api(client, job_id, "PUT", "/news/setting", json={"setting": {**POPUP, "what": "세모의 겨울 굿즈"}}).status_code == 200
    assert client.get(f"/api/jobs/{job_id}").json()["newsSetting"]["what"] == "세모의 겨울 굿즈"
    # 예전에 저장한 설정 자료(무엇을 없음)도 그대로 2장을 만듭니다
    old = {k: v for k, v in news.clean_setting(POPUP).items() if k != "what"}
    assert news.template_fields(old, "news-02")["what"] == "세모의 팝업·굿즈"
    assert "what" in news.empty_setting() and news.TEXT_MAX["what"] == 40

# ---------- 4장 놓치면 안 될 포인트: 아이콘 카드 · 가로 단계 · 체크 목록 ----------
def _points():
    els = templates.TEMPLATES["news-04"]["elements"]
    return els, next(el for el in els if el["type"] == "panels")


def test_points_layout_uses_icons_and_visual_sections():
    els, panels = _points()
    extra, cards, steps, checks = panels["panels"]
    assert [els[0]["type"], els[1].get("field"), els[-2].get("text"), els[-1]["type"]] == ["header", "label_heading", news.DISCLAIMER, "footer"]
    assert extra["if"] == "extra_lines"  # 다른 조합(콜라보 + 팝업 등)의 두 번째 종류 띠는 그대로
    assert cards["kind"] == "cards" and cards["heading"]["icon"] == "gift" and cards["card"]["fill"] == "#FFE7EE" and cards["defaultIcon"] == "gift"
    assert cards["event"] == {"field": "event", "labelField": "label_event", "labelFallback": "특별 이벤트"}
    assert steps["kind"] == "steps" and steps["heading"]["icon"] == "ticket" and steps["fill"] == "white" and steps["note"] == "how_to_note"
    assert checks["kind"] == "checks" and checks["heading"]["icon"] == "info" and checks["fill"] == "soft" and checks["heading"]["fallback"] == "방문 시 유의사항"
    assert checks["text"]["color"] == "ink"  # 검은 배경 없이 어두운 글자
    # 아이콘은 렌더러가 직접 그리는 것만 (이미지 파일·외부 다운로드 없음)
    renderer = (templates.TEMPLATE_DIR.parent / "static" / "renderer.js").read_text(encoding="utf-8")
    block = renderer[renderer.index("const ICONS = {"):renderer.index("function drawIcon")]
    assert set(re.findall(r"^    (\w+): ", block, re.M)) == templates.ICONS
    used = {r["icon"] for p in (cards, steps) for r in p["iconRules"]} | {p["heading"]["icon"] for p in (cards, steps, checks)}
    assert used <= templates.ICONS and "http" not in json.dumps(templates.TEMPLATES["news-04"])
    hidden = {f["key"] for f in templates.TEMPLATES["news-04"]["fields"] if f.get("hidden")}
    assert hidden == {"info", "how_to_mode"}  # 순서(차례대로/골라서)는 입력 화면에서 정함. 레이아웃 편집 기능 없음


def test_points_data_new_and_old_formats():
    new = news.clean_setting(POPUP)
    assert new["perks"][0] == {"condition": "3만 원 이상 구매 시", "name": "프렌즈 엽서"}
    assert new["howTo"][0] == {"title": "사전 예약", "detail": "채널 공지의 링크에서"} and new["howToMode"] == "choice"
    assert new["howToNote"] == "인형 키링은 1인 2개까지 구매할 수 있어요"
    # 예전 형식(한 줄 글): 특전 이름 / 세부 안내 칸으로 옮겨 내용을 잃지 않음
    old = news.clean_setting({**POPUP, "perks": ["3만 원 이상 구매 시 프렌즈 엽서"], "howTo": ["예약은 채널 공지의 링크에서"], "howToMode": None})
    assert old["perks"] == [{"condition": "", "name": "3만 원 이상 구매 시 프렌즈 엽서"}]
    assert old["howTo"] == [{"title": "", "detail": "예약은 채널 공지의 링크에서"}] and old["howToMode"] == "steps"
    assert news.clean_setting(COLLAB)["perks"][0]["name"]  # 팀 예시(콜라보)는 예전 형식 그대로 둬서 함께 확인
    for bad in ({"perks": [{"name": "가" * 41}]}, {"perks": [{"condition": "가" * 25}]}, {"howTo": [{"title": "가" * 13}]},
                {"perks": [{"name": str(n)} for n in range(5)]}, {"howToMode": "random"}, {"howToNote": "가" * 41}):
        with pytest.raises(news.SettingError):
            news.clean_setting({**POPUP, **bad})
    lines = news.setting_lines(new)
    assert "한정 특전: 3만 원 이상 구매 시 프렌즈 엽서" in lines and "예약·구매 방법: 사전 예약 - 채널 공지의 링크에서" in lines
    assert "예약·구매 추가 안내: 인형 키링은 1인 2개까지 구매할 수 있어요" in lines


def test_points_card_values_and_special_event(client):
    job = run(client, POPUP)
    points = fields(job, "card-04")
    assert points["perks"] == POPUP["perks"] and points["how_to"] == POPUP["howTo"]
    assert points["how_to_mode"] == "choice" and points["how_to_note"] == POPUP["howToNote"]
    assert points["event"] == POPUP["event"] and points["label_event"] == "특별 이벤트"  # 3장이 굿즈 소개라 4장에 특별 이벤트 카드
    assert not job["outline"]["issues"]["card-04"]["errors"]
    # 특전과 같은 이벤트는 한 번만 (카드 하나)
    same = {**POPUP, "event": "선착순 100명 도형 배지"}
    assert fields(run(client, same), "card-04")["event"] == ""
    # 팝업만 고른 소식은 3장 팝업 상세에 이벤트가 있어 4장에는 다시 쓰지 않음
    popup_only = run(client, {**POPUP, "kinds": ["popup"]})
    assert fields(popup_only, "card-03")["event"] == POPUP["event"] and fields(popup_only, "card-04")["event"] == ""
    # 이벤트가 없으면 카드도 없음
    assert fields(run(client, {**POPUP, "event": ""}), "card-04")["event"] == ""
    # 카드 편집: 특전 조건·이름, 단계 제목·안내, 추가 안내, 제목 모두 고칠 수 있음
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-04")
    edited = {**card["fields"], "perks": [{"condition": "5만 원 이상 구매", "name": "한정 쇼핑백"}], "how_to_note": "결제는 카드만 가능",
              "how_to": [{"title": "굿즈 구매", "detail": "현장 구매"}], "label_notices": "꼭 확인해 주세요"}
    r = api(client, job["id"], "PUT", "/outline/cards/card-04", json={"fields": edited, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200, r.text
    saved = fields(r.json(), "card-04")
    assert saved["perks"] == [{"condition": "5만 원 이상 구매", "name": "한정 쇼핑백"}] and saved["how_to_mode"] == "choice"


def test_old_points_card_is_upgraded_without_losing_text(client):
    job = run(client, POPUP)
    from app import jobs as job_store
    saved = job_store._read(job["id"])
    card = next(c for c in saved["outline"]["cards"] if c["frame"] == "card-04")
    card["fields"] = {**card["fields"], "perks": ["3만 원 이상 구매 시 프렌즈 엽서", "선착순 100명 도형 배지"],
                      "how_to": ["예약은 채널 공지의 링크에서"], "label_notices": news.OLD_NOTICES_TITLE}
    for key in ("event", "how_to_mode", "how_to_note", "label_event"):
        card["fields"].pop(key)
    job_store.save(saved)
    opened = fields(client.get(f"/api/jobs/{job['id']}").json(), "card-04")
    assert opened["perks"] == [{"condition": "", "name": "3만 원 이상 구매 시 프렌즈 엽서"}, {"condition": "", "name": "선착순 100명 도형 배지"}]
    assert opened["how_to"] == [{"title": "", "detail": "예약은 채널 공지의 링크에서"}]
    assert opened["label_notices"] == "방문 시 유의사항"  # 예전 기본 제목만 새 기본 제목으로 (고친 제목은 그대로)
    assert news.upgrade_points_card({"label_notices": "내가 쓴 제목"})["label_notices"] == "내가 쓴 제목"

# ---------- 5장 마무리: 팝업 방문 정보 · 저장·공유 안내 · 세모귀 계정 홍보 ----------
def test_closing_page_layout():
    tpl = templates.TEMPLATES["news-05"]
    els = tpl["elements"]
    visit, share, brand = next(el for el in els if el["type"] == "panels")["panels"]
    assert [els[0]["type"], els[1]["field"], els[1]["fallback"], els[-1]["type"]] == ["header", "label_heading", "우리 팝업에서 만나요!", "footer"]
    assert els[1]["size"] == 64  # 카드 제목 글꼴·크기 그대로 (기본 문구는 preset이 '우리 팝업에서 만나요!')
    assert visit["kind"] == "iconrows" and visit["fill"] == "accent" and visit["title"]["text"] == "팝업 방문 정보"
    assert [(i["icon"], i["field"]) for i in visit["items"]] == [("calendar", "period"), ("pin", "place")] and visit["value"]["maxLines"] == 2
    assert share["kind"] == "tiles" and share["fill"] == "#FFE7EE" and share["title"]["text"] == "귀여운 순간을 놓치지 마세요!"
    assert [(i["icon"], i["title"], i["detail"]) for i in share["items"]] == [("bookmark", "저장하기", "방문 전에 다시 보기"), ("share", "공유하기", "함께 갈 친구에게")]
    # 인스타그램 아이디는 저장된 계정명 칸과 관계없이 고정 브랜드 정보 (2026-12-01: @semogwi → @semogwi_613)
    assert [i.get("text") or i.get("field") for i in brand["items"]] == ["세상의 모든 귀여운 것들", "세모귀", "@semogwi_613", "promo"]
    assert brand["items"][2]["icon"] == "instagram" and "field" not in brand["items"][2] and brand["items"][2]["pill"]["fill"] == "accent"
    assert tpl["images"] == [] and not any(el["type"] in ("image", "circle") for el in els)  # 캐릭터 그림 없음
    assert any(el["type"] == "rect" and el["box"]["y"] == 1166 for el in els) and any(el.get("text") == news.DISCLAIMER for el in els)
    # 편집 화면: 카드 제목·운영 기간·장소·마무리 홍보 문구만 (계정명은 고정 브랜드 정보라 칸을 숨김, 예전 작업의 값은 남음)
    assert [f["key"] for f in tpl["fields"] if not f.get("hidden")] == ["period", "place", "label_heading", "promo"]
    assert news.DEFAULT_CHANNEL == "@semogwi_613"


def test_closing_page_values_edit_and_old_cards(client):
    job = run(client, {**POPUP, "channel": "@semogwi_friends"})
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-05")
    assert card["fields"]["channel"] == "@semogwi_friends" and not job["outline"]["issues"]["card-05"]["errors"]
    edited = {**card["fields"], "channel": "@semogwi", "promo": "다음 소식도 기대해 주세요", "label_heading": "팝업에서 만나요"}
    r = api(client, job["id"], "PUT", "/outline/cards/card-05", json={"fields": edited, "role": card["role"], "source": card["source"]})
    assert r.status_code == 200, r.text
    saved = fields(r.json(), "card-05")
    assert saved["promo"] == "다음 소식도 기대해 주세요" and saved["label_heading"] == "팝업에서 만나요"
    # 예전 5장 카드: 예전 기본 제목만 새 기본 제목으로, 없앤 칸(운영 시간·친구 줄·마무리 한 줄 등)은 카드에 그리지 않음
    from app import jobs as job_store
    stored = job_store._read(job["id"])
    old = next(c for c in stored["outline"]["cards"] if c["frame"] == "card-05")
    old["fields"] = {**old["fields"], "label_heading": news.OLD_CLOSING_TITLE, "hours": "11:00 ~ 20:00", "friends_line": "네모", "wrap": "세모와 함께"}
    job_store.save(stored)
    opened = fields(client.get(f"/api/jobs/{job['id']}").json(), "card-05")
    assert opened["label_heading"] == "우리 팝업에서 만나요!"
    assert news.upgrade_closing_card({"label_heading": "내가 쓴 제목"})["label_heading"] == "내가 쓴 제목"
    assert news.COPY_KEYS.keys() == {"hook"} and news.copy_defaults(news.clean_setting(POPUP)).keys() == {"hook"}

def test_renderer_has_no_duplicate_function_names():
    """같은 이름의 함수가 두 번 있으면 뒤의 것이 앞의 것을 조용히 덮어씁니다 (5장 작업 중 실제로 겪은 문제)."""
    renderer = (templates.TEMPLATE_DIR.parent / "static" / "renderer.js").read_text(encoding="utf-8")
    names = re.findall(r"^  (?:async )?function (\w+)\(", renderer, re.M)
    assert len(names) == len(set(names)), sorted({n for n in names if names.count(n) > 1})

# ---------- 표지 정보 (캐릭터 입력 간소화) ----------
def test_cover_info_only_and_old_character_data_kept(client):
    """입력 화면은 표지 이미지·캐릭터 또는 브랜드명·한 줄 소개만. 예전 친구·상세 프로필 칸은 저장 자료에 남지만 결과에는 쓰지 않습니다."""
    old = {**POPUP, "characters": [{"name": "세모", "intro": "겨울을 여는 귀여운 팝업", "species": "스타벅스 토끼"},
                                   {"name": "스타벅스", "intro": "친구"}]}
    s = news.clean_setting(old)
    assert len(s["characters"]) == 2 and s["characters"][1]["name"] == "스타벅스"  # 예전 자료 보존
    assert news.setting_warnings(s) == []  # 화면에 없는 칸(친구·종족)의 실제 브랜드는 경고하지 않음 (고칠 수 없으므로)
    assert news.setting_warnings({**s, "characters": [{**s["characters"][0], "name": "스타벅스"}]})  # 보이는 이름은 그대로 경고
    lines = news.setting_lines(s)
    assert "캐릭터·브랜드: 세모" in lines and "한 줄 소개: 겨울을 여는 귀여운 팝업" in lines and not any("스타벅스" in l for l in lines)
    job = run(client, old)  # 예전 형식으로도 5장 모두 문제없이 만들어짐
    assert len(job["outline"]["cards"]) == 5 and all(not v["errors"] for v in job["outline"]["issues"].values())
    assert fields(job, "card-01")["character_name"] == "세모" and fields(job, "card-01")["hook"] == "겨울을 여는 귀여운 팝업"
    with pytest.raises(news.SettingError, match="표지 이름"):
        news.clean_setting({**POPUP, "characters": [{"name": "가" * 13}]})
