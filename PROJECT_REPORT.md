# Gbox — Detailed Project Report

**Project Title:** Gbox — Agentic AI-Based Intelligent Email Management and Workflow Automation System  
**Repository:** https://github.com/shrinithisk/Gbox (`main`)  

---

## 1. Abstract & Problem Statement

Modern knowledge workers, students, and teams receive high volumes of mixed emails daily—ranging from urgent security alerts, academic/work deadlines, and action-requiring threads to automated notifications and promotional newsletters. Traditional email clients only store and display messages passively, forcing users to manually read, triage, track commitments, check whether replies are overdue, and draft responses from scratch.

**Gbox** solves inbox overload by wrapping Gmail in a **multi-agent Agentic AI architecture** built on **FastAPI**, **LangGraph**, **Google Gemini (`gemini-2.5-flash`)**, **PostgreSQL 16**, **APScheduler**, and **React 18**. Unlike single-prompt AI wrappers, Gbox uses specialized tool-calling agents that maintain stateful memory in PostgreSQL, combine LLM reasoning with deterministic scoring/deadline tools, monitor unanswered threads autonomously in the background, and pause at durable **Human-in-the-Loop (HITL)** checkpoints before sending any email or modifying Gmail state.

---

## 2. Project Objectives

1. **Secure Gmail Integration:** Authenticate via Google OAuth 2.0 (`openid`, `userinfo.email`, `userinfo.profile`, `gmail.readonly`, `gmail.send`, `gmail.modify`), encrypt tokens at rest using Fernet symmetric encryption, and parse multipart MIME/HTML payloads safely.
2. **Stateful Multi-Agent Email Triage:** Process emails through a multi-node LangGraph `StateGraph` (`Email Intelligence Agent` -> `Task & Decision Agent` -> `Action & Monitoring Agent`) backed by PostgreSQL checkpointing (`AsyncPostgresSaver`).
3. **Human-in-the-Loop Safety:** Enforce an explicit `interrupt()` checkpoint gate and local confirmation workflow (`EmailDraft`) so no reply or label/archive mutation executes in Gmail without human review (`approve`, `revise`, or `reject`).
4. **Conversational Orchestrator Workspace:** Provide an AI Assistant capable of planning multi-step operations, searching synced mail, generating tone-customized replies, summarizing messages, listing extracted deadlines, and creating daily executive briefings.
5. **Quick Triage UX:** Deliver a clean Gmail-style web interface with folder navigation, fast SQL keyword search, date-scoped/latest-N one-liner digests (`Mail Digest`), and daily intelligence highlights (`AI Insights`).
6. **Quota & Reliability Resilience:** Isolate high-volume classification calls onto a separate Gemini API key (`GEMINI_CLASSIFY_API_KEY`) with automatic HTTP `429` failover to `GEMINI_API_KEY` and exponential backoff on transient `5xx` errors.

---

## 3. System Architecture

Gbox uses a decoupled four-tier architecture: **Presentation (React SPA)**, **Application & Agent Orchestration (FastAPI + LangGraph + APScheduler)**, **Persistence (PostgreSQL 16)**, and **External Cloud APIs (Google Gmail + Gemini)**.

```mermaid
flowchart TB
    User["User (Browser)"]

    subgraph FE["Frontend — React 18 + TypeScript + Tailwind CSS (:5173)"]
        Layout["Layout & Keyword Search"]
        Inbox["GboxInbox & EmailDetailPage"]
        Digest["Mail Digest (/digest)"]
        Insights["AI Insights (/insights)"]
        Drafts["Drafts Approval Queue (/drafts)"]
        Assistant["AI Assistant (/assistant)"]
    end

    subgraph BE["Backend — FastAPI + Uvicorn (:8000)"]
        Routers["8 REST Routers + /health"]
        Graph["LangGraph StateGraph (3-Agent Pipeline + HITL Interrupt)"]
        Orch["Orchestrator & Specialized Agents (Search, Summary, Reply, Digest, Briefing)"]
        Sched["APScheduler (5-Min Follow-Up Monitor)"]
        LLM["LLM Service (Dual-Key Routing, Retry & Tool Calling)"]
        Gmail["Gmail OAuth & REST Service"]
        Mime["MIME & BeautifulSoup HTML Sanitizer"]
        Sec["Security (Fernet Encryption & OAuth State TTL)"]
    end

    subgraph DB["Persistence — PostgreSQL 16 (:5432)"]
        Tables["9 Relational ORM Tables (Alembic 0001-0003)"]
        Ckpt["LangGraph AsyncPostgresSaver Checkpoints"]
    end

    subgraph Cloud["External Services"]
        GoogleAPI["Google OAuth 2.0 & Gmail API"]
        GeminiAPI["Google Gemini API (gemini-2.5-flash)"]
    end

    User --> FE
    FE -->|"REST JSON"| Routers
    Routers --> Graph
    Routers --> Orch
    Sched --> Gmail
    Sched --> Tables
    Graph --> LLM
    Graph --> Gmail
    Graph --> Tables
    Graph --> Ckpt
    Orch --> LLM
    Orch --> Gmail
    Orch --> Tables
    Gmail --> Mime
    Gmail --> Sec
    Gmail --> GoogleAPI
    LLM -->|"Primary or Classify Key"| GeminiAPI
```

### Architectural Highlights
- **Lifespan Management (`backend/app/main.py`):** On startup, FastAPI opens an async `psycopg_pool.AsyncConnectionPool`, initializes LangGraph checkpoint tables via `AsyncPostgresSaver.setup()`, compiles the `StateGraph`, and starts the `AsyncIOScheduler` background monitor.
- **Dual-Key Quota Isolation (`backend/app/services/llm_service.py`):** Calls inside `use_llm_purpose("classify")` prioritize `GEMINI_CLASSIFY_API_KEY` (used by `Email Intelligence Agent` and `Task & Decision Agent`), reserving `GEMINI_API_KEY` for interactive summarization, reply drafting, daily briefing, one-liner digest, and assistant chat. On `429`, `_call_gemini_with_retry` automatically falls back to the alternate configured key.

---

## 4. Technology Stack & Project Layout

| Component | Technologies Used | Configuration / Source |
| :--- | :--- | :--- |
| **Backend API** | Python 3.11+, FastAPI `>=0.115.0`, Uvicorn `>=0.30.0`, Pydantic Settings | [backend/pyproject.toml](backend/pyproject.toml) |
| **Agent Framework** | LangGraph `>=0.3.0`, `langgraph-checkpoint-postgres >=2.0.0`, `google-genai >=1.0.0` | [backend/app/agents/graph.py](backend/app/agents/graph.py) |
| **Database & Migrations** | PostgreSQL `16-alpine` (Docker), SQLAlchemy Async `>=2.0.35`, Psycopg 3, Alembic | [docker-compose.yml](docker-compose.yml) |
| **Email & Security** | `google-api-python-client`, `google-auth-oauthlib`, `cryptography` (Fernet), `beautifulsoup4` | [backend/app/services/gmail_service.py](backend/app/services/gmail_service.py) |
| **Background Tasks** | APScheduler `AsyncIOScheduler >=3.10.4` | [backend/app/scheduler/followups.py](backend/app/scheduler/followups.py) |
| **Frontend SPA** | React `18.3.1`, TypeScript `5.7.2`, Vite `6.0.3`, React Router `6.28.0`, Tailwind CSS `3.4.17`, `lucide-react` | [frontend/package.json](frontend/package.json) |
| **Testing** | `pytest >=8.3.0`, `pytest-asyncio >=0.24.0`, `aiosqlite >=0.20.0` | [backend/tests/](backend/tests/) |

---

## 5. Database Design

Defined in [backend/app/models/models.py](backend/app/models/models.py) and versioned across three Alembic migrations (`0001_initial_schema`, `0002_gbox_email_fields`, `0003_email_html_body`), the schema contains **9 application tables**:

```mermaid
erDiagram
    users ||--o{ gmail_accounts : "connects"
    users ||--o{ emails : "owns"
    users ||--o{ tasks : "tracks"
    users ||--o{ chat_messages : "sends"
    gmail_accounts ||--o{ emails : "syncs"
    emails ||--o| email_analysis : "has"
    emails ||--o{ tasks : "spawns"
    emails ||--o{ email_drafts : "proposes"
    emails ||--o{ followups : "monitors"
    emails ||--o{ agent_logs : "logs"

    users {
        int id PK
        string email UK
        string name
        json preferences "vip_senders, default_reply_tone, signature"
    }
    gmail_accounts {
        int id PK
        int user_id FK
        string google_email UK
        text encrypted_access_token
        text encrypted_refresh_token
        datetime token_expiry
        json scopes
        string connection_status
        datetime last_synced_at
    }
    emails {
        int id PK
        int user_id FK
        int gmail_account_id FK
        string gmail_message_id UK
        string gmail_thread_id
        string sender
        string subject
        text clean_body
        text html_body
        string folder "inbox, sent, archived, trash"
        bool is_unread
        bool is_starred
        bool is_archived
        bool is_trashed
        string processing_status "pending, analyzed, awaiting_approval, completed"
    }
    email_analysis {
        int id PK
        int email_id FK "unique"
        string category
        string priority
        string intent
        bool requires_response
        bool requires_action
        json extracted_info "entities, reasoning, structured_summary, one_liner"
        text summary
    }
    tasks {
        int id PK
        int user_id FK
        int email_id FK
        string title
        datetime deadline
        string priority
        string status "pending, in_progress, completed, dismissed"
    }
    email_drafts {
        int id PK
        int user_id FK
        int email_id FK
        string graph_thread_id
        string proposed_action "reply, reply_and_archive, organize, followup"
        json proposed_labels
        string approval_status "pending, approved, rejected"
        string execution_status "not_started, executed, failed"
        string gmail_draft_id
        string sent_message_id
    }
    followups {
        int id PK
        int user_id FK
        int email_id FK
        string gmail_thread_id
        datetime due_at
        string status "waiting, overdue, resolved, dismissed"
    }
    agent_logs {
        int id PK
        string graph_thread_id
        int email_id FK "nullable"
        string agent_name
        text decision
        string tool_called
        json tool_input
        text result
    }
    chat_messages {
        int id PK
        int user_id FK
        string session_id
        string role "user, assistant"
        text content
        json referenced_email_ids
        json agent_trace
    }
```

---

## 6. Agentic Modules & Core Workflows

### 6.1 Autonomous Triage & Human-in-the-Loop Graph (`backend/app/agents/graph.py`)

When an email (or batch of pending emails) enters triage via `POST /workflows/analyze/{email_id}` or `POST /workflows/analyze-pending`, LangGraph executes a 7-node workflow sharing `MailMateState`:

```mermaid
flowchart TD
    Start(("START")) --> Intel["1. email_intelligence_agent<br/>Tools: fetch_email, fetch_email_thread, search_related_emails"]
    Intel --> Decision["2. task_decision_agent<br/>Tools: get_user_preferences, get_pending_tasks,<br/>check_deadline, calculate_priority, create_task"]
    Decision --> Route1{"next_workflow?"}

    Route1 -->|"none"| NoAction["finalize_no_action"]
    NoAction --> End1(("END (no_action)"))

    Route1 -->|"reply / organize / followup"| ActionMon["3. action_monitoring_agent<br/>Generate draft/labels/archive + schedule_followup"]
    ActionMon --> Gate["human_approval_gate<br/>LangGraph interrupt(draft_id, proposed_action, labels)"]

    Gate -->|"Command(resume)"| Route2{"Human Decision"}
    Route2 -->|"revise + feedback"| ActionMon
    Route2 -->|"approve"| Execute["execute_gmail_action<br/>Send reply & apply labels/archive"]
    Route2 -->|"reject"| Reject["cancel_rejected_action<br/>Mark rejected, leave Gmail untouched"]

    Execute --> End2(("END (executed)"))
    Reject --> End3(("END (rejected)"))
```

1. **Agent 1 — `Email Intelligence Agent` ([intelligence.py](backend/app/agents/intelligence.py)):**
   - Loads target message via `fetch_email_tool` and selectively queries `fetch_email_thread` or `search_related_emails` via multi-round tool calling (`max_tool_rounds=2`).
   - Classifies emails (`urgent`, `important`, `work_academic`, `personal`, `promotions`, `spam_suspicious`, `financial`, `automated`), extracts intent, response/action flags, ISO-8601 deadlines, commitments, and entities into `EmailAnalysis`.
2. **Agent 2 — `Task & Decision Agent` ([task_decision.py](backend/app/agents/task_decision.py)):**
   - Combines LLM judgment with deterministic tools in [tools.py](backend/app/agents/tools.py):
     - `check_deadline_tool`: Calculates exact UTC `hours_remaining` and overdue flags.
     - `calculate_priority_tool`: Scores `+2` for actionable categories, `-2` for promotions/automated, `+2` for response needed, `+2` for action needed, `+4` (<=48h) / `+2` (<=7d) for deadlines, and `+3` for VIP senders (`>=6 urgent`, `>=4 high`, `>=1 medium`, `<1 low`).
   - Creates deduplicated `Task` rows (`create_task_tool`) and routes `next_workflow` (`reply`, `organize`, `followup`, or `none`).
3. **Agent 3 — `Action & Monitoring Agent` ([action_monitor.py](backend/app/agents/action_monitor.py)):**
   - Drafts contextual replies (`DraftGenerationOutput`), proposes labels/archive state, creates a Gmail draft if write scopes exist, optionally schedules a `FollowUp`, and enters `human_approval_gate`.
4. **Human Approval Gate (`human_approval_gate` -> `POST /approvals/{draft_id}/decide`):**
   - Pauses cleanly via `interrupt(...)` until the user inspects the draft in `/drafts` and sends `approve`, `revise` (looping back to Agent 3 with feedback), or `reject`.

### 6.2 Conversational Orchestrator Workflow (`backend/app/agents/orchestrator.py`)

```mermaid
sequenceDiagram
    actor User
    participant API as POST /chat
    participant Orch as Orchestrator Agent
    participant Sub as Sub-Agents<br/>(Search / Summary / Reply / Briefing / FollowUp)
    participant DB as PostgreSQL

    User->>API: Natural language prompt (+ session_id, active_email_id)
    API->>Orch: run_orchestrator_chat(...)
    Orch->>DB: Save user ChatMessage & load last 6 messages
    Orch->>Orch: Generate OrchestratorPlanOutput<br/>(3-5 execution steps + primary_action)
    Orch->>DB: Log plan to AgentLog

    alt search_and_draft_reply
        Orch->>Sub: Search Agent -> target email
        Orch->>Sub: Reply Agent -> pending EmailDraft
    else summarize_emails
        Orch->>Sub: Summarisation Agent -> StructuredEmailSummary
    else daily_briefing
        Orch->>Sub: Daily Briefing Agent -> stats + highlights
    else list_tasks_and_deadlines
        Orch->>DB: get_pending_tasks_tool(...)
    else check_followups
        Orch->>Sub: check_pending_followups(...)
    else search_emails / general_qa
        Orch->>Sub: Search Agent -> top matches
    end

    Orch->>Orch: Synthesize grounded final reply
    Orch->>DB: Save assistant ChatMessage (referenced_email_ids + trace)
    API-->>User: Reply, referenced emails, optional draft card, trace
```

### 6.3 Specialized On-Demand Agents & Background Scheduler
- **`Summarisation Agent` ([summarizer_agent.py](backend/app/agents/summarizer_agent.py)):** Generates and caches structured thread-aware summaries (`overview`, `important_points`, `dates_and_deadlines`, `action_items`, `questions_to_answer`, `attachments_mentioned`) inside `EmailAnalysis.extracted_info["structured_summary"]`.
- **`Mail Digest` ([digest_agent.py](backend/app/agents/digest_agent.py)):** Produces crisp `<18`-word one-line summaries (`OneLinerBatchLLMOutput`) filtered by local calendar date (`tz_offset_minutes` -> UTC bounds) or latest N (`1..15`, default `10`) emails, falling back cleanly to latest emails if a date has no mail, and caching `one_liner` into `EmailAnalysis`.
- **`Reply Agent` ([reply_agent.py](backend/app/agents/reply_agent.py)):** Drafts replies in 5 selectable tones (`professional`, `formal`, `friendly`, `concise`, `apologetic`) grounded in thread context and user signature settings.
- **`Daily Briefing Agent` ([briefing_agent.py](backend/app/agents/briefing_agent.py)):** Aggregates unread counts, urgent emails, pending tasks, and overdue follow-ups into `My Daily Briefing` (with deterministic fallback if Gemini quota is exhausted).
- **`Follow-Up Scheduler` ([followups.py](backend/app/scheduler/followups.py)):** Polls waiting `FollowUp` rows every **5 minutes**, checking Gmail threads via `check_thread_for_newer_message` to mark threads `resolved` or `overdue`.

---

## 7. Security, Privacy & Reliability Controls

- **Encrypted Credential Storage ([security.py](backend/app/core/security.py)):** Google OAuth access and refresh tokens are encrypted at rest with `Fernet(FERNET_KEY)`.
- **Anti-CSRF OAuth State:** Login state parameters are signed JSON tokens validated within a strict `600s` TTL (`verify_oauth_state`).
- **MIME & XSS Sanitization ([mime_parser.py](backend/app/services/mime_parser.py)):** Before storing `html_body`, `_sanitize_html_for_display` removes `<script>`, `<iframe>`, `<object>`, `<embed>`, `<noscript>`, `<base>`, all `on*` inline event attributes, and `javascript:` URLs.
- **Explicit Outbound Confirmation:** Both LangGraph actions (`human_approval_gate`) and direct compose (`POST /emails/compose` defaulting `confirm_send=False`) create pending `EmailDraft` records rather than sending outbound mail autonomously; `has_write_scopes()` blocks write actions if Gmail was only authorized read-only.

---

## 8. REST API & Frontend Summary

### Backend API Endpoints
- **Auth (`/auth`):** `/google/login`, `/google/callback`, `/status`, `/google/disconnect`
- **Emails (`/emails`):** `/sync`, `` (list with folder filter), `/{email_id}`, `/thread/{gmail_thread_id}`, `/ai-search` (`mode=keyword` default or `mode=ai`), `/compose`, `/{email_id}/state`, `/{email_id}/summarize`, `/{email_id}/ai-reply`
- **Workflows & Approvals:** `/workflows/run/{email_id}`, `/workflows/analyze/{email_id}`, `/workflows/analyze-pending`, `/agent-logs`, `/approvals/pending`, `/approvals`, `/approvals/{draft_id}/decide`, `/approvals/{draft_id}/retry`
- **Tasks, Follow-ups & Intelligence:** `/tasks`, `/tasks/{task_id}`, `/followups`, `/followups/check`, `/followups/{followup_id}`, `/briefing/daily`, `/digest/one-liners`, `/chat`, `/chat/history`, `/settings`, `/dashboard/summary`, `/health`

### Frontend Pages (`frontend/src/App.tsx` & `Layout.tsx`)
- **`/` (`GboxInbox`):** Light Gmail-inspired mailbox (`Inbox`, `Starred`, `Sent`, `Important`, `Archived`, `Trash`), keyword search results, one-click star/read/archive/trash controls, and `Classify & Extract Tasks` batch button.
- **`/email/:emailId` (`EmailDetailPage`):** Full sanitized HTML/text body viewer, thread history, AI Summarize card, and tone-customized AI Reply generator.
- **`/drafts` (`ApprovalCentre`):** Editable pending draft queue with `Approve & Send`, `Revise with Feedback`, `Reject`, and `Retry`.
- **`/insights` (`AIInsights`):** `My Daily Briefing` + mailbox and priority distribution stats.
- **`/digest` (`OneLinerDigest`):** Date-wise / latest-N one-line email triage view.
- **`/assistant` (`Assistant`) + `FloatingAssistant`:** Multi-turn Orchestrator Agent chat accessible from the sidebar and the floating robot button.

---

## 9. Verification & Current Test Results

- **Backend Test Suite (`pytest -v`):** **16/16 passed in `0.95s`** across `test_api_phase1.py` (4), `test_api_phase2.py` (3), `test_api_phase3.py` (3), `test_gbox_features.py` (2), and `test_security_and_mime.py` (4), exercising OAuth, idempotent sync, dual Gemini key routing, deterministic priority/deadline tools, LangGraph interrupt/resume/reject cycles, Orchestrator delegation, follow-up checks, Fernet encryption, and MIME/HTML sanitization (run with in-memory SQLite + mocked Gmail/LLM).
- **Frontend Build (`tsc -b && vite build`):** Passed with **0 TypeScript or bundle errors** (`1593` modules transformed in `1.77s`).
- **Live Stack Verification:** PostgreSQL 16 Docker container healthy at Alembic head `0003_email_html_body`, backend FastAPI (`http://localhost:8000`) and Vite dev server (`http://localhost:5173`) serving live requests (`200 OK`).

---

## 10. Current Limitations & Future Scope

1. **Single-Tenant Default User Resolution:** Endpoints currently resolve the active connected Gmail user cleanly for single-user desktop/workspace usage; multi-tenant deployments would require JWT/session user authentication middleware.
2. **External Quota Bounds:** Free-tier Gemini RPM/RPD limits can throttle large batch triage; while dual keys (`GEMINI_API_KEY` + `GEMINI_CLASSIFY_API_KEY`) and deterministic fallbacks mitigate lockouts, production scale would benefit from background worker queues or selectable model tiers.
3. **Future Enhancements:** Real-time Gmail Pub/Sub push webhooks (replacing periodic manual sync), full semantic vector search embeddings (`pgvector`), attachment content extraction (PDF/DOCX summarization), and Google Calendar scheduling integration.
