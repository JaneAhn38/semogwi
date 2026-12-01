"""인스타그램 게시 화면 (feature/instagram-ui, 2026-11-30). 실제 API 없이 Mock 어댑터만 씁니다. 브라우저 동작은 별도 렌더링 테스트로 확인합니다."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

STATIC = Path(__file__).resolve().parent.parent / "static"
JS = (STATIC / "instagram.js").read_text(encoding="utf-8")
CSS = (STATIC / "instagram.css").read_text(encoding="utf-8")
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
APP = (STATIC / "app.js").read_text(encoding="utf-8")


def test_button_sits_next_to_downloads_and_starts_disabled():
    download = INDEX[INDEX.index('<section id="download"'):INDEX.index("</section>", INDEX.index('<section id="download"'))]
    button = re.search(r'<button id="instagram-open"[^>]*>', download)
    assert button and "disabled" in button.group(0) and 'aria-haspopup="dialog"' in button.group(0)
    assert download.index('id="download-zip"') < download.index('id="instagram-open"')  # ZIP 받기 옆
    # 새 파일로 분리: app.js 다음에 읽어 SemogwiCards를 씀
    assert INDEX.index("/app.js?v=") < INDEX.index("/instagram.js?v=") and "/instagram.css?v=" in INDEX


def test_static_files_are_served_under_csp():
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        for path, kind in (("/instagram.js", "javascript"), ("/instagram.css", "css")):
            r = client.get(path)
            assert r.status_code == 200 and kind in r.headers["content-type"]
        csp = client.get("/").headers["content-security-policy"]
        assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "blob:" in csp  # 미리보기는 blob: 이미지


def test_only_finished_and_approved_cards_are_exposed():
    bridge = APP[APP.index("function finishedJob()"):APP.index("function notifyCards()")]
    assert 'job.state !== "done"' in bridge and "!job.preview.approved" in bridge
    assert "canvasBlob(frame)" in bridge  # 다운로드 PNG와 같은 캔버스 (다시 그리지 않음)
    assert "notifyCards();" in APP[APP.index("async function renderJob()"):APP.index("function resetToForm()")]
    assert "notifyCards();" in APP[APP.index("function resetToForm()"):APP.index("function resetToForm()") + 2000]


def test_mock_is_default_and_never_real_publish():
    assert 'mode: "mock"' in JS and "window.SemogwiInstagramApi || MockInstagramApi" in JS
    publish = JS[JS.index("function publish()"):JS.index("function mockPublish()")]
    assert "if (!isLive()) return;" in publish  # 실제 API가 없으면 게시하지 않음
    assert "실제 인스타그램에는 올라가지 않았어요" in JS and "Mock · 실제 연결 아님" in JS and "실제 인스타그램 계정이 아니에요" in JS
    # 서버 호출은 AI 게시글 생성 하나뿐 (계정 연결·게시는 파트너의 어댑터가 맡음)
    assert re.findall(r"fetch\(`([^`]*)`", JS) == ["/api/jobs/${encodeURIComponent(job.id)}/instagram/caption"]
    assert JS.count("fetch(") == 1


def test_no_secrets_in_frontend_and_drafts_are_per_job():
    lowered = JS.lower()
    for word in ("access_token", "accesstoken", "api_key", "apikey", "client_secret", "authorization", "bearer"):
        assert word not in lowered, word
    stored = re.findall(r"localStorage\.setItem\(([^,]+),", JS)
    assert stored == ["DRAFT_PREFIX + jobId", "recordKey(record.mode"]  # 작업별 초안과 게시 요청 기록(requestId 등)뿐
    assert 'DRAFT_PREFIX = "semogwi.instagram.draft."' in JS
    assert "sessionStorage" not in JS and "document.cookie" not in JS


def test_modal_order_and_style_follow_semogwi():
    order = ["인스타그램 게시", "인스타그램 계정 연결", "게시할 카드뉴스", "게시글 본문", "AI 본문 생성", "해시태그", "본문 + 해시태그 복사",
             "인스타그램에 게시하기", "ui.status"]
    body = JS[JS.index("ui.dialog.append("):JS.index('ui.dialog.addEventListener("close"')]
    positions = [body.index(word) if word in body else JS.index(word) for word in order[:1]] + [body.index(w) for w in order[1:] if w in body]
    assert positions == sorted(positions)
    assert "aspect-ratio: 4 / 5" in CSS and "overflow-y: auto" in CSS and "var(--pink" in CSS and "var(--font-display)" in CSS


def test_publish_contract_has_approval_hash_and_request_id():
    """합의한 어댑터 규격: publish({ jobId, approvalHash, requestId, images, caption, onProgress })."""
    call = JS[JS.index("result = await adapter.publish({"):JS.index("onProgress: (text)", JS.index("result = await adapter.publish({"))]
    for key in ("jobId: record.jobId", "approvalHash: record.approvalHash", "requestId: record.requestId", "images", "caption: record.caption"):
        assert key in call, key
    run = JS[JS.index("async function runPublish(mock)"):JS.index("function staleMessage(")]
    assert run.index("if (busy) return;") < run.index("busy = true;")  # 중복 클릭: 첫 줄에서 막음
    assert run.index("newRequestId()") < run.index("await collectImages(record)") < run.index("adapter.publish(")  # 보내기 전에 기록
    assert "unsettled(previous)" in run and "record = previous;" in run  # 결과 모르는 요청은 같은 requestId 재사용
    assert "crypto.randomUUID()" in JS
    images = JS[JS.index("async function collectImages(record)"):JS.index("function modeOf(")]
    assert images.count("check();") == 2 and "job.approvalHash !== record.approvalHash" in images  # 이미지 추출 전후 확인
    for code in ("stale_approval", "publish_in_progress", "httpStatus === 409"):
        assert code in JS
    assert "if (!mock && job.demo)" in run  # 데모 작업 실제 게시 차단 유지
