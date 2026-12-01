"""크루별 사진 연결과 사진 칸 배경 제거 모델 선택 테스트 (2026-12-01). Claude와 외부 사이트에 접속하지 않습니다 (데모 흐름).

크루를 고르면 바로 크루 조사·구성안으로 갑니다 (중간 사진 등록 화면 없음). 크루 사진은 구성안의 card-04 사진 칸에서 넣고,
넣은 사진은 crewImages[crewId]에도 기록해 '크루 다시 고르기'(순서 바꾸기·빼기·다시 넣기)에서 그 캐릭터를 따라갑니다.
사진 칸(캐릭터 소개)에서는 배경 제거 모델을 자동 / 고품질 중에서 고르고 다시 처리할 수 있습니다 (선택은 사진에 저장).
"""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import friend_pick, jobs, research_library, site_policy, templates
from app.main import app

USE_TEMPLATES = True
FRIEND_PICK = True  # conftest: 이 파일은 크루 고르기를 켭니다

PNG = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\x03\x20\0\0\x03\x20" + b"\0" * 32
DEMO = [c["name"] for c in friend_pick.DEMO_CANDIDATES]  # 푸린, 이브이, 파이리, 꼬부기
SLOTS = ["friend_image_1", "friend_image_2", "friend_image_3", "friend_image_4"]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    site_policy.COOLDOWN_FILE.unlink(missing_ok=True)
    monkeypatch.setattr(research_library, "DIR", tmp_path / "research")


@pytest.fixture
def client():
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


def start(client, assets=0):
    job_id = client.post("/api/jobs/draft").json()["id"]
    ids = [api(client, job_id, "POST", "/assets", files={"image": (f"step1-{n}.png", PNG + bytes([n]), "image/png")}).json()["assets"][n]["id"]
           for n in range(assets)]
    r = api(client, job_id, "POST", "/start", json={"topic": "피카츄", "contentType": "character", "url": "", "mode": "demo"})
    assert r.status_code == 200, r.text
    wait(client, job_id, "waiting_friends")
    return (job_id, ids) if assets else job_id


def pick(client, job_id, names):
    r = api(client, job_id, "POST", "/friends/pick", json={"names": names})
    assert r.status_code == 200, r.text
    return wait(client, job_id, "waiting_outline")


def put_photo(client, job_id, n, name):
    """구성안의 카드 4 사진 칸(N번째 크루)에 사진을 올려 넣습니다. 돌려주는 값: 그 사진 id"""
    r = api(client, job_id, "POST", f"/cards/card-04/slots/friend_image_{n}/upload", files={"image": (f"{name}.png", PNG + name.encode(), "image/png")})
    assert r.status_code == 201, r.text
    return r.json()["slotImages"]["card-04"][f"friend_image_{n}"]["assetId"]


def crew_asset(job, name):
    return ((job.get("crewImages") or {}).get(friend_pick.crew_id(name)) or {}).get("assetId")


def slot_assets(job):
    slots = (job.get("slotImages") or {}).get("card-04") or {}
    return [(slots.get(k) or {}).get("assetId") for k in SLOTS]


def card04(job):
    return next(c for c in job["outline"]["cards"] if c["frame"] == "card-04")


def card04_names(job):
    return [f["name"] for f in card04(job)["fields"]["friends"]]


def finish(client, job_id):
    assert api(client, job_id, "POST", "/outline/approve").status_code == 200
    job = wait(client, job_id, "waiting_preview", "done")
    if job["state"] == "waiting_preview":
        assert api(client, job_id, "POST", "/preview/approve").status_code == 200
        job = wait(client, job_id, "done")
    return job


# ---------- 크루 id ----------
def test_crew_id_normalizes_only_spacing_width_and_case():
    assert friend_pick.crew_id("노하라 히로시") == friend_pick.crew_id("노하라히로시") == friend_pick.crew_id(" 노하라  히로시 ")
    assert friend_pick.crew_id("Kirby") == friend_pick.crew_id("kirby") == friend_pick.crew_id("ＫＩＲＢＹ")
    assert friend_pick.crew_id("푸린") != friend_pick.crew_id("푸린2") == friend_pick.crew_id("푸 린 2")
    assert friend_pick.crew_id("이브이") != friend_pick.crew_id("이브")  # 한 글자 차이도 다른 캐릭터


def test_crew_ids_do_not_collide_for_different_names():
    names = [f"{a}{b}{n}" for a in "가나다라마바사아자차" for b in "카타파하ABCDE" for n in range(20)]
    keys = {friend_pick.crew_key(n) for n in names}
    assert len({friend_pick.crew_id(n) for n in names}) == len(keys) == len(names)


def test_case_only_duplicate_names_are_rejected():
    with pytest.raises(ValueError, match="두 번"):
        friend_pick.check_names(["Kirby", "kirby"])


# ---------- 기존 흐름 복원 ----------
def test_pick_goes_straight_to_research_and_outline(client):
    job_id = start(client)
    job = get(client, job_id)
    assert "selected" not in job["friendPick"] and job["crewImages"] is None
    for path in ("/friends/select", "/friends/confirm"):  # 중간 사진 등록 단계는 없앴습니다
        assert api(client, job_id, "POST", path, json={"names": ["푸린", "이브이"]}).status_code in (404, 405)
    r = api(client, job_id, "POST", "/friends/pick", json={"names": ["푸린", "이브이"]})
    assert r.status_code == 200 and r.json()["state"] == "running"  # 고르면 바로 조사·구성안
    job = wait(client, job_id, "waiting_outline")
    assert card04_names(job) == ["푸린", "이브이"] and job["crewImages"] == {}  # 이제부터 크루 id로 사진을 잇습니다


# ---------- 크루 2·3·4명, 사진 없음·일부·전체 ----------
@pytest.mark.parametrize("count", [2, 3, 4])
@pytest.mark.parametrize("pattern", ["none", "some", "all"])
def test_photos_follow_each_crew_through_reorder(client, count, pattern):
    job_id = start(client)
    crew = DEMO[:count]
    pick(client, job_id, crew)
    with_photo = {"none": [], "some": crew[:1] if count == 2 else crew[::2], "all": crew}[pattern]
    ids = {name: put_photo(client, job_id, crew.index(name) + 1, name) for name in with_photo}
    job = get(client, job_id)
    assert {n: crew_asset(job, n) for n in with_photo} == ids
    # 순서를 거꾸로 다시 고르면 사진이 각 캐릭터를 따라 칸을 옮깁니다
    job = pick(client, job_id, crew[::-1])
    assert slot_assets(job) == [ids.get(n) for n in crew[::-1]] + [None] * (4 - count)
    shown = [s["key"] for s in templates.active_slots(job, "card-04")]
    assert [k for k in SLOTS if k in shown] == SLOTS[:count]
    job = finish(client, job_id)
    spec = next(c for c in job["preview"]["cards"] if c["frame"] == "card-04")["spec"]["images"]
    assert [(spec.get(k) or {}).get("assetId") for k in SLOTS[:count]] == [ids.get(n) for n in crew[::-1]]
    assert job["preview"]["approvalHash"]


def test_deselect_and_reselect_keep_photo_with_character(client):
    job_id = start(client)
    pick(client, job_id, ["푸린", "이브이", "파이리"])
    ids = {n: put_photo(client, job_id, i, n) for i, n in enumerate(["푸린", "이브이", "파이리"], 1)}
    job = pick(client, job_id, ["파이리", "꼬부기"])  # 푸린·이브이 빼고 새 크루
    assert slot_assets(job) == [ids["파이리"], None, None, None]  # 사진 없는 꼬부기 칸에 다른 사진이 끼어들지 않음
    assert crew_asset(job, "푸린") == ids["푸린"]  # 뺀 크루의 사진 기록은 남음
    job = pick(client, job_id, ["이브이", "푸린", "파이리"])  # 다시 넣기
    assert slot_assets(job)[:3] == [ids["이브이"], ids["푸린"], ids["파이리"]]


def test_renamed_crew_keeps_photo_without_double_link(client):
    job_id = start(client)
    pick(client, job_id, ["푸린", "이브이"])
    photo = put_photo(client, job_id, 1, "푸린")
    # 구성안 편집에서 1번 크루 이름을 '토게피'로 고침 → 사진 기록도 토게피로 옮겨 감 (푸린에 겹쳐 남지 않음)
    card = card04(get(client, job_id))
    friends_ = card["fields"]["friends"]
    body = {"role": card["role"], "fields": {"friends": [{**friends_[0], "name": "토게피"}, friends_[1]]},
            "source": card["source"], "itemOrder": {"friends": [0, 1]}}
    r = api(client, job_id, "PUT", "/outline/cards/card-04", json=body)
    assert r.status_code == 200, r.text
    job = r.json()
    assert crew_asset(job, "토게피") == photo and crew_asset(job, "푸린") is None
    # 예전 이름과 새 이름을 함께 골라도 사진은 한 캐릭터에만
    job = pick(client, job_id, ["푸린", "토게피"])
    assert slot_assets(job)[:2] == [None, photo]
    assert sum(1 for a in slot_assets(job) if a == photo) == 1


# ---------- 추천 복원 ----------
def test_step1_photos_are_suggested_for_crew_slots_but_not_photos_of_other_crews(client):
    job_id, step1 = start(client, assets=8)  # 앞 카드 칸부터 추천하므로 넉넉히
    job = pick(client, job_id, ["푸린", "이브이", "파이리"])
    suggested = (job.get("slotSuggestions") or {}).get("card-04") or {}
    assert set(suggested) & set(SLOTS)  # 1단계에서 올린 사진을 크루 칸에 추천 (기존 기능)
    # 이브이에 사진을 넣고 이브이를 빼면, 그 사진은 다른 크루 칸에 추천하지 않습니다
    eevee = put_photo(client, job_id, 2, "이브이")
    job = pick(client, job_id, ["푸린", "파이리"])
    suggested = [s["assetId"] for slots in (job.get("slotSuggestions") or {}).values() for s in slots.values()]
    assert eevee not in suggested and crew_asset(job, "이브이") == eevee
    # 추천은 빈 칸만: 직접 넣은 사진을 덮어쓰지 않음
    pudding = put_photo(client, job_id, 1, "푸린")
    r = api(client, job_id, "POST", "/slot-suggestions/apply", json={})
    job = r.json() if r.status_code == 200 else get(client, job_id)
    assert slot_assets(job)[0] == pudding


def test_removed_or_not_permitted_photo_is_unlinked(client):
    job_id = start(client)
    pick(client, job_id, ["푸린", "이브이"])
    a, b = put_photo(client, job_id, 1, "푸린"), put_photo(client, job_id, 2, "이브이")
    job = api(client, job_id, "PATCH", f"/assets/{a}", json={"rights": "허가 안 됨"}).json()
    assert crew_asset(job, "푸린") is None and slot_assets(job)[0] is None
    job = api(client, job_id, "DELETE", f"/assets/{b}").json()
    assert crew_asset(job, "이브이") is None and slot_assets(job)[1] is None


def test_old_job_without_crew_records_starts_following_on_repick(client):
    job_id = start(client)
    pick(client, job_id, ["푸린", "이브이"])
    a, b = put_photo(client, job_id, 1, "푸린"), put_photo(client, job_id, 2, "이브이")
    # 예전 작업처럼 crewImages 키가 아예 없는 저장 자료
    raw = json.loads(jobs._path(job_id).read_text(encoding="utf-8"))
    raw.pop("crewImages")
    jobs._path(job_id).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    assert get(client, job_id)["crewImages"] is None
    job = pick(client, job_id, ["이브이", "푸린"])  # 다시 고르면 지금 칸의 사진을 크루별로 옮긴 뒤 따라가게 함
    assert slot_assets(job)[:2] == [b, a]
    assert crew_asset(job, "푸린") == a and crew_asset(job, "이브이") == b


# ---------- 사진 칸 배경 제거 모델 (자동 / 고품질) ----------
CUTOUT_STATS = {"format": "PNG", "mode": "RGBA", "width": 800, "height": 800, "transparent": 0.6, "opaque": 0.3, "bbox": [200, 100, 600, 700], "holes": 0.0}


class FakeCutout:
    """기존 배경 제거 API 뒤의 실행만 바꿉니다. fail=True면 실패, gate를 닫아 두면 끝나지 않게 붙잡아 둡니다."""

    def __init__(self, monkeypatch):
        self.calls, self.fail, self.gate = [], False, threading.Event()
        self.gate.set()
        monkeypatch.setattr(jobs.cutout, "run_cutout", self.run)
        models = [{"id": m, "label": m} for m in ("auto", "flat-outline", "isnet-anime", "bria-rmbg")]
        monkeypatch.setattr(jobs.cutout, "status", lambda: {"available": True, "models": models, "reason": ""})

    def run(self, source, target, model):
        self.calls.append(model)
        self.gate.wait(5)
        if self.fail:
            raise jobs.cutout.CutoutError("모델이 피사체를 찾지 못했어요.")
        target.write_bytes(PNG + model.encode())
        return {**CUTOUT_STATS, "model": model, "tried": []}


def asset_of(job, asset_id):
    return next(a for a in job["assets"] if a["id"] == asset_id)


def run_cutout(client, job_id, asset_id, model):
    r = api(client, job_id, "POST", f"/assets/{asset_id}/cutout", json={"model": model})
    assert r.status_code == 202, r.text
    for _ in range(300):
        job = get(client, job_id)
        if asset_of(job, asset_id)["cutout"]["status"] != "processing":
            return job
        time.sleep(0.01)
    raise AssertionError("배경 제거가 끝나지 않음")


def test_cutout_model_choice_is_saved_on_photo_without_touching_approval(client):
    job_id = start(client)
    pick(client, job_id, ["푸린", "이브이"])
    a = put_photo(client, job_id, 1, "푸린")
    assert api(client, job_id, "PATCH", f"/assets/{a}", json={"cutoutModel": "auto"}).status_code == 200
    # 사진이 다른 칸으로 옮겨 가도(크루 순서 변경) 선택은 그 사진을 따라감
    api(client, job_id, "PATCH", f"/assets/{a}", json={"cutoutModel": "bria-rmbg"})
    job = pick(client, job_id, ["이브이", "푸린"])
    assert slot_assets(job)[1] == a and asset_of(job, a)["cutoutModel"] == "bria-rmbg"
    api(client, job_id, "PATCH", f"/assets/{a}", json={"cutoutModel": "auto"})
    job = finish(client, job_id)
    approval = job["preview"]["approvalHash"]
    assert asset_of(job, a)["cutoutModel"] == "auto"
    r = api(client, job_id, "PATCH", f"/assets/{a}", json={"cutoutModel": "bria-rmbg"})
    assert r.status_code == 200 and asset_of(r.json(), a)["cutoutModel"] == "bria-rmbg"
    assert r.json()["state"] == "done" and r.json()["preview"]["approvalHash"] == approval  # 고르기만 해서는 카드가 바뀌지 않음
    for other in ("isnet-anime", "flat-outline", "없는모델"):  # 사진 칸은 자동·고품질 두 가지만
        assert api(client, job_id, "PATCH", f"/assets/{a}", json={"cutoutModel": other}).status_code == 422
    assert asset_of(jobs.load(job_id), a)["cutoutModel"] == "bria-rmbg"  # 새로고침해도 유지


def test_cutout_rerun_failure_keeps_previous_result_and_retry_reaches_card(client, monkeypatch):
    fake = FakeCutout(monkeypatch)
    job_id = start(client)
    pick(client, job_id, ["푸린", "이브이"])
    a = put_photo(client, job_id, 1, "푸린")
    # 자동 → 카드 칸에 배경 제거본
    job = run_cutout(client, job_id, a, "auto")
    first = asset_of(job, a)["cutout"]
    assert first["status"] == "done" and first["model"] == "auto"
    assert job["slotImages"]["card-04"]["friend_image_1"]["variant"] == "cutout"
    # 고품질로 다시 처리하다 실패 → 자동 결과를 그대로 씀
    api(client, job_id, "PATCH", f"/assets/{a}", json={"cutoutModel": "bria-rmbg"})
    fake.fail = True
    job = run_cutout(client, job_id, a, "bria-rmbg")
    failed = asset_of(job, a)["cutout"]
    assert failed["status"] == "failed" and failed["file"] == first["file"] and failed["model"] == "auto"
    assert job["slotImages"]["card-04"]["friend_image_1"]["variant"] == "cutout"
    assert client.get(f"/api/jobs/{job_id}/assets/{a}", params={"variant": "cutout"}).content == PNG + b"auto"
    # 다시 시도 → 고품질 결과가 카드에 들어감
    fake.fail = False
    job = run_cutout(client, job_id, a, "bria-rmbg")
    assert asset_of(job, a)["cutout"]["model"] == "bria-rmbg" and asset_of(job, a)["cutout"]["version"] == 2
    assert fake.calls == ["auto", "bria-rmbg", "bria-rmbg"]
    job = finish(client, job_id)
    spec = next(c for c in job["preview"]["cards"] if c["frame"] == "card-04")["spec"]["images"]["friend_image_1"]
    assert spec["assetId"] == a and spec["variant"] == "cutout"
    assert client.get(f"/api/jobs/{job_id}/assets/{a}", params={"variant": "cutout"}).content == PNG + b"bria-rmbg"


def test_cutout_cannot_run_twice_at_once(client, monkeypatch):
    fake = FakeCutout(monkeypatch)
    fake.gate.clear()
    job_id = start(client)
    pick(client, job_id, ["푸린", "이브이"])
    a = put_photo(client, job_id, 1, "푸린")
    try:
        assert api(client, job_id, "POST", f"/assets/{a}/cutout", json={"model": "auto"}).status_code == 202
        again = api(client, job_id, "POST", f"/assets/{a}/cutout", json={"model": "bria-rmbg"})
        assert again.status_code == 409 and "이미" in again.json()["detail"]
    finally:
        fake.gate.set()
    for _ in range(300):
        if asset_of(get(client, job_id), a)["cutout"]["status"] == "done":
            break
        time.sleep(0.01)
    assert fake.calls == ["auto"]


def test_photo_panel_wiring():
    from pathlib import Path
    static = Path(__file__).resolve().parent.parent / "static"
    app_js, html = (static / "app.js").read_text(encoding="utf-8"), (static / "index.html").read_text(encoding="utf-8")
    assert '["auto", "자동 (사진·그림 판별)"], ["bria-rmbg", "고품질 (느림, 수 분 소요)"]' in app_js
    assert 'job.contentType === "character"' in app_js  # 귀여운 소식 칸에는 모델 선택을 붙이지 않음
    assert "friends/select" not in app_js and "friends/confirm" not in app_js and "crewImagesPanel" not in app_js
    assert 'id="crew-photo-hint"' in html and "친구" not in html


# ---------- 실제 AI 흐름 (가짜 Claude, test_friend_pick.py와 같은 가짜) ----------
def test_ai_flow_reorder_keeps_photos_and_checks_each_once(monkeypatch):
    from app import ai_provider, claude_cli
    from test_friend_pick import Fake

    fake = Fake()
    monkeypatch.setattr(claude_cli, "run", fake)
    monkeypatch.setattr(claude_cli, "status", lambda force=False: {"available": True, "reason": "", "plan": "pro"})
    seen = []

    def identify(self, image_path, topic):
        seen.append(image_path.name)
        return {"suggested": "라이츄", "confidence": "높음", "candidates": ["라이츄"], "evidence": "노란 몸", "calls": []}

    monkeypatch.setattr(ai_provider.AIProvider, "identify_character", identify)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        job_id = client.post("/api/jobs/draft").json()["id"]
        api(client, job_id, "POST", "/start", json={"topic": "피카츄", "contentType": "character", "url": "", "mode": "ai"})
        wait(client, job_id, "waiting_friends")
        assert api(client, job_id, "POST", "/friends/pick", json={"names": ["꼬부기", "라이츄"]}).json()["state"] == "running"
        wait(client, job_id, "waiting_outline")
        raichu = put_photo(client, job_id, 2, "라이츄")
        for _ in range(200):
            if ((get(client, job_id)["slotIdentities"].get("card-04") or {}).get("friend_image_2") or {}).get("status") != "processing":
                break
            time.sleep(0.01)
        assert len(seen) == 1
        r = api(client, job_id, "POST", "/friends/pick", json={"names": ["라이츄", "꼬부기"]})
        assert r.status_code == 200, r.text
        job = wait(client, job_id, "waiting_outline")
        assert card04_names(job) == ["라이츄", "꼬부기"] and slot_assets(job)[:2] == [raichu, None]
        record = job["slotIdentities"]["card-04"]["friend_image_1"]
        assert record["assetId"] == raichu and record["status"] == "suggested" and len(seen) == 1  # 같은 사진은 다시 확인하지 않음
