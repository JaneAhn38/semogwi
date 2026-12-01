r"""인스타그램 게시 연동 테스트 (게시 버튼 화면 없이, 서버 API를 직접 부릅니다).

주의: 실제로 @계정에 게시됩니다. 올라간 뒤 인스타그램에서 직접 지워 주세요.

준비
  1. web\share.bat 으로 서버 + 터널을 켭니다 (cloudflared를 따로 켜지 않음).
  2. 웹앱에서 최종 승인한 작업(데모 아님)을 열고 5단계에서 'ZIP 다운로드'로 semogwi-cards.zip 을 받습니다.
     (PNG 5장을 따로 받아 한 폴더에 둬도 됩니다: semogwi-card-01.png ~ semogwi-card-05.png)

사용법 (저장소 폴더에서)
  py scripts\instagram_test_publish.py --list                       승인된 작업 목록
  py scripts\instagram_test_publish.py <jobId> <ZIP 또는 PNG 폴더>     게시 (확인 질문에 yes 입력)
  옵션: --caption "세모귀 연동 테스트"  --server http://127.0.0.1:8000

표준 라이브러리만 씁니다 (어느 Python으로 실행해도 됨). 토큰은 서버만 갖고 있어 이 스크립트는 몰라도 됩니다.
"""

import argparse
import json
import re
import struct
import sys
import time
import uuid
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
JOBS_DIR = ROOT / "web" / "data" / "jobs"
FRAMES = ("card-01", "card-02", "card-03", "card-04", "card-05")
NAME_RE = re.compile(r"(?<!demo-)(card-0[1-5])\.png$", re.IGNORECASE)
DEFAULT_CAPTION = "세모귀 연동 테스트"
POLL_SECONDS = 2
POLL_LIMIT = 300  # 최대 10분


def say(text=""):
    print(text, flush=True)


def call(server, method, path, body=None, headers=None, timeout=60):
    """(상태 코드, JSON). 서버가 오류를 돌려줘도 JSON을 꺼냅니다."""
    req = Request(server + path, data=body, method=method, headers=headers or {})
    try:
        with urlopen(req, timeout=timeout) as res:
            return res.status, json.loads(res.read().decode("utf-8") or "{}")
    except HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8") or "{}")
        except ValueError:
            return exc.code, {}


def png_size(data):
    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    return struct.unpack(">II", data[16:24])


def load_images(source: Path) -> dict:
    found = {}
    if source.is_file() and source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as z:
            for name in z.namelist():
                m = NAME_RE.search(name.replace("\\", "/").rsplit("/", 1)[-1])
                if m:
                    found.setdefault(m.group(1).lower(), []).append((name, z.read(name)))
    elif source.is_dir():
        for path in sorted(source.glob("*.png")):
            m = NAME_RE.search(path.name)
            if m:
                found.setdefault(m.group(1).lower(), []).append((path.name, path.read_bytes()))
    else:
        sys.exit(f"[오류] ZIP 파일이나 PNG 폴더가 아니에요: {source}")
    images = {}
    for frame in FRAMES:
        items = found.get(frame, [])
        if not items:
            sys.exit(f"[오류] {frame} 이미지가 없어요. semogwi-{frame}.png 이름으로 넣어 주세요. (데모 PNG는 게시할 수 없어요)")
        if len(items) > 1:
            sys.exit(f"[오류] {frame} 이미지가 여러 개예요: {', '.join(n for n, _ in items)}")
        name, data = items[0]
        if png_size(data) != (1080, 1350):
            sys.exit(f"[오류] {name}: 1080×1350 PNG가 아니에요.")
        images[frame] = data
    return images


def multipart(fields: dict, files: dict):
    boundary = f"----semogwi{uuid.uuid4().hex}"
    out = []
    for key, value in fields.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'.encode() + value.encode("utf-8") + b"\r\n")
    for key, data in files.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{key}.png"\r\n'
                   f"Content-Type: image/png\r\n\r\n".encode() + data + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={boundary}"


def list_jobs():
    rows = []
    for path in JOBS_DIR.glob("*/job.json"):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        preview = job.get("preview") or {}
        if job.get("demo") or not preview.get("approved"):
            continue
        topic = job.get("topic") or ((job.get("input") or {}).get("topic")) or ""
        rows.append((path.stat().st_mtime, job.get("id") or path.parent.name, job.get("contentType", ""), topic))
    if not rows:
        say("승인된(데모 아닌) 작업이 없어요. 웹앱에서 카드뉴스를 만들고 최종 승인해 주세요.")
        return
    say("최종 승인된 작업 (최근 순):")
    for mtime, job_id, kind, topic in sorted(rows, reverse=True):
        say(f"  {job_id}  [{kind}] {topic}  ({time.strftime('%Y-%m-%d %H:%M', time.localtime(mtime))})")


def main():
    parser = argparse.ArgumentParser(description="인스타그램 게시 연동 테스트 (실제로 게시됩니다)")
    parser.add_argument("job_id", nargs="?")
    parser.add_argument("images", nargs="?", help="semogwi-cards.zip 또는 PNG 5장이 있는 폴더")
    parser.add_argument("--caption", default=DEFAULT_CAPTION)
    parser.add_argument("--server", default="http://127.0.0.1:8000")
    parser.add_argument("--list", action="store_true", help="승인된 작업 목록")
    args = parser.parse_args()
    server = args.server.rstrip("/")

    if args.list:
        return list_jobs()
    if not args.job_id or not args.images:
        parser.error("jobId와 이미지(ZIP 또는 폴더)를 같이 적어 주세요. 작업 목록은 --list")

    images = load_images(Path(args.images).expanduser())
    say(f"이미지 5장 확인: {', '.join(FRAMES)} (1080×1350 PNG)")

    try:
        code, job = call(server, "GET", f"/api/jobs/{args.job_id}")
    except URLError:
        sys.exit(f"[오류] 서버({server})에 연결하지 못했어요. web\\share.bat을 먼저 켜 주세요.")
    if code != 200:
        sys.exit(f"[오류] 작업을 찾지 못했어요: {args.job_id}")
    approval = (job.get("preview") or {}).get("approvalHash") or ""
    say(f"작업: {job.get('topic', '')} · 데모={bool(job.get('demo'))} · 승인={bool((job.get('preview') or {}).get('approved'))}")

    _, status = call(server, "GET", f"/api/instagram/status?jobId={args.job_id}")
    say(f"인스타그램: connected={status.get('connected')} username=@{status.get('username', '')} reason={status.get('reason') or '-'}")
    if not status.get("canPublish"):
        sys.exit(f"[중단] 지금은 게시할 수 없어요 (reason={status.get('reason')}). 위 상태를 확인해 주세요.")

    say()
    say(f"@{status.get('username')} 계정에 실제로 게시돼요. 캡션: {args.caption!r}")
    if input("계속하려면 yes 를 입력하세요: ").strip().lower() != "yes":
        sys.exit("취소했어요.")

    request_id = f"test-{uuid.uuid4().hex}"  # 다시 보낼 때도 같은 값 → 두 번 게시되지 않음
    body, ctype = multipart({"jobId": args.job_id, "approvalHash": approval, "requestId": request_id, "caption": args.caption}, images)
    result = None
    for attempt in range(3):
        try:
            result = call(server, "POST", "/api/instagram/publish", body, {"Content-Type": ctype}, timeout=120)
            break
        except URLError:
            say(f"  요청이 끊겼어요. 같은 requestId로 다시 보내요 ({attempt + 1}/3)")
            time.sleep(2)
    if result is None:
        sys.exit("[오류] 게시 요청을 보내지 못했어요.")
    code, started = result
    if code not in (200, 202):
        detail = started.get("detail") or {}
        sys.exit(f"[거절] {code} {detail.get('code', '')}: {detail.get('message', started)}")
    publish_id = started["publishId"]
    say(f"게시 시작: publishId={publish_id}")

    last = ""
    for _ in range(POLL_LIMIT):
        _, record = call(server, "GET", f"/api/instagram/publish/{publish_id}")
        if record.get("status") != last:
            last = record.get("status", "")
            say(f"  상태: {last}")
        if record.get("done"):
            say()
            if record.get("success"):
                say(f"[성공] 게시물 ID {record.get('mediaId')}")
                say(f"       링크 {record.get('permalink') or '(주소를 받지 못함 — 인스타그램 앱에서 확인)'}")
                say("       테스트가 끝나면 인스타그램에서 게시물을 직접 지워 주세요.")
            else:
                error = record.get("error") or {}
                say(f"[실패] {error.get('code')}: {error.get('message')}")
                if error.get("meta"):
                    say(f"       Meta 원본 오류: {json.dumps(error['meta'], ensure_ascii=False)}")
            return
        time.sleep(POLL_SECONDS)
    say(f"[확인 필요] 10분이 지나도 끝나지 않았어요. 나중에 {server}/api/instagram/publish/{publish_id} 를 열어 보세요.")


if __name__ == "__main__":
    main()
