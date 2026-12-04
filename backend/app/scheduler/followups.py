import logging
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.tools import record_agent_log
from app.core.database import AsyncSessionLocal
from app.models.models import Email, FollowUp
from app.services import gmail_service

logger = logging.getLogger(__name__)


async def check_pending_followups(db: AsyncSession) -> dict[str, int]:
    """Check due follow-ups against Gmail threads and flag overdue threads."""
    now = datetime.now(timezone.utc)
    rows = list(
        (
            await db.execute(
                select(FollowUp).where(FollowUp.status == "waiting")
            )
        )
        .scalars()
        .all()
    )

    account = await gmail_service.get_connected_account(db)
    overdue_count = 0
    resolved_count = 0

    for row in rows:
        due_at = (
            row.due_at.replace(tzinfo=timezone.utc)
            if row.due_at.tzinfo is None
            else row.due_at.astimezone(timezone.utc)
        )
        if due_at > now:
            continue

        email_row = await db.get(Email, row.email_id)
        answered = False
        if account is not None and email_row is not None:
            try:
                answered = await gmail_service.check_thread_for_newer_message(
                    db,
                    account,
                    gmail_thread_id=row.gmail_thread_id,
                    known_gmail_message_id=email_row.gmail_message_id,
                )
            except gmail_service.GmailServiceError:
                answered = False

        if answered:
            row.status = "resolved"
            resolved_count += 1
            await record_agent_log(
                db,
                graph_thread_id=f"followup-{row.id}",
                email_id=row.email_id,
                agent_name="Action & Monitoring Agent",
                decision="Detected newer thread activity; marked follow-up resolved.",
                tool_called="check_pending_followups",
                tool_input={"followup_id": row.id},
                result="status=resolved",
            )
        else:
            row.status = "overdue"
            overdue_count += 1
            await record_agent_log(
                db,
                graph_thread_id=f"followup-{row.id}",
                email_id=row.email_id,
                agent_name="Action & Monitoring Agent",
                decision=(
                    f"Follow-up #{row.id} is overdue ({row.reason}). "
                    "Recommend sending a gentle follow-up."
                ),
                tool_called="check_pending_followups",
                tool_input={"followup_id": row.id},
                result="status=overdue",
            )

    await db.commit()
    return {
        "checked": len(rows),
        "overdue_count": overdue_count,
        "resolved_count": resolved_count,
    }


async def _scheduled_followup_job() -> None:
    try:
        async with AsyncSessionLocal() as db:
            summary = await check_pending_followups(db)
            if summary["overdue_count"] or summary["resolved_count"]:
                logger.info("Scheduled follow-up check summary: %s", summary)
    except Exception:  # noqa: BLE001
        logger.exception("Scheduled follow-up check failed")


def start_followup_scheduler() -> AsyncIOScheduler:
    """Create and start APScheduler for periodic follow-up monitoring."""
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _scheduled_followup_job,
        "interval",
        minutes=5,
        id="mailmate_followup_monitor",
        replace_existing=True,
    )
    scheduler.start()
    return scheduler
