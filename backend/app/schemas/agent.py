from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


EmailCategory = Literal[
    "urgent",
    "important",
    "work_academic",
    "personal",
    "promotions",
    "spam_suspicious",
    "academic",
    "professional",
    "financial",
    "promotional",
    "automated",
    "other",
]

PriorityLevel = Literal["urgent", "high", "medium", "low"]
NextWorkflowRoute = Literal["none", "reply", "organize", "followup"]


class ExtractedEntities(BaseModel):
    deadlines: list[str] = Field(
        default_factory=list,
        description="ISO-8601 date/datetime strings or explicit date phrases found in the email.",
    )
    requests: list[str] = Field(
        default_factory=list,
        description="Specific requests or questions asked of the recipient.",
    )
    commitments: list[str] = Field(
        default_factory=list,
        description="Commitments or promises made by sender or recipient.",
    )
    key_people_or_orgs: list[str] = Field(
        default_factory=list,
        description="Important people, courses, companies, or institutions mentioned.",
    )


class EmailIntelligenceOutput(BaseModel):
    category: EmailCategory
    intent: str = Field(description="Concise 1-sentence statement of the sender's intent.")
    summary: str = Field(description="Concise 1-2 sentence summary of the email.")
    requires_response: bool
    requires_action: bool
    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)
    reasoning: str = Field(description="Brief explanation of why this classification was chosen.")


class PlannedTaskItem(BaseModel):
    title: str = Field(max_length=250)
    description: str = ""
    deadline_iso: str | None = Field(
        default=None,
        description="ISO-8601 UTC timestamp if a concrete deadline exists, otherwise null.",
    )
    priority: PriorityLevel = "medium"


class ActionPlanOutput(BaseModel):
    priority: PriorityLevel
    requires_response: bool
    next_workflow: NextWorkflowRoute
    tasks_to_create: list[PlannedTaskItem] = Field(default_factory=list)
    recommended_labels: list[str] = Field(default_factory=list)
    followup_reason: str | None = None
    decision_summary: str = Field(
        description="Clear explanation of priority, tasks created, and next workflow route."
    )


class EmailAnalysisResponse(BaseModel):
    id: int
    email_id: int
    category: str
    priority: str
    intent: str
    requires_response: bool
    requires_action: bool
    extracted_info: dict[str, Any]
    summary: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TaskResponse(BaseModel):
    id: int
    email_id: int
    title: str
    description: str
    deadline: datetime | None
    priority: str
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TaskUpdateRequest(BaseModel):
    status: Literal["pending", "in_progress", "completed", "dismissed"] | None = None
    priority: PriorityLevel | None = None


class AgentLogResponse(BaseModel):
    id: int
    graph_thread_id: str
    email_id: int | None
    agent_name: str
    decision: str
    tool_called: str | None
    tool_input: dict[str, Any] | None
    result: str
    created_at: datetime

    model_config = {"from_attributes": True}


class WorkflowRunResponse(BaseModel):
    graph_thread_id: str
    email_id: int
    processing_status: str
    next_workflow: str
    awaiting_approval: bool = False
    analysis: EmailAnalysisResponse
    tasks_created: list[TaskResponse]
    draft: "ApprovalDraftResponse | None" = None
    logs: list[AgentLogResponse]


class BatchAnalyzeResponse(BaseModel):
    processed: int
    results: list[WorkflowRunResponse]


class DraftGenerationOutput(BaseModel):
    reply_subject: str
    reply_body: str = Field(
        description="Contextual, concise email reply ready for user review (empty if organize-only)."
    )
    proposed_action: Literal["reply", "organize", "reply_and_archive", "followup"]
    proposed_labels: list[str] = Field(default_factory=list)
    propose_archive: bool = False
    schedule_followup_days: int | None = Field(
        default=None,
        description="Number of days until follow-up check if tracking a pending response.",
    )
    followup_reason: str | None = None
    action_reasoning: str


class ApprovalDraftResponse(BaseModel):
    id: int
    email_id: int
    graph_thread_id: str
    recipient: str
    subject: str
    body: str
    proposed_action: str
    proposed_labels: list[str]
    approval_status: str
    execution_status: str
    gmail_draft_id: str | None
    sent_message_id: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    email_subject: str | None = None
    email_sender: str | None = None
    email_snippet: str | None = None

    model_config = {"from_attributes": True}


class ApprovalDecisionRequest(BaseModel):
    action: Literal["approve", "reject", "revise"]
    edited_body: str | None = None
    proposed_labels: list[str] | None = None
    archive: bool = False
    feedback: str | None = None


class ApprovalDecisionResponse(BaseModel):
    draft: ApprovalDraftResponse
    processing_status: str
    execution_result: dict[str, Any]


class FollowUpResponse(BaseModel):
    id: int
    email_id: int
    gmail_thread_id: str
    due_at: datetime
    reason: str
    status: str
    created_at: datetime
    updated_at: datetime
    email_subject: str | None = None
    email_sender: str | None = None

    model_config = {"from_attributes": True}


class FollowUpCheckResponse(BaseModel):
    checked: int
    overdue_count: int
    resolved_count: int


class DashboardSummaryResponse(BaseModel):
    total_emails: int
    unread_emails: int
    analyzed_emails: int
    pending_analysis_emails: int
    urgent_emails: int
    high_priority_emails: int
    pending_tasks: int
    pending_approvals: int
    overdue_followups: int = 0
    category_breakdown: dict[str, int]
    priority_breakdown: dict[str, int]
