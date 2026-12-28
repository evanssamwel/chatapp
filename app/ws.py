from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket


@dataclass
class ClientConnection:
    websocket: WebSocket
    username: str


class ConnectionManager:
    """Manages room-scoped and user-scoped WebSocket connections."""

    def __init__(self) -> None:
        self._rooms: dict[int, list[ClientConnection]] = defaultdict(list)
        self._users: dict[int, list[ClientConnection]] = defaultdict(list)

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

    async def connect_user(
        self, user_id: int, username: str, websocket: WebSocket
    ) -> None:
        await websocket.accept()
        self._users[user_id].append(
            ClientConnection(websocket=websocket, username=username)
        )

    def disconnect_user(self, user_id: int, websocket: WebSocket) -> None:
        connections = self._users.get(user_id)
        if not connections:
            return
        remaining = [c for c in connections if c.websocket is not websocket]
        if remaining:
            self._users[user_id] = remaining
        else:
            self._users.pop(user_id, None)

    def online_usernames(self) -> list[str]:
        seen: set[str] = set()
        usernames: list[str] = []
        for conns in self._users.values():
            for conn in conns:
                if conn.username not in seen:
                    seen.add(conn.username)
                    usernames.append(conn.username)
        return sorted(usernames)

    async def send_to_user(self, user_id: int, payload: dict[str, Any]) -> None:
        connections = list(self._users.get(user_id, []))
        stale: list[WebSocket] = []
        for conn in connections:
            try:
                await conn.websocket.send_json(payload)
            except Exception:
                stale.append(conn.websocket)
        for ws in stale:
            self.disconnect_user(user_id, ws)

    async def broadcast_all_users(self, payload: dict[str, Any]) -> None:
        for user_id in list(self._users.keys()):
            await self.send_to_user(user_id, payload)
