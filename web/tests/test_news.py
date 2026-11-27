"""귀여운 소식(news) 1단계: 가상 설정 자료로 만들기 (2026-11-27). Claude와 외부 사이트에 접속하지 않습니다.

- 웹 조사 없이 설정 자료만으로 구성안을 씁니다 (데모: 설정 값을 그대로 옮김, AI: 웹 도구 없이 1~2회 호출).
- 자료에 없는 숫자는 막고, 실제 브랜드 금지어는 경고만 합니다.
- 팝업·굿즈·콜라보는 새로 만들 수 없습니다 (예전 작업은 보기만).
"""

import copy
import time

import pytest
from fastapi.testclient import TestClient

from app import ai_provider, claude_cli, jobs, news
from app.claude_cli import CliRun
from app.main import app
from app.provider import FRAMES

EXAMPLE = next(e for e in news.examples() if e["id"] == "malang-winter-popup")["setting"]  # 말랑곰 겨울잠 팝업 (팝업 + 굿즈)


def setting(**changes):
    s = copy.deepcopy(EXAMPLE)
    s.update(changes)
    return s


class Fake:
    def __init__(self):
        self.calls = []
        self.cards = None
        self.rewrite = None

    def kinds(self, kind):
        return [c for c in self.calls if c["kind"] == kind]

    def __call__(self, prompt, system, schema, *, tools=(), disallowed=(), **kwargs):
        run = CliRun(model="fake", turns=1)
        kind = "rewrite" if "다시 쓸 카드" in prompt else "compose"
        self.calls.append({"kind": kind, "prompt": prompt, "system": system, "tools": tools})
        if kind == "rewrite":
            run.structured = {"cards": [self.rewrite]}
            return run
        cards = self.cards or [
            {"frame": "card-01", "role": "표지", "title": "말랑곰 겨울잠 팝업", "body": "말랑곰을 만나러 가요", "source": "", "sourceIds": []},
            {"frame": "card-02", "role": "한눈에", "title": "언제 어디서", "body": "2026.12.05 ~ 12.28\n솜사탕몰 3층 구름홀", "source": "출처: 아무거나", "sourceIds": ["user1"]},
            {"frame": "card-03", "role": "자세히", "title": "운영 안내", "body": "11:00 ~ 20:00, 사전 예약 + 현장 대기", "source": "", "sourceIds": ["user1"]},
            {"frame": "card-04", "role": "포인트", "title": "놓치지 마세요", "body": "3만 원 이상 구매 시 겨울잠 엽서", "source": "", "sourceIds": ["user1"]},
            {"frame": "card-05", "role": "정리", "title": "저장해 두세요", "body": "채널 @semogwi 에서 소식을 확인해요", "source": "", "sourceIds": ["user1"]},
        ]
        run.structured = {"status": "ok", "missing": [], "cards": cards}
        return run


@pytest.fixture
def fake(monkeypatch):
    claude = Fake()
    monkeypatch.setattr(claude_cli, "run", claude)
    monkeypatch.setattr(claude_cli, "status", lambda force=False: {"available": True, "reason": "", "plan": "pro"})
    return claude


@pytest.fixture
def client(fake):
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


def api(client, job_id, method, path, **kwargs):
    return client.request(method, f"/api/jobs/{job_id}{path}", **kwargs)


def get(client, job_id):
    return client.get(f"/api/jobs/{job_id}").json()


def wait(client, job_id, *states):
    for _ in range(600):
        job = get(client, job_id)
        if job["state"] in states and not job["aiTask"]:
            return job
        time.sleep(0.01)
    raise AssertionError(f"{states}: {job['state']} {job.get('error')}")


def draft(client, value=None):
    job_id = client.post("/api/jobs/draft").json()["id"]
    r = api(client, job_id, "PUT", "/news/setting", json={"setting": EXAMPLE if value is None else value})
    assert r.status_code == 200, r.text
    return job_id


def start(client, job_id, mode="demo"):
    return api(client, job_id, "POST", "/start", json={"topic": "", "contentType": "news", "url": "", "mode": mode})


# ---------- 설정 자료 ----------
def test_clean_setting_drops_unknown_keys_and_fills_defaults():
    s = news.clean_setting({"title": "  말랑곰   팝업 ", "kinds": ["goods", "popup", "goods"], "hacker": "x",
                            "place": {"name": "구름홀", "exitSide": "left", "evil": 1}, "goods": [{"name": "키링", "price": "1,000원"}, {}]})
    assert s["title"] == "말랑곰 팝업" and s["kinds"] == ["goods", "popup"] and s["mainKind"] == "goods"
    assert "hacker" not in s and "evil" not in s["place"] and s["place"]["exitSide"] == "left"
    assert s["goods"] == [{"name": "키링", "price": "1,000원", "type": ""}]  # 빈 상품은 버림
    assert news.channel_of(s) == news.DEFAULT_CHANNEL  # 채널 기본값은 세모귀 계정


@pytest.mark.parametrize("raw, message", [
    ({"kinds": ["concert"]}, "종류는"),
    ({"kinds": ["popup"], "mainKind": "goods"}, "대표 종류"),
    ({"place": {"exitSide": "up"}}, "출구 방향"),
    ({"title": "가" * 31}, "30자 이내"),
    ({"goods": [{"name": "a"}] * 5}, "4개까지"),
    ({"notices": "문자열"}, "목록으로"),
])
def test_clean_setting_rejects_bad_values(raw, message):
    with pytest.raises(news.SettingError, match=message):
        news.clean_setting(raw)


def test_missing_depends_on_main_kind():
    assert news.missing(EXAMPLE) == []
    lacking = news.missing(news.clean_setting({"kinds": ["goods"]}))
    assert lacking == ["소식 제목", "캐릭터 이름", "기간", "상품 1개 이상 (굿즈)"]


def test_brand_warnings_use_word_boundaries_for_latin():
    found = news.brand_warnings({"title": "말랑곰 cute 팝업", "collab": {"brand": "스타벅스"}, "notices": ["CU 편의점 한정"]})
    assert {(w["field"], w["word"]) for w in found} == {("collab.brand", "스타벅스"), ("notices.0", "CU")}
    assert news.brand_warnings(EXAMPLE) == []


def test_fixtures_have_character_and_examples():
    bear = news.character("malang-bear")
    assert bear["name"] == "말랑곰" and bear["images"] == ["malang-bear.png"]
    assert news.character_image("malang-bear", "../../app/main.py") is None  # 폴더 밖 파일은 주지 않음
    assert {e["id"] for e in news.examples()} >= {"malang-winter-popup", "malang-cocoa-collab"}
    assert all(news.missing(e["setting"]) == [] for e in news.examples())


# ---------- 데모 흐름 ----------
def test_demo_builds_outline_from_setting_without_research(client):
    job_id = draft(client)
    r = start(client, job_id)
    assert r.status_code == 200, r.text
    job = wait(client, job_id, "waiting_outline")
    steps = {s["key"]: s["status"] for s in job["steps"]}
    assert steps["research"] == "skipped" and steps["outline"] == "done"
    assert job["topic"] == "말랑곰 겨울잠 팝업" and job["research"] is None
    cards = job["outline"]["cards"]
    assert [c["title"] for c in cards] == ["말랑곰 겨울잠 팝업", "한눈에 보기", "자세히 보기", "놓치면 안 될 포인트", "정리"]
    assert cards[0]["source"] == "" and all(c["source"] == news.SOURCE_LINE for c in cards[1:])
    assert "2026.12.05 ~ 12.28" in cards[1]["body"] and "저장해 두고 꺼내 보세요" in cards[4]["body"]
    assert all(not v["errors"] for v in job["outline"]["issues"].values())


def test_start_requires_essential_fields(client):
    job_id = draft(client, {"title": "말랑곰 팝업", "kinds": ["popup"]})
    r = start(client, job_id)
    assert r.status_code == 409 and "캐릭터 이름" in r.json()["detail"] and "장소 이름 (팝업)" in r.json()["detail"]


def test_setting_errors_and_brand_warnings_reach_screen(client):
    job_id = client.post("/api/jobs/draft").json()["id"]
    r = api(client, job_id, "PUT", "/news/setting", json={"setting": {"kinds": ["fanmeeting"]}})
    assert r.status_code == 409 and "종류는" in r.json()["detail"]
    job = api(client, job_id, "PUT", "/news/setting", json={"setting": setting(seller="다이소 성수점")}).json()
    assert job["newsWarnings"] == [{"field": "seller", "word": "다이소"}]
    assert job["topic"] == "말랑곰 겨울잠 팝업"


def test_brand_words_in_cards_are_warnings_not_errors(client):
    job_id = draft(client, setting(perks=["스타벅스 쿠폰 증정"]))
    start(client, job_id)
    job = wait(client, job_id, "waiting_outline")
    warnings = job["outline"]["issues"]["card-04"]["warnings"]
    assert any("스타벅스" in w for w in warnings) and not job["outline"]["issues"]["card-04"]["errors"]


def test_use_fixture_character_copies_image(client):
    job_id = client.post("/api/jobs/draft").json()["id"]
    job = api(client, job_id, "POST", "/news/character", json={"id": "malang-bear"}).json()
    assert job["newsSetting"]["character"] == {"id": "malang-bear", "name": "말랑곰", "intro": "만지면 말랑한 겨울잠 대장 곰"}
    assert len(job["assets"]) == 1 and job["assets"][0]["rights"] == jobs.PERMITTED
    again = api(client, job_id, "POST", "/news/character", json={"id": "malang-bear"}).json()
    assert len(again["assets"]) == 1  # 같은 그림을 두 번 넣지 않음
    assert api(client, job_id, "POST", "/news/character", json={"id": "nobody"}).status_code == 409
    assert client.get("/api/news/characters/malang-bear/images/malang-bear.png").headers["content-type"] == "image/png"


def test_setting_locked_after_start(client):
    job_id = draft(client)
    start(client, job_id)
    wait(client, job_id, "waiting_outline")
    assert api(client, job_id, "PUT", "/news/setting", json={"setting": EXAMPLE}).status_code == 409


def test_options_hide_legacy_types_and_describe_news(client):
    options = client.get("/api/options").json()
    types = {t["id"]: t for t in options["contentTypes"]}
    assert types["news"]["label"] == "귀여운 소식" and not types["news"]["legacy"]
    assert all(types[t]["legacy"] for t in ("goods", "popup", "collab"))
    assert options["news"]["disclaimer"] == news.DISCLAIMER and options["news"]["accent"] == news.ACCENT
    assert [k["id"] for k in options["news"]["kinds"]] == ["popup", "goods", "collab"]


def test_classify_never_picks_news():
    # 귀여운 소식은 설정 자료가 있어야 해서 '자동'으로 고르지 않습니다 (예전 유형 정리는 5단계)
    assert "news" not in ai_provider.CLASSIFY_SCHEMA["properties"]["contentType"]["enum"]


def test_news_and_other_types_do_not_switch(client):
    job_id = draft(client)
    start(client, job_id)
    wait(client, job_id, "waiting_outline")
    r = api(client, job_id, "PUT", "/content-type", json={"contentType": "character"})
    assert r.status_code == 409


# ---------- 실제 AI 흐름 (가짜 claude_cli) ----------
def test_ai_composes_from_setting_without_web_tools(client, fake):
    job_id = draft(client)
    assert start(client, job_id, mode="ai").status_code == 200
    job = wait(client, job_id, "waiting_outline")
    assert [c["kind"] for c in fake.calls] == ["compose"]
    call = fake.calls[0]
    assert call["tools"] == () and "[유형: 귀여운 소식]" in call["prompt"] and "실제 브랜드" in call["prompt"]
    assert "기간: 2026.12.05 ~ 12.28" in call["prompt"]  # 설정 자료가 사실로 들어감
    cards = job["outline"]["cards"]
    assert cards[0]["source"] == "" and all(c["source"] == news.SOURCE_LINE for c in cards[1:])  # 출처 칸은 서버가 적음
    assert {s["key"]: s["status"] for s in job["steps"]}["research"] == "skipped"
    assert job["research"]["newsSetting"] and job["research"]["sources"][0]["title"] == ai_provider.NEWS_SOURCE_TITLE
    assert all(not v["errors"] for v in job["outline"]["issues"].values())


def test_ai_numbers_not_in_setting_are_rewritten_then_blocked(client, fake):
    fake.cards = [{"frame": f, "role": "역할", "title": "말랑곰 팝업", "body": "말랑곰 소식", "source": "", "sourceIds": ["user1"]} for f in FRAMES]
    fake.cards[2] = {**fake.cards[2], "body": "입장료 9,900원"}  # 설정 자료에 없는 가격
    fake.rewrite = {**fake.cards[2], "body": "입장료 7,700원"}  # 고쳐 써도 여전히 없는 가격
    job_id = draft(client)
    start(client, job_id, mode="ai")
    job = wait(client, job_id, "waiting_outline")
    assert [c["kind"] for c in fake.calls] == ["compose", "rewrite"]
    assert any("7,700" in e for e in job["outline"]["issues"]["card-03"]["errors"])
