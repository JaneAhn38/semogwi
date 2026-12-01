"""인스타그램 게시글 본문·해시태그 생성 API (app/instagram_caption.py). main.py와 충돌하지 않게 라우트를 이 파일에 둡니다.

- POST /api/jobs/{job_id}/instagram/caption: 최종 승인한 작업에서만. 실제 AI 작업은 AI를 한 번 부르고, 데모 작업은 규칙 문구.
- 같은 작업에 생성이 겹치지 않게 막습니다 (화면에서도 버튼을 막지만, 탭 두 개 등에서 겹칠 수 있음).
- 결과는 작업 파일에 저장하지 않습니다 (본문·해시태그 초안은 화면이 작업별로 브라우저에 저장). AI 호출 기록만 작업에 남깁니다.
- 인스타그램 인증·게시는 여기서 하지 않습니다 (파트너의 instagram-api).
"""

import asyncio

from fastapi import APIRouter, HTTPException

from . import instagram_caption, jobs
from .claude_cli import AIError

router = APIRouter()
_running: set[str] = set()  # 생성 중인 작업 id


@router.post("/api/jobs/{job_id}/instagram/caption")
async def instagram_caption_generate(job_id: str):
    job = jobs.load(job_id)
    if job is None:
        raise HTTPException(404, "작업을 찾을 수 없어요")
    if job_id in _running:
        raise HTTPException(409, "이미 게시글을 만들고 있어요. 잠시만 기다려 주세요")
    _running.add(job_id)
    try:
        result = await asyncio.to_thread(instagram_caption.generate, job)
    except instagram_caption.CaptionError as e:
        raise HTTPException(409, str(e))
    except AIError as e:
        raise HTTPException(502, f"AI 게시글을 만들지 못했어요: {e.message} 직접 입력하거나 다시 시도해 주세요")
    finally:
        _running.discard(job_id)
    calls = result.pop("calls")
    if calls:
        # AI 사용 기록은 다른 AI 호출과 같은 자리(aiCalls·aiUsage)에 남깁니다
        latest = jobs.load(job_id)
        if latest is not None:
            jobs._record_calls(latest, calls)
            jobs.save(latest)
    return result
