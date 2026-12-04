from typing import Any, TypedDict


class MailMateState(TypedDict, total=False):
    """Shared JSON-serializable state passed across LangGraph nodes."""

    graph_thread_id: str
    email_id: int
    user_id: int
    email_payload: dict[str, Any]
    analysis: dict[str, Any]
    analysis_id: int
    action_plan: dict[str, Any]
    created_task_ids: list[int]
    next_workflow: str
    draft_id: int
    proposed_action: str
    proposed_labels: list[str]
    propose_archive: bool
    approval_decision: dict[str, Any]
    execution_result: dict[str, Any]
