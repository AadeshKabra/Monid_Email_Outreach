import base64
import json
import time
from email import message_from_bytes
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.main import create_app
from app.models import Draft, GmailAccount, Person, SentEmail
from app.services.gmail import SCOPE_SEND, GoogleClient


def id_token(email: str) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'none'})}.{enc({'email': email})}.sig"


class FakeGoogle:
    """Answers Google's token, send and revoke endpoints; records every call."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.scope = f"openid email {SCOPE_SEND}"
        self.refresh_error: str | None = None
        self.send_statuses: list[int] = []  # statuses to answer before succeeding

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            self.calls.append(("token", form))
            if form["grant_type"] == "authorization_code":
                return httpx.Response(200, json={
                    "access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3599,
                    "scope": self.scope, "id_token": id_token("me@gmail.com")})
            if self.refresh_error:
                return httpx.Response(400, json={"error": self.refresh_error})
            return httpx.Response(200, json={"access_token": "at-2", "expires_in": 3599, "scope": self.scope})
        if url.startswith("https://gmail.googleapis.com"):
            body = json.loads(req.content)
            self.calls.append(("send", {"auth": req.headers["authorization"], "raw": body["raw"]}))
            if self.send_statuses:
                return httpx.Response(self.send_statuses.pop(0), json={"error": {"message": "nope"}})
            return httpx.Response(200, json={"id": "msg-1", "threadId": "thr-1", "labelIds": ["SENT"]})
        if url.startswith("https://oauth2.googleapis.com/revoke"):
            self.calls.append(("revoke", {}))
            return httpx.Response(200)
        return httpx.Response(404)

    def sends(self):
        return [c for kind, c in self.calls if kind == "send"]


@pytest.fixture
def fake():
    return FakeGoogle()


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "profile.md").write_text("A student.", encoding="utf-8")
    return Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}",
                    monid_api_key="", monid_min_interval=0, profile_path=tmp_path / "profile.md",
                    frontend_origin="http://localhost:5173", gmail_daily_send_limit=2)


@pytest.fixture
def client(settings, fake):
    g = GoogleClient("cid", "secret", "http://localhost:8000/auth/google/callback",
                     transport=httpx.MockTransport(fake.handler))
    with TestClient(create_app(settings, google=g)) as c:
        yield c


def seed(c, *, email="ada@acme.com", channel="email", connected=True, expires_at=None) -> str:
    with Session(c.app.state.engine) as s:
        p = Person(name="Ada", email=email, email_status="found" if email else "unknown",
                   linkedin_url=f"https://www.linkedin.com/in/ada-{time.time_ns()}")
        s.add(p)
        s.flush()
        d = Draft(person_id=p.id, channel=channel, subject="Quick question" if channel == "email" else None,
                  body="Hi Ada,\nCould we talk?\nSam")
        s.add(d)
        if connected:
            s.add(GmailAccount(email="me@gmail.com", refresh_token="rt-1", access_token="at-1",
                               expires_at=expires_at if expires_at is not None else time.time() + 3000))
        s.commit()
        return d.id


# ---- connect ------------------------------------------------------------------------


def test_connect_flow(client, fake):
    r = client.get("/auth/google/start", follow_redirects=False)
    assert r.status_code == 307
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["access_type"] == ["offline"] and q["code_challenge_method"] == ["S256"]
    assert SCOPE_SEND in q["scope"][0].split()

    cb = client.get("/auth/google/callback", params={"state": q["state"][0], "code": "c-1"}, follow_redirects=False)
    assert cb.status_code == 303 and cb.headers["location"] == "http://localhost:5173/profile?gmail=connected"
    token_call = fake.calls[0][1]
    assert token_call["code"] == "c-1" and len(token_call["code_verifier"]) > 40

    st = client.get("/gmail/status").json()
    assert st["configured"] and st["connected"] and st["email"] == "me@gmail.com"

    # the state is single-use
    again = client.get("/auth/google/callback", params={"state": q["state"][0], "code": "c-1"}, follow_redirects=False)
    assert "gmail_error" in again.headers["location"]


def test_connect_without_send_scope_is_refused(client, fake):
    fake.scope = "openid email"
    state = parse_qs(urlparse(client.get("/auth/google/start", follow_redirects=False).headers["location"]).query)["state"][0]
    cb = client.get("/auth/google/callback", params={"state": state, "code": "c"}, follow_redirects=False)
    assert "gmail_error" in cb.headers["location"] and "send" in cb.headers["location"].lower()
    assert client.get("/gmail/status").json()["connected"] is False


def test_user_cancels_consent(client):
    cb = client.get("/auth/google/callback", params={"error": "access_denied", "state": "x"}, follow_redirects=False)
    assert "cancelled" in cb.headers["location"]


def test_disconnect_revokes(client, fake):
    seed(client)
    assert client.post("/gmail/disconnect").json()["connected"] is False
    assert ("revoke", {}) in fake.calls


def test_not_configured(settings):
    with TestClient(create_app(settings)) as c:  # no GOOGLE_CLIENT_ID in these settings
        assert c.get("/gmail/status").json()["configured"] is False
        assert c.get("/auth/google/start", follow_redirects=False).status_code == 503


# ---- send ---------------------------------------------------------------------------


def test_send_records_and_marks_contacted(client, fake):
    did = seed(client)
    r = client.post(f"/drafts/{did}/send")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["sent_to"] == "ada@acme.com" and d["gmail_thread_id"] == "thr-1" and d["sent_at"]

    call = fake.sends()[0]
    assert call["auth"] == "Bearer at-1"
    raw = base64.urlsafe_b64decode(call["raw"] + "=" * (-len(call["raw"]) % 4))
    msg = message_from_bytes(raw)
    assert msg["To"] == "ada@acme.com" and msg["Subject"] == "Quick question"
    assert "Could we talk?" in msg.get_payload(decode=True).decode()

    with Session(client.app.state.engine) as s:
        sent = s.exec(select(SentEmail)).one()
        assert sent.gmail_message_id == "msg-1" and sent.from_email == "me@gmail.com"
        assert s.get(Person, sent.person_id).contacted_via == "email"
    assert client.get("/gmail/status").json()["sent_today"] == 1
    assert client.get(f"/people/{sent.person_id}/drafts").json()[0]["sent_at"]


def test_sent_version_is_locked(client):
    did = seed(client)
    client.post(f"/drafts/{did}/send")
    assert client.post(f"/drafts/{did}/send").json()["detail"]["code"] == "already_sent"
    assert client.patch(f"/drafts/{did}", json={"body": "x"}).status_code == 409
    assert client.delete(f"/drafts/{did}").status_code == 409


def test_expired_access_token_is_refreshed_first(client, fake):
    did = seed(client, expires_at=0)
    assert client.post(f"/drafts/{did}/send").status_code == 200
    assert fake.calls[0][0] == "token" and fake.sends()[0]["auth"] == "Bearer at-2"


def test_401_on_send_refreshes_and_retries_once(client, fake):
    fake.send_statuses = [401]
    did = seed(client)
    assert client.post(f"/drafts/{did}/send").status_code == 200
    assert [c["auth"] for c in fake.sends()] == ["Bearer at-1", "Bearer at-2"]


def test_dead_refresh_token_asks_to_reconnect(client, fake):
    fake.refresh_error = "invalid_grant"
    did = seed(client, expires_at=0)
    r = client.post(f"/drafts/{did}/send")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "gmail_reauth"
    assert client.get("/gmail/status").json()["connected"] is False
    assert fake.sends() == []


def test_gmail_error_is_reported_and_nothing_recorded(client, fake):
    fake.send_statuses = [400]
    did = seed(client)
    r = client.post(f"/drafts/{did}/send")
    assert r.status_code == 502 and "nope" in r.json()["detail"]["message"]
    with Session(client.app.state.engine) as s:
        assert s.exec(select(SentEmail)).all() == []


@pytest.mark.parametrize("kw,code", [
    ({"email": None}, "no_address"),
    ({"channel": "linkedin"}, "not_email"),
    ({"connected": False}, "gmail_not_connected"),
])
def test_send_guards(client, fake, kw, code):
    did = seed(client, **kw)
    assert client.post(f"/drafts/{did}/send").json()["detail"]["code"] == code
    assert fake.sends() == []


def test_daily_limit(client, fake):
    ids = [seed(client, connected=(i == 0), email=f"p{i}@x.com") for i in range(3)]
    assert [client.post(f"/drafts/{i}/send").status_code for i in ids] == [200, 200, 429]
    assert len(fake.sends()) == 2
