from datetime import datetime
from typing import Any
from pydantic import BaseModel

from app.schemas.agent import EmailAnalysisResponse


class EmailSummary(BaseModel):
    id: int
    gmail_message_id: str
    gmail_thread_id: str
    sender: str
    recipients: list[str]
    subject: str
    snippet: str
    received_at: datetime | None
    gmail_labels: list[str]
    attachments: list[dict[str, Any]] = []
    is_unread: bool
    is_starred: bool = False
    is_archived: bool = False
    is_trashed: bool = False
    folder: str = "inbox"
    processing_status: str
    analysis: EmailAnalysisResponse | None = None

    model_config = {"from_attributes": True}


class EmailDetail(EmailSummary):
    clean_body: str
    html_body: str | None = None
    created_at: datetime


class EmailListResponse(BaseModel):
    total: int
    items: list[EmailSummary]


class EmailSyncRequest(BaseModel):
    query: str = "in:inbox"
    max_results: int = 20


class EmailSyncResponse(BaseModel):
    fetched: int
    inserted: int
    skipped: int
    last_synced_at: datetime


class ThreadResponse(BaseModel):
    gmail_thread_id: str
    messages: list[EmailDetail]
