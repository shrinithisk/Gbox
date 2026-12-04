from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.tools import update_task_tool
from app.core.database import get_db
from app.models.models import Task
from app.schemas.agent import TaskResponse, TaskUpdateRequest

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskResponse])
async def list_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """List extracted tasks ordered by deadline and priority."""
    stmt = select(Task)
    if status_filter:
        stmt = stmt.where(Task.status == status_filter)
    if priority:
        stmt = stmt.where(Task.priority == priority)

    rows = (
        await db.execute(
            stmt.order_by(Task.deadline.asc().nulls_last(), Task.id.desc())
        )
    ).scalars().all()
    return [TaskResponse.model_validate(row) for row in rows]


@router.patch("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: int,
    payload: TaskUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update task status or priority."""
    task = await update_task_tool(
        db,
        task_id=task_id,
        status=payload.status,
        priority=payload.priority,
    )
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found.",
        )
    await db.commit()
    await db.refresh(task)
    return TaskResponse.model_validate(task)
