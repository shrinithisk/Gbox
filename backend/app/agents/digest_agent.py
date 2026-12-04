import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.tools import record_agent_log
from app.models.models import Email, EmailAnalysis
from app.schemas.gbox import (
    OneLinerBatchLLMOutput,
    OneLinerDigestItem,
    OneLinerDigestResponse,
)
from app.services.llm_service import LLMServiceError, generate_structured

AGENT_NAME = "Summarisation Agent"


def _local_day_utc_bounds(
    target_date_str: str, tz_offset_minutes: int
) -> tuple[datetime, datetime]:
    """Convert YYYY-MM-DD + browser getTimezoneOffset() into UTC [start, end)."""
    year, month, day = map(int, target_date_str.split("-"))
    local_tz = timezone(timedelta(minutes=-tz_offset_minutes))
    local_start = datetime(year, month, day, 0, 0, 0, tzinfo=local_tz)
    utc_start = local_start.astimezone(timezone.utc)
    return utc_start, utc_start + timedelta(days=1)


async def generate_one_liner_digest(
    db: AsyncSession,
    *,
    target_date: str | None = None,
    mode: str = "date",
    limit: int = 10,
    tz_offset_minutes: int = 0,
    force_refresh: bool = False,
) -> OneLinerDigestResponse:
    """Return crisp one-line summaries for a specific date or the latest N emails."""
    effective_limit = min(max(limit, 1), 15)
    fallback_to_latest = False
    resolved_mode = "latest" if mode == "latest" or not target_date else "date"

    emails: list[Email] = []
    if resolved_mode == "date" and target_date:
        utc_start, utc_end = _local_day_utc_bounds(target_date, tz_offset_minutes)
        emails = list(
            (
                await db.execute(
                    select(Email)
                    .options(selectinload(Email.analysis))
                    .where(
                        Email.is_trashed.is_(False),
                        Email.folder != "sent",
                        Email.received_at >= utc_start,
                        Email.received_at < utc_end,
                    )
                    .order_by(Email.received_at.desc(), Email.id.desc())
                    .limit(effective_limit)
                )
            )
            .scalars()
            .all()
        )
        if not emails:
            fallback_to_latest = True
            resolved_mode = "latest"

    if resolved_mode == "latest":
        emails = list(
            (
                await db.execute(
                    select(Email)
                    .options(selectinload(Email.analysis))
                    .where(
                        Email.is_trashed.is_(False),
                        Email.folder != "sent",
                    )
                    .order_by(Email.received_at.desc(), Email.id.desc())
                    .limit(effective_limit)
                )
            )
            .scalars()
            .all()
        )

    cached_by_id: dict[int, tuple[str, str]] = {}
    need_generation: list[Email] = []

    for em in emails:
        existing_one_liner = None
        existing_prio = "medium"
        if em.analysis:
            existing_prio = em.analysis.priority or "medium"
            info = em.analysis.extracted_info or {}
            if isinstance(info, dict) and info.get("one_liner"):
                existing_one_liner = str(info["one_liner"])
            elif em.analysis.summary:
                existing_one_liner = str(em.analysis.summary)

        if existing_one_liner and not force_refresh:
            cached_by_id[em.id] = (existing_one_liner, existing_prio)
        else:
            need_generation.append(em)

    generated_by_id: dict[int, tuple[str, str]] = {}
    if need_generation:
        email_blocks = "\n".join(
            (
                f"ID={em.id} | From={em.sender} | Subject={em.subject}\n"
                f"Body={(em.clean_body or em.snippet)[:600]}"
            )
            for em in need_generation
        )
        try:
            batch = await generate_structured(
                system_instruction=(
                    "You are Gbox's Digest Summarizer. For each email provided, write a crisp "
                    "one-line summary (under 18 words) that tells the user immediately what it is "
                    "about or if action is needed, plus a suggested_priority (urgent, high, medium, low). "
                    "Preserve the exact email_id."
                ),
                prompt=f"Summarize these {len(need_generation)} emails:\n\n{email_blocks}",
                response_schema=OneLinerBatchLLMOutput,
            )
            for item in batch.items:
                generated_by_id[item.email_id] = (
                    item.one_liner.strip(),
                    item.suggested_priority,
                )

            # Persist generated one-liners into EmailAnalysis so future loads are instant
            for em in need_generation:
                gen = generated_by_id.get(em.id)
                if not gen:
                    continue
                one_liner, prio = gen
                if em.analysis is None:
                    db.add(
                        EmailAnalysis(
                            email_id=em.id,
                            category="important" if prio in {"urgent", "high"} else "personal",
                            priority=prio,
                            intent=one_liner[:256],
                            requires_response=False,
                            requires_action=False,
                            extracted_info={"one_liner": one_liner},
                            summary=one_liner,
                        )
                    )
                else:
                    info = dict(em.analysis.extracted_info or {})
                    info["one_liner"] = one_liner
                    em.analysis.extracted_info = info

            await record_agent_log(
                db,
                graph_thread_id=f"digest-{uuid.uuid4().hex[:8]}",
                email_id=need_generation[0].id,
                agent_name=AGENT_NAME,
                decision=f"Batch-generated {len(generated_by_id)} one-line email summaries.",
                tool_called="generate_one_liner_digest",
                tool_input={"mode": resolved_mode, "target_date": target_date, "count": len(need_generation)},
                result=f"generated={len(generated_by_id)}",
            )
            await db.commit()
        except LLMServiceError:
            # Graceful fallback to snippet if quota/network unavailable
            for em in need_generation:
                generated_by_id[em.id] = (
                    (em.snippet or em.subject)[:140],
                    em.analysis.priority if em.analysis else "medium",
                )

    digest_items: list[OneLinerDigestItem] = []
    for em in emails:
        if em.id in cached_by_id:
            one_liner, prio = cached_by_id[em.id]
            is_cached = True
        elif em.id in generated_by_id:
            one_liner, prio = generated_by_id[em.id]
            is_cached = False
        else:
            one_liner = (em.snippet or em.subject)[:140]
            prio = em.analysis.priority if em.analysis else "medium"
            is_cached = False

        digest_items.append(
            OneLinerDigestItem(
                email_id=em.id,
                sender=em.sender,
                subject=em.subject,
                received_at=em.received_at,
                is_unread=em.is_unread,
                category=em.analysis.category if em.analysis else None,
                priority=prio,
                one_liner=one_liner,
                cached=is_cached,
            )
        )

    return OneLinerDigestResponse(
        mode="latest" if resolved_mode == "latest" else "date",
        target_date=target_date,
        fallback_to_latest=fallback_to_latest,
        total=len(digest_items),
        items=digest_items,
    )
