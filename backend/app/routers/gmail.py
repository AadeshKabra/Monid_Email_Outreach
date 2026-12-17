"""Connect a Gmail account (OAuth) and send email drafts through it."""

import time
from datetime import datetime, time as dtime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, func, select

from app.db import get_session
from app.models import Draft, GmailAccount, Person, SentEmail, utcnow
from app.routers.drafts import draft_out
from app.schemas import DraftOut, GmailStatus
from app.services.gmail import GmailError, GmailReauthRequired, GoogleClient, PendingAuth, build_message

router = APIRouter(tags=["gmail"])

PENDING_TTL = 600  # seconds a sign-in may take


def _google(request: Request) -> GoogleClient:
    g = request.app.state.google
    if g is None:
        raise HTTPException(503, detail={"code": "gmail_not_configured",
                                         "message": "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env"})
    return g


def _sent_today(s: Session) -> int:
    start = datetime.combine(utcnow().date(), dtime.min, tzinfo=timezone.utc)
    return s.exec(select(func.count()).select_from(SentEmail).where(SentEmail.sent_at >= start)).one()


def _frontend(request: Request, **params: str) -> RedirectResponse:
    base = request.app.state.settings.frontend_origin.rstrip("/")
    return RedirectResponse(f"{base}/profile?{urlencode(params)}", status_code=303)


# ---- status & connection -----------------------------------------------------------


@router.get("/gmail/status", response_model=GmailStatus)
def gmail_status(request: Request, s: Session = Depends(get_session)):
    st = request.app.state.settings
    acct = s.get(GmailAccount, 1)
    return GmailStatus(
        configured=request.app.state.google is not None, connected=acct is not None,
        email=acct.email if acct else None, connected_at=acct.connected_at if acct else None,
        sent_today=_sent_today(s), daily_limit=st.gmail_daily_send_limit, redirect_uri=st.google_redirect_uri,
    )


@router.get("/auth/google/start")
def google_start(request: Request):
    """Browser navigates here; we bounce it to Google's consent screen."""
    url, pending = _google(request).start()
    store: dict[str, PendingAuth] = request.app.state.oauth_pending
    now = time.time()
    for k in [k for k, v in store.items() if now - v.created > PENDING_TTL]:
        del store[k]
    store[pending.state] = pending
    return RedirectResponse(url, status_code=307)


@router.get("/auth/google/callback")
def google_callback(request: Request, state: str = "", code: str = "", error: str = "",
                    s: Session = Depends(get_session)):
    """Google redirects here after consent; we store the tokens and return to the app."""
    pending = request.app.state.oauth_pending.pop(state, None)
    if error:
        return _frontend(request, gmail_error="Google sign-in was cancelled" if error == "access_denied" else error)
    if not pending or time.time() - pending.created > PENDING_TTL:
        return _frontend(request, gmail_error="Sign-in link expired or was already used. Try connecting again.")
    try:
        tokens = _google(request).exchange(code, pending.verifier)
    except GmailError as err:
        return _frontend(request, gmail_error=str(err))

    acct = s.get(GmailAccount, 1) or GmailAccount(refresh_token=tokens.refresh_token or "")
    acct.email, acct.refresh_token = tokens.email, tokens.refresh_token or acct.refresh_token
    acct.access_token, acct.expires_at, acct.scope = tokens.access_token, tokens.expires_at, tokens.scope
    acct.connected_at = utcnow()
    s.add(acct)
    s.commit()
    return _frontend(request, gmail="connected")


@router.post("/gmail/disconnect", response_model=GmailStatus)
def gmail_disconnect(request: Request, s: Session = Depends(get_session)):
    acct = s.get(GmailAccount, 1)
    if acct:
        if request.app.state.google:
            request.app.state.google.revoke(acct.refresh_token)
        s.delete(acct)
        s.commit()
    return gmail_status(request, s)


# ---- sending -------------------------------------------------------------------------


def _fresh_token(google: GoogleClient, acct: GmailAccount, s: Session, force: bool = False) -> str:
    if force or not acct.access_token or acct.expires_at <= time.time():
        t = google.refresh(acct.refresh_token)
        acct.access_token, acct.expires_at = t.access_token, t.expires_at
        s.add(acct)
        s.commit()
    return acct.access_token


def _http_error(err: GmailError) -> HTTPException:
    status = {"gmail_reauth": 401, "gmail_rate_limited": 429}.get(err.code, 502)
    return HTTPException(status, detail={"code": err.code, "message": str(err)})


@router.post("/drafts/{draft_id}/send", response_model=DraftOut)
def send_draft(draft_id: str, request: Request, s: Session = Depends(get_session)):
    """Send this email draft (as saved) to the person's address through the connected Gmail account."""
    google = _google(request)
    d = s.get(Draft, draft_id)
    if not d:
        raise HTTPException(404, "Draft not found")
    p = s.get(Person, d.person_id)
    if d.channel != "email":
        raise HTTPException(422, detail={"code": "not_email", "message": "Only email drafts can be sent."})
    if not p.email:
        raise HTTPException(422, detail={"code": "no_address", "message": "Find this person's email first."})
    if not (d.subject or "").strip() or not d.body.strip():
        raise HTTPException(422, detail={"code": "empty", "message": "Subject and body can't be empty."})
    if s.exec(select(SentEmail).where(SentEmail.draft_id == d.id)).first():
        raise HTTPException(409, detail={"code": "already_sent", "message": "This version was already sent."})
    limit = request.app.state.settings.gmail_daily_send_limit
    if _sent_today(s) >= limit:
        raise HTTPException(429, detail={"code": "send_limit",
                                         "message": f"Daily send limit reached ({limit}). It resets at midnight UTC."})
    acct = s.get(GmailAccount, 1)
    if not acct:
        raise HTTPException(409, detail={"code": "gmail_not_connected", "message": "Connect Gmail first."})

    raw = build_message(p.email, d.subject, d.body)
    try:
        try:
            result = google.send(_fresh_token(google, acct, s), raw)
        except GmailReauthRequired:
            # Access token rejected early (revoked or clock skew): refresh once, then retry.
            result = google.send(_fresh_token(google, acct, s, force=True), raw)
    except GmailReauthRequired as err:
        s.delete(acct)  # the refresh token is dead; make the UI show "Connect Gmail" again
        s.commit()
        raise _http_error(err)
    except GmailError as err:
        raise _http_error(err)

    sent = SentEmail(draft_id=d.id, person_id=p.id, from_email=acct.email, to_email=p.email,
                     subject=d.subject, body=d.body, gmail_message_id=result["id"],
                     gmail_thread_id=result.get("threadId"))
    p.contacted_at, p.contacted_via, p.updated_at = utcnow(), "email", utcnow()
    s.add_all([sent, p])
    s.commit()
    s.refresh(d)
    s.refresh(sent)
    return draft_out(d, p, sent)
