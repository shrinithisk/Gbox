from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.models import Email, EmailAnalysis, EmailDraft, FollowUp, Task
from app.schemas.agent import DashboardSummaryResponse

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
async def dashboard_summary(db: AsyncSession = Depends(get_db)):
    """Aggregate live email, analysis, task, and approval counts from PostgreSQL."""
    total_emails = (await db.execute(select(func.count(Email.id)))).scalar_one()
    unread_emails = (
        await db.execute(select(func.count(Email.id)).where(Email.is_unread.is_(True)))
    ).scalar_one()
    analyzed_emails = (
        await db.execute(select(func.count(EmailAnalysis.id)))
    ).scalar_one()
    pending_analysis_emails = (
        await db.execute(
            select(func.count(Email.id)).where(Email.processing_status == "pending")
        )
    ).scalar_one()
    pending_tasks = (
        await db.execute(
            select(func.count(Task.id)).where(Task.status.in_(["pending", "in_progress"]))
        )
    ).scalar_one()
    pending_approvals = (
        await db.execute(
            select(func.count(EmailDraft.id)).where(
                EmailDraft.approval_status == "pending"
            )
        )
    ).scalar_one()
    overdue_followups = (
        await db.execute(
            select(func.count(FollowUp.id)).where(FollowUp.status == "overdue")
        )
    ).scalar_one()

    cat_rows = (
        await db.execute(
            select(EmailAnalysis.category, func.count(EmailAnalysis.id)).group_by(
                EmailAnalysis.category
            )
        )
    ).all()
    category_breakdown = {str(cat): int(cnt) for cat, cnt in cat_rows}

    prio_rows = (
        await db.execute(
            select(EmailAnalysis.priority, func.count(EmailAnalysis.id)).group_by(
                EmailAnalysis.priority
            )
        )
    ).all()
    priority_breakdown = {str(prio): int(cnt) for prio, cnt in prio_rows}

    return DashboardSummaryResponse(
        total_emails=total_emails,
        unread_emails=unread_emails,
        analyzed_emails=analyzed_emails,
        pending_analysis_emails=pending_analysis_emails,
        urgent_emails=priority_breakdown.get("urgent", 0),
        high_priority_emails=priority_breakdown.get("high", 0),
        pending_tasks=pending_tasks,
        pending_approvals=pending_approvals,
        overdue_followups=overdue_followups,
        category_breakdown=category_breakdown,
        priority_breakdown=priority_breakdown,
    )
