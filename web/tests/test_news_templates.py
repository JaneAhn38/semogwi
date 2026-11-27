"""귀여운 소식(news) 3단계: 고정 템플릿 5장 (2026-11-27). Claude와 외부 사이트에 접속하지 않습니다.

- 사실 칸(날짜·장소·상품·가격 등)은 데모와 실제 AI 모두 서버가 설정 자료에서 그대로 옮깁니다.
- 실제 AI는 짧은 문구 칸(표지 한 줄·마무리 한 줄)만 한 번의 호출로 씁니다.
- 3장은 대표 종류(팝업·굿즈·콜라보)에 따라 템플릿이 바뀝니다. 모든 카드 하단에 고지 문구가 들어갑니다.
"""

import copy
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
        assert tpl["elements"][0] == {"type": "header", "tag": "귀여운 소식", "tagFill": "accent"}  # 로고·머리말 자리는 다른 유형과 같음
        assert any(el["type"] == "footer" for el in tpl["elements"])  # 하단 쪽수 자리
    for tid in ("news-01", "news-05"):  # 표지와 5장은 작은 띠 상자
        assert any(el["type"] == "rect" and el["box"]["y"] == 1166 for el in templates.TEMPLATES[tid]["elements"])
    assert any(el["type"] == "badges" for el in templates.TEMPLATES["news-01"]["elements"])
    assert any(el["type"] == "map" for el in templates.TEMPLATES["news-02"]["elements"])


def test_detail_card_follows_main_kind():
    assert news.template_set(POPUP)[2] == "news-03"
    assert news.template_set({**POPUP, "mainKind": "goods"})[2] == "news-03-goods"
    assert news.template_set(COLLAB)[2] == "news-03-collab"


def test_bad_map_or_badges_element_is_rejected():
    tpl = copy.deepcopy(templates.TEMPLATES["news-01"])
    next(el for el in tpl["elements"] if el["type"] == "badges")["field"] = "title"
    with pytest.raises(templates.TemplateError, match="badges"):
        templates._check_template(tpl, "bad.json")


# ---------- 데모: 설정 자료 그대로 ----------
def test_demo_popup_cards_copy_setting_values(client):
    job = run(client, POPUP)
    assert job["format"] == templates.FORMAT and job["templateSet"] == ["news-01", "news-02", "news-03", "news-04", "news-05"]
    cover = fields(job, "card-01")
    assert cover["title"] == "세모귀 프렌즈 겨울 팝업" and cover["kinds"] == ["팝업", "굿즈"] and cover["character_name"] == "세모"
    glance = fields(job, "card-02")
    assert glance["period"] == "2026.12.05 ~ 12.28" and glance["station"] == "별빛역" and glance["exit"] == "2번 출구"
    assert glance["exit_side"] == "right" and glance["walk"] == "도보 3분" and glance["what"] == "세모와 친구들의 팝업·굿즈"
    detail = fields(job, "card-03")
    assert detail["place"] == "솜사탕몰 3층 구름홀" and detail["entry"] == "사전 예약 + 현장 대기"
    points = fields(job, "card-04")
    assert points["perks"] == POPUP["perks"] and points["how_to"] == POPUP["howTo"] and len(points["notices"]) == 3
    wrap = fields(job, "card-05")
    assert wrap["friends_line"] == "네모 · 동그랭 · 다이아 · 별이" and wrap["channel"] == "@semogwi"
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


def test_main_character_image_goes_to_cover_and_last_card(client):
    job = run(client, POPUP, image=True)
    asset = job["newsSetting"]["characters"][0]["assetId"]
    assert job["slotImages"]["card-01"]["character_image"]["assetId"] == asset
    assert job["slotImages"]["card-05"]["character_image"]["assetId"] == asset


def test_card_without_image_still_works(client):
    job = run(client, COLLAB)
    assert job["slotImages"]["card-01"]["character_image"] is None  # 그림을 안 올려도 만들 수 있음 (빈 자리는 흰 면)


# ---------- 4장: 두 번째 종류를 작게 ----------
def test_second_kind_strip_on_points_card(client):
    job = run(client, POPUP)  # 팝업(대표) + 굿즈
    points = fields(job, "card-04")
    assert points["extra_label"] == "함께 나오는 굿즈"
    assert points["extra_lines"] == ["세모 인형 키링 15,000원 · 프렌즈 머그컵 18,000원", "도형 스티커 팩 4,000원 · 별이 담요 쿠션 32,000원"]
    assert not job["outline"]["issues"]["card-04"]["errors"]  # 가격은 입력한 그대로라 숫자 검사 통과
    goods = run(client, {**POPUP, "mainKind": "goods"})
    assert fields(goods, "card-04")["extra_label"] == "함께 열리는 팝업"
    assert fields(goods, "card-04")["extra_lines"] == ["2026.12.05 ~ 12.28 · 솜사탕몰 3층 구름홀"]
    collab = news.clean_setting({**COLLAB, "kinds": ["collab", "popup"]})
    assert news.extra_kind(collab)[0] == "함께 열리는 팝업"
    assert news.extra_kind(news.clean_setting({**COLLAB, "kinds": ["popup", "collab"], "mainKind": "popup"}))[1][0].startswith("포근카페 · ")


def test_second_kind_strip_skipped_when_one_kind_or_too_many_items():
    assert news.extra_kind(COLLAB) == ("", [])  # 종류 하나
    full = news.clean_setting({**POPUP, "notices": ["가", "나", "다", "라", "마"]})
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
    assert set(fake.calls[0]["schema"]["properties"]) == {"hook", "wrap"}
    assert "주인공: 세모 (토끼)" in fake.calls[0]["prompt"]
    assert fields(job, "card-01")["hook"] == "세모와 친구들이 겨울을 열어요"
    assert fields(job, "card-05")["wrap"] == "겨울엔 세모귀 프렌즈와 함께"
    assert fields(job, "card-02")["period"] == "2026.12.05 ~ 12.28"  # 사실 칸은 설정 자료 그대로


def test_ai_copy_with_numbers_or_too_long_falls_back(client, fake):
    fake.reply = {"hook": "12월 31일까지 열려요", "wrap": "가" * 31}
    job = run(client, POPUP, mode="ai")
    defaults = news.copy_defaults(job["newsSetting"])
    assert fields(job, "card-01")["hook"] == defaults["hook"] and fields(job, "card-05")["wrap"] == defaults["wrap"]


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
