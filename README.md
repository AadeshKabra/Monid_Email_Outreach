# Monid Email Outreach

Find people, get their work email, and draft a personal email or LinkedIn note for each one.

1. **Search** with LinkedIn filters (title, company, location, keywords) or a plain-English description.
2. **Pick** the people you want and find their work emails.
3. **Draft** an email and a LinkedIn connection note with Claude and edit them. Send the email from your
   own Gmail with one click (after a confirmation step), or open it in Gmail compose. For LinkedIn, copy
   the note and open their profile. Nothing is ever sent without you clicking Send.
4. **Track** everyone you've found and contacted on the People page.

People data comes from the free [Monid](https://monid.ai) people endpoints. Drafts are written by the
local [Claude Code](https://claude.com/claude-code) CLI, so no Anthropic API key is needed.

## Stack

| Part | Tech |
|---|---|
| Backend | FastAPI, SQLModel (SQLite), httpx; slow Monid calls run as in-process background jobs |
| Frontend | React 19, TypeScript, Vite, Tailwind 4, TanStack Query, React Router |
| Drafting | `claude -p` (Claude Code CLI) with JSON-schema replies |
| Sending | Gmail API (`users.messages.send`) with Google OAuth (PKCE, `gmail.send` scope only) |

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

## Gmail sending setup (optional)

Without this, the app still works: email drafts open in Gmail compose and you press Send there.
To send from inside the app, create your own Google OAuth client once:

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project (or pick one) and
   enable the **Gmail API** (APIs & Services → Library).
2. **OAuth consent screen** (Google Auth Platform): user type **External**, fill in the app name and your
   email, add the scope `https://www.googleapis.com/auth/gmail.send`, and add your Gmail address under
   **Test users**.
3. **Credentials → Create credentials → OAuth client ID**, type **Web application**, with the authorized
   redirect URI `http://localhost:8000/auth/google/callback` (exactly this).
4. Put the client ID and secret in `backend/.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`,
   restart the backend, then click **Connect Gmail** on the Profile page.

Notes:
- The app asks only for `gmail.send`: it can send mail as you but can't read your inbox.
- Tokens are stored in `backend/data/app.db`, which is gitignored. Keep that file private.
- While the consent screen is in **Testing**, Google expires the sign-in after 7 days; the app then
  asks you to reconnect. Publishing the app removes that, but Google's verification for Gmail scopes
  is only needed if other people will use it.
- Every send is logged with exactly what went out, marks the person as contacted, and locks that
  draft version. `GMAIL_DAILY_SEND_LIMIT` (default 40) caps sends per day to protect your account's
  reputation; unverified addresses are flagged before you send because bounces hurt it.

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
