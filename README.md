# OnlineChat

A simple real-time chat application built with **FastAPI**, **WebSockets**, **PostgreSQL**, and vanilla **HTML/CSS/JS**.

## Features

- **User accounts & auth**: Registration, login, `scrypt` password hashing, and signed HS256 bearer tokens
- **Public rooms & private 1-on-1 DMs**: Create/switch rooms (`#general`, `#random`) and start private DMs (`@username`) with room-level access control
- **Real-time messaging**: Live room chat, online user presence, and typing indicators over WebSockets (`/ws/{room_id}`)
- **Message interactions**: Live emoji reactions (toggleable with counts), inline message editing with `(edited)` indicator, and message deletion
- **Search & pagination**: Case-insensitive room message search (`?q=...`) and cursor pagination (`?before_id=...`) with "Load older messages"
- **PostgreSQL persistence**: Connection pooling via `psycopg_pool` and automatic idempotent schema setup from `db/init.sql`

## Project Structure

```text
chatapp/
├── app/
│   ├── auth.py            # scrypt password hashing & HS256 JWT helpers
│   ├── config.py          # Environment-based configuration
│   ├── db.py              # PostgreSQL connection pool & repository layer
│   ├── main.py            # FastAPI app, REST endpoints & WebSocket handler
│   ├── schemas.py         # Pydantic request/response models
│   ├── ws.py              # Room-scoped WebSocket connection manager
│   └── static/            # Vanilla HTML/CSS/JS frontend
├── db/
│   └── init.sql           # PostgreSQL schema & default seed rooms
├── tests/
│   └── test_chat.py       # REST API & WebSocket test suite
├── docker-compose.yml     # PostgreSQL 16 service
└── requirements.txt
```

## Getting Started

### 1. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

### 3. Start PostgreSQL with Docker Compose

```bash
docker compose up -d
```

This starts PostgreSQL 16 on port `5432` and initializes `users`, `rooms`, `room_members`, `messages`, and `message_reactions` from `db/init.sql`.

### 4. Run the development server

```bash
uvicorn app.main:app --reload
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000) in two browser tabs, register two accounts, and chat in real time.

## Running Tests

```bash
.venv/bin/pytest -v
```

## API Overview

| Method / Protocol | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | App & PostgreSQL health check |
| `POST` | `/api/auth/register` | Register a new account and return a bearer token |
| `POST` | `/api/auth/login` | Sign in and return a bearer token |
| `GET` | `/api/auth/me` | Return the currently authenticated user |
| `GET` | `/api/users` | List registered users |
| `GET` | `/api/rooms` | List public chat rooms |
| `POST` | `/api/rooms` | Create a new public chat room |
| `GET` | `/api/dms` | List the current user's direct message threads |
| `POST` | `/api/dms` | Start or open a private 1-on-1 DM with another user |
| `GET` | `/api/rooms/{room_id}/messages` | Fetch messages (`limit`, `before_id`, `q` search) |
| `POST` | `/api/rooms/{room_id}/messages` | Persist & broadcast a new message |
| `GET` | `/api/rooms/{room_id}/online` | List active users in a room |
| `PATCH` | `/api/messages/{message_id}` | Edit your own message & broadcast update |
| `DELETE` | `/api/messages/{message_id}` | Delete your own message & broadcast removal |
| `POST` | `/api/messages/{message_id}/reactions` | Toggle an emoji reaction & broadcast update |
| `WS` | `/ws/{room_id}?token=...` | Authenticated real-time room chat, presence & typing |
