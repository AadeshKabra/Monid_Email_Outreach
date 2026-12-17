from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, col, func, or_, select

from app.db import get_session
from app.deps import get_runner, require_quota
from app.jobs import JobRunner
from app.models import Draft, Job, Person, utcnow
from app.schemas import ContactedIn, EnrichResponse, JobOut, PeopleStats, PersonOut, PersonPage
from app.services.monid_client import EP_ENRICH_EMAIL

router = APIRouter(prefix="/people", tags=["people"])


def _person_or_404(s: Session, person_id: str) -> Person:
    p = s.get(Person, person_id)
    if not p:
        raise HTTPException(404, "Person not found")
    return p


def _out(p: Person) -> PersonOut:
    return PersonOut.model_validate(p, from_attributes=True)


@router.get("", response_model=PersonPage)
def list_people(
    q: Optional[str] = None,
    filter: Literal["all", "contacted", "not_contacted", "has_email"] = "all",
    limit: int = 50,
    offset: int = 0,
    s: Session = Depends(get_session),
):
    query = select(Person)
    if q:
        like = f"%{q}%"
        query = query.where(or_(col(Person.name).ilike(like), col(Person.company).ilike(like),
                                col(Person.title).ilike(like), col(Person.email).ilike(like)))
    if filter == "contacted":
        query = query.where(col(Person.contacted_at).is_not(None))
    elif filter == "not_contacted":
        query = query.where(col(Person.contacted_at).is_(None))
    elif filter == "has_email":
        query = query.where(Person.email_status == "found")
    total = s.exec(select(func.count()).select_from(query.subquery())).one()
    rows = s.exec(query.order_by(col(Person.updated_at).desc()).offset(offset).limit(min(limit, 200))).all()
    counts = dict(s.exec(
        select(Draft.person_id, func.count()).where(col(Draft.person_id).in_([p.id for p in rows]))
        .group_by(Draft.person_id)
    ).all()) if rows else {}
    items = [_out(p).model_copy(update={"draft_count": counts.get(p.id, 0)}) for p in rows]
    return PersonPage(items=items, total=total)


@router.get("/stats", response_model=PeopleStats)
def people_stats(s: Session = Depends(get_session)):
    def count(*where) -> int:
        return s.exec(select(func.count()).select_from(Person).where(*where)).one()

    return PeopleStats(
        total=count(),
        with_email=count(Person.email_status == "found"),
        contacted=count(col(Person.contacted_at).is_not(None)),
        with_drafts=s.exec(select(func.count(func.distinct(Draft.person_id)))).one(),
    )


@router.get("/{person_id}", response_model=PersonOut)
def get_person(person_id: str, s: Session = Depends(get_session)):
    return _out(_person_or_404(s, person_id))


@router.post("/{person_id}/enrich", response_model=EnrichResponse)
def enrich_person(person_id: str, force: bool = False, s: Session = Depends(get_session),
                  runner: JobRunner = Depends(get_runner)):
    """Find a work email. Answers from the cache when this person was already looked up,
    unless force=true (which spends quota again)."""
    p = _person_or_404(s, person_id)
    if p.email_status in ("found", "not_found") and not force:
        return EnrichResponse(person=_out(p), job=None, cached=True)
    if not p.linkedin_url:
        raise HTTPException(422, "This person has no LinkedIn URL to look up")
    if p.email_status != "pending":
        require_quota(runner, EP_ENRICH_EMAIL)
    job = runner.start_enrich(person_id)
    s.refresh(p)
    return EnrichResponse(person=_out(p), job=JobOut.model_validate(job, from_attributes=True), cached=False)


@router.post("/{person_id}/contacted", response_model=PersonOut)
def mark_contacted(person_id: str, body: ContactedIn, s: Session = Depends(get_session)):
    p = _person_or_404(s, person_id)
    p.contacted_at, p.contacted_via, p.updated_at = utcnow(), body.via, utcnow()
    s.add(p)
    s.commit()
    s.refresh(p)
    return _out(p)


@router.delete("/{person_id}/contacted", response_model=PersonOut)
def unmark_contacted(person_id: str, s: Session = Depends(get_session)):
    p = _person_or_404(s, person_id)
    p.contacted_at, p.contacted_via = None, None
    s.add(p)
    s.commit()
    s.refresh(p)
    return _out(p)


@router.get("/{person_id}/jobs", response_model=list[JobOut])
def person_jobs(person_id: str, s: Session = Depends(get_session)):
    rows = s.exec(select(Job).where(Job.person_id == person_id).order_by(col(Job.created_at).desc())).all()
    return [JobOut.model_validate(j, from_attributes=True) for j in rows]
