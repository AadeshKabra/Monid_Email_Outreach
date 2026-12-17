from fastapi import HTTPException, Request

from app import quota
from app.jobs import JobRunner


def get_runner(request: Request) -> JobRunner:
    return request.app.state.runner


def require_quota(runner: JobRunner, endpoint: str) -> None:
    """Fail fast (before creating a job) when Monid can't be called right now."""
    if runner.source is None:
        raise HTTPException(503, detail={"code": "auth", "message": "MONID_API_KEY is not set in backend/.env"})
    if quota.remaining(runner.engine, endpoint) <= 0:
        raise HTTPException(429, detail={
            "code": "quota_exhausted",
            "message": "Today's free Monid quota for this tool is used up; it resets at 00:00 UTC.",
        })
