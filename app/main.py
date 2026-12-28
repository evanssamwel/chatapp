from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import ChatRepository, PostgresRepository, RoomAlreadyExistsError
from app.schemas import MessageCreate, MessageOut, RoomCreate, RoomOut

STATIC_DIR = Path(__file__).resolve().parent / "static"


def get_repo(request: Request) -> ChatRepository:
    return request.app.state.repo


def create_app(repository: ChatRepository | None = None) -> FastAPI:
    repo = repository or PostgresRepository(settings.database_url)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.repo = repo
        repo.open()
        repo.init_schema()
        try:
            yield
        finally:
            repo.close()

    application = FastAPI(
        title="OnlineChat",
        description="Simple real-time chat app built with FastAPI, WebSockets, and PostgreSQL.",
        version="0.2.0",
        lifespan=lifespan,
    )
    application.state.repo = repo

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
    def create_message(
        room_id: int,
        payload: MessageCreate,
        db: ChatRepository = Depends(get_repo),
    ) -> dict:
        if db.get_room(room_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Room {room_id} not found",
            )
        return db.create_message(
            room_id=room_id,
            sender=payload.sender,
            content=payload.content,
        )

    return application


app = create_app()
