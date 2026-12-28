from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import RoomAlreadyExistsError
from app.main import create_app


class InMemoryRepository:
    """In-memory ChatRepository implementation for fast unit/API tests."""

    def __init__(self) -> None:
        self._rooms: list[dict[str, Any]] = []
        self._messages: list[dict[str, Any]] = []
        self._room_seq = 0
        self._msg_seq = 0

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def init_schema(self) -> None:
        if not self._rooms:
            self.create_room("general", "General conversation for everyone")
            self.create_room("random", "Off-topic chats and fun stuff")

    def ping(self) -> bool:
        return True

    def list_rooms(self) -> list[dict[str, Any]]:
        return list(self._rooms)

    def get_room(self, room_id: int) -> dict[str, Any] | None:
        for room in self._rooms:
            if room["id"] == room_id:
                return room
        return None

    def create_room(self, name: str, description: str = "") -> dict[str, Any]:
        if any(r["name"] == name for r in self._rooms):
            raise RoomAlreadyExistsError(f"Room '{name}' already exists")
        self._room_seq += 1
        room = {
            "id": self._room_seq,
            "name": name,
            "description": description,
            "created_at": datetime.now(timezone.utc),
        }
        self._rooms.append(room)
        return room

    def list_messages(self, room_id: int, limit: int = 50) -> list[dict[str, Any]]:
        room_messages = [m for m in self._messages if m["room_id"] == room_id]
        return room_messages[-limit:]

    def create_message(
        self, room_id: int, sender: str, content: str
    ) -> dict[str, Any]:
        self._msg_seq += 1
        message = {
            "id": self._msg_seq,
            "room_id": room_id,
            "sender": sender,
            "content": content,
            "created_at": datetime.now(timezone.utc),
        }
        self._messages.append(message)
        return message


@pytest.fixture
def client() -> TestClient:
    app = create_app(repository=InMemoryRepository())
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_static_assets(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "connected"}

    index = client.get("/")
    assert index.status_code == 200
    assert "OnlineChat" in index.text

    css = client.get("/static/style.css")
    assert css.status_code == 200

    js = client.get("/static/app.js")
    assert js.status_code == 200


def test_rooms_crud_and_conflict(client: TestClient) -> None:
    rooms = client.get("/api/rooms")
    assert rooms.status_code == 200
    names = [r["name"] for r in rooms.json()]
    assert names == ["general", "random"]

    created = client.post(
        "/api/rooms",
        json={"name": "Dev Talk", "description": "Engineering chat"},
    )
    assert created.status_code == 201
    room = created.json()
    assert room["name"] == "dev-talk"
    assert room["description"] == "Engineering chat"

    duplicate = client.post("/api/rooms", json={"name": "dev-talk"})
    assert duplicate.status_code == 409


def test_messages_rest_api(client: TestClient) -> None:
    missing = client.get("/api/rooms/999/messages")
    assert missing.status_code == 404

    post_res = client.post(
        "/api/rooms/1/messages",
        json={"sender": "alice", "content": "Hello from REST!"},
    )
    assert post_res.status_code == 201
    msg = post_res.json()
    assert msg["sender"] == "alice"
    assert msg["content"] == "Hello from REST!"

    blank_res = client.post(
        "/api/rooms/1/messages",
        json={"sender": "alice", "content": "   "},
    )
    assert blank_res.status_code == 422

    history = client.get("/api/rooms/1/messages")
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["content"] == "Hello from REST!"


def test_websocket_realtime_broadcast_and_persistence(client: TestClient) -> None:
    with client.websocket_connect("/ws/1?username=alice") as ws_alice:
        alice_join = ws_alice.receive_json()
        assert alice_join["type"] == "presence"
        assert alice_join["action"] == "join"
        assert alice_join["online_users"] == ["alice"]

        with client.websocket_connect("/ws/1?username=bob") as ws_bob:
            bob_join_for_alice = ws_alice.receive_json()
            bob_join_for_bob = ws_bob.receive_json()
            assert bob_join_for_alice["online_users"] == ["alice", "bob"]
            assert bob_join_for_bob["online_users"] == ["alice", "bob"]

            online = client.get("/api/rooms/1/online")
            assert online.status_code == 200
            assert online.json()["online_users"] == ["alice", "bob"]

            ws_alice.send_json({"type": "typing", "is_typing": True})
            typing_evt = ws_bob.receive_json()
            assert typing_evt == {
                "type": "typing",
                "username": "alice",
                "is_typing": True,
            }

            ws_alice.send_json({"type": "message", "content": "Hey Bob!"})
            msg_alice = ws_alice.receive_json()
            msg_bob = ws_bob.receive_json()
            assert msg_alice["type"] == "message"
            assert msg_alice["message"]["sender"] == "alice"
            assert msg_alice["message"]["content"] == "Hey Bob!"
            assert msg_bob == msg_alice

            # REST-created message should also broadcast to WebSocket clients
            rest_res = client.post(
                "/api/rooms/1/messages",
                json={"sender": "system-bot", "content": "Announcement"},
            )
            assert rest_res.status_code == 201
            assert ws_alice.receive_json()["message"]["content"] == "Announcement"
            assert ws_bob.receive_json()["message"]["content"] == "Announcement"

        # After Bob disconnects, Alice should receive leave presence
        leave_evt = ws_alice.receive_json()
        assert leave_evt["type"] == "presence"
        assert leave_evt["action"] == "leave"
        assert leave_evt["username"] == "bob"
        assert leave_evt["online_users"] == ["alice"]

    # Verify both messages were persisted
    history = client.get("/api/rooms/1/messages").json()
    assert [m["content"] for m in history] == ["Hey Bob!", "Announcement"]


def test_websocket_missing_room_closes(client: TestClient) -> None:
    with client.websocket_connect("/ws/999?username=alice") as ws:
        with pytest.raises(Exception):
            ws.receive_json()
