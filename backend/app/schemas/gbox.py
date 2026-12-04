from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.agent import ApprovalDraftResponse, EmailAnalysisResponse
from app.schemas.email import EmailSummary

ReplyTone = Literal["professional", "formal", "friendly", "concise", "apologetic"]


class EmailStatePatchRequest(BaseModel):
    is_unread: bool | None = None
    is_starred: bool | None = None
    is_archived: bool | None = None
    is_trashed: bool | None = None


class ComposeEmailRequest(BaseModel):
    to_email: str
    subject: str
    body: str
    thread_id: str | None = None
    confirmed: bool = Field(
        default=False,
        description="Explicit user confirmation required before sending.",
    )


class ComposeEmailResponse(BaseModel):
    sent: bool
    gmail_message_id: str
    gmail_thread_id: str
    email: EmailSummary


class SearchIntentOutput(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    sender_hints: list[str] = Field(default_factory=list)
    category_hint: str | None = None
    has_attachments: bool | None = None
    days_back: int | None = None
    search_reasoning: str = ""


class SearchMatchItem(BaseModel):
    email: EmailSummary
    relevance_score: int
    match_reason: str


class AISearchResponse(BaseModel):
    query: str
    mode: Literal["keyword", "ai"]
    interpretation: str
    total: int
    matches: list[SearchMatchItem]


class StructuredEmailSummary(BaseModel):
    overview: str
    important_points: list[str] = Field(default_factory=list)
    dates_and_deadlines: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    questions_to_answer: list[str] = Field(default_factory=list)
    attachments_mentioned: list[str] = Field(default_factory=list)


class SummarizeEmailResponse(BaseModel):
    email_id: int
    summary: StructuredEmailSummary
    cached: bool = False


class AIReplyRequest(BaseModel):
    tone: ReplyTone = "professional"
    instructions: str = ""
    draft_id: int | None = None


class AIReplyResponse(BaseModel):
    draft: ApprovalDraftResponse
    sender_intent: str
    tone: ReplyTone


class DailyBriefingOutput(BaseModel):
    headline: str
    executive_summary: str
    urgent_highlights: list[str] = Field(default_factory=list)
    upcoming_deadlines: list[str] = Field(default_factory=list)
    reply_recommendations: list[str] = Field(default_factory=list)
    meetings_and_events: list[str] = Field(default_factory=list)


class DailyBriefingResponse(BaseModel):
    generated_at: datetime
    stats: dict[str, int]
    briefing: DailyBriefingOutput


class OrchestratorPlanOutput(BaseModel):
    understood_intent: str
    execution_plan: list[str] = Field(default_factory=list)
    primary_action: Literal[
        "search_emails",
        "summarize_emails",
        "search_and_draft_reply",
        "list_tasks_and_deadlines",
        "check_followups",
        "daily_briefing",
        "general_qa",
    ]
    search_query: str | None = None
    reply_instructions: str | None = None
    reply_tone: ReplyTone = "professional"
    unread_only: bool = False
    priority_filter: str | None = None


class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    active_email_id: int | None = None


class ChatMessageResponse(BaseModel):
    id: int
    session_id: str
    role: str
    content: str
    referenced_emails: list[EmailSummary] = Field(default_factory=list)
    generated_draft: ApprovalDraftResponse | None = None
    agent_trace: dict[str, Any] | None = None
    created_at: datetime


class UserSettingsResponse(BaseModel):
    email: str | None = None
    name: str = ""
    vip_senders: list[str] = Field(default_factory=list)
    default_reply_tone: ReplyTone = "professional"
    signature: str = ""


class UserSettingsUpdateRequest(BaseModel):
    vip_senders: list[str] | None = None
    default_reply_tone: ReplyTone | None = None
    signature: str | None = None


class EmailSummaryWithAnalysis(EmailSummary):
    analysis: EmailAnalysisResponse | None = None


class OneLinerLLMItem(BaseModel):
    email_id: int
    one_liner: str = Field(
        description="Single crisp sentence (max ~18 words) summarizing what the email is about or asks."
    )
    suggested_priority: Literal["urgent", "high", "medium", "low"] = "medium"


class OneLinerBatchLLMOutput(BaseModel):
    items: list[OneLinerLLMItem] = Field(default_factory=list)


class OneLinerDigestItem(BaseModel):
    email_id: int
    sender: str
    subject: str
    received_at: datetime | None
    is_unread: bool
    category: str | None = None
    priority: str = "medium"
    one_liner: str
    cached: bool = False


class OneLinerDigestResponse(BaseModel):
    mode: Literal["date", "latest"]
    target_date: str | None = None
    fallback_to_latest: bool = False
    total: int
    items: list[OneLinerDigestItem]
