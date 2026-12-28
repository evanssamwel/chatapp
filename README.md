# OnlineChat

A simple real-time chat application built with **FastAPI**, **WebSockets**, **PostgreSQL**, and vanilla **HTML/CSS/JS**.

## Features

- Real-time messaging per room via WebSockets (`/ws/{room_id}`)
- Message persistence and room management backed by PostgreSQL (`rooms` and `messages` tables)
- Create and switch between chat rooms (`#general` and `#random` seeded by default)
- Live online user presence and typing indicators
- Responsive vanilla HTML/CSS/JS interface served directly by FastAPI

## Project Structure

```text
chatapp/
├── app/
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

This starts PostgreSQL 16 on port `5432` and initializes `rooms` and `messages` from `db/init.sql`.

### 4. Run the development server

```bash
uvicorn app.main:app --reload
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000) in two browser tabs to chat in real time.

## Running Tests

```bash
pytest -v
```

## API Overview

| Method / Protocol | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | App & PostgreSQL health check |
| `GET` | `/api/rooms` | List all chat rooms |
| `POST` | `/api/rooms` | Create a new chat room |
| `GET` | `/api/rooms/{room_id}/messages` | Fetch recent messages for a room |
| `POST` | `/api/rooms/{room_id}/messages` | Persist & broadcast a message |
| `GET` | `/api/rooms/{room_id}/online` | List active users in a room |
| `WS` | `/ws/{room_id}?username=...` | Real-time room chat, presence & typing |
