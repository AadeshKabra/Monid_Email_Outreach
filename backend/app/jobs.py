"""In-process background jobs for slow Monid calls.

Each job runs as an asyncio task. Calls to the same Monid endpoint are spaced out by a
RateGate so the free tier's 3-per-minute limit is never hit; extra jobs simply wait their turn
(their status stays "queued" until then).
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Protocol

from sqlalchemy import Engine
from sqlmodel import Session, select

from app import quota
from app.models import Job, Person, Search, SearchResult, utcnow
from app.services.monid_client import (
    EP_ENRICH_EMAIL,
    EP_SEARCH_DESCRIPTION,
    EP_SEARCH_LINKEDIN,
    EmailResult,
    MonidAuthError,
    MonidError,
    MonidRateLimited,
    MonidUnavailable,
    PersonHit,
)

log = logging.getLogger(__name__)


class PeopleSource(Protocol):
    """What the runner needs from MonidClient (lets tests pass a fake)."""

    async def search_people_by_description(self, description: str, limit: int = 10) -> list[PersonHit]: ...
    async def search_linkedin(self, **filters: Any) -> list[PersonHit]: ...
    async def find_work_email(self, *, linkedin_url: str | None = None, **kw: Any) -> EmailResult | None: ...


class QuotaExhausted(Exception):
    pass


class RateGate:
    """Serialises calls to one endpoint and keeps at least `interval` seconds between them."""

    def __init__(self, interval: float):
        self.interval = interval
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def __aenter__(self):
        await self._lock.acquire()
        wait = self._last + self.interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)

    async def __aexit__(self, *exc):
        self._last = time.monotonic()
        self._lock.release()


class JobRunner:
    def __init__(self, engine: Engine, source: PeopleSource | None, min_interval: float):
        self.engine = engine
        self.source = source
        self.gates = {ep: RateGate(min_interval) for ep in quota.DAILY_LIMITS}
        self._tasks: set[asyncio.Task] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    # ---- lifecycle -----------------------------------------------------------

    def recover_orphans(self) -> int:
        """Jobs left queued/running by a previous process can never finish: mark them failed."""
        with Session(self.engine) as s:
            jobs = s.exec(select(Job).where(Job.status.in_(("queued", "running")))).all()
            for job in jobs:
                job.status, job.error, job.error_code = "failed", "Server restarted before the job finished", "failed"
                job.finished_at = utcnow()
                if job.search_id and (search := s.get(Search, job.search_id)) and search.status != "done":
                    search.status, search.error = "failed", job.error
                if job.person_id and (p := s.get(Person, job.person_id)) and p.email_status == "pending":
                    p.email_status, p.email_error = "error", job.error
            s.commit()
            return len(jobs)

    async def shutdown(self) -> None:
        for t in list(self._tasks):
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Called at startup with the server's event loop. Sync routes run in worker threads,
        so jobs are handed to this loop thread-safely."""
        self.loop = loop

    def _spawn(self, coro) -> None:
        def create() -> None:
            task = self.loop.create_task(coro)
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            create()
        else:
            self.loop.call_soon_threadsafe(create)

    # ---- public API ------------------------------------------------------------

    def start_search(self, search: Search) -> Job:
        with Session(self.engine) as s:
            job = Job(kind="search", search_id=search.id)
            s.add(job)
            s.commit()
            s.refresh(job)
        self._spawn(self._run_search(job.id))
        return job

    def start_enrich(self, person_id: str) -> Job:
        """Start (or reuse an in-flight) email lookup for a person."""
        with Session(self.engine) as s:
            existing = s.exec(
                select(Job).where(Job.person_id == person_id, Job.kind == "enrich",
                                  Job.status.in_(("queued", "running")))
            ).first()
            if existing:
                return existing
            person = s.get(Person, person_id)
            person.email_status, person.email_error = "pending", None
            job = Job(kind="enrich", person_id=person_id)
            s.add_all([person, job])
            s.commit()
            s.refresh(job)
        self._spawn(self._run_enrich(job.id))
        return job

    # ---- job bodies ----------------------------------------------------------

    async def _call(self, endpoint: str, fn, *args, **kwargs):
        """Gate, check quota, call Monid, record usage."""
        if self.source is None:
            raise MonidAuthError("MONID_API_KEY is not set (add it to backend/.env)")
        async with self.gates[endpoint]:
            if quota.remaining(self.engine, endpoint) <= 0:
                raise QuotaExhausted("Today's free Monid quota for this tool is used up; it resets at 00:00 UTC.")
            outcome = "error"
            try:
                result = await fn(*args, **kwargs)
                outcome = "ok" if result not in (None, []) else "not_found"
                return result
            finally:
                quota.record(self.engine, endpoint, outcome)

    def _set_job(self, job_id: str, **fields) -> None:
        with Session(self.engine) as s:
            job = s.get(Job, job_id)
            for k, v in fields.items():
                setattr(job, k, v)
            s.add(job)
            s.commit()

    async def _run_search(self, job_id: str) -> None:
        with Session(self.engine) as s:
            job = s.get(Job, job_id)
            search = s.get(Search, job.search_id)
            kind, params, search_id = search.kind, dict(search.params), search.id

        self._set_job(job_id, status="running", started_at=utcnow())
        self._update_search(search_id, status="running")
        try:
            if kind == "description":
                hits = await self._call(EP_SEARCH_DESCRIPTION, self.source.search_people_by_description,
                                        params["description"], params.get("limit", 10))
            else:
                filters = {k: params.get(k) for k in ("title", "company", "location", "keywords")}
                hits = await self._call(EP_SEARCH_LINKEDIN, self.source.search_linkedin,
                                        **filters, limit=params.get("limit", 10))
            count = self._save_hits(search_id, hits)
            self._update_search(search_id, status="done", result_count=count)
            self._set_job(job_id, status="done", finished_at=utcnow())
        except Exception as err:  # noqa: BLE001 - every failure must land on the job
            code, msg = _classify(err)
            self._update_search(search_id, status="failed", error=msg)
            self._set_job(job_id, status="failed", error=msg, error_code=code, finished_at=utcnow())
            if code == "failed":
                log.exception("search job %s failed", job_id)

    async def _run_enrich(self, job_id: str) -> None:
        with Session(self.engine) as s:
            job = s.get(Job, job_id)
            person = s.get(Person, job.person_id)
            person_id, url = person.id, person.linkedin_url

        self._set_job(job_id, status="running", started_at=utcnow())
        try:
            if not url:
                raise ValueError("This person has no LinkedIn URL to look up")
            res = await self._call(EP_ENRICH_EMAIL, self.source.find_work_email, linkedin_url=url)
            with Session(self.engine) as s:
                p = s.get(Person, person_id)
                if res:
                    p.email, p.email_verified, p.employer_domain = res.email, res.verified, res.employer_domain
                    p.email_status = "found"
                else:
                    p.email_status = "not_found"
                p.email_error, p.enriched_at, p.updated_at = None, utcnow(), utcnow()
                s.add(p)
                s.commit()
            self._set_job(job_id, status="done", finished_at=utcnow())
        except Exception as err:  # noqa: BLE001
            code, msg = _classify(err)
            with Session(self.engine) as s:
                p = s.get(Person, person_id)
                # A quota/rate stop isn't the person's fault: leave them retryable.
                p.email_status = "unknown" if code in ("rate_limited", "quota_exhausted") else "error"
                p.email_error = msg
                s.add(p)
                s.commit()
            self._set_job(job_id, status="failed", error=msg, error_code=code, finished_at=utcnow())
            if code == "failed":
                log.exception("enrich job %s failed", job_id)

    # ---- persistence helpers ---------------------------------------------------

    def _update_search(self, search_id: str, **fields) -> None:
        with Session(self.engine) as s:
            search = s.get(Search, search_id)
            for k, v in fields.items():
                setattr(search, k, v)
            s.add(search)
            s.commit()

    def _save_hits(self, search_id: str, hits: list[PersonHit]) -> int:
        """Upsert people by LinkedIn URL (so cached emails survive) and link them to the search."""
        with Session(self.engine) as s:
            seen: set[str] = set()
            for rank, h in enumerate(hits):
                person = None
                if h.linkedin_url:
                    person = s.exec(select(Person).where(Person.linkedin_url == h.linkedin_url)).first()
                if person is None:
                    person = Person(linkedin_url=h.linkedin_url)
                for f in ("name", "title", "company", "location", "headline"):
                    if (v := getattr(h, f)) is not None:
                        setattr(person, f, v)
                person.raw, person.updated_at = h.raw, utcnow()
                s.add(person)
                s.flush()
                if person.id in seen:
                    continue
                seen.add(person.id)
                s.add(SearchResult(search_id=search_id, person_id=person.id, rank=rank))
            s.commit()
            return len(seen)


def _classify(err: Exception) -> tuple[str, str]:
    if isinstance(err, QuotaExhausted):
        return "quota_exhausted", str(err)
    if isinstance(err, MonidRateLimited):
        return "rate_limited", "Monid rate limit hit; try again in a minute (or tomorrow if the daily limit is used)."
    if isinstance(err, MonidUnavailable):
        return "unavailable", "Monid's provider is temporarily unavailable; try again in a few minutes."
    if isinstance(err, MonidAuthError):
        return "auth", str(err)
    if isinstance(err, (MonidError, ValueError)):
        return "failed", str(err)
    return "failed", f"Unexpected error: {err}"
