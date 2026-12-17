"""Google OAuth (authorization code + PKCE) and Gmail sending, over plain httpx.

Only the `gmail.send` scope is requested: the app can send mail as you but cannot read your inbox.
Docs: https://developers.google.com/identity/protocols/oauth2/web-server
      https://developers.google.com/gmail/api/reference/rest/v1/users.messages/send
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

SCOPE_SEND = "https://www.googleapis.com/auth/gmail.send"
SCOPES = ["openid", "email", SCOPE_SEND]


class GmailError(Exception):
    def __init__(self, message: str, code: str = "gmail_failed", http_status: int | None = None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


class GmailReauthRequired(GmailError):
    """Refresh token revoked or expired (Google expires them after 7 days while the OAuth app is in Testing)."""

    def __init__(self, message: str = "Gmail access expired or was revoked. Reconnect Gmail."):
        super().__init__(message, code="gmail_reauth", http_status=401)


@dataclass
class Tokens:
    access_token: str
    expires_at: float  # unix seconds
    refresh_token: str | None = None
    scope: str = ""
    email: str | None = None


@dataclass
class PendingAuth:
    state: str
    verifier: str
    created: float


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _email_from_id_token(id_token: str | None) -> str | None:
    """Read the email claim. The token came straight from Google's token endpoint over TLS,
    so its signature does not need re-checking here (OpenID Connect Core 3.1.3.7)."""
    if not id_token:
        return None
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload)).get("email")
    except (IndexError, ValueError):
        return None


def build_message(to: str, subject: str, body: str, sender: str | None = None) -> str:
    """RFC 2822 plain-text message, base64url-encoded as Gmail's `raw` field expects."""
    msg = EmailMessage()
    msg["To"] = to
    if sender:
        msg["From"] = sender
    msg["Subject"] = subject
    msg.set_content(body)
    return _b64url(msg.as_bytes())


class GoogleClient:
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str,
                 transport: httpx.BaseTransport | None = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._http = httpx.Client(timeout=30, transport=transport)

    def close(self) -> None:
        self._http.close()

    # ---- OAuth ---------------------------------------------------------------

    def start(self) -> tuple[str, PendingAuth]:
        """Authorization URL plus the state/verifier to keep until the callback."""
        pending = PendingAuth(state=secrets.token_urlsafe(24), verifier=secrets.token_urlsafe(48),
                              created=time.time())
        challenge = _b64url(hashlib.sha256(pending.verifier.encode()).digest())
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",   # we need a refresh token
            "prompt": "consent",        # ...and Google only re-issues one on consent
            "include_granted_scopes": "true",
            "state": pending.state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{AUTH_URL}?{urlencode(params)}", pending

    def exchange(self, code: str, verifier: str) -> Tokens:
        data = self._token_request({
            "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
            "redirect_uri": self.redirect_uri,
        })
        scope = data.get("scope", "")
        if SCOPE_SEND not in scope.split():
            raise GmailError("Gmail send permission was not granted. Connect again and tick "
                             "\"Send email on your behalf\".", code="gmail_scope_missing")
        if not data.get("refresh_token"):
            raise GmailError("Google did not return a refresh token. Remove the app's access at "
                             "myaccount.google.com/permissions and connect again.", code="gmail_no_refresh")
        return Tokens(access_token=data["access_token"], refresh_token=data["refresh_token"],
                      expires_at=time.time() + int(data.get("expires_in", 3600)) - 60,
                      scope=scope, email=_email_from_id_token(data.get("id_token")))

    def refresh(self, refresh_token: str) -> Tokens:
        data = self._token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})
        return Tokens(access_token=data["access_token"], refresh_token=refresh_token,
                      expires_at=time.time() + int(data.get("expires_in", 3600)) - 60,
                      scope=data.get("scope", ""))

    def revoke(self, token: str) -> None:
        try:
            self._http.post(REVOKE_URL, data={"token": token})
        except httpx.HTTPError:
            pass  # best effort: we forget the token either way

    def _token_request(self, form: dict) -> dict:
        form = {**form, "client_id": self.client_id, "client_secret": self.client_secret}
        try:
            resp = self._http.post(TOKEN_URL, data=form)
        except httpx.HTTPError as err:
            raise GmailError(f"Could not reach Google: {err}", code="gmail_unreachable") from None
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 400 and data.get("error") == "invalid_grant":
            raise GmailReauthRequired()
        if resp.status_code >= 400:
            detail = data.get("error_description") or data.get("error") or resp.text[:200]
            raise GmailError(f"Google sign-in failed: {detail}", code="gmail_oauth_failed",
                             http_status=resp.status_code)
        return data

    # ---- sending -------------------------------------------------------------

    def send(self, access_token: str, raw: str) -> dict:
        """Returns Gmail's {id, threadId, labelIds}. Raises GmailReauthRequired on 401."""
        try:
            resp = self._http.post(SEND_URL, json={"raw": raw},
                                   headers={"Authorization": f"Bearer {access_token}"})
        except httpx.HTTPError as err:
            raise GmailError(f"Could not reach Gmail: {err}", code="gmail_unreachable") from None
        if resp.status_code == 401:
            raise GmailReauthRequired()
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("error", {}).get("message", resp.text[:200])
            except ValueError:
                detail = resp.text[:200]
            code = "gmail_rate_limited" if resp.status_code == 429 else "gmail_failed"
            raise GmailError(f"Gmail refused the message (HTTP {resp.status_code}): {detail}",
                             code=code, http_status=resp.status_code)
        return resp.json()
