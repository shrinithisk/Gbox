from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.models import Email, EmailAnalysis, FollowUp, Task
from app.schemas.gbox import DailyBriefingOutput
from app.services.llm_service import LLMServiceError, generate_structured


async def generate_daily_briefing(
    db: AsyncSession,
) -> tuple[dict[str, int], DailyBriefingOutput]:
    """Build My Daily Briefing from live emails, tasks, deadlines, and follow-ups."""
    total_emails = (
        await db.execute(select(func.count(Email.id)).where(Email.is_trashed.is_(False)))
    ).scalar_one()
    unread_emails = (
        await db.execute(
            select(func.count(Email.id)).where(
                Email.is_unread.is_(True), Email.is_trashed.is_(False)
            )
        )
    ).scalar_one()
    important_urgent = (
        await db.execute(
            select(func.count(EmailAnalysis.id)).where(
                EmailAnalysis.priority.in_(["urgent", "high"])
            )
        )
    ).scalar_one()
    awaiting_replies = (
        await db.execute(
            select(func.count(EmailAnalysis.id)).where(
                EmailAnalysis.requires_response.is_(True)
            )
        )
    ).scalar_one()
    pending_tasks = (
        await db.execute(
            select(func.count(Task.id)).where(Task.status.in_(["pending", "in_progress"]))
        )
    ).scalar_one()
    overdue_followups = (
        await db.execute(
            select(func.count(FollowUp.id)).where(FollowUp.status == "overdue")
        )
    ).scalar_one()

    recent_emails = list(
        (
            await db.execute(
                select(Email)
                .options(selectinload(Email.analysis))
                .where(Email.is_trashed.is_(False))
                .order_by(Email.received_at.desc(), Email.id.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    open_tasks = list(
        (
            await db.execute(
                select(Task)
                .where(Task.status.in_(["pending", "in_progress"]))
                .order_by(Task.deadline.asc().nulls_last())
                .limit(12)
            )
        )
        .scalars()
        .all()
    )

    stats = {
        "total_emails": total_emails,
        "unread_emails": unread_emails,
        "important_urgent_emails": important_urgent,
        "emails_requiring_replies": awaiting_replies,
        "pending_tasks": pending_tasks,
        "overdue_followups": overdue_followups,
    }

    email_lines = [
        (
            f"- [#{e.id}] From: {e.sender} | Subject: {e.subject} | "
            f"Unread={e.is_unread} | "
            f"Analysis={e.analysis.category + '/' + e.analysis.priority + ': ' + e.analysis.summary if e.analysis else e.snippet[:120]}"
        )
        for e in recent_emails
    ]
    task_lines = [
        f"- {t.title} (priority={t.priority}, deadline={t.deadline.isoformat() if t.deadline else 'none'})"
        for t in open_tasks
    ]

    try:
        briefing = await generate_structured(
            system_instruction=(
                "You are Gbox's Daily Briefing Agent. Generate a crisp, practical executive briefing "
                "called 'My Daily Briefing' strictly grounded in the provided emails and tasks. "
                "Do not fabricate emails, deadlines, or meetings."
            ),
            prompt=(
                f"Stats: {stats}\n\n"
                f"Recent Emails:\n{chr(10).join(email_lines) or 'None'}\n\n"
                f"Open Tasks:\n{chr(10).join(task_lines) or 'None'}"
            ),
            response_schema=DailyBriefingOutput,
        )
    except LLMServiceError:
        briefing = DailyBriefingOutput(
            headline=f"You have {unread_emails} unread emails and {pending_tasks} pending tasks.",
            executive_summary=(
                f"Tracking {total_emails} synced emails ({important_urgent} urgent/high priority, "
                f"{awaiting_replies} awaiting replies) and {pending_tasks} open tasks."
            ),
            urgent_highlights=[
                f"{e.subject} — {e.sender}"
                for e in recent_emails
                if e.analysis and e.analysis.priority in {"urgent", "high"}
            ][:5],
            upcoming_deadlines=[
                f"{t.title} (due {t.deadline.strftime('%b %d')})"
                for t in open_tasks
                if t.deadline
            ][:5],
            reply_recommendations=[
                f"Reply to: {e.subject} ({e.sender})"
                for e in recent_emails
                if e.analysis and e.analysis.requires_response
            ][:5],
            meetings_and_events=[],
        )

    return stats, briefing
