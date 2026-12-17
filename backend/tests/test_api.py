import time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.main import create_app
from app.models import Job, Person, UsageEvent
from app.services.monid_client import (
    EP_SEARCH_LINKEDIN,
    EmailResult,
    MonidRateLimited,
    PersonHit,
)

ADA = PersonHit(name="Ada L", title="CTO", company="Acme", location="Austin",
                linkedin_url="https://www.linkedin.com/in/ada", raw={"name": "Ada L"})
BO = PersonHit(name="Bo K", title="VP Eng", company="Beta", location="Austin",
               linkedin_url="https://www.linkedin.com/in/bo", raw={"name": "Bo K"})


class FakeSource:
    def __init__(self):
        self.calls: list[str] = []
        self.people = [ADA, BO]
        self.emails = {ADA.linkedin_url: EmailResult("ada@acme.com", True, "Acme", "acme.com")}
        self.fail_with: Exception | None = None

    async def search_people_by_description(self, description, limit=10):
        self.calls.append("description")
        return self.people[:limit]

    async def search_linkedin(self, limit=10, **filters):
        self.calls.append("linkedin")
        if self.fail_with:
            raise self.fail_with
        return self.people[:limit]

    async def find_work_email(self, *, linkedin_url=None, **kw):
        self.calls.append("email")
        if self.fail_with:
            raise self.fail_with
        return self.emails.get(linkedin_url)


@pytest.fixture
def source():
    return FakeSource()


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}",
                    monid_api_key="", monid_min_interval=0)


@pytest.fixture
def client(settings, source):
    with TestClient(create_app(settings, source)) as c:
        yield c


def wait_job(client, job_id, timeout=5.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def run_search(client, **body) -> dict:
    r = client.post("/searches", json={"kind": "linkedin", "title": "CTO", **body})
    assert r.status_code == 202, r.text
    started = r.json()
    wait_job(client, started["job"]["id"])
    return client.get(f"/searches/{started['search']['id']}").json()


def test_search_saves_people_and_counts_usage(client, source):
    detail = run_search(client)
    assert detail["status"] == "done"
    assert detail["result_count"] == 2
    assert [p["name"] for p in detail["people"]] == ["Ada L", "Bo K"]
    assert detail["people"][0]["email_status"] == "unknown"
    assert client.get("/usage").json()["tools"]["linkedin_search"]["used"] == 1
    assert client.get("/searches").json()[0]["id"] == detail["id"]


def test_description_search(client, source):
    r = client.post("/searches", json={"kind": "description", "description": "CTOs in Austin", "limit": 1})
    wait_job(client, r.json()["job"]["id"])
    detail = client.get(f"/searches/{r.json()['search']['id']}").json()
    assert source.calls == ["description"]
    assert len(detail["people"]) == 1


def test_enrich_found_then_cached(client, source):
    ada = run_search(client)["people"][0]
    r = client.post(f"/people/{ada['id']}/enrich").json()
    assert r["cached"] is False
    assert r["person"]["email_status"] == "pending"
    wait_job(client, r["job"]["id"])
    p = client.get(f"/people/{ada['id']}").json()
    assert (p["email"], p["email_status"], p["email_verified"]) == ("ada@acme.com", "found", True)

    again = client.post(f"/people/{ada['id']}/enrich").json()
    assert again["cached"] is True and again["job"] is None
    assert source.calls.count("email") == 1


def test_enrich_not_found_is_cached_too(client, source):
    bo = run_search(client)["people"][1]
    wait_job(client, client.post(f"/people/{bo['id']}/enrich").json()["job"]["id"])
    assert client.get(f"/people/{bo['id']}").json()["email_status"] == "not_found"
    assert client.post(f"/people/{bo['id']}/enrich").json()["cached"] is True
    # force=true spends quota again
    forced = client.post(f"/people/{bo['id']}/enrich?force=true").json()
    assert forced["cached"] is False
    wait_job(client, forced["job"]["id"])
    assert source.calls.count("email") == 2


def test_same_person_across_searches_keeps_email(client, source):
    ada = run_search(client)["people"][0]
    wait_job(client, client.post(f"/people/{ada['id']}/enrich").json()["job"]["id"])
    second = run_search(client, title="Chief Technology Officer")
    assert second["people"][0]["id"] == ada["id"]
    assert second["people"][0]["email"] == "ada@acme.com"
    assert client.get("/people").json()["total"] == 2


def test_quota_exhausted_rejected_before_calling(client, source):
    with Session(client.app.state.engine) as s:
        s.add_all([UsageEvent(endpoint=EP_SEARCH_LINKEDIN, outcome="ok") for _ in range(30)])
        s.commit()
    r = client.post("/searches", json={"kind": "linkedin", "title": "CTO"})
    assert r.status_code == 429
    assert r.json()["detail"]["code"] == "quota_exhausted"
    assert source.calls == []


def test_rate_limit_fails_job_and_leaves_person_retryable(client, source):
    ada = run_search(client)["people"][0]
    source.fail_with = MonidRateLimited("429", http_status=429)
    job = wait_job(client, client.post(f"/people/{ada['id']}/enrich").json()["job"]["id"])
    assert job["status"] == "failed" and job["error_code"] == "rate_limited"
    p = client.get(f"/people/{ada['id']}").json()
    assert p["email_status"] == "unknown" and "rate limit" in p["email_error"]


def test_failed_search_is_reported(client, source):
    source.fail_with = MonidRateLimited("429", http_status=429)
    r = client.post("/searches", json={"kind": "linkedin", "title": "CTO"}).json()
    job = wait_job(client, r["job"]["id"])
    assert job["error_code"] == "rate_limited"
    assert client.get(f"/searches/{r['search']['id']}").json()["status"] == "failed"


def test_validation(client):
    assert client.post("/searches", json={"kind": "linkedin"}).status_code == 422
    assert client.post("/searches", json={"kind": "description"}).status_code == 422
    assert client.post("/searches", json={"kind": "linkedin", "title": "x", "limit": 50}).status_code == 422


def test_contacted_and_filters(client):
    ada, bo = run_search(client)["people"]
    p = client.post(f"/people/{ada['id']}/contacted", json={"via": "linkedin"}).json()
    assert p["contacted_via"] == "linkedin" and p["contacted_at"]
    assert [x["id"] for x in client.get("/people?filter=contacted").json()["items"]] == [ada["id"]]
    assert [x["id"] for x in client.get("/people?filter=not_contacted").json()["items"]] == [bo["id"]]
    assert client.get("/people?q=beta").json()["items"][0]["id"] == bo["id"]
    client.delete(f"/people/{ada['id']}/contacted")
    assert client.get("/people?filter=contacted").json()["total"] == 0


def test_no_key_gives_503(settings):
    with TestClient(create_app(settings, None)) as c:
        r = c.post("/searches", json={"kind": "linkedin", "title": "CTO"})
        assert r.status_code == 503
        assert c.get("/health").json()["monid_key_configured"] is False


def test_orphaned_jobs_marked_failed_on_restart(settings, source):
    with TestClient(create_app(settings, source)) as c:
        ada = run_search(c)["people"][0]
        with Session(c.app.state.engine) as s:
            s.add(Job(kind="enrich", person_id=ada["id"], status="running"))
            person = s.get(Person, ada["id"])
            person.email_status = "pending"
            s.add(person)
            s.commit()
    with TestClient(create_app(settings, source)) as c:
        p = c.get(f"/people/{ada['id']}").json()
        assert p["email_status"] == "error"
        assert "restarted" in p["email_error"]
