# OnlineChat

[![CI](https://github.com/evanssamwel/chatapp/actions/workflows/ci.yml/badge.svg)](https://github.com/evanssamwel/chatapp/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

A self-contained, full-stack real-time messaging application built with **FastAPI**, **WebSockets**, **PostgreSQL**, and zero-framework **HTML/CSS/JS**. Originally sketched as a static HTML prototype in 2024 and rebuilt end-to-end into a production-style chat app with persistent storage, authentication, private DMs, read receipts, attachments, and Docker deployment.

---

## Highlights

- **Authentication & User Profiles** — Account registration and sign-in with salted `scrypt` password hashing, signed HS256 bearer tokens, auto-assigned avatar colors, and editable status bios.
- **Public Channels & Private 1-on-1 DMs** — Create and switch public rooms (`#general`, `#random` seeded on startup) or message any user privately (`@username`) with server-enforced membership checks on both REST and WebSockets.
- **Real-Time Delivery & Global Presence** — Room-scoped WebSockets (`/ws/{room_id}`) for live messaging, typing indicators, edits, deletes, and reactions, paired with a global user WebSocket (`/ws/user`) for live online status dots, incoming DM alerts, unread count badges, browser tab unread counters, and clickable toast notifications.
- **Read Receipts** — Per-user read tracking persisted in PostgreSQL with live **✓ Sent** / **✓✓ Seen** indicators.
- **Quote Replies & File Attachments** — Reply directly to any message (click the quoted block to jump to and highlight the original) and attach images or documents (`📎`, up to 5 MB) with inline image previews and download cards.
- **Message Interactions & Search** — Toggleable emoji reactions with live counts, owner-only inline editing (`(edited)` indicator) and deletion, case-insensitive room search (`?q=...`), and cursor-based pagination (`?before_id=...`) with **Load older messages**.
- **Containerized & Tested** — Single-command Docker Compose stack, automated `pytest` API/WebSocket suite, and GitHub Actions CI.

---

## Architecture

```mermaid
flowchart LR
    Browser["Vanilla HTML / CSS / JS Client"]
    API["FastAPI App<br/>REST + /ws/{room_id} + /ws/user"]
    Pool["psycopg_pool<br/>PostgresRepository"]
    PG[("PostgreSQL 16<br/>users · rooms · room_members<br/>messages · message_reactions · room_reads")]
    Uploads[("uploads/<br/>Static file storage")]

    Browser <-->|"HTTPS / Bearer JWT"| API
    Browser <-->|"WebSockets (?token=...)"| API
    API --> Pool --> PG
    API --> Uploads
```

### Database Schema (`db/init.sql`)
Schema creation and column migrations run automatically and idempotently on application startup:

| Table | Purpose |
| --- | --- |
| `users` | User accounts, `scrypt` password hashes, status bios, and avatar colors |
| `rooms` | Public channels (`is_dm = FALSE`) and canonical 1-on-1 DM rooms (`dm_key`) |
| `room_members` | Membership mapping enforcing private DM access control |
| `messages` | Room/DM messages with optional `reply_to_id`, attachment metadata, and `edited_at` |
| `message_reactions` | Unique `(message_id, user_id, emoji)` reaction rows |
| `room_reads` | Per-user `last_read_message_id` watermark for unread counts and read receipts |

---

## Quick Start

### Option 1 — Full Stack with Docker Compose (Recommended)

```bash
git clone https://github.com/evanssamwel/chatapp.git
cd chatapp
cp .env.example .env
docker compose up --build -d
```

Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in a normal browser window and an incognito window, register two accounts (e.g., `alice` and `bob`), and start texting in real time.

Stop the stack at any time with:

```bash
docker compose down
```

### Option 2 — Local Python Server + Docker PostgreSQL

```bash
cp .env.example .env
docker compose up -d postgres

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn app.main:app --reload
```

Interactive OpenAPI documentation is available at **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**.

---

## Configuration

Copy `.env.example` to `.env` and adjust as needed:

| Variable | Default | Description |
| --- | --- | --- |
| `POSTGRES_USER` | `chatapp` | PostgreSQL username |
| `POSTGRES_PASSWORD` | `chatapp_dev_password` | PostgreSQL password |
| `POSTGRES_DB` | `chatapp` | PostgreSQL database name |
| `POSTGRES_PORT` | `5432` | Host port mapped to PostgreSQL |
| `DATABASE_URL` | `postgresql://chatapp:...@localhost:5432/chatapp` | Connection string used by the FastAPI app |
| `AUTH_SECRET` | `dev-change-me-in-production` | HMAC-SHA256 signing secret for bearer tokens (replace in production) |
| `AUTH_TOKEN_TTL_SECONDS` | `604800` | Bearer token lifetime in seconds (7 days) |
| `APP_PORT` | `8000` | Host port mapped to the web server |

---

## API & WebSocket Reference

### REST Endpoints

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Application and PostgreSQL health check |
| `POST` | `/api/auth/register` | Public | Register a new account and return a bearer token |
| `POST` | `/api/auth/login` | Public | Authenticate and return a bearer token |
| `GET` / `PATCH` | `/api/auth/me` | Bearer | Fetch or update the current user's bio and avatar color |
| `GET` | `/api/users` | Bearer | List registered users |
| `GET` / `POST` | `/api/rooms` | Bearer | List public rooms (with unread counts & previews) or create one |
| `GET` / `POST` | `/api/dms` | Bearer | List private DM threads or open/create a 1-on-1 DM |
| `GET` / `POST` | `/api/rooms/{room_id}/messages` | Bearer | List messages (`limit`, `before_id`, `q`) or send a message |
| `GET` / `POST` | `/api/rooms/{room_id}/reads` / `/read` | Bearer | Retrieve or update read receipts |
| `GET` | `/api/rooms/{room_id}/online` | Bearer | List currently connected users in a room |
| `POST` | `/api/uploads?filename=...` | Bearer | Upload an image or file attachment (max 5 MB) |
| `PATCH` / `DELETE` | `/api/messages/{message_id}` | Bearer | Edit or delete your own message |
| `POST` | `/api/messages/{message_id}/reactions` | Bearer | Toggle an emoji reaction on a message |

### WebSocket Endpoints

| Endpoint | Direction | Events |
| --- | --- | --- |
| `WS /ws/{room_id}?token=<jwt>` | Bidirectional | Client sends `message`, `typing`; server broadcasts `message`, `message_updated`, `message_deleted`, `reaction_updated`, `read_receipt`, `presence`, `typing` |
| `WS /ws/user?token=<jwt>` | Server → Client | `global_presence` (online user list) and `room_activity` (cross-room unread/DM notifications) |

---

## Project Structure

```text
chatapp/
├── .github/workflows/ci.yml   # GitHub Actions pytest + JS syntax CI
├── app/
│   ├── auth.py                # scrypt password hashing & HS256 JWT tokens
│   ├── config.py              # Environment-based settings
│   ├── db.py                  # PostgreSQL connection pool & repository layer
│   ├── main.py                # FastAPI routes & WebSocket handlers
│   ├── schemas.py             # Pydantic validation & response schemas
│   ├── ws.py                  # Room-scoped & user-scoped WebSocket manager
│   └── static/
│       ├── index.html         # Single-page chat UI markup
│       ├── style.css          # Responsive dark theme styling
│       └── app.js             # REST + WebSocket client logic
├── db/
│   └── init.sql               # PostgreSQL schema & default rooms
├── tests/
│   └── test_chat.py           # End-to-end REST & WebSocket test suite
├── Dockerfile                 # Non-root Python 3.12 container image
├── docker-compose.yml         # Full-stack app + PostgreSQL 16 compose setup
├── .env.example               # Environment variable template
└── requirements.txt           # Python dependencies
```

---

## Testing & CI

Run the full test suite and frontend syntax check locally:

```bash
.venv/bin/pytest -v
node --check app/static/app.js
```

GitHub Actions (`.github/workflows/ci.yml`) runs both checks automatically on pushes to `main` and pull requests.

---

## Status

Feature-complete (`v1.0.0`) and archived as a finished project. Built by [@evanssamwel](https://github.com/evanssamwel).
