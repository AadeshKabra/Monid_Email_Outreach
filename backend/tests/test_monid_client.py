import json

import httpx
import pytest

from app.services.monid_client import (
    MonidAuthError,
    MonidClient,
    MonidRateLimited,
    MonidRunFailed,
    MonidUnavailable,
)

async def _no_sleep(_):
    return None


def make_client(handler, **kw) -> MonidClient:
    return MonidClient(
        "monid_test_key",
        transport=httpx.MockTransport(handler),
        sleep=_no_sleep,
        **kw,
    )


def run_body(output, http=200, status="COMPLETED", run_id="run_1"):
    return {"runId": run_id, "status": status, "output": output, "providerResponse": {"httpStatus": http}}


async def test_sends_bearer_and_wraps_input_body():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers["authorization"]
        seen["payload"] = json.loads(req.content)
        return httpx.Response(200, json=run_body([]))

    async with make_client(handler) as c:
        await c.search_people_by_description("CTOs in Austin", limit=3)

    assert seen["auth"] == "Bearer monid_test_key"
    assert seen["payload"] == {
        "provider": "sft",
        "endpoint": "/free/people/search-by-description",
        "input": {"body": {"description": "CTOs in Austin", "limit": 3}},
    }


async def test_sync_search_parses_people_from_wrapped_list():
    people = [{"name": "Ada L", "title": "CTO", "company": "Acme", "location": "Austin",
               "linkedinUrl": "https://www.linkedin.com/in/ada"}]

    async with make_client(lambda r: httpx.Response(200, json=run_body({"people": people}))) as c:
        hits = await c.search_people_by_description("CTOs in Austin")

    assert len(hits) == 1
    assert hits[0].name == "Ada L"
    assert hits[0].linkedin_url == "https://www.linkedin.com/in/ada"


async def test_async_run_is_polled_until_terminal():
    calls = {"get": 0}

    def handler(req: httpx.Request):
        if req.method == "POST":
            return httpx.Response(202, json={"runId": "run_9", "status": "READY"})
        calls["get"] += 1
        if calls["get"] < 3:
            return httpx.Response(200, json={"runId": "run_9", "status": "RUNNING"})
        return httpx.Response(200, json=run_body([{"name": "Bo"}], run_id="run_9"))

    async with make_client(handler) as c:
        hits = await c.search_linkedin(title="Head of Growth")

    assert calls["get"] == 3
    assert hits[0].name == "Bo"


async def test_email_found():
    out = {"email": "ada@acme.com", "verified": True, "employer": {"name": "Acme", "domain": "acme.com"}}
    async with make_client(lambda r: httpx.Response(200, json=run_body(out))) as c:
        res = await c.find_work_email(linkedin_url="https://www.linkedin.com/in/ada")
    assert res.email == "ada@acme.com"
    assert res.verified is True
    assert res.employer_domain == "acme.com"


async def test_email_not_found_returns_none():
    # Sync run: HTTP status mirrors the provider's 404.
    async with make_client(lambda r: httpx.Response(404, json=run_body(None, http=404))) as c:
        assert await c.find_work_email(linkedin_url="https://www.linkedin.com/in/x") is None


async def test_search_404_returns_empty_list():
    async with make_client(lambda r: httpx.Response(404, json=run_body(None, http=404))) as c:
        assert await c.search_linkedin(company="Nope Inc") == []


async def test_503_retried_then_succeeds():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json=run_body(None, http=503))
        return httpx.Response(200, json=run_body({"email": "a@b.com"}))

    async with make_client(handler) as c:
        res = await c.find_work_email(linkedin_url="https://www.linkedin.com/in/a")
    assert calls["n"] == 2
    assert res.email == "a@b.com"


async def test_503_gives_up_after_retries():
    async with make_client(lambda r: httpx.Response(503, json=run_body(None, http=503))) as c:
        with pytest.raises(MonidUnavailable):
            await c.find_work_email(linkedin_url="https://www.linkedin.com/in/a")


async def test_rate_limited():
    async with make_client(lambda r: httpx.Response(429, json=run_body(None, http=429))) as c:
        with pytest.raises(MonidRateLimited):
            await c.search_people_by_description("anyone")


async def test_blocked_run_raises():
    body = {"runId": "r", "status": "BLOCKED", "reason": "budget exceeded"}
    async with make_client(lambda r: httpx.Response(200, json=body)) as c:
        with pytest.raises(MonidRunFailed, match="budget exceeded"):
            await c.search_people_by_description("anyone")


async def test_bad_key():
    async with make_client(lambda r: httpx.Response(401, json={"error": "unauthorized"})) as c:
        with pytest.raises(MonidAuthError):
            await c.search_people_by_description("anyone")


def test_missing_key_rejected_early():
    with pytest.raises(MonidAuthError):
        MonidClient("")


async def test_linkedin_search_needs_a_filter():
    async with make_client(lambda r: httpx.Response(200, json=run_body([]))) as c:
        with pytest.raises(ValueError):
            await c.search_linkedin()
