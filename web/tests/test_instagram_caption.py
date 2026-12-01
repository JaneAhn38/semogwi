"""인스타그램 게시글 본문·해시태그 생성 (app/instagram_caption.py). 실제 Claude 대신 가짜 응답을 씁니다. 인스타그램에 접속하지 않습니다."""

import time

import pytest
from fastapi.testclient import TestClient

from app import claude_cli, instagram_caption, instagram_caption_api, news
from app.claude_cli import AIError, CliRun
from app.main import app

USE_TEMPLATES = True
EXAMPLES = {e["id"]: e["setting"] for e in news.examples()}
POPUP = EXAMPLES["semogwi-winter-popup"]
REAL = {**POPUP, "infoType": "real", "officialName": "세모귀 공식 인스타그램", "officialUrl": "https://example.com/semogwi"}


class Fake:
    """카드 문구(hook) 호출과 게시글(caption) 호출을 스키마로 나눠 답합니다."""

    def __init__(self):
        self.calls = []
        self.caption = {"caption": "겨울 팝업이 열려요! ⛄\n📅 2026.12.05 ~ 12.28\n📍 솜사탕몰 3층 구름홀\n저장해 두고 친구에게 공유해 주세요 💗",
                        "hashtags": ["세모귀", "#세모귀", "팝업 스토어", "세모", "다이어트", "스타벅스", "굿즈", "겨울팝업", "프렌즈", "추가태그"]}
        self.error = None

    def __call__(self, prompt, system, schema, **kwargs):
        self.calls.append({"prompt": prompt, "system": system, "schema": schema})
        if "caption" in schema["properties"]:
            if self.error:
                raise self.error
            run = CliRun(model="fake", turns=1)
            run.structured = dict(self.caption)
            return run
        run = CliRun(model="fake", turns=1)
        run.structured = {"hook": "세모와 친구들이 겨울을 열어요"}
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


def wait(client, job_id, *states):
    for _ in range(600):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in states and not job["aiTask"]:
            return job
        time.sleep(0.01)
    raise AssertionError(f"{states}: {job['state']} {job.get('error')}")


def finished_news(client, setting, mode="demo"):
    job_id = client.post("/api/jobs/draft").json()["id"]
    assert client.put(f"/api/jobs/{job_id}/news/setting", json={"setting": setting}).status_code == 200
    assert client.post(f"/api/jobs/{job_id}/start", json={"topic": "", "contentType": "news", "url": "", "mode": mode}).status_code == 200
    wait(client, job_id, "waiting_outline")
    return job_id


def approve(client, job_id):
    assert client.post(f"/api/jobs/{job_id}/outline/approve").status_code == 200
    wait(client, job_id, "waiting_preview")
    assert client.post(f"/api/jobs/{job_id}/preview/approve").status_code == 200
    return wait(client, job_id, "done")


def caption(client, job_id):
    return client.post(f"/api/jobs/{job_id}/instagram/caption")


def test_only_after_final_approval(client):
    job_id = finished_news(client, POPUP)
    r = caption(client, job_id)
    assert r.status_code == 409 and "최종 승인" in r.json()["detail"]
    assert client.post("/api/jobs/" + "0" * 32 + "/instagram/caption").status_code == 404


def test_demo_job_gets_rule_caption_without_ai(client, fake):
    job_id = finished_news(client, POPUP)
    job = approve(client, job_id)
    r = caption(client, job_id)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "demo" and "AI를 부르지 않고" in body["note"] and body["approvalHash"] == job["preview"]["approvalHash"]
    text = body["caption"]
    assert POPUP["title"] in text and POPUP["period"] in text and POPUP["place"]["name"] in text and "공유" in text
    assert text.endswith(news.DISCLAIMER)  # 가상 정보 고지 문구 필수
    tags = body["hashtags"]
    assert tags[0] == "#세모귀" and len(tags) <= instagram_caption.HASHTAG_LIMIT == 5 and len(set(tags)) == len(tags)
    assert "#세모" in tags and "#팝업스토어" in tags and "#굿즈" in tags
    assert not [c for c in fake.calls if "caption" in c["schema"]["properties"]]  # 데모: AI를 부르지 않음


def test_ai_caption_uses_final_cards_and_is_cleaned(client, fake):
    job_id = finished_news(client, POPUP, mode="ai")
    # 최종 승인 전에 카드 2장의 운영 기간을 고침 → AI에는 최종 카드 내용이 들어가야 함
    job = client.get(f"/api/jobs/{job_id}").json()
    card = next(c for c in job["outline"]["cards"] if c["frame"] == "card-02")
    edited = {**card["fields"], "period": "2026.12.06 ~ 12.28"}
    assert client.put(f"/api/jobs/{job_id}/outline/cards/card-02", json={"fields": edited, "role": card["role"], "source": card["source"]}).status_code == 200
    approve(client, job_id)
    fake.caption["caption"] = fake.caption["caption"].replace("12.05", "12.06")
    r = caption(client, job_id)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "ai" and body["caption"].startswith("겨울 팝업이 열려요!") and body["caption"].endswith(news.DISCLAIMER)
    call = [c for c in fake.calls if "caption" in c["schema"]["properties"]][-1]
    assert "<cards>" in call["prompt"] and "2026.12.06 ~ 12.28" in call["prompt"] and "<facts>" in call["prompt"]
    assert "<cards>(최종 승인한 카드뉴스)와 <facts>(처음 입력한 설정)가 다르면 <cards>를 따른다" in call["system"]
    assert "세상의 모든 귀여운 것들" in call["system"] and "label_" not in call["prompt"]  # 고정 이름표 칸은 근거에서 뺌
    # 해시태그: #세모귀 맨 앞, 중복·공백·무관한 것(다이어트)·실제 브랜드(가상 정보: 스타벅스) 제거, 5개까지
    tags = body["hashtags"]
    assert tags[0] == "#세모귀" and len(tags) == 5 and "#팝업스토어" in tags and "#세모" in tags
    assert not {"#다이어트", "#스타벅스"} & set(tags) and len(set(tags)) == 5
    # AI 호출은 1번, 기록은 작업에 남음
    assert len([c for c in fake.calls if "caption" in c["schema"]["properties"]]) == 1
    assert client.get(f"/api/jobs/{job_id}").json()["aiCalls"][-1]["kind"] == "instagram_caption"


def test_real_info_gets_official_source_and_no_disclaimer(client, fake):
    job_id = finished_news(client, REAL, mode="ai")
    approve(client, job_id)
    fake.caption["hashtags"] = ["세모귀", "스타벅스", "팝업스토어"]
    body = caption(client, job_id).json()
    assert body["caption"].endswith("출처: 세모귀 공식 인스타그램") and news.DISCLAIMER not in body["caption"]
    assert "#스타벅스" not in body["hashtags"]  # 자료에 없는 낱말이라 관련 없는 태그로 뺌
    assert "정보 종류: 실제 정보" in [c for c in fake.calls if "caption" in c["schema"]["properties"]][-1]["prompt"]


def test_invented_numbers_fall_back_and_errors_keep_nothing(client, fake):
    job_id = finished_news(client, POPUP, mode="ai")
    approve(client, job_id)
    fake.caption = {"caption": "선착순 500명에게 선물을 줘요! 🎁", "hashtags": ["세모귀"]}  # 자료에 없는 숫자
    body = caption(client, job_id).json()
    assert body["source"] == "fallback" and "500" in body["note"] and "500" not in body["caption"]
    assert body["caption"].endswith(news.DISCLAIMER) and len(body["hashtags"]) >= 3
    fake.error = AIError("timeout", "시간이 초과됐어요.")
    r = caption(client, job_id)
    assert r.status_code == 502 and "직접 입력" in r.json()["detail"]


def test_duplicate_request_is_refused(client):
    job_id = finished_news(client, POPUP)
    approve(client, job_id)
    instagram_caption_api._running.add(job_id)
    try:
        r = caption(client, job_id)
        assert r.status_code == 409 and "이미" in r.json()["detail"]
    finally:
        instagram_caption_api._running.discard(job_id)
    assert caption(client, job_id).status_code == 200


def test_character_content_is_supported(client):
    job_id = client.post("/api/jobs/draft").json()["id"]
    assert client.post(f"/api/jobs/{job_id}/start", json={"topic": "치이카와", "contentType": "character", "url": "", "mode": "demo"}).status_code == 200
    wait(client, job_id, "waiting_outline")
    approve(client, job_id)
    body = caption(client, job_id).json()
    assert body["source"] == "demo" and "치이카와" in body["caption"] and news.DISCLAIMER not in body["caption"]
    assert body["hashtags"][0] == "#세모귀" and "#치이카와" in body["hashtags"] and "#캐릭터" in body["hashtags"]
