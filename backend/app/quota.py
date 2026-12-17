"""Local tracking of the Monid free-tier daily limits (counted from this app's own calls, UTC day)."""

from datetime import datetime, time, timedelta, timezone

from sqlalchemy import Engine
from sqlmodel import Session, func, select

from app.models import UsageEvent, utcnow
from app.services.monid_client import EP_ENRICH_EMAIL, EP_SEARCH_DESCRIPTION, EP_SEARCH_LINKEDIN

DAILY_LIMITS = {
    EP_SEARCH_DESCRIPTION: 30,
    EP_SEARCH_LINKEDIN: 30,
    EP_ENRICH_EMAIL: 30,
}
SHARED_DAILY_LIMIT = 300  # every sft endpoint together

LABELS = {
    EP_SEARCH_DESCRIPTION: "description_search",
    EP_SEARCH_LINKEDIN: "linkedin_search",
    EP_ENRICH_EMAIL: "email_lookup",
}


def _day_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    now = now or utcnow()
    start = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def used_today(engine: Engine, endpoint: str | None = None) -> int:
    start, end = _day_bounds()
    with Session(engine) as s:
        q = select(func.count()).select_from(UsageEvent).where(UsageEvent.at >= start, UsageEvent.at < end)
        if endpoint:
            q = q.where(UsageEvent.endpoint == endpoint)
        return s.exec(q).one()


def remaining(engine: Engine, endpoint: str) -> int:
    per_tool = DAILY_LIMITS[endpoint] - used_today(engine, endpoint)
    shared = SHARED_DAILY_LIMIT - used_today(engine)
    return max(0, min(per_tool, shared))


def record(engine: Engine, endpoint: str, outcome: str) -> None:
    with Session(engine) as s:
        s.add(UsageEvent(endpoint=endpoint, outcome=outcome))
        s.commit()


def summary(engine: Engine) -> dict:
    start, end = _day_bounds()
    tools = {
        LABELS[ep]: {"used": used_today(engine, ep), "limit": lim, "remaining": remaining(engine, ep)}
        for ep, lim in DAILY_LIMITS.items()
    }
    return {
        "day_start_utc": start.isoformat(),
        "resets_at_utc": end.isoformat(),
        "tools": tools,
        "shared": {"used": used_today(engine), "limit": SHARED_DAILY_LIMIT},
        "note": "Counted from this app's own calls; calls made elsewhere with the same key are not included.",
    }
