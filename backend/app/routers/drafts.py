from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel import Session, col, select

from app.db import get_session
from app.models import Draft, Person, SentEmail, utcnow
from app.schemas import DraftCreate, DraftOut, DraftUpdate, ProfileIn, ProfileOut
from app.services import drafter
from app.services.llm import LLMUnavailableError

router = APIRouter(tags=["drafts"])


def draft_out(d: Draft, p: Person, sent: SentEmail | None = None) -> DraftOut:
    compose = None
    if d.channel == "email" and p.email:
        compose = "https://mail.google.com/mail/?" + urlencode(
            {"view": "cm", "fs": "1", "to": p.email, "su": d.subject or "", "body": d.body})
    return DraftOut(
        **d.model_dump(), char_count=len(d.body), compose_url=compose,
        linkedin_url=p.linkedin_url if d.channel == "linkedin" else None,
        sent_at=sent.sent_at if sent else None,
        sent_to=sent.to_email if sent else None,
        gmail_thread_id=sent.gmail_thread_id if sent else None,
    )


def _sent_for(s: Session, draft_ids: list[str]) -> dict[str, SentEmail]:
    if not draft_ids:
        return {}
    rows = s.exec(select(SentEmail).where(col(SentEmail.draft_id).in_(draft_ids))
                  .order_by(col(SentEmail.sent_at))).all()
    return {r.draft_id: r for r in rows}  # latest send wins


def _out(d: Draft, p: Person, s: Session | None = None) -> DraftOut:
    return draft_out(d, p, _sent_for(s, [d.id]).get(d.id) if s else None)


def _person_or_404(s: Session, person_id: str) -> Person:
    p = s.get(Person, person_id)
    if not p:
        raise HTTPException(404, "Person not found")
    return p


# ---- profile ---------------------------------------------------------------------


@router.get("/profile", response_model=ProfileOut)
def get_profile(request: Request):
    text = drafter.read_profile(request.app.state.settings.profile_path)
    return ProfileOut(text=text, configured=drafter.profile_configured(text))


@router.put("/profile", response_model=ProfileOut)
def put_profile(body: ProfileIn, request: Request):
    request.app.state.settings.profile_path.write_text(body.text, encoding="utf-8")
    return ProfileOut(text=body.text, configured=drafter.profile_configured(body.text))


# ---- drafts ----------------------------------------------------------------------


@router.post("/people/{person_id}/drafts", status_code=status.HTTP_201_CREATED, response_model=DraftOut)
def create_draft(person_id: str, body: DraftCreate, request: Request, s: Session = Depends(get_session)):
    """Generate a draft now (Claude Code usually answers in 5-20 s). Sync route: runs in a worker thread."""
    p = _person_or_404(s, person_id)
    settings = request.app.state.settings
    profile = drafter.read_profile(settings.profile_path)
    try:
        out = drafter.generate(request.app.state.llm, p, profile, body.channel, body.tone, body.notes)
    except LLMUnavailableError as err:
        code = "llm_limit" if err.limit_reached else "llm_unavailable"
        raise HTTPException(503, detail={"code": code, "message": str(err)})
    except drafter.DraftQualityError as err:
        raise HTTPException(502, detail={"code": "draft_quality", "message": str(err)})

    d = Draft(person_id=p.id, channel=body.channel, subject=getattr(out, "subject", None),
              body=out.body.strip(), tone=body.tone, notes=body.notes, model=settings.claude_code_model)
    s.add(d)
    s.commit()
    s.refresh(d)
    return _out(d, p)


@router.get("/people/{person_id}/drafts", response_model=list[DraftOut])
def list_drafts(person_id: str, channel: str | None = None, s: Session = Depends(get_session)):
    p = _person_or_404(s, person_id)
    q = select(Draft).where(Draft.person_id == person_id)
    if channel:
        q = q.where(Draft.channel == channel)
    drafts = s.exec(q.order_by(col(Draft.created_at).desc())).all()
    sent = _sent_for(s, [d.id for d in drafts])
    return [draft_out(d, p, sent.get(d.id)) for d in drafts]


@router.patch("/drafts/{draft_id}", response_model=DraftOut)
def update_draft(draft_id: str, body: DraftUpdate, s: Session = Depends(get_session)):
    d = s.get(Draft, draft_id)
    if not d:
        raise HTTPException(404, "Draft not found")
    if body.subject is not None and d.channel == "email":
        d.subject = body.subject
    if body.body is not None:
        d.body = body.body
    if _sent_for(s, [d.id]):
        raise HTTPException(409, detail={"code": "already_sent",
                                         "message": "This version was already sent; regenerate to write a new one."})
    d.edited, d.updated_at = True, utcnow()
    s.add(d)
    s.commit()
    s.refresh(d)
    return _out(d, s.get(Person, d.person_id), s)


@router.delete("/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(draft_id: str, s: Session = Depends(get_session)):
    d = s.get(Draft, draft_id)
    if not d:
        raise HTTPException(404, "Draft not found")
    if _sent_for(s, [d.id]):
        raise HTTPException(409, detail={"code": "already_sent",
                                         "message": "Sent versions are kept as a record and can't be deleted."})
    s.delete(d)
    s.commit()
