from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, col, select

from app.db import get_session
from app.deps import get_runner, require_quota
from app.jobs import JobRunner
from app.models import Job, Person, Search, SearchResult
from app.schemas import JobOut, PersonOut, SearchCreate, SearchDetail, SearchOut, SearchStarted
from app.services.monid_client import EP_SEARCH_DESCRIPTION, EP_SEARCH_LINKEDIN

router = APIRouter(prefix="/searches", tags=["searches"])


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=SearchStarted)
def create_search(body: SearchCreate, s: Session = Depends(get_session), runner: JobRunner = Depends(get_runner)):
    require_quota(runner, EP_SEARCH_DESCRIPTION if body.kind == "description" else EP_SEARCH_LINKEDIN)
    search = Search(kind=body.kind, params=body.params())
    s.add(search)
    s.commit()
    s.refresh(search)
    job = runner.start_search(search)
    return SearchStarted(search=SearchOut.model_validate(search, from_attributes=True),
                         job=JobOut.model_validate(job, from_attributes=True))


@router.get("", response_model=list[SearchOut])
def list_searches(limit: int = 50, s: Session = Depends(get_session)):
    rows = s.exec(select(Search).order_by(col(Search.created_at).desc()).limit(min(limit, 200))).all()
    return [SearchOut.model_validate(r, from_attributes=True) for r in rows]


@router.get("/{search_id}", response_model=SearchDetail)
def get_search(search_id: str, s: Session = Depends(get_session)):
    search = s.get(Search, search_id)
    if not search:
        raise HTTPException(404, "Search not found")
    people = s.exec(
        select(Person).join(SearchResult, SearchResult.person_id == Person.id)
        .where(SearchResult.search_id == search_id).order_by(SearchResult.rank)
    ).all()
    job = s.exec(select(Job).where(Job.search_id == search_id).order_by(col(Job.created_at).desc())).first()
    return SearchDetail(
        **SearchOut.model_validate(search, from_attributes=True).model_dump(),
        people=[PersonOut.model_validate(p, from_attributes=True) for p in people],
        job=JobOut.model_validate(job, from_attributes=True) if job else None,
    )
