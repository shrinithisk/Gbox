from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.agents.graph import build_mailmate_graph
from app.api.approvals import router as approvals_router
from app.api.auth import router as auth_router
from app.api.dashboard import router as dashboard_router
from app.api.emails import router as emails_router
from app.api.followups import router as followups_router
from app.api.gbox import router as gbox_router
from app.api.tasks import router as tasks_router
from app.api.workflows import router as workflows_router
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.scheduler.followups import start_followup_scheduler

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize PostgreSQL LangGraph checkpointer and APScheduler."""
    pool = AsyncConnectionPool(
        conninfo=settings.psycopg_dsn,
        max_size=10,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=False,
    )
    await pool.open()
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()

    app.state.pg_pool = pool
    app.state.mailmate_graph = build_mailmate_graph(
        checkpointer=checkpointer,
        session_factory=AsyncSessionLocal,
    )
    scheduler = start_followup_scheduler()
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
        await pool.close()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Gbox — Agentic AI Email Assistant & Workflow Automation Backend",
    lifespan=lifespan,
)

allowed_origins = list(
    dict.fromkeys(
        [
            settings.frontend_url.rstrip("/"),
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(emails_router)
app.include_router(workflows_router)
app.include_router(approvals_router)
app.include_router(tasks_router)
app.include_router(followups_router)
app.include_router(dashboard_router)
app.include_router(gbox_router)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "service": settings.app_name}
