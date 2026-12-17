"""API request/response shapes (what the frontend sees)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class SearchCreate(BaseModel):
    kind: Literal["description", "linkedin"]
    description: Optional[str] = Field(default=None, min_length=3, max_length=500)
    title: Optional[str] = Field(default=None, max_length=120)
    company: Optional[str] = Field(default=None, max_length=120)
    location: Optional[str] = Field(default=None, max_length=120)
    keywords: Optional[str] = Field(default=None, max_length=200)
    limit: int = Field(default=10, ge=1, le=10)

    @model_validator(mode="after")
    def _check(self) -> "SearchCreate":
        if self.kind == "description" and not self.description:
            raise ValueError("description is required for a description search")
        if self.kind == "linkedin" and not any((self.title, self.company, self.location, self.keywords)):
            raise ValueError("give at least one of title, company, location, keywords")
        return self

    def params(self) -> dict:
        if self.kind == "description":
            return {"description": self.description, "limit": self.limit}
        return {k: v for k, v in self.model_dump(include={"title", "company", "location", "keywords"}).items()
                if v} | {"limit": self.limit}


class JobOut(BaseModel):
    id: str
    kind: str
    status: str
    search_id: Optional[str] = None
    person_id: Optional[str] = None
    error: Optional[str] = None
    error_code: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class PersonOut(BaseModel):
    id: str
    linkedin_url: Optional[str]
    name: Optional[str]
    title: Optional[str]
    company: Optional[str]
    location: Optional[str]
    headline: Optional[str]
    email: Optional[str]
    email_verified: Optional[bool]
    employer_domain: Optional[str]
    email_status: str
    email_error: Optional[str]
    enriched_at: Optional[datetime]
    contacted_at: Optional[datetime]
    contacted_via: Optional[str]
    created_at: datetime
    draft_count: Optional[int] = None  # filled in by the People list only


class PeopleStats(BaseModel):
    total: int
    with_email: int
    contacted: int
    with_drafts: int


class SearchOut(BaseModel):
    id: str
    kind: str
    params: dict
    status: str
    error: Optional[str]
    result_count: int
    created_at: datetime


class SearchDetail(SearchOut):
    people: list[PersonOut]
    job: Optional[JobOut] = None


class SearchStarted(BaseModel):
    search: SearchOut
    job: JobOut


class EnrichResponse(BaseModel):
    person: PersonOut
    job: Optional[JobOut]  # None when the answer came from the cache
    cached: bool


class ContactedIn(BaseModel):
    via: Literal["email", "linkedin"]


class DraftCreate(BaseModel):
    channel: Literal["email", "linkedin"]
    tone: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=1000)


class DraftUpdate(BaseModel):
    subject: Optional[str] = Field(default=None, max_length=200)
    body: Optional[str] = Field(default=None, max_length=10000)


class DraftOut(BaseModel):
    id: str
    person_id: str
    channel: str
    subject: Optional[str]
    body: str
    tone: Optional[str]
    notes: Optional[str]
    model: Optional[str]
    edited: bool
    created_at: datetime
    updated_at: datetime
    char_count: int
    compose_url: Optional[str] = None  # Gmail compose link (email drafts with a known address)
    linkedin_url: Optional[str] = None  # where to paste a LinkedIn note
    # Set once this draft was sent through the Gmail API
    sent_at: Optional[datetime] = None
    sent_to: Optional[str] = None
    gmail_thread_id: Optional[str] = None


class GmailStatus(BaseModel):
    configured: bool  # GOOGLE_CLIENT_ID/SECRET present in .env
    connected: bool
    email: Optional[str] = None
    connected_at: Optional[datetime] = None
    sent_today: int = 0
    daily_limit: int
    redirect_uri: str


class ProfileOut(BaseModel):
    text: str
    configured: bool  # False while the file still has TODO lines


class ProfileIn(BaseModel):
    text: str = Field(max_length=20000)


class PersonPage(BaseModel):
    items: list[PersonOut]
    total: int
