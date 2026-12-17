# Monid Email Outreach

Find people, get their work email, and draft a personal email or LinkedIn note for each one.

1. **Search** with LinkedIn filters (title, company, location, keywords) or a plain-English description.
2. **Pick** the people you want and find their work emails.
3. **Draft** an email and a LinkedIn connection note with Claude, edit them, then open the email in Gmail
   or copy the note and open their LinkedIn profile. Nothing is sent automatically.
4. **Track** everyone you've found and contacted on the People page.

People data comes from the free [Monid](https://monid.ai) people endpoints. Drafts are written by the
local [Claude Code](https://claude.com/claude-code) CLI, so no Anthropic API key is needed.

## Stack

| Part | Tech |
|---|---|
| Backend | FastAPI, SQLModel (SQLite), httpx; slow Monid calls run as in-process background jobs |
| Frontend | React 19, TypeScript, Vite, Tailwind 4, TanStack Query, React Router |
| Drafting | `claude -p` (Claude Code CLI) with JSON-schema replies |

## Setup

Requirements: Python 3.12+, Node 22+, and Claude Code installed and logged in (`claude` on PATH).

```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # then put your Monid key in MONID_API_KEY

# Frontend
cd ..\frontend
npm install
```

Fill in `backend/profile.md` (or the **Profile** page in the app) with who you are and what you're
asking for. Lines that still start with `TODO` are left out of every prompt.

## Run

```powershell
cd backend;  .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
cd frontend; npm run dev
```

Open http://localhost:5173. Vite forwards `/api/*` to the backend on port 8000.

## Free-tier limits

Monid's free endpoints allow about 30 calls per tool per day (3 per minute). The app spaces calls
21 s apart, refuses new calls once a tool's daily count is used, caches every email lookup by
LinkedIn URL, and shows what's left in the header. Counts reset at midnight UTC.

## Development

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest          # API + client tests (fake Monid and LLM)
cd frontend; npm run typecheck; npm run build

# After changing backend routes or schemas, regenerate the typed API client:
cd backend; .\.venv\Scripts\python.exe scripts\export_openapi.py
cd frontend; npm run gen:api
```

`backend/scripts/smoke_monid.py` calls the real Monid API (uses free quota).
