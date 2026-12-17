"""Async client for the Monid HTTP API, plus typed helpers for the free people endpoints.

Monid docs: https://monid.ai/docs/api/overview
- POST /v1/run   -> sync providers answer immediately (HTTP status mirrors the provider's),
                    async providers answer 202 with a runId to poll.
- GET  /v1/runs/{runId} -> status + output once terminal.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx

TERMINAL_STATUSES = {"COMPLETED", "FAILED", "BLOCKED", "STOPPED", "TIMED_OUT"}

# Free endpoints from the "Simple Free Tools" (sft) provider.
PROVIDER = "sft"
EP_SEARCH_DESCRIPTION = "/free/people/search-by-description"
EP_SEARCH_LINKEDIN = "/free/linkedin/search"
EP_ENRICH_EMAIL = "/free/people/enrich"


# --------------------------------------------------------------------------- errors


class MonidError(Exception):
    def __init__(self, message: str, *, http_status: int | None = None, run_id: str | None = None):
        super().__init__(message)
        self.http_status = http_status
        self.run_id = run_id


class MonidAuthError(MonidError):
    """Missing or rejected API key (401/403)."""


class MonidNotFound(MonidError):
    """Provider answered 404: no match / no email found. Still counts toward free quota."""


class MonidRateLimited(MonidError):
    """Provider or Monid answered 429 (free tier: 3/min, 30/day per tool)."""


class MonidUnavailable(MonidError):
    """Provider answered 503 and retries were exhausted."""


class MonidRunFailed(MonidError):
    """Run ended FAILED / BLOCKED / STOPPED / TIMED_OUT, or the provider returned another error."""


# --------------------------------------------------------------------------- results


@dataclass
class RunResult:
    run_id: str | None
    status: str
    http_status: int
    output: Any
    raw: dict = field(repr=False, default_factory=dict)


@dataclass
class PersonHit:
    name: str | None
    title: str | None
    company: str | None
    location: str | None
    linkedin_url: str | None
    headline: str | None = None
    raw: dict = field(repr=False, default_factory=dict)


@dataclass
class EmailResult:
    email: str
    verified: bool | None
    employer_name: str | None
    employer_domain: str | None
    raw: dict = field(repr=False, default_factory=dict)


# --------------------------------------------------------------------------- client

Sleep = Callable[[float], Awaitable[None]]


class MonidClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.monid.ai",
        *,
        request_timeout: float = 120.0,
        poll_interval: float = 3.0,
        max_wait: float = 240.0,
        unavailable_retries: int = 1,
        unavailable_retry_delay: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Sleep = asyncio.sleep,
    ):
        if not api_key:
            raise MonidAuthError("MONID_API_KEY is not set (add it to backend/.env)")
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=request_timeout,
            transport=transport,
        )
        self._poll_interval = poll_interval
        self._max_wait = max_wait
        self._unavailable_retries = unavailable_retries
        self._unavailable_retry_delay = unavailable_retry_delay
        self._sleep = sleep

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> "MonidClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    # ---- generic run -------------------------------------------------------

    async def run(self, provider: str, endpoint: str, body: dict) -> RunResult:
        """Run an endpoint to completion and return its successful result.

        Raises a MonidError subclass for anything other than a 2xx provider response.
        Retries a provider 503 (the free endpoints ask for a retry a minute later).
        """
        attempt = 0
        while True:
            try:
                return await self._run_once(provider, endpoint, body)
            except MonidUnavailable:
                if attempt >= self._unavailable_retries:
                    raise
                attempt += 1
                await self._sleep(self._unavailable_retry_delay)

    async def _run_once(self, provider: str, endpoint: str, body: dict) -> RunResult:
        payload = {"provider": provider, "endpoint": endpoint, "input": {"body": body}}
        resp = await self._http.post("/v1/run", json=payload)

        if resp.status_code in (401, 403) and not _looks_like_run(resp):
            raise MonidAuthError("Monid rejected the API key", http_status=resp.status_code)

        data = _json(resp)
        if resp.status_code == 202:
            run_id = data.get("runId")
            if not run_id:
                raise MonidRunFailed("Async run accepted without a runId", http_status=202)
            data = await self._poll(run_id)
        return _to_result(data, fallback_http=resp.status_code)

    async def get_run(self, run_id: str) -> dict:
        resp = await self._http.get(f"/v1/runs/{run_id}")
        if resp.status_code in (401, 403):
            raise MonidAuthError("Not allowed to read this run", http_status=resp.status_code, run_id=run_id)
        resp.raise_for_status()
        return _json(resp)

    async def _poll(self, run_id: str) -> dict:
        waited = 0.0
        while True:
            data = await self.get_run(run_id)
            if data.get("status") in TERMINAL_STATUSES:
                return data
            if waited >= self._max_wait:
                raise MonidRunFailed(
                    f"Run still {data.get('status')} after {self._max_wait:.0f}s", run_id=run_id
                )
            await self._sleep(self._poll_interval)
            waited += self._poll_interval

    # ---- typed helpers for the free people endpoints -------------------------

    async def search_people_by_description(self, description: str, limit: int = 10) -> list[PersonHit]:
        """Plain-English people search. No emails. ~1 min. Returns [] when nothing matches."""
        try:
            res = await self.run(PROVIDER, EP_SEARCH_DESCRIPTION, {"description": description, "limit": limit})
        except MonidNotFound:
            return []
        return [_to_person(p) for p in _extract_list(res.output)]

    async def search_linkedin(
        self,
        *,
        title: str | None = None,
        company: str | None = None,
        location: str | None = None,
        keywords: str | None = None,
        limit: int = 10,
    ) -> list[PersonHit]:
        """Structured LinkedIn search. At least one filter required. Returns [] on no match."""
        filters = {k: v for k, v in
                   {"title": title, "company": company, "location": location, "keywords": keywords}.items() if v}
        if not filters:
            raise ValueError("Give at least one of title, company, location, keywords")
        try:
            res = await self.run(PROVIDER, EP_SEARCH_LINKEDIN, {**filters, "limit": limit})
        except MonidNotFound:
            return []
        return [_to_person(p) for p in _extract_list(res.output)]

    async def find_work_email(
        self,
        *,
        linkedin_url: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        company_domain: str | None = None,
    ) -> EmailResult | None:
        """Find a work email. Prefer linkedin_url. Returns None when no email is found (404)."""
        if linkedin_url:
            body = {"url": linkedin_url}
        elif first_name and last_name and company_domain:
            body = {"firstName": first_name, "lastName": last_name, "companyDomain": company_domain}
        else:
            raise ValueError("Give linkedin_url, or first_name + last_name + company_domain")
        try:
            res = await self.run(PROVIDER, EP_ENRICH_EMAIL, body)
        except MonidNotFound:
            return None
        return _to_email(res.output)


# --------------------------------------------------------------------------- helpers


def _json(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
    except ValueError:
        raise MonidError(f"Non-JSON response from Monid (HTTP {resp.status_code})", http_status=resp.status_code)
    return data if isinstance(data, dict) else {"output": data}


def _looks_like_run(resp: httpx.Response) -> bool:
    """A sync run whose *provider* returned 401/403 still carries a run body."""
    try:
        return "runId" in resp.json()
    except ValueError:
        return False


def _to_result(data: dict, fallback_http: int) -> RunResult:
    run_id = data.get("runId")
    status = data.get("status") or ("COMPLETED" if fallback_http < 400 else "UNKNOWN")
    http = (data.get("providerResponse") or {}).get("httpStatus") or fallback_http

    if status in ("FAILED", "BLOCKED", "STOPPED", "TIMED_OUT") or fallback_http == 408:
        reason = data.get("reason") or data.get("error") or data.get("message") or status
        raise MonidRunFailed(f"Run {status}: {reason}", http_status=http, run_id=run_id)

    if http == 404:
        raise MonidNotFound("No match", http_status=404, run_id=run_id)
    if http == 429:
        raise MonidRateLimited("Rate limited (free tier: 3/min, 30/day per tool)", http_status=429, run_id=run_id)
    if http == 503:
        raise MonidUnavailable("Provider temporarily unavailable", http_status=503, run_id=run_id)
    if http >= 400:
        detail = _error_detail(data)
        raise MonidRunFailed(f"Provider error HTTP {http}: {detail}", http_status=http, run_id=run_id)

    return RunResult(run_id=run_id, status=status, http_status=http, output=data.get("output"), raw=data)


def _error_detail(data: dict) -> str:
    out = data.get("output")
    if isinstance(out, dict):
        for k in ("error", "message", "detail"):
            if out.get(k):
                return str(out[k])
    return str(data.get("message") or data.get("error") or out or "unknown")


def _extract_list(output: Any) -> list[dict]:
    """Search endpoints may return a bare list or wrap it ({people|results|items|data: [...]})."""
    if isinstance(output, list):
        return [p for p in output if isinstance(p, dict)]
    if isinstance(output, dict):
        for key in ("people", "results", "items", "data", "profiles"):
            val = output.get(key)
            if isinstance(val, list):
                return [p for p in val if isinstance(p, dict)]
    return []


def _pick(d: dict, *keys: str) -> Any:
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _to_person(p: dict) -> PersonHit:
    company = p.get("company")
    if isinstance(company, dict):
        company = company.get("name")
    name = _pick(p, "name", "fullName", "full_name")
    if not name and (p.get("firstName") or p.get("lastName")):
        name = " ".join(x for x in (p.get("firstName"), p.get("lastName")) if x)
    return PersonHit(
        name=name,
        title=_pick(p, "title", "jobTitle", "job_title"),
        company=company,
        location=_pick(p, "location"),
        linkedin_url=_pick(p, "linkedinUrl", "linkedin_url", "linkedin", "url"),
        headline=_pick(p, "headline"),
        raw=p,
    )


def _to_email(output: Any) -> EmailResult | None:
    if not isinstance(output, dict):
        return None
    email = _pick(output, "email", "workEmail", "work_email")
    if not email:
        return None
    employer = output.get("employer") or {}
    return EmailResult(
        email=email,
        verified=output.get("verified"),
        employer_name=employer.get("name") if isinstance(employer, dict) else None,
        employer_domain=employer.get("domain") if isinstance(employer, dict) else None,
        raw=output,
    )
