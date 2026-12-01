"""귀여운 소식 설정 자료 보관함 API (app/news_library.py). main.py와 충돌하지 않게 라우트를 이 파일에 둡니다.

main.py는 이 router를 정적 파일 mount보다 먼저 include_router로 연결합니다 (mount("/")가 뒤의 경로를 모두 가리기 때문).
AI를 부르지 않습니다. 저장·덮어쓰기는 지금 작업의 설정 자료와 이미지를 그대로 복사합니다 (화면이 먼저 설정을 저장한 뒤 부름).
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import jobs, news_library

router = APIRouter()


class NameBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(default="", max_length=200)


def _job(job_id: str) -> dict:
    job = jobs.load(job_id)
    if job is None:
        raise HTTPException(404, "작업을 찾을 수 없어요")
    return job


def _call(fn, *args):
    try:
        return fn(*args)
    except KeyError:
        raise HTTPException(404, "저장한 설정 자료를 찾을 수 없어요")
    except (news_library.LibraryError, jobs.JobConflict) as e:
        raise HTTPException(409, str(e))


@router.get("/api/news-library")
async def news_library_items():
    """저장한 설정 자료(최근 수정 순)와 팀 예시(읽기 전용) 목록."""
    return {"items": news_library.items()}


@router.post("/api/jobs/{job_id}/news-library", status_code=201)
async def save_news_setting(job_id: str, body: NameBody):
    """지금 입력 내용을 새 자료로 저장 ('저장' · '다른 이름으로 저장'). 필수 칸이 비어 있어도 초안으로 저장합니다."""
    item = _call(news_library.save_new, _job(job_id), body.name)
    return {"item": item, "items": news_library.items()}


@router.put("/api/jobs/{job_id}/news-library/{save_id}")
async def overwrite_news_setting(job_id: str, save_id: str):
    """기존 자료를 지금 입력 내용으로 덮어씁니다 (이름·처음 저장한 날짜는 그대로)."""
    item = _call(news_library.overwrite, save_id, _job(job_id))
    return {"item": item, "items": news_library.items()}


@router.patch("/api/news-library/{save_id}")
async def rename_news_setting(save_id: str, body: NameBody):
    """자료 이름만 바꿉니다. 카드뉴스 제목과 이미지는 그대로입니다."""
    item = _call(news_library.rename, save_id, body.name)
    return {"item": item, "items": news_library.items()}


@router.delete("/api/news-library/{save_id}")
async def delete_news_setting(save_id: str):
    _call(news_library.delete, save_id)
    return {"items": news_library.items()}


@router.post("/api/jobs/{job_id}/news-library/{save_id}/load")
async def load_news_setting(job_id: str, save_id: str):
    """저장한 자료(또는 팀 예시)를 시작 전 작업에 불러옵니다. 첨부 이미지도 복원합니다."""
    return _call(news_library.load_into, job_id, save_id)
