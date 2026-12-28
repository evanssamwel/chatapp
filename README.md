# OnlineChat

A real-time chat application built with **FastAPI**, **WebSockets**, **PostgreSQL**, and vanilla **HTML/CSS/JS**.

## Features

- **User accounts & profiles**: Registration, login, `scrypt` password hashing, HS256 bearer tokens, colored avatars, and editable status bios
- **Public rooms & private 1-on-1 DMs**: Create/switch rooms (`#general`, `#random`) and text other users directly (`@username`) with room-level access control
- **Live notifications & read receipts**: Global user WebSocket (`/ws/user`) for instant incoming DM alerts, unread count badges, last-message previews, toast notifications, global online dots, and **✓✓ Seen** read receipts
- **Quote replies & attachments**: Reply directly to any message (click quoted bubble to jump to original) and upload images or files (`📎`, up to 5 MB) with inline image previews
- **Message interactions**: Live emoji reactions (toggleable with counts), inline message editing with `(edited)` indicator, and message deletion
- **Search & pagination**: Case-insensitive room search (`?q=...`) and cursor pagination (`?before_id=...`) with **Load older messages**
- **PostgreSQL persistence**: Connection pooling via `psycopg_pool` and automatic idempotent schema migrations from `db/init.sql`

## Project Structure

```text
chatapp/
├── app/
│   ├── auth.py            # scrypt password hashing & HS256 JWT helpers
│   ├── config.py          # Environment-based configuration
│   ├── db.py              # PostgreSQL connection pool & repository layer
│   ├── main.py            # FastAPI app, REST endpoints & WebSocket handlers
│   ├── schemas.py         # Pydantic request/response models
│   ├── ws.py              # Room-scoped & user-scoped WebSocket manager
│   └── static/            # Vanilla HTML/CSS/JS frontend
├── db/
│   └── init.sql           # PostgreSQL schema & default seed rooms
├── tests/
│   └── test_chat.py       # REST API & WebSocket test suite
├── docker-compose.yml     # PostgreSQL 16 service
└── requirements.txt
```

## Getting Started

### Option A — Run the Full Stack with Docker Compose

```bash
cp .env.example .env
docker compose up --build -d
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000).

### Option B — Local Python Dev Server + Docker PostgreSQL

#### 1. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

#### 2. Configure environment variables

```bash
cp .env.example .env
```

#### 3. Start PostgreSQL with Docker Compose

```bash
docker compose up -d postgres
```

#### 4. Run the development server

```bash
.venv/bin/uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in a normal window and an incognito window, register two accounts, and text each other in real time.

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
| `GET` / `PATCH` | `/api/auth/me` | View or update your profile (bio & avatar color) |
| `GET` | `/api/users` | List registered users |
| `GET` / `POST` | `/api/rooms` | List public rooms (with unread counts) or create one |
| `GET` / `POST` | `/api/dms` | List your DM threads or start a private 1-on-1 DM |
| `GET` / `POST` | `/api/rooms/{room_id}/messages` | Fetch (`limit`, `before_id`, `q`) or send messages (with replies/attachments) |
| `GET` / `POST` | `/api/rooms/{room_id}/reads` / `/read` | Fetch or update read receipts (`✓✓ Seen`) |
| `GET` | `/api/rooms/{room_id}/online` | List active users in a room |
| `POST` | `/api/uploads?filename=...` | Upload an image or file attachment (max 5 MB) |
| `PATCH` / `DELETE` | `/api/messages/{message_id}` | Edit or delete your own message in real time |
| `POST` | `/api/messages/{message_id}/reactions` | Toggle an emoji reaction in real time |
| `WS` | `/ws/{room_id}?token=...` | Real-time room chat, presence, typing & read receipts |
| `WS` | `/ws/user?token=...` | Global user notifications & online presence |
