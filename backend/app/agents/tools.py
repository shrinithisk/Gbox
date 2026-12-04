from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import AgentLog, Email, FollowUp, Task, User


async def record_agent_log(
    db: AsyncSession,
    *,
    graph_thread_id: str,
    email_id: int | None,
    agent_name: str,
    decision: str,
    tool_called: str | None = None,
    tool_input: dict[str, Any] | None = None,
    result: str = "",
) -> AgentLog:
    """Persist an auditable agent decision or tool execution entry."""
    entry = AgentLog(
        graph_thread_id=graph_thread_id,
        email_id=email_id,
        agent_name=agent_name,
        decision=decision,
        tool_called=tool_called,
        tool_input=tool_input,
        result=result[:1000],
    )
    db.add(entry)
    await db.flush()
    return entry


async def fetch_email_tool(db: AsyncSession, email_id: int) -> dict[str, Any]:
    """Tool: fetch full stored email metadata and clean body."""
    email = await db.get(Email, email_id)
    if email is None:
        return {"found": False, "email_id": email_id}
    return {
        "found": True,
        "email_id": email.id,
        "gmail_message_id": email.gmail_message_id,
        "gmail_thread_id": email.gmail_thread_id,
        "sender": email.sender,
        "recipients": email.recipients,
        "subject": email.subject,
        "received_at": email.received_at.isoformat() if email.received_at else None,
        "gmail_labels": email.gmail_labels,
        "is_unread": email.is_unread,
        "body": (email.clean_body or email.snippet)[:4000],
    }


async def fetch_email_thread_tool(
    db: AsyncSession, gmail_thread_id: str
) -> dict[str, Any]:
    """Tool: fetch chronological messages belonging to the same Gmail thread."""
    rows = (
        await db.execute(
            select(Email)
            .where(Email.gmail_thread_id == gmail_thread_id)
            .order_by(Email.received_at.asc(), Email.id.asc())
        )
    ).scalars().all()
    return {
        "gmail_thread_id": gmail_thread_id,
        "message_count": len(rows),
        "messages": [
            {
                "email_id": r.id,
                "sender": r.sender,
                "subject": r.subject,
                "received_at": r.received_at.isoformat() if r.received_at else None,
                "excerpt": (r.clean_body or r.snippet)[:800],
            }
            for r in rows
        ],
    }


async def search_related_emails_tool(
    db: AsyncSession,
    *,
    user_id: int,
    sender_query: str = "",
    keyword: str = "",
    exclude_email_id: int | None = None,
) -> dict[str, Any]:
    """Tool: search previously synced emails by sender or subject keyword."""
    stmt = select(Email).where(Email.user_id == user_id)
    if exclude_email_id is not None:
        stmt = stmt.where(Email.id != exclude_email_id)

    filters = []
    if sender_query.strip():
        filters.append(Email.sender.ilike(f"%{sender_query.strip()}%"))
    if keyword.strip():
        kw = f"%{keyword.strip()}%"
        filters.append(or_(Email.subject.ilike(kw), Email.snippet.ilike(kw)))
    if filters:
        stmt = stmt.where(or_(*filters))

    rows = (
        await db.execute(stmt.order_by(Email.received_at.desc()).limit(5))
    ).scalars().all()
    return {
        "match_count": len(rows),
        "matches": [
            {
                "email_id": r.id,
                "sender": r.sender,
                "subject": r.subject,
                "received_at": r.received_at.isoformat() if r.received_at else None,
                "snippet": r.snippet[:250],
            }
            for r in rows
        ],
    }


async def get_user_preferences_tool(db: AsyncSession, user_id: int) -> dict[str, Any]:
    """Tool: retrieve stored user preferences and VIP rules."""
    user = await db.get(User, user_id)
    prefs = dict(user.preferences) if user and user.preferences else {}
    return {
        "user_id": user_id,
        "email": user.email if user else None,
        "preferences": prefs,
    }


async def get_pending_tasks_tool(db: AsyncSession, user_id: int) -> dict[str, Any]:
    """Tool: list existing pending or in-progress tasks for deduplication & load context."""
    rows = (
        await db.execute(
            select(Task)
            .where(Task.user_id == user_id, Task.status.in_(["pending", "in_progress"]))
            .order_by(Task.deadline.asc().nulls_last(), Task.id.desc())
            .limit(20)
        )
    ).scalars().all()
    return {
        "pending_count": len(rows),
        "tasks": [
            {
                "task_id": t.id,
                "email_id": t.email_id,
                "title": t.title,
                "priority": t.priority,
                "status": t.status,
                "deadline": t.deadline.isoformat() if t.deadline else None,
            }
            for t in rows
        ],
    }


def check_deadline_tool(deadlines: list[str]) -> dict[str, Any]:
    """Tool: parse ISO-8601 deadlines and compute hours remaining."""
    now = datetime.now(timezone.utc)
    parsed_deadlines: list[dict[str, Any]] = []
    min_hours: float | None = None

    for raw in deadlines:
        try:
            normalized = raw.strip().replace("Z", "+00:00")
            dt = datetime.fromisoformat(normalized)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            hours_left = round((dt - now).total_seconds() / 3600.0, 1)
            parsed_deadlines.append(
                {
                    "raw": raw,
                    "iso_utc": dt.astimezone(timezone.utc).isoformat(),
                    "hours_remaining": hours_left,
                    "is_overdue": hours_left < 0,
                }
            )
            if min_hours is None or hours_left < min_hours:
                min_hours = hours_left
        except ValueError:
            parsed_deadlines.append({"raw": raw, "iso_utc": None, "hours_remaining": None})

    return {
        "evaluated_at_utc": now.isoformat(),
        "parsed": parsed_deadlines,
        "soonest_hours_remaining": min_hours,
    }


def calculate_priority_tool(
    *,
    category: str,
    requires_response: bool,
    requires_action: bool,
    soonest_hours_remaining: float | None = None,
    sender: str = "",
    vip_senders: list[str] | None = None,
) -> dict[str, Any]:
    """Tool: deterministic priority scoring baseline to inform Task & Decision Agent."""
    score = 0
    reasons: list[str] = []

    if category in {"urgent", "important", "work_academic", "academic", "professional", "financial"}:
        score += 2
        reasons.append(f"category={category}(+2)")
    elif category in {"promotions", "spam_suspicious", "promotional", "automated"}:
        score -= 2
        reasons.append(f"category={category}(-2)")

    if requires_response:
        score += 2
        reasons.append("requires_response(+2)")
    if requires_action:
        score += 2
        reasons.append("requires_action(+2)")

    if soonest_hours_remaining is not None:
        if soonest_hours_remaining <= 48:
            score += 4
            reasons.append("deadline<=48h(+4)")
        elif soonest_hours_remaining <= 168:
            score += 2
            reasons.append("deadline<=7d(+2)")

    if vip_senders and any(v.lower() in sender.lower() for v in vip_senders):
        score += 3
        reasons.append("vip_sender(+3)")

    if score >= 6:
        priority = "urgent"
    elif score >= 4:
        priority = "high"
    elif score >= 1:
        priority = "medium"
    else:
        priority = "low"

    return {"score": score, "suggested_priority": priority, "reasons": reasons}


def _parse_optional_deadline(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


async def create_task_tool(
    db: AsyncSession,
    *,
    user_id: int,
    email_id: int,
    title: str,
    description: str,
    deadline_iso: str | None,
    priority: str,
) -> tuple[Task, bool]:
    """Tool: create a task idempotently (avoid duplicates on re-analysis of same email)."""
    clean_title = title.strip()[:300]
    existing = (
        await db.execute(
            select(Task).where(
                Task.user_id == user_id,
                Task.email_id == email_id,
                Task.title == clean_title,
            )
        )
    ).scalar_one_or_none()

    parsed_deadline = _parse_optional_deadline(deadline_iso)
    if existing is not None:
        existing.description = description
        existing.priority = priority
        if parsed_deadline is not None:
            existing.deadline = parsed_deadline
        await db.flush()
        return existing, False

    task = Task(
        user_id=user_id,
        email_id=email_id,
        title=clean_title,
        description=description,
        deadline=parsed_deadline,
        priority=priority,
        status="pending",
    )
    db.add(task)
    await db.flush()
    return task, True


async def update_task_tool(
    db: AsyncSession,
    *,
    task_id: int,
    status: str | None = None,
    priority: str | None = None,
) -> Task | None:
    """Tool: update an existing task's status or priority."""
    task = await db.get(Task, task_id)
    if task is None:
        return None
    if status is not None:
        task.status = status
    if priority is not None:
        task.priority = priority
    await db.flush()
    return task


async def schedule_followup_tool(
    db: AsyncSession,
    *,
    user_id: int,
    email_id: int,
    gmail_thread_id: str,
    days_ahead: int,
    reason: str,
) -> tuple[FollowUp, bool]:
    """Tool: schedule or update a follow-up reminder for an email thread."""
    due_at = datetime.now(timezone.utc) + timedelta(days=max(days_ahead, 1))
    existing = (
        await db.execute(
            select(FollowUp).where(
                FollowUp.user_id == user_id,
                FollowUp.email_id == email_id,
                FollowUp.status.in_(["waiting", "overdue"]),
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        existing.due_at = due_at
        existing.reason = reason
        existing.status = "waiting"
        await db.flush()
        return existing, False

    row = FollowUp(
        user_id=user_id,
        email_id=email_id,
        gmail_thread_id=gmail_thread_id,
        due_at=due_at,
        reason=reason,
        status="waiting",
    )
    db.add(row)
    await db.flush()
    return row, True
