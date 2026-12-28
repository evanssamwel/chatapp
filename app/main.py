import mimetypes
import re
import uuid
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
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from app.auth import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.config import settings
from app.db import (
    ChatRepository,
    PostgresRepository,
    RoomAlreadyExistsError,
    UserAlreadyExistsError,
)
from app.schemas import (
    AuthCredentials,
    AuthTokenOut,
    DMCreate,
    DMRoomOut,
    MessageCreate,
    MessageOut,
    MessageUpdate,
    ProfileUpdate,
    ReactionResponse,
    ReactionToggle,
    ReadReceiptOut,
    RoomCreate,
    RoomOut,
    RoomReadRequest,
    UploadOut,
    UserOut,
)
from app.ws import ConnectionManager

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".pdf",
    ".txt",
    ".csv",
    ".json",
    ".zip",
}
SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
bearer_scheme = HTTPBearer(auto_error=False)


def get_repo(request: Request) -> ChatRepository:
    return request.app.state.repo


def get_ws_manager(request: Request) -> ConnectionManager:
    return request.app.state.ws_manager


def _resolve_user_from_token(token: str, db: ChatRepository) -> dict | None:
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (InvalidTokenError, ValueError, TypeError):
        return None
    return db.get_user_by_id(user_id)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: ChatRepository = Depends(get_repo),
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = _resolve_user_from_token(credentials.credentials, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _serialize_message(row: dict) -> dict:
    return MessageOut.model_validate(row).model_dump(mode="json")


def _serialize_read_receipt(row: dict) -> dict:
    return ReadReceiptOut.model_validate(row).model_dump(mode="json")


async def _broadcast_new_message(
    room: dict,
    saved: dict,
    sender_user_id: int,
    db: ChatRepository,
    manager: ConnectionManager,
) -> None:
    room_id = room["id"]
    serialized = _serialize_message(saved)

    await run_in_threadpool(db.mark_room_read, room_id, sender_user_id, saved["id"])
    await manager.broadcast(room_id, {"type": "message", "message": serialized})

    activity = {
        "type": "room_activity",
        "room_id": room_id,
        "room_name": room["name"],
        "is_dm": bool(room.get("is_dm", False)),
        "message": serialized,
    }
    if room.get("is_dm"):
        member_ids = await run_in_threadpool(db.get_room_member_ids, room_id)
        for uid in member_ids:
            await manager.send_to_user(uid, activity)
    else:
        await manager.broadcast_all_users(activity)


def _ensure_room_access(room_id: int, user_id: int, db: ChatRepository) -> dict:
    room = db.get_room(room_id)
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Room {room_id} not found",
        )
    if room.get("is_dm") and not db.is_room_member(room_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this direct message",
        )
    return room


def _validate_reply_target(
    room_id: int, reply_to_id: int | None, db: ChatRepository
) -> None:
    if reply_to_id is None:
        return
    parent = db.get_message(reply_to_id)
    if parent is None or parent["room_id"] != room_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Replied message does not exist in this room",
        )


def create_app(
    repository: ChatRepository | None = None,
    upload_dir: Path | None = None,
) -> FastAPI:
    repo = repository or PostgresRepository(settings.database_url)
    ws_manager = ConnectionManager()
    resolved_upload_dir = (upload_dir or DEFAULT_UPLOAD_DIR).resolve()
    resolved_upload_dir.mkdir(parents=True, exist_ok=True)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.repo = repo
        application.state.ws_manager = ws_manager
        application.state.upload_dir = resolved_upload_dir
        repo.open()
        repo.init_schema()
        try:
            yield
        finally:
            repo.close()

    application = FastAPI(
        title="OnlineChat",
        description="Simple real-time chat app built with FastAPI, WebSockets, and PostgreSQL.",
        version="0.5.0",
        lifespan=lifespan,
    )
    application.state.repo = repo
    application.state.ws_manager = ws_manager
    application.state.upload_dir = resolved_upload_dir

    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    application.mount(
        "/uploads", StaticFiles(directory=resolved_upload_dir), name="uploads"
    )

    @application.get("/health")
    def health_check(db: ChatRepository = Depends(get_repo)) -> dict[str, str]:
        db_status = "connected" if db.ping() else "disconnected"
        return {"status": "ok", "database": db_status}

    @application.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.post(
        "/api/auth/register",
        response_model=AuthTokenOut,
        status_code=status.HTTP_201_CREATED,
    )
    def register(
        payload: AuthCredentials,
        db: ChatRepository = Depends(get_repo),
    ) -> dict:
        password_hash = hash_password(payload.password)
        try:
            user = db.create_user(
                username=payload.username,
                password_hash=password_hash,
            )
        except UserAlreadyExistsError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        token = create_access_token(user_id=user["id"], username=user["username"])
        return {"access_token": token, "token_type": "bearer", "user": user}

    @application.post("/api/auth/login", response_model=AuthTokenOut)
    def login(
        payload: AuthCredentials,
        db: ChatRepository = Depends(get_repo),
    ) -> dict:
        record = db.get_user_by_username(payload.username)
        if record is None or not verify_password(payload.password, record["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )

        user = {
            "id": record["id"],
            "username": record["username"],
            "bio": record.get("bio", ""),
            "avatar_color": record.get("avatar_color", "#3b82f6"),
            "created_at": record["created_at"],
        }
        token = create_access_token(user_id=user["id"], username=user["username"])
        return {"access_token": token, "token_type": "bearer", "user": user}

    @application.get("/api/auth/me", response_model=UserOut)
    def read_me(current_user: dict = Depends(get_current_user)) -> dict:
        return current_user

    @application.patch("/api/auth/me", response_model=UserOut)
    def update_me(
        payload: ProfileUpdate,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> dict:
        updated = db.update_user_profile(
            current_user["id"],
            bio=payload.bio,
            avatar_color=payload.avatar_color,
        )
        assert updated is not None
        return updated

    @application.get("/api/users", response_model=list[UserOut])
    def list_users(
        _: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> list[dict]:
        return db.list_users()

    @application.get("/api/rooms", response_model=list[RoomOut])
    def list_rooms(
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> list[dict]:
        return db.list_rooms(user_id=current_user["id"])

    @application.post(
        "/api/rooms",
        response_model=RoomOut,
        status_code=status.HTTP_201_CREATED,
    )
    def create_room(
        payload: RoomCreate,
        _: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> dict:
        try:
            return db.create_room(name=payload.name, description=payload.description)
        except RoomAlreadyExistsError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

    @application.get("/api/dms", response_model=list[DMRoomOut])
    def list_dms(
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> list[dict]:
        return db.list_dms(current_user["id"])

    @application.post(
        "/api/dms",
        response_model=DMRoomOut,
        status_code=status.HTTP_201_CREATED,
    )
    def create_or_get_dm(
        payload: DMCreate,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> dict:
        target = db.get_user_by_username(payload.username)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User '{payload.username}' not found",
            )
        if target["id"] == current_user["id"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot start a direct message with yourself",
            )
        return db.get_or_create_dm(current_user["id"], target["id"])

    @application.get("/api/rooms/{room_id}/online")
    def room_online_users(
        room_id: int,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> dict:
        _ensure_room_access(room_id, current_user["id"], db)
        return {"room_id": room_id, "online_users": manager.active_users(room_id)}

    @application.get(
        "/api/rooms/{room_id}/messages",
        response_model=list[MessageOut],
    )
    def list_messages(
        room_id: int,
        limit: int = Query(default=50, ge=1, le=200),
        before_id: int | None = Query(default=None, ge=1),
        q: str | None = Query(default=None, max_length=100),
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> list[dict]:
        _ensure_room_access(room_id, current_user["id"], db)
        return db.list_messages(
            room_id=room_id,
            limit=limit,
            before_id=before_id,
            query=q,
        )

    @application.get("/api/rooms/{room_id}/reads", response_model=list[ReadReceiptOut])
    def list_room_reads(
        room_id: int,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
    ) -> list[dict]:
        _ensure_room_access(room_id, current_user["id"], db)
        return db.get_room_reads(room_id)

    @application.post("/api/rooms/{room_id}/read", response_model=ReadReceiptOut)
    async def mark_room_read(
        room_id: int,
        payload: RoomReadRequest | None = None,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> dict:
        await run_in_threadpool(_ensure_room_access, room_id, current_user["id"], db)
        last_id = payload.last_read_message_id if payload is not None else None
        receipt = await run_in_threadpool(
            db.mark_room_read, room_id, current_user["id"], last_id
        )
        await manager.broadcast(
            room_id,
            {
                "type": "read_receipt",
                "room_id": room_id,
                "receipt": _serialize_read_receipt(receipt),
            },
        )
        return receipt

    @application.post(
        "/api/uploads",
        response_model=UploadOut,
        status_code=status.HTTP_201_CREATED,
    )
    async def upload_file(
        request: Request,
        filename: str = Query(..., min_length=1, max_length=255),
        _: dict = Depends(get_current_user),
    ) -> dict:
        clean_name = SAFE_FILENAME_RE.sub("_", Path(filename).name).strip()
        ext = Path(clean_name).suffix.lower()
        if not clean_name or ext not in ALLOWED_UPLOAD_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported file type",
            )

        body = await request.body()
        if not body:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty",
            )
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="File exceeds 5 MB limit",
            )

        stored_name = f"{uuid.uuid4().hex}{ext}"
        target_path = request.app.state.upload_dir / stored_name
        await run_in_threadpool(target_path.write_bytes, body)

        guessed_type, _ = mimetypes.guess_type(clean_name)
        header_type = request.headers.get("content-type", "").split(";")[0].strip()
        content_type = (
            guessed_type
            or (header_type if header_type and header_type != "application/octet-stream" else None)
            or "application/octet-stream"
        )
        return {
            "url": f"/uploads/{stored_name}",
            "name": clean_name,
            "content_type": content_type,
            "size": len(body),
        }

    @application.post(
        "/api/rooms/{room_id}/messages",
        response_model=MessageOut,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_message(
        room_id: int,
        payload: MessageCreate,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> dict:
        room = await run_in_threadpool(
            _ensure_room_access, room_id, current_user["id"], db
        )
        await run_in_threadpool(_validate_reply_target, room_id, payload.reply_to_id, db)
        saved = await run_in_threadpool(
            db.create_message,
            room_id,
            current_user["username"],
            payload.content,
            current_user["id"],
            payload.reply_to_id,
            payload.attachment_url,
            payload.attachment_name,
            payload.attachment_type,
        )
        await _broadcast_new_message(room, saved, current_user["id"], db, manager)
        return saved

    @application.patch("/api/messages/{message_id}", response_model=MessageOut)
    async def edit_message(
        message_id: int,
        payload: MessageUpdate,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> dict:
        message = await run_in_threadpool(db.get_message, message_id)
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Message {message_id} not found",
            )
        await run_in_threadpool(
            _ensure_room_access, message["room_id"], current_user["id"], db
        )
        if message.get("user_id") != current_user["id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only edit your own messages",
            )
        updated = await run_in_threadpool(db.update_message, message_id, payload.content)
        assert updated is not None
        await manager.broadcast(
            updated["room_id"],
            {"type": "message_updated", "message": _serialize_message(updated)},
        )
        return updated

    @application.delete(
        "/api/messages/{message_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_message(
        message_id: int,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> None:
        message = await run_in_threadpool(db.get_message, message_id)
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Message {message_id} not found",
            )
        await run_in_threadpool(
            _ensure_room_access, message["room_id"], current_user["id"], db
        )
        if message.get("user_id") != current_user["id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only delete your own messages",
            )
        await run_in_threadpool(db.delete_message, message_id)
        await manager.broadcast(
            message["room_id"],
            {
                "type": "message_deleted",
                "message_id": message_id,
                "room_id": message["room_id"],
            },
        )

    @application.post(
        "/api/messages/{message_id}/reactions",
        response_model=ReactionResponse,
    )
    async def toggle_reaction(
        message_id: int,
        payload: ReactionToggle,
        current_user: dict = Depends(get_current_user),
        db: ChatRepository = Depends(get_repo),
        manager: ConnectionManager = Depends(get_ws_manager),
    ) -> dict:
        message = await run_in_threadpool(db.get_message, message_id)
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Message {message_id} not found",
            )
        await run_in_threadpool(
            _ensure_room_access, message["room_id"], current_user["id"], db
        )
        reactions = await run_in_threadpool(
            db.toggle_reaction, message_id, current_user["id"], payload.emoji
        )
        await manager.broadcast(
            message["room_id"],
            {
                "type": "reaction_updated",
                "message_id": message_id,
                "room_id": message["room_id"],
                "reactions": reactions,
            },
        )
        return {"message_id": message_id, "reactions": reactions}

    @application.websocket("/ws/user")
    async def websocket_user_events(
        websocket: WebSocket,
        token: str | None = Query(default=None),
    ) -> None:
        db: ChatRepository = websocket.app.state.repo
        manager: ConnectionManager = websocket.app.state.ws_manager

        if not token:
            await websocket.accept()
            await websocket.close(code=4001, reason="Authentication required")
            return

        user = await run_in_threadpool(_resolve_user_from_token, token, db)
        if user is None:
            await websocket.accept()
            await websocket.close(code=4001, reason="Invalid or expired token")
            return

        await manager.connect_user(user["id"], user["username"], websocket)
        await manager.broadcast_all_users(
            {
                "type": "global_presence",
                "online_usernames": manager.online_usernames(),
            }
        )

        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            manager.disconnect_user(user["id"], websocket)
            await manager.broadcast_all_users(
                {
                    "type": "global_presence",
                    "online_usernames": manager.online_usernames(),
                }
            )

    @application.websocket("/ws/{room_id}")
    async def websocket_chat(
        websocket: WebSocket,
        room_id: int,
        token: str | None = Query(default=None),
    ) -> None:
        db: ChatRepository = websocket.app.state.repo
        manager: ConnectionManager = websocket.app.state.ws_manager

        if not token:
            await websocket.accept()
            await websocket.close(code=4001, reason="Authentication required")
            return

        user = await run_in_threadpool(_resolve_user_from_token, token, db)
        if user is None:
            await websocket.accept()
            await websocket.close(code=4001, reason="Invalid or expired token")
            return

        room = await run_in_threadpool(db.get_room, room_id)
        if room is None:
            await websocket.accept()
            await websocket.close(code=4004, reason="Room not found")
            return

        if room.get("is_dm"):
            is_member = await run_in_threadpool(db.is_room_member, room_id, user["id"])
            if not is_member:
                await websocket.accept()
                await websocket.close(code=4003, reason="Forbidden")
                return

        username = user["username"]
        user_id = user["id"]
        await manager.connect(room_id, websocket, username)

        await manager.broadcast(
            room_id,
            {
                "type": "presence",
                "action": "join",
                "username": username,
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
                            "username": username,
                            "is_typing": bool(data.get("is_typing", False)),
                        },
                        exclude=websocket,
                    )
                    continue

                raw_content = str(data.get("content", "")).strip()
                raw_reply_to = data.get("reply_to_id")
                attachment_url = data.get("attachment_url")
                attachment_name = data.get("attachment_name")
                attachment_type = data.get("attachment_type")

                if not raw_content and not attachment_url:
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

                if attachment_url is not None and not str(attachment_url).startswith("/uploads/"):
                    await websocket.send_json(
                        {"type": "error", "detail": "Invalid attachment URL"}
                    )
                    continue

                reply_to_id: int | None = None
                if raw_reply_to is not None:
                    try:
                        reply_to_id = int(raw_reply_to)
                    except (TypeError, ValueError):
                        reply_to_id = None
                    if reply_to_id is not None:
                        parent = await run_in_threadpool(db.get_message, reply_to_id)
                        if parent is None or parent["room_id"] != room_id:
                            reply_to_id = None

                saved = await run_in_threadpool(
                    db.create_message,
                    room_id,
                    username,
                    raw_content,
                    user_id,
                    reply_to_id,
                    str(attachment_url) if attachment_url else None,
                    str(attachment_name)[:255] if attachment_name else None,
                    str(attachment_type)[:100] if attachment_type else None,
                )
                await _broadcast_new_message(room, saved, user_id, db, manager)
        except WebSocketDisconnect:
            pass
        finally:
            manager.disconnect(room_id, websocket)
            await manager.broadcast(
                room_id,
                {
                    "type": "presence",
                    "action": "leave",
                    "username": username,
                    "online_users": manager.active_users(room_id),
                },
            )

    return application


app = create_app()
