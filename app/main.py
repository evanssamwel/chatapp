from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import ChatRepository, PostgresRepository, RoomAlreadyExistsError
from app.schemas import MessageCreate, MessageOut, RoomCreate, RoomOut
from app.ws import ConnectionManager

STATIC_DIR = Path(__file__).resolve().parent / "static"


def get_repo(request: Request) -> ChatRepository:
    return request.app.state.repo


def get_ws_manager(request: Request) -> ConnectionManager:
    return request.app.state.ws_manager


def _serialize_message(row: dict) -> dict:
    return MessageOut.model_validate(row).model_dump(mode="json")


def create_app(repository: ChatRepository | None = None) -> FastAPI:
    repo = repository or PostgresRepository(settings.database_url)
    ws_manager = ConnectionManager()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.repo = repo
        application.state.ws_manager = ws_manager
        repo.open()
        repo.init_schema()
        try:
            yield
        finally:
            repo.close()

    application = FastAPI(
        title="OnlineChat",
        description="Simple real-time chat app built with FastAPI, WebSockets, and PostgreSQL.",
        version="0.3.0",
        lifespan=lifespan,
    )
    application.state.repo = repo
    application.state.ws_manager = ws_manager

    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @application.get("/health")
    def health_check(db: ChatRepository = Depends(get_repo)) -> dict[str, str]:
        db_status = "connected" if db.ping() else "disconnected"
        return {"status": "ok", "database": db_status}

    @application.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.get("/api/rooms", response_model=list[RoomOut])
    def list_rooms(db: ChatRepository = Depends(get_repo)) -> list[dict]:
        return db.list_rooms()

    @application.post(
        "/api/rooms",
        response_model=RoomOut,
        status_code=status.HTTP_201_CREATED,
    )
    def create_room(
        payload: RoomCreate,
        db: ChatRepository = Depends(get_repo),
    ) -> dict:
        try:
            return db.create_room(name=payload.name, description=payload.description)
        except RoomAlreadyExistsError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

    @application.get("/api/rooms/{room_id}/online")
    def room_online_users(
        room_id: int,
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> dict:
        if db.get_room(room_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Room {room_id} not found",
            )
        return {"room_id": room_id, "online_users": manager.active_users(room_id)}

    @application.get(
        "/api/rooms/{room_id}/messages",
        response_model=list[MessageOut],
    )
    def list_messages(
        room_id: int,
        limit: int = Query(default=50, ge=1, le=200),
        db: ChatRepository = Depends(get_repo),
    ) -> list[dict]:
        if db.get_room(room_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Room {room_id} not found",
            )
        return db.list_messages(room_id=room_id, limit=limit)

    @application.post(
        "/api/rooms/{room_id}/messages",
        response_model=MessageOut,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_message(
        room_id: int,
        payload: MessageCreate,
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> dict:
        room = await run_in_threadpool(db.get_room, room_id)
        if room is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Room {room_id} not found",
            )
        saved = await run_in_threadpool(
            db.create_message,
            room_id,
            payload.sender,
            payload.content,
        )
        await manager.broadcast(
            room_id,
            {"type": "message", "message": _serialize_message(saved)},
        )
        return saved

    @application.websocket("/ws/{room_id}")
    async def websocket_chat(
        websocket: WebSocket,
        room_id: int,
        username: str = Query(default="anonymous"),
    ) -> None:
        db: ChatRepository = websocket.app.state.repo
        manager: ConnectionManager = websocket.app.state.ws_manager

        room = await run_in_threadpool(db.get_room, room_id)
        if room is None:
            await websocket.accept()
            await websocket.close(code=4004, reason="Room not found")
            return

        clean_username = username.strip()[:64] or "anonymous"
        await manager.connect(room_id, websocket, clean_username)

        await manager.broadcast(
            room_id,
            {
                "type": "presence",
                "action": "join",
                "username": clean_username,
                "online_users": manager.active_users(room_id),
            },
        )

        try:
            while True:
                data = await websocket.receive_json()
                event_type = data.get("type", "message")

                if event_type == "typing":
                    await manager.broadcast(
                        room_id,
                        {
                            "type": "typing",
                            "username": clean_username,
                            "is_typing": bool(data.get("is_typing", False)),
                        },
                        exclude=websocket,
                    )
                    continue

                raw_content = str(data.get("content", "")).strip()
                if not raw_content:
                    await websocket.send_json(
                        {"type": "error", "detail": "Message cannot be empty"}
                    )
                    continue

                if len(raw_content) > 2000:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "detail": "Message exceeds 2000 characters",
                        }
                    )
                    continue

                saved = await run_in_threadpool(
                    db.create_message,
                    room_id,
                    clean_username,
                    raw_content,
                )
                await manager.broadcast(
                    room_id,
                    {"type": "message", "message": _serialize_message(saved)},
                )
        except WebSocketDisconnect:
            pass
        finally:
            manager.disconnect(room_id, websocket)
            await manager.broadcast(
                room_id,
                {
                    "type": "presence",
                    "action": "leave",
                    "username": clean_username,
                    "online_users": manager.active_users(room_id),
                },
            )

    return application


app = create_app()
