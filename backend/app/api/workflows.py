from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import build_mailmate_graph, run_email_analysis_workflow
from app.core.database import get_db
from app.models.models import AgentLog, Email
from app.schemas.agent import (
    AgentLogResponse,
    BatchAnalyzeResponse,
    WorkflowRunResponse,
)
from app.services.llm_service import LLMServiceError

router = APIRouter(tags=["workflows"])


def _get_graph(request: Request):
    return getattr(request.app.state, "mailmate_graph", None) or build_mailmate_graph()


@router.post("/workflows/run/{email_id}", response_model=WorkflowRunResponse)
@router.post("/workflows/analyze/{email_id}", response_model=WorkflowRunResponse)
async def analyze_email(
    email_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Run the full 3-agent LangGraph workflow until completion or approval interrupt."""
    try:
        result = await run_email_analysis_workflow(
            db, email_id, graph=_get_graph(request)
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except LLMServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return WorkflowRunResponse.model_validate(result)


@router.post("/workflows/analyze-pending", response_model=BatchAnalyzeResponse)
async def analyze_pending_emails(
    request: Request,
    limit: int = Query(default=5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    """Run the LangGraph workflow on up to `limit` pending emails."""
    pending_ids = list(
        (
            await db.execute(
                select(Email.id)
                .where(Email.processing_status == "pending")
                .order_by(Email.received_at.desc(), Email.id.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )

    graph = _get_graph(request)
    results: list[WorkflowRunResponse] = []
    for email_id in pending_ids:
        try:
            res = await run_email_analysis_workflow(db, email_id, graph=graph)
            results.append(WorkflowRunResponse.model_validate(res))
        except LLMServiceError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

    return BatchAnalyzeResponse(processed=len(results), results=results)


@router.get("/agent-logs", response_model=list[AgentLogResponse])
async def list_agent_logs(
    email_id: int | None = Query(default=None),
    agent_name: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """Return chronological agent decisions and tool calls."""
    stmt = select(AgentLog)
    if email_id is not None:
        stmt = stmt.where(AgentLog.email_id == email_id)
    if agent_name:
        stmt = stmt.where(AgentLog.agent_name == agent_name)

    rows = (
        await db.execute(stmt.order_by(AgentLog.id.desc()).limit(limit))
    ).scalars().all()
    return [AgentLogResponse.model_validate(row) for row in rows]
