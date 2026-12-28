from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket


@dataclass
class ClientConnection:
    websocket: WebSocket
    username: str


class ConnectionManager:
    """Manages active WebSocket connections grouped by chat room."""

    def __init__(self) -> None:
        self._rooms: dict[int, list[ClientConnection]] = defaultdict(list)

    async def connect(
        self, room_id: int, websocket: WebSocket, username: str
    ) -> None:
        await websocket.accept()
        self._rooms[room_id].append(
            ClientConnection(websocket=websocket, username=username)
        )

    def disconnect(self, room_id: int, websocket: WebSocket) -> str | None:
        connections = self._rooms.get(room_id)
        if not connections:
            return None

        removed_user: str | None = None
        remaining: list[ClientConnection] = []
        for conn in connections:
            if conn.websocket is websocket:
                removed_user = conn.username
            else:
                remaining.append(conn)

        if remaining:
            self._rooms[room_id] = remaining
        else:
            self._rooms.pop(room_id, None)

        return removed_user

    def active_users(self, room_id: int) -> list[str]:
        seen: set[str] = set()
        users: list[str] = []
        for conn in self._rooms.get(room_id, []):
            if conn.username not in seen:
                seen.add(conn.username)
                users.append(conn.username)
        return users

    async def broadcast(
        self,
        room_id: int,
        payload: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        connections = list(self._rooms.get(room_id, []))
        stale: list[WebSocket] = []

        for conn in connections:
            if exclude is not None and conn.websocket is exclude:
                continue
            try:
                await conn.websocket.send_json(payload)
            except Exception:
                stale.append(conn.websocket)

        for ws in stale:
            self.disconnect(room_id, ws)
