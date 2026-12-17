from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from app import quota
from app.db import get_session
from app.models import Job
from app.schemas import JobOut

router = APIRouter(tags=["system"])


@router.get("/health")
def health(request: Request) -> dict:
    st = request.app.state.settings
    return {
        "ok": True,
        "monid_key_configured": bool(st.monid_api_key),
        "claude_code_model": st.claude_code_model,
    }


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, s: Session = Depends(get_session)):
    job = s.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return JobOut.model_validate(job, from_attributes=True)


@router.get("/usage")
def usage(request: Request) -> dict:
    return quota.summary(request.app.state.engine)
