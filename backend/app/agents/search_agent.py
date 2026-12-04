import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.tools import record_agent_log
from app.models.models import Email
from app.schemas.gbox import SearchIntentOutput
from app.services.llm_service import LLMServiceError, generate_structured

AGENT_NAME = "Search Agent"


_STOPWORDS = {
    "find",
    "show",
    "get",
    "the",
    "mail",
    "mails",
    "email",
    "emails",
    "from",
    "for",
    "with",
    "about",
    "that",
    "this",
    "where",
    "when",
    "have",
    "were",
    "was",
    "are",
    "and",
    "you",
    "your",
}


async def run_search_agent(
    db: AsyncSession,
    *,
    query: str,
    use_ai: bool = True,
    limit: int = 20,
    graph_thread_id: str | None = None,
) -> tuple[str, list[tuple[Email, int, str]]]:
    """Search synced emails using natural-language understanding + SQL/keyword scoring."""
    run_id = graph_thread_id or f"search-{uuid.uuid4().hex[:8]}"
    clean_query = query.strip()
    raw_tokens = [w.strip(".,?!\"'") for w in clean_query.split()]
    filtered_tokens = [
        w for w in raw_tokens if len(w) > 2 and w.lower() not in _STOPWORDS
    ] or [w for w in raw_tokens if len(w) > 1]
    intent = SearchIntentOutput(
        keywords=filtered_tokens,
        search_reasoning=f"Keyword search for: {', '.join(filtered_tokens) or clean_query}",
    )

    if use_ai and clean_query:
        try:
            intent = await generate_structured(
                system_instruction=(
                    "You are the Search Agent in Gbox. Extract search filters from a user's "
                    "natural-language email query. Return concise root keywords (e.g. 'assignment', "
                    "'deadline', 'placement', 'interview', 'meeting'), sender hints (e.g. 'professor', "
                    "'coordinator', or names), optional category_hint, has_attachments, and days_back."
                ),
                prompt=f"User query: {clean_query}",
                response_schema=SearchIntentOutput,
            )
        except LLMServiceError:
            # Graceful fallback to keyword extraction if LLM is unavailable
            pass

    stmt = (
        select(Email)
        .options(selectinload(Email.analysis))
        .where(Email.is_trashed.is_(False))
        .order_by(Email.received_at.desc(), Email.id.desc())
        .limit(150)
    )
    candidates = list((await db.execute(stmt)).scalars().all())

    cutoff: datetime | None = None
    if intent.days_back and intent.days_back > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=intent.days_back)

    lower_q = clean_query.lower()
    keywords = [k.lower() for k in intent.keywords if k.strip()]
    sender_hints = [s.lower() for s in intent.sender_hints if s.strip()]

    scored: list[tuple[Email, int, str]] = []
    for email in candidates:
        if cutoff and email.received_at:
            rec = (
                email.received_at.replace(tzinfo=timezone.utc)
                if email.received_at.tzinfo is None
                else email.received_at.astimezone(timezone.utc)
            )
            if rec < cutoff:
                continue

        if intent.has_attachments and not email.attachments:
            continue

        haystack_subject = (email.subject or "").lower()
        haystack_sender = (email.sender or "").lower()
        haystack_body = f"{email.clean_body or ''} {email.snippet or ''}".lower()
        haystack_att = " ".join(
            str(a.get("filename") or "").lower() for a in (email.attachments or [])
        )
        analysis_text = ""
        if email.analysis:
            analysis_text = (
                f"{email.analysis.category} {email.analysis.intent} "
                f"{email.analysis.summary} {email.analysis.extracted_info}"
            ).lower()

        score = 0
        reasons: list[str] = []

        if lower_q and (lower_q in haystack_subject or lower_q in haystack_body):
            score += 6
            reasons.append("Exact phrase match")

        for kw in keywords:
            if kw in haystack_subject:
                score += 4
                reasons.append(f"Subject matches '{kw}'")
            elif kw in haystack_body:
                score += 2
                reasons.append(f"Body matches '{kw}'")
            elif kw in haystack_att:
                score += 3
                reasons.append(f"Attachment matches '{kw}'")
            elif kw in analysis_text:
                score += 2
                reasons.append(f"AI analysis matches '{kw}'")

        for sh in sender_hints:
            if sh in haystack_sender or sh in haystack_body or sh in analysis_text:
                score += 3
                reasons.append(f"Sender/context matches '{sh}'")

        if intent.category_hint and email.analysis:
            if intent.category_hint.lower() in email.analysis.category.lower():
                score += 2
                reasons.append(f"Category '{email.analysis.category}'")

        if score > 0:
            dedup_reasons = ", ".join(dict.fromkeys(reasons))[:180]
            scored.append((email, score, dedup_reasons))

    scored.sort(key=lambda item: (item[1], item[0].id), reverse=True)
    top_matches = scored[:limit]

    await record_agent_log(
        db,
        graph_thread_id=run_id,
        email_id=top_matches[0][0].id if top_matches else None,
        agent_name=AGENT_NAME,
        decision=(
            f"Interpreted query '{clean_query}' -> keywords={intent.keywords}, "
            f"sender_hints={intent.sender_hints}."
        ),
        tool_called="search_emails",
        tool_input={"query": clean_query, "use_ai": use_ai},
        result=f"matched={len(top_matches)} emails",
    )
    await db.flush()

    return intent.search_reasoning or f"Searched for: {clean_query}", top_matches
