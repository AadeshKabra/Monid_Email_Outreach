"""Database tables. SQLite now; the same models work on Postgres later."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Timezone-aware UTC (SQLModel's datetime columns require it)."""
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class Search(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    kind: str  # "description" | "linkedin"
    params: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "queued"  # queued | running | done | failed
    error: Optional[str] = None
    result_count: int = 0
    created_at: datetime = Field(default_factory=utcnow, index=True)


class Person(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    linkedin_url: Optional[str] = Field(default=None, index=True, unique=True)
    name: Optional[str] = None
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    headline: Optional[str] = None
    raw: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))

    # Email enrichment
    email: Optional[str] = None
    email_verified: Optional[bool] = None
    employer_domain: Optional[str] = None
    email_status: str = "unknown"  # unknown | pending | found | not_found | error
    email_error: Optional[str] = None
    enriched_at: Optional[datetime] = None

    contacted_at: Optional[datetime] = None
    contacted_via: Optional[str] = None  # "email" | "linkedin"
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)


class SearchResult(SQLModel, table=True):
    search_id: str = Field(foreign_key="search.id", primary_key=True)
    person_id: str = Field(foreign_key="person.id", primary_key=True)
    rank: int = 0


class Job(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    kind: str  # "search" | "enrich"
    status: str = "queued"  # queued | running | done | failed
    search_id: Optional[str] = Field(default=None, foreign_key="search.id", index=True)
    person_id: Optional[str] = Field(default=None, foreign_key="person.id", index=True)
    error: Optional[str] = None
    error_code: Optional[str] = None  # rate_limited | quota_exhausted | unavailable | failed | auth
    created_at: datetime = Field(default_factory=utcnow)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class Draft(SQLModel, table=True):
    """One generated message. Regenerating adds a new row, so earlier versions stay available."""
    id: str = Field(default_factory=new_id, primary_key=True)
    person_id: str = Field(foreign_key="person.id", index=True)
    channel: str  # "email" | "linkedin"
    subject: Optional[str] = None  # email only
    body: str
    tone: Optional[str] = None
    notes: Optional[str] = None  # extra instructions the user gave for this draft
    model: Optional[str] = None
    edited: bool = False
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)


class GmailAccount(SQLModel, table=True):
    """The one connected Gmail account (id is always 1). Holds OAuth tokens: keep the DB private."""
    id: int = Field(default=1, primary_key=True)
    email: Optional[str] = None
    refresh_token: str
    access_token: Optional[str] = None
    expires_at: float = 0.0  # unix seconds
    scope: str = ""
    connected_at: datetime = Field(default_factory=utcnow)


class SentEmail(SQLModel, table=True):
    """Audit log of every email the app sent through Gmail (a snapshot of exactly what went out)."""
    id: str = Field(default_factory=new_id, primary_key=True)
    draft_id: Optional[str] = Field(default=None, foreign_key="draft.id", index=True)
    person_id: str = Field(foreign_key="person.id", index=True)
    from_email: Optional[str] = None
    to_email: str
    subject: str
    body: str
    gmail_message_id: str
    gmail_thread_id: Optional[str] = None
    sent_at: datetime = Field(default_factory=utcnow, index=True)


class UsageEvent(SQLModel, table=True):
    """One row per Monid call this app makes; used to track the free daily quota."""
    id: Optional[int] = Field(default=None, primary_key=True)
    endpoint: str = Field(index=True)
    outcome: str  # ok | not_found | error
    at: datetime = Field(default_factory=utcnow, index=True)
