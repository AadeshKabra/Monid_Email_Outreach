import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.db import init_db, make_engine
from app.jobs import JobRunner, PeopleSource
from app.routers import drafts, people, searches, system
from app.services.drafter import LLMCall
from app.services.llm import _claude_code as claude_code_call
from app.services.monid_client import MonidClient

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, source: PeopleSource | None = None,
               llm: LLMCall | None = None) -> FastAPI:
    """App factory. Tests pass their own settings (temp DB), a fake people source and a fake LLM."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(settings.database_url)
        init_db(engine)
        client = None
        src = source
        if src is None and settings.monid_api_key:
            client = src = MonidClient(settings.monid_api_key, settings.monid_base_url)
        runner = JobRunner(engine, src, settings.monid_min_interval)
        runner.attach_loop(asyncio.get_running_loop())
        if n := runner.recover_orphans():
            log.warning("Marked %d unfinished jobs from a previous run as failed", n)
        app.state.settings, app.state.engine, app.state.runner = settings, engine, runner
        app.state.llm = llm or claude_code_call
        try:
            yield
        finally:
            await runner.shutdown()
            if client:
                await client.aclose()
            engine.dispose()

    app = FastAPI(title="Monid Outreach API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(system.router)
    app.include_router(searches.router)
    app.include_router(people.router)
    app.include_router(drafts.router)
    return app


app = create_app()
