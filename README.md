# MailMate AI

An Agentic AI-Based Intelligent Email Management and Workflow Automation System built with FastAPI, PostgreSQL, LangGraph, Gemini, Gmail API, and React.

## Current Status: Phase 1 — Foundation, PostgreSQL & Gmail OAuth

Phase 1 delivers:
- PostgreSQL 16 Docker configuration and full 8-table SQLAlchemy + Alembic schema
- Fernet-encrypted OAuth refresh token storage and automatic token refresh
- Google OAuth 2.0 flow (`gmail.readonly` staged scope)
- Gmail MIME parser and idempotent message + thread sync (`POST /emails/sync`)
- Automated unit & API tests (`pytest`)

---

## Quick Start (Phase 1)

### 1. Start PostgreSQL
```bash
docker compose up -d
```

### 2. Configure Environment Variables
```bash
cp .env.example .env
```
Generate a Fernet key and paste it into `.env` as `FERNET_KEY`:
```bash
python3.11 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` from Google Cloud Console:
1. Create a Google Cloud project and enable the **Gmail API**.
2. Configure **OAuth consent screen** as **External** in **Testing** mode and add your Gmail address under **Test users**.
3. Create **OAuth 2.0 Client ID** (Web application) with Authorized redirect URI:
   `http://localhost:8000/auth/google/callback`

### 3. Install Backend Dependencies & Run Migrations
```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
```

### 4. Start the API Server
```bash
uvicorn app.main:app --reload
```
Open `http://localhost:8000/docs` to:
1. Visit `GET /auth/google/login` (in a browser) to connect your test Gmail account.
2. Call `POST /emails/sync` to fetch messages and threads into PostgreSQL.
3. Call `GET /emails` and `GET /emails/thread/{gmail_thread_id}` to inspect synced data.

### 5. Run Tests
```bash
cd backend
pytest
```
