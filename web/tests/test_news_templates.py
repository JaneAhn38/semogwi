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
def test_news_templates_load_with_lavender_and_disclaimer():
    assert templates.enabled("news") and all(t in templates.TEMPLATES for t in NEWS_IDS)
    for tid in NEWS_IDS:
        tpl = templates.TEMPLATES[tid]
        assert tpl["palette"]["accent"] == news.ACCENT and tpl["fonts"] == {"display": "Jua", "body": "Gowun Dodum"}
        assert any(el.get("text") == news.DISCLAIMER for el in tpl["elements"]), tid  # 모든 카드 하단에 고지 문구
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
