"""귀여운 소식 설정 자료 보관함 (app/news_library.py, 2026-11-30). AI를 부르지 않고, 외부 사이트에 접속하지 않습니다."""

import copy
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import claude_cli, jobs, news, news_library, research_library
from app.main import app

EXAMPLES = {e["id"]: e["setting"] for e in news.examples()}
POPUP = EXAMPLES["semogwi-winter-popup"]
REAL = {**POPUP, "infoType": "real", "officialName": "세모귀 공식 인스타그램", "officialUrl": "https://example.com/semogwi"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PNG2 = b"\x89PNG\r\n\x1a\n" + b"\x01" * 80


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(news_library, "DIR", tmp_path / "news-settings")
    monkeypatch.setattr(research_library, "DIR", tmp_path / "research")

    def no_ai(*args, **kwargs):
        raise AssertionError("설정 자료 보관함은 AI를 부르지 않아요")

    monkeypatch.setattr(claude_cli, "run", no_ai)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


def draft(client, setting=None, cover=False, extra=False):
    job_id = client.post("/api/jobs/draft").json()["id"]
    if setting is not None:
        assert client.put(f"/api/jobs/{job_id}/news/setting", json={"setting": setting}).status_code == 200
    if cover:
        assert client.post(f"/api/jobs/{job_id}/news/characters/0/image", files={"image": ("cover.png", PNG, "image/png")}).status_code == 200
    if extra:  # 굿즈 사진처럼 따로 올린 이미지
        r = client.post(f"/api/jobs/{job_id}/assets", files={"image": ("goods.png", PNG2, "image/png")}, data={"rights": "허가됨", "source": "직접 촬영"})
        assert r.status_code == 201, r.text
    return job_id


def visible(job):
    return [a for a in job["assets"] if not a["removed"]]


def test_save_list_rename_overwrite_delete(client):
    job_id = draft(client, POPUP, cover=True, extra=True)
    r = client.post(f"/api/jobs/{job_id}/news-library", json={"name": "겨울 팝업 기본안"})
    assert r.status_code == 201, r.text
    item = r.json()["item"]
    assert item["name"] == "겨울 팝업 기본안" and item["title"] == POPUP["title"] and item["source"] == "saved"
    assert item["imageCount"] == 2 and item["hasCover"] and item["createdAt"] == item["updatedAt"] and item["missing"] == []
    folder = news_library.DIR / item["id"]
    record = json.loads((folder / "record.json").read_text(encoding="utf-8"))
    assert record["format"] == "semogwi-news-setting" and sorted(p.name for p in (folder / "images").iterdir()) == ["1.png", "2.png"]
    assert record["setting"]["characters"][0]["assetId"] == "" and record["links"] == {"0": "1"}  # 작업마다 다른 id 대신 이미지 번호로
    # 이름 변경: 이름만 (카드뉴스 제목·이미지 경로 그대로)
    r = client.patch(f"/api/news-library/{item['id']}", json={"name": "최종안"})
    assert r.status_code == 200 and r.json()["item"]["name"] == "최종안" and r.json()["item"]["title"] == POPUP["title"]
    assert (folder / "images" / "1.png").read_bytes() == PNG
    assert client.patch(f"/api/news-library/{item['id']}", json={"name": "  "}).status_code == 409
    # 덮어쓰기: 같은 자료(id·이름·처음 저장일)에 지금 내용으로
    time.sleep(1.1)
    assert client.put(f"/api/jobs/{job_id}/news/setting", json={"setting": {**POPUP, "title": "세모귀 프렌즈 크리스마스 팝업"}}).status_code == 200
    r = client.put(f"/api/jobs/{job_id}/news-library/{item['id']}")
    assert r.status_code == 200, r.text
    after = r.json()["item"]
    assert after["id"] == item["id"] and after["name"] == "최종안" and after["title"] == "세모귀 프렌즈 크리스마스 팝업"
    assert after["createdAt"] == item["createdAt"] and after["updatedAt"] > item["updatedAt"]
    assert [i["id"] for i in client.get("/api/news-library").json()["items"] if i["source"] == "saved"] == [item["id"]]
    # 다른 이름으로 저장: 새 자료
    other = client.post(f"/api/jobs/{job_id}/news-library", json={"name": "크리스마스안"}).json()["item"]
    assert other["id"] != item["id"] and len([i for i in client.get("/api/news-library").json()["items"] if i["source"] == "saved"]) == 2
    # 삭제: 그 자료 폴더만
    assert client.delete(f"/api/news-library/{item['id']}").status_code == 200
    assert not folder.exists() and (news_library.DIR / other["id"]).is_dir()
    assert client.delete(f"/api/news-library/{item['id']}").status_code == 404


def test_load_restores_every_field_and_images(client):
    source_id = draft(client, REAL, cover=True, extra=True)  # 실제 정보도 저장
    source = client.get(f"/api/jobs/{source_id}").json()
    saved = client.post(f"/api/jobs/{source_id}/news-library", json={"name": "실제 정보 자료"}).json()["item"]
    target_id = draft(client, {**POPUP, "title": "다른 내용"}, extra=True)
    r = client.post(f"/api/jobs/{target_id}/news-library/{saved['id']}/load")
    assert r.status_code == 200, r.text
    job = r.json()
    # 설정 자료 전체가 그대로 (그림 연결 id만 새 이미지로)
    expected = news.clean_setting(copy.deepcopy(source["newsSetting"]))
    got = copy.deepcopy(job["newsSetting"])
    for s in (expected, got):
        for c in s["characters"]:
            c["assetId"] = ""
    assert got == expected and got["infoType"] == "real" and got["officialName"] == "세모귀 공식 인스타그램"
    # 이미지: 예전 이미지는 목록에서 빠지고, 저장한 표지·굿즈 이미지가 같은 내용·권한·출처로 복원
    images = visible(job)
    assert len(images) == 2
    cover = next(a for a in images if a["id"] == job["newsSetting"]["characters"][0]["assetId"])
    assert (jobs.uploads_dir(target_id) / f"{cover['id']}{cover['ext']}").read_bytes() == PNG
    goods = next(a for a in images if a is not cover)
    assert goods["rights"] == "허가됨" and goods["source"] == "직접 촬영"
    assert (jobs.uploads_dir(target_id) / f"{goods['id']}{goods['ext']}").read_bytes() == PNG2
    # 불러온 뒤 그대로 제작할 수 있음 (AI 없이 데모)
    r = client.post(f"/api/jobs/{target_id}/start", json={"topic": "", "contentType": "news", "url": "", "mode": "demo"})
    assert r.status_code == 200, r.text


def test_cutout_image_is_restored_with_its_measurements(client):
    job_id = draft(client, POPUP, cover=True)
    job = jobs.load(job_id)
    asset = visible(job)[0]
    name = f"{asset['id']}-cutout-1.png"
    (jobs.uploads_dir(job_id) / name).write_bytes(PNG2)
    asset.update(useVariant="cutout", cutout={"status": "done", "file": name, "version": 1, "model": "isnet", "stats": {"bbox": [1, 2, 3, 4]},
                                              "error": None, "pendingModel": None})
    jobs.save(job)
    saved = client.post(f"/api/jobs/{job_id}/news-library", json={"name": "누끼"}).json()["item"]
    loaded = client.post(f"/api/jobs/{draft(client)}/news-library/{saved['id']}/load").json()
    restored = visible(loaded)[0]
    assert restored["useVariant"] == "cutout" and restored["cutout"]["stats"] == {"bbox": [1, 2, 3, 4]} and restored["cutout"]["model"] == "isnet"
    assert (jobs.uploads_dir(loaded["id"]) / restored["cutout"]["file"]).read_bytes() == PNG2


def test_incomplete_draft_saves_and_started_job_cannot_load(client):
    job_id = draft(client, {"title": "아직 쓰는 중"})  # 필수 칸이 비어 있는 초안
    item = client.post(f"/api/jobs/{job_id}/news-library", json={"name": ""}).json()["item"]
    assert item["name"] == "아직 쓰는 중" and "기간" in item["missing"]  # 이름을 비우면 소식 제목, 비어 있는 필수 칸 안내
    empty = client.post(f"/api/jobs/{draft(client)}/news-library", json={"name": ""}).json()["item"]
    assert empty["name"] == "이름 없는 설정 자료"
    started = draft(client, POPUP)
    assert client.post(f"/api/jobs/{started}/start", json={"topic": "", "contentType": "news", "url": "", "mode": "demo"}).status_code == 200
    r = client.post(f"/api/jobs/{started}/news-library/{item['id']}/load")
    assert r.status_code == 409 and "시작한 작업" in r.json()["detail"]


def test_examples_are_listed_read_only_and_loadable(client):
    items = client.get("/api/news-library").json()["items"]
    examples = [i for i in items if i["source"] == "example"]
    assert {i["id"] for i in examples} == {f"example:{k}" for k in EXAMPLES}
    job = client.post(f"/api/jobs/{draft(client)}/news-library/example:semogwi-winter-popup/load").json()
    assert job["newsSetting"]["title"] == POPUP["title"] and visible(job) == []
    assert client.patch("/api/news-library/example:semogwi-winter-popup", json={"name": "x"}).status_code == 404  # 예시는 이름 변경·삭제 없음
    assert client.delete("/api/news-library/example:semogwi-winter-popup").status_code == 404
    assert client.post(f"/api/jobs/{draft(client)}/news-library/example:nope/load").status_code == 404


def test_kept_apart_from_character_research_library(client):
    job_id = draft(client, POPUP)
    client.post(f"/api/jobs/{job_id}/news-library", json={"name": "자료"})
    assert news_library.DIR.name == "news-settings" and research_library.DIR.name == "research"
    assert not research_library.DIR.exists()  # 조사 자료 보관함에는 아무것도 쓰지 않음
    assert client.get("/api/research-library", params={"topic": POPUP["title"], "contentType": "news"}).json()["versions"] == []
    for bad in ("../../etc", "x" * 32, "0" * 31):
        assert client.patch(f"/api/news-library/{bad}", json={"name": "a"}).status_code in (404, 405)


def test_new_save_uses_one_timestamp_even_if_the_clock_ticks(client, monkeypatch):
    """이미지를 복사하는 사이 초가 넘어가도 새 자료의 처음 저장 시각과 수정 시각이 같아야 합니다 (예전: 가끔 1초 차이)."""
    ticks = iter(f"2026-12-01T15:00:{n:02d}" for n in range(60))
    monkeypatch.setattr(news_library, "_now", lambda: next(ticks))  # 부를 때마다 1초씩 흐름
    job_id = draft(client, POPUP, cover=True, extra=True)
    item = client.post(f"/api/jobs/{job_id}/news-library", json={"name": "시각 확인"}).json()["item"]
    assert item["createdAt"] == item["updatedAt"] == "2026-12-01T15:00:00"
    after = client.put(f"/api/jobs/{job_id}/news-library/{item['id']}").json()["item"]  # 덮어쓰기는 새 수정 시각
    assert after["createdAt"] == item["createdAt"] and after["updatedAt"] > item["updatedAt"]
