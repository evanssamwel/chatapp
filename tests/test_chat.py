from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import RoomAlreadyExistsError, UserAlreadyExistsError, default_avatar_color
from app.main import create_app


class InMemoryRepository:
    """In-memory ChatRepository implementation for fast unit/API tests."""

    def __init__(self) -> None:
        self._users: list[dict[str, Any]] = []
        self._rooms: list[dict[str, Any]] = []
        self._room_members: set[tuple[int, int]] = set()
        self._room_reads: dict[tuple[int, int], dict[str, Any]] = {}
        self._messages: list[dict[str, Any]] = []
        self._reactions: list[tuple[int, int, str]] = []
        self._user_seq = 0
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

    def create_user(self, username: str, password_hash: str) -> dict[str, Any]:
        if any(u["username"] == username for u in self._users):
            raise UserAlreadyExistsError(f"Username '{username}' is already taken")
        self._user_seq += 1
        user = {
            "id": self._user_seq,
            "username": username,
            "password_hash": password_hash,
            "bio": "",
            "avatar_color": default_avatar_color(username),
            "created_at": datetime.now(timezone.utc),
        }
        self._users.append(user)
        return {
            "id": user["id"],
            "username": user["username"],
            "bio": user["bio"],
            "avatar_color": user["avatar_color"],
            "created_at": user["created_at"],
        }

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        for user in self._users:
            if user["username"] == username:
                return dict(user)
        return None

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        for user in self._users:
            if user["id"] == user_id:
                return {
                    "id": user["id"],
                    "username": user["username"],
                    "bio": user["bio"],
                    "avatar_color": user["avatar_color"],
                    "created_at": user["created_at"],
                }
        return None

    def update_user_profile(
        self, user_id: int, bio: str | None = None, avatar_color: str | None = None
    ) -> dict[str, Any] | None:
        for user in self._users:
            if user["id"] == user_id:
                if bio is not None:
                    user["bio"] = bio
                if avatar_color is not None:
                    user["avatar_color"] = avatar_color
                return self.get_user_by_id(user_id)
        return None

    def list_users(self) -> list[dict[str, Any]]:
        return sorted(
            [
                {
                    "id": u["id"],
                    "username": u["username"],
                    "bio": u["bio"],
                    "avatar_color": u["avatar_color"],
                    "created_at": u["created_at"],
                }
                for u in self._users
            ],
            key=lambda u: u["username"],
        )

    def _room_activity(
        self, room_id: int, user_id: int | None
    ) -> tuple[int, dict[str, Any] | None]:
        msgs = [m for m in self._messages if m["room_id"] == room_id]
        last_msg = None
        if msgs:
            latest = msgs[-1]
            last_msg = {
                "id": latest["id"],
                "sender": latest["sender"],
                "content": latest["content"],
                "created_at": latest["created_at"],
            }
        unread = 0
        if user_id is not None:
            receipt = self._room_reads.get((room_id, user_id))
            last_read_id = receipt["last_read_message_id"] if receipt else 0
            unread = sum(
                1
                for m in msgs
                if m["id"] > last_read_id and m.get("user_id") != user_id
            )
        return unread, last_msg

    def list_rooms(self, user_id: int | None = None) -> list[dict[str, Any]]:
        results = []
        for r in self._rooms:
            if r["is_dm"]:
                continue
            unread, last_msg = self._room_activity(r["id"], user_id)
            results.append({**r, "unread_count": unread, "last_message": last_msg})
        return results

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
            "is_dm": False,
            "dm_key": None,
            "unread_count": 0,
            "last_message": None,
            "created_at": datetime.now(timezone.utc),
        }
        self._rooms.append(room)
        return room

    def is_room_member(self, room_id: int, user_id: int) -> bool:
        return (room_id, user_id) in self._room_members

    def get_room_member_ids(self, room_id: int) -> list[int]:
        return sorted(uid for (rid, uid) in self._room_members if rid == room_id)

    def get_or_create_dm(
        self, current_user_id: int, other_user_id: int
    ) -> dict[str, Any]:
        low_id, high_id = sorted((current_user_id, other_user_id))
        dm_key = f"{low_id}:{high_id}"
        room = next((r for r in self._rooms if r["dm_key"] == dm_key), None)
        if room is None:
            self._room_seq += 1
            room = {
                "id": self._room_seq,
                "name": f"dm-{low_id}-{high_id}",
                "description": "",
                "is_dm": True,
                "dm_key": dm_key,
                "created_at": datetime.now(timezone.utc),
            }
            self._rooms.append(room)
        self._room_members.add((room["id"], current_user_id))
        self._room_members.add((room["id"], other_user_id))
        other = self.get_user_by_id(other_user_id)
        assert other is not None
        unread, last_msg = self._room_activity(room["id"], current_user_id)
        return {
            "id": room["id"],
            "name": room["name"],
            "is_dm": True,
            "other_user": {"id": other["id"], "username": other["username"]},
            "unread_count": unread,
            "last_message": last_msg,
            "created_at": room["created_at"],
        }

    def list_dms(self, user_id: int) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for room in reversed(self._rooms):
            if not room["is_dm"]:
                continue
            if (room["id"], user_id) not in self._room_members:
                continue
            other_id = next(
                uid for (rid, uid) in self._room_members if rid == room["id"] and uid != user_id
            )
            other = self.get_user_by_id(other_id)
            assert other is not None
            unread, last_msg = self._room_activity(room["id"], user_id)
            results.append(
                {
                    "id": room["id"],
                    "name": room["name"],
                    "is_dm": True,
                    "other_user": {"id": other["id"], "username": other["username"]},
                    "unread_count": unread,
                    "last_message": last_msg,
                    "created_at": room["created_at"],
                }
            )
        results.sort(
            key=lambda d: (
                d["last_message"]["created_at"] if d["last_message"] else d["created_at"]
            ),
            reverse=True,
        )
        return results

    def mark_room_read(
        self,
        room_id: int,
        user_id: int,
        last_read_message_id: int | None = None,
    ) -> dict[str, Any]:
        target_id = last_read_message_id
        if target_id is None:
            room_msgs = [m["id"] for m in self._messages if m["room_id"] == room_id]
            target_id = max(room_msgs) if room_msgs else 0
        existing = self._room_reads.get((room_id, user_id))
        if existing is not None:
            target_id = max(existing["last_read_message_id"], target_id)
        user = self.get_user_by_id(user_id)
        receipt = {
            "room_id": room_id,
            "user_id": user_id,
            "username": user["username"] if user else "",
            "last_read_message_id": target_id,
            "read_at": datetime.now(timezone.utc),
        }
        self._room_reads[(room_id, user_id)] = receipt
        return receipt

    def get_room_reads(self, room_id: int) -> list[dict[str, Any]]:
        return [
            r for (rid, _), r in self._room_reads.items() if rid == room_id
        ]

    def _reactions_for(self, message_id: int) -> list[dict[str, Any]]:
        grouped: dict[str, list[str]] = {}
        for mid, uid, emoji in self._reactions:
            if mid != message_id:
                continue
            user = self.get_user_by_id(uid)
            if user is None:
                continue
            grouped.setdefault(emoji, []).append(user["username"])
        return [
            {"emoji": emoji, "count": len(users), "users": users}
            for emoji, users in grouped.items()
        ]

    def _hydrate(self, message: dict[str, Any]) -> dict[str, Any]:
        reply_to = None
        if message.get("reply_to_id"):
            parent = next(
                (m for m in self._messages if m["id"] == message["reply_to_id"]), None
            )
            if parent is not None:
                reply_to = {
                    "id": parent["id"],
                    "sender": parent["sender"],
                    "content": parent["content"],
                    "attachment_name": parent.get("attachment_name"),
                }
        return {
            **message,
            "reply_to": reply_to,
            "reactions": self._reactions_for(message["id"]),
        }

    def list_messages(
        self,
        room_id: int,
        limit: int = 50,
        before_id: int | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        room_messages = [m for m in self._messages if m["room_id"] == room_id]
        if before_id is not None:
            room_messages = [m for m in room_messages if m["id"] < before_id]
        cleaned_query = query.strip().lower() if query else ""
        if cleaned_query:
            room_messages = [
                m
                for m in room_messages
                if cleaned_query in m["content"].lower()
                or cleaned_query in m["sender"].lower()
                or cleaned_query in (m.get("attachment_name") or "").lower()
            ]
        return [self._hydrate(m) for m in room_messages[-limit:]]

    def get_message(self, message_id: int) -> dict[str, Any] | None:
        for msg in self._messages:
            if msg["id"] == message_id:
                return self._hydrate(msg)
        return None

    def create_message(
        self,
        room_id: int,
        sender: str,
        content: str,
        user_id: int | None = None,
        reply_to_id: int | None = None,
        attachment_url: str | None = None,
        attachment_name: str | None = None,
        attachment_type: str | None = None,
    ) -> dict[str, Any]:
        self._msg_seq += 1
        message = {
            "id": self._msg_seq,
            "room_id": room_id,
            "user_id": user_id,
            "sender": sender,
            "content": content,
            "reply_to_id": reply_to_id,
            "attachment_url": attachment_url,
            "attachment_name": attachment_name,
            "attachment_type": attachment_type,
            "edited_at": None,
            "created_at": datetime.now(timezone.utc),
        }
        self._messages.append(message)
        return self._hydrate(message)

    def update_message(self, message_id: int, content: str) -> dict[str, Any] | None:
        for msg in self._messages:
            if msg["id"] == message_id:
                msg["content"] = content
                msg["edited_at"] = datetime.now(timezone.utc)
                return self._hydrate(msg)
        return None

    def delete_message(self, message_id: int) -> bool:
        for idx, msg in enumerate(self._messages):
            if msg["id"] == message_id:
                self._messages.pop(idx)
                self._reactions = [r for r in self._reactions if r[0] != message_id]
                return True
        return False

    def toggle_reaction(
        self, message_id: int, user_id: int, emoji: str
    ) -> list[dict[str, Any]]:
        key = (message_id, user_id, emoji)
        if key in self._reactions:
            self._reactions.remove(key)
        else:
            self._reactions.append(key)
        return self._reactions_for(message_id)


@pytest.fixture
def client(tmp_path) -> TestClient:
    app = create_app(repository=InMemoryRepository(), upload_dir=tmp_path / "uploads")
    with TestClient(app) as test_client:
        yield test_client


def register_user(client: TestClient, username: str, password: str = "secret123") -> dict:
    res = client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    assert res.status_code == 201, res.text
    return res.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_static_assets(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "connected"}

    assert client.get("/").status_code == 200
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_auth_register_login_and_protection(client: TestClient) -> None:
    # Unauthenticated access should be rejected
    assert client.get("/api/rooms").status_code == 401
    assert client.get("/api/auth/me").status_code == 401

    registered = register_user(client, "Alice")
    assert registered["user"]["username"] == "alice"
    token = registered["access_token"]

    # Duplicate registration fails with 409
    dup = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": "otherpassword"},
    )
    assert dup.status_code == 409

    # Wrong password fails with 401
    bad_login = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds
    good_login = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "secret123"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["user"]["username"] == "alice"

    # /api/auth/me works with Bearer token
    me = client.get("/api/auth/me", headers=auth_headers(token))
    assert me.status_code == 200
    assert me.json()["username"] == "alice"


def test_rooms_crud_and_conflict(client: TestClient) -> None:
    alice = register_user(client, "alice")
    headers = auth_headers(alice["access_token"])

    rooms = client.get("/api/rooms", headers=headers)
    assert rooms.status_code == 200
    assert [r["name"] for r in rooms.json()] == ["general", "random"]

    created = client.post(
        "/api/rooms",
        headers=headers,
        json={"name": "Dev Talk", "description": "Engineering chat"},
    )
    assert created.status_code == 201
    room = created.json()
    assert room["name"] == "dev-talk"
    assert room["description"] == "Engineering chat"

    duplicate = client.post(
        "/api/rooms",
        headers=headers,
        json={"name": "dev-talk"},
    )
    assert duplicate.status_code == 409


def test_messages_rest_api(client: TestClient) -> None:
    alice = register_user(client, "alice")
    headers = auth_headers(alice["access_token"])

    assert client.get("/api/rooms/999/messages", headers=headers).status_code == 404

    post_res = client.post(
        "/api/rooms/1/messages",
        headers=headers,
        json={"content": "Hello from REST!"},
    )
    assert post_res.status_code == 201
    msg = post_res.json()
    assert msg["sender"] == "alice"
    assert msg["user_id"] == alice["user"]["id"]
    assert msg["content"] == "Hello from REST!"

    blank_res = client.post(
        "/api/rooms/1/messages",
        headers=headers,
        json={"content": "   "},
    )
    assert blank_res.status_code == 422

    history = client.get("/api/rooms/1/messages", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["content"] == "Hello from REST!"


def test_websocket_realtime_broadcast_and_persistence(client: TestClient) -> None:
    alice = register_user(client, "alice")
    bob = register_user(client, "bob")
    alice_token = alice["access_token"]
    bob_token = bob["access_token"]

    with client.websocket_connect(f"/ws/1?token={alice_token}") as ws_alice:
        alice_join = ws_alice.receive_json()
        assert alice_join["type"] == "presence"
        assert alice_join["action"] == "join"
        assert alice_join["online_users"] == ["alice"]

        with client.websocket_connect(f"/ws/1?token={bob_token}") as ws_bob:
            bob_join_for_alice = ws_alice.receive_json()
            bob_join_for_bob = ws_bob.receive_json()
            assert bob_join_for_alice["online_users"] == ["alice", "bob"]
            assert bob_join_for_bob["online_users"] == ["alice", "bob"]

            online = client.get("/api/rooms/1/online", headers=auth_headers(alice_token))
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
            assert msg_alice["message"]["user_id"] == alice["user"]["id"]
            assert msg_alice["message"]["content"] == "Hey Bob!"
            assert msg_bob == msg_alice

            rest_res = client.post(
                "/api/rooms/1/messages",
                headers=auth_headers(bob_token),
                json={"content": "Announcement"},
            )
            assert rest_res.status_code == 201
            assert ws_alice.receive_json()["message"]["content"] == "Announcement"
            assert ws_bob.receive_json()["message"]["content"] == "Announcement"

        leave_evt = ws_alice.receive_json()
        assert leave_evt["type"] == "presence"
        assert leave_evt["action"] == "leave"
        assert leave_evt["username"] == "bob"
        assert leave_evt["online_users"] == ["alice"]

    history = client.get("/api/rooms/1/messages", headers=auth_headers(alice_token)).json()
    assert [m["content"] for m in history] == ["Hey Bob!", "Announcement"]


def test_websocket_rejects_unauthenticated_or_missing_room(client: TestClient) -> None:
    with client.websocket_connect("/ws/1") as ws:
        with pytest.raises(Exception):
            ws.receive_json()

    alice = register_user(client, "alice")
    with client.websocket_connect(f"/ws/999?token={alice['access_token']}") as ws:
        with pytest.raises(Exception):
            ws.receive_json()


def test_direct_messages_privacy_and_realtime(client: TestClient) -> None:
    alice = register_user(client, "alice")
    bob = register_user(client, "bob")
    charlie = register_user(client, "charlie")

    alice_h = auth_headers(alice["access_token"])
    bob_h = auth_headers(bob["access_token"])
    charlie_h = auth_headers(charlie["access_token"])

    # Cannot DM yourself or unknown user
    assert client.post("/api/dms", headers=alice_h, json={"username": "alice"}).status_code == 400
    assert client.post("/api/dms", headers=alice_h, json={"username": "nobody"}).status_code == 404

    # Creating DM is idempotent from either side
    dm1 = client.post("/api/dms", headers=alice_h, json={"username": "bob"})
    assert dm1.status_code == 201
    dm_data = dm1.json()
    assert dm_data["other_user"]["username"] == "bob"

    dm2 = client.post("/api/dms", headers=bob_h, json={"username": "alice"})
    assert dm2.status_code == 201
    assert dm2.json()["id"] == dm_data["id"]
    assert dm2.json()["other_user"]["username"] == "alice"

    dm_id = dm_data["id"]

    # DM should not leak into public rooms list
    public_room_ids = [r["id"] for r in client.get("/api/rooms", headers=alice_h).json()]
    assert dm_id not in public_room_ids

    # Both Alice and Bob see the DM; Charlie does not
    assert [d["id"] for d in client.get("/api/dms", headers=alice_h).json()] == [dm_id]
    assert [d["id"] for d in client.get("/api/dms", headers=bob_h).json()] == [dm_id]
    assert client.get("/api/dms", headers=charlie_h).json() == []

    # Charlie cannot read, post, or connect to Alice & Bob's DM
    assert client.get(f"/api/rooms/{dm_id}/messages", headers=charlie_h).status_code == 403
    assert (
        client.post(
            f"/api/rooms/{dm_id}/messages",
            headers=charlie_h,
            json={"content": "sneaking in"},
        ).status_code
        == 403
    )
    with client.websocket_connect(f"/ws/{dm_id}?token={charlie['access_token']}") as ws:
        with pytest.raises(Exception):
            ws.receive_json()

    # Alice and Bob can chat live over WebSocket in the DM
    with client.websocket_connect(f"/ws/{dm_id}?token={alice['access_token']}") as ws_a:
        ws_a.receive_json()  # join presence
        with client.websocket_connect(f"/ws/{dm_id}?token={bob['access_token']}") as ws_b:
            ws_a.receive_json()
            ws_b.receive_json()
            ws_a.send_json({"type": "message", "content": "Private hello!"})
            assert ws_a.receive_json()["message"]["content"] == "Private hello!"
            assert ws_b.receive_json()["message"]["content"] == "Private hello!"


def test_message_edit_delete_and_reactions(client: TestClient) -> None:
    alice = register_user(client, "alice")
    bob = register_user(client, "bob")
    alice_h = auth_headers(alice["access_token"])
    bob_h = auth_headers(bob["access_token"])

    with client.websocket_connect(f"/ws/1?token={bob['access_token']}") as ws_bob:
        ws_bob.receive_json()  # join presence

        created = client.post(
            "/api/rooms/1/messages",
            headers=alice_h,
            json={"content": "Original message"},
        )
        assert created.status_code == 201
        msg_id = created.json()["id"]
        assert ws_bob.receive_json()["type"] == "message"

        # Bob cannot edit or delete Alice's message
        assert (
            client.patch(
                f"/api/messages/{msg_id}",
                headers=bob_h,
                json={"content": "Hacked"},
            ).status_code
            == 403
        )
        assert client.delete(f"/api/messages/{msg_id}", headers=bob_h).status_code == 403

        # Bob reacts with 👍, Alice reacts with 👍, then Bob toggles it off
        r1 = client.post(
            f"/api/messages/{msg_id}/reactions",
            headers=bob_h,
            json={"emoji": "👍"},
        )
        assert r1.status_code == 200
        assert r1.json()["reactions"] == [{"emoji": "👍", "count": 1, "users": ["bob"]}]
        ws_r1 = ws_bob.receive_json()
        assert ws_r1["type"] == "reaction_updated"
        assert ws_r1["reactions"][0]["count"] == 1

        r2 = client.post(
            f"/api/messages/{msg_id}/reactions",
            headers=alice_h,
            json={"emoji": "👍"},
        )
        assert r2.json()["reactions"] == [
            {"emoji": "👍", "count": 2, "users": ["bob", "alice"]}
        ]
        assert ws_bob.receive_json()["type"] == "reaction_updated"

        r3 = client.post(
            f"/api/messages/{msg_id}/reactions",
            headers=bob_h,
            json={"emoji": "👍"},
        )
        assert r3.json()["reactions"] == [{"emoji": "👍", "count": 1, "users": ["alice"]}]
        assert ws_bob.receive_json()["type"] == "reaction_updated"

        # Alice edits her message
        edited = client.patch(
            f"/api/messages/{msg_id}",
            headers=alice_h,
            json={"content": "Edited message"},
        )
        assert edited.status_code == 200
        assert edited.json()["content"] == "Edited message"
        assert edited.json()["edited_at"] is not None
        assert edited.json()["reactions"] == [
            {"emoji": "👍", "count": 1, "users": ["alice"]}
        ]
        ws_edit = ws_bob.receive_json()
        assert ws_edit["type"] == "message_updated"
        assert ws_edit["message"]["content"] == "Edited message"

        # Alice deletes her message
        deleted = client.delete(f"/api/messages/{msg_id}", headers=alice_h)
        assert deleted.status_code == 204
        ws_del = ws_bob.receive_json()
        assert ws_del == {"type": "message_deleted", "message_id": msg_id, "room_id": 1}

    assert client.get("/api/rooms/1/messages", headers=alice_h).json() == []


def test_message_search_and_cursor_pagination(client: TestClient) -> None:
    alice = register_user(client, "alice")
    headers = auth_headers(alice["access_token"])

    contents = [
        "First deploy note",
        "Second message about Postgres",
        "Third casual hello",
        "Fourth Postgres indexing tip",
        "Fifth wrap-up",
    ]
    created_ids = []
    for text in contents:
        res = client.post("/api/rooms/1/messages", headers=headers, json={"content": text})
        assert res.status_code == 201
        created_ids.append(res.json()["id"])

    # Latest 2 messages
    page1 = client.get("/api/rooms/1/messages?limit=2", headers=headers).json()
    assert [m["content"] for m in page1] == [
        "Fourth Postgres indexing tip",
        "Fifth wrap-up",
    ]

    # Previous 2 messages before page1[0]["id"]
    page2 = client.get(
        f"/api/rooms/1/messages?limit=2&before_id={page1[0]['id']}",
        headers=headers,
    ).json()
    assert [m["content"] for m in page2] == [
        "Second message about Postgres",
        "Third casual hello",
    ]

    # Case-insensitive search
    search = client.get("/api/rooms/1/messages?q=postgres", headers=headers).json()
    assert [m["content"] for m in search] == [
        "Second message about Postgres",
        "Fourth Postgres indexing tip",
    ]


def test_unread_counts_read_receipts_and_user_notifications(client: TestClient) -> None:
    alice = register_user(client, "alice")
    bob = register_user(client, "bob")
    alice_h = auth_headers(alice["access_token"])
    bob_h = auth_headers(bob["access_token"])

    dm = client.post("/api/dms", headers=alice_h, json={"username": "bob"}).json()
    dm_id = dm["id"]

    # Bob is connected to global /ws/user while Alice sends him a DM
    with client.websocket_connect(f"/ws/user?token={bob['access_token']}") as ws_bob_user:
        presence = ws_bob_user.receive_json()
        assert presence["type"] == "global_presence"
        assert "bob" in presence["online_usernames"]

        with client.websocket_connect(f"/ws/{dm_id}?token={alice['access_token']}") as ws_alice_dm:
            ws_alice_dm.receive_json()  # join presence

            sent = client.post(
                f"/api/rooms/{dm_id}/messages",
                headers=alice_h,
                json={"content": "Hey Bob, are you free?"},
            )
            assert sent.status_code == 201
            msg_id = sent.json()["id"]
            assert ws_alice_dm.receive_json()["type"] == "message"

            # Bob gets instant live room_activity notification over /ws/user
            notif = ws_bob_user.receive_json()
            assert notif["type"] == "room_activity"
            assert notif["room_id"] == dm_id
            assert notif["is_dm"] is True
            assert notif["message"]["content"] == "Hey Bob, are you free?"

            # Bob's DM list shows unread_count=1 and last_message preview; Alice has unread_count=0
            bob_dms = client.get("/api/dms", headers=bob_h).json()
            assert bob_dms[0]["unread_count"] == 1
            assert bob_dms[0]["last_message"]["content"] == "Hey Bob, are you free?"
            alice_dms = client.get("/api/dms", headers=alice_h).json()
            assert alice_dms[0]["unread_count"] == 0

            # Bob marks the DM read -> Alice receives a live read_receipt event
            read_res = client.post(
                f"/api/rooms/{dm_id}/read",
                headers=bob_h,
                json={"last_read_message_id": msg_id},
            )
            assert read_res.status_code == 200
            assert read_res.json()["last_read_message_id"] == msg_id

            ws_receipt = ws_alice_dm.receive_json()
            assert ws_receipt["type"] == "read_receipt"
            assert ws_receipt["receipt"]["username"] == "bob"
            assert ws_receipt["receipt"]["last_read_message_id"] == msg_id

            # Bob's unread count is now 0 and GET /reads lists both users
            assert client.get("/api/dms", headers=bob_h).json()[0]["unread_count"] == 0
            reads = client.get(f"/api/rooms/{dm_id}/reads", headers=alice_h).json()
            assert {r["username"] for r in reads} == {"alice", "bob"}


def test_quote_replies_and_file_attachments(client: TestClient) -> None:
    alice = register_user(client, "alice")
    bob = register_user(client, "bob")
    alice_h = auth_headers(alice["access_token"])
    bob_h = auth_headers(bob["access_token"])

    # Unsupported extension rejected
    bad_upload = client.post(
        "/api/uploads?filename=script.exe",
        headers=alice_h,
        content=b"MZ...",
    )
    assert bad_upload.status_code == 400

    # Upload a valid text file
    upload = client.post(
        "/api/uploads?filename=notes.txt",
        headers={**alice_h, "Content-Type": "text/plain"},
        content=b"Meeting notes",
    )
    assert upload.status_code == 201
    file_meta = upload.json()
    assert file_meta["url"].startswith("/uploads/")
    assert file_meta["name"] == "notes.txt"
    assert file_meta["size"] == len(b"Meeting notes")

    # Uploaded file is downloadable
    fetched = client.get(file_meta["url"])
    assert fetched.status_code == 200
    assert fetched.content == b"Meeting notes"

    # Send an attachment-only message (empty content)
    att_msg = client.post(
        "/api/rooms/1/messages",
        headers=alice_h,
        json={
            "content": "",
            "attachment_url": file_meta["url"],
            "attachment_name": file_meta["name"],
            "attachment_type": file_meta["content_type"],
        },
    )
    assert att_msg.status_code == 201
    parent_id = att_msg.json()["id"]
    assert att_msg.json()["attachment_name"] == "notes.txt"

    # Replying across rooms is rejected
    cross_room = client.post(
        "/api/rooms/2/messages",
        headers=bob_h,
        json={"content": "Wrong room reply", "reply_to_id": parent_id},
    )
    assert cross_room.status_code == 400

    # Valid reply in the same room hydrates reply_to preview
    reply = client.post(
        "/api/rooms/1/messages",
        headers=bob_h,
        json={"content": "Got the notes!", "reply_to_id": parent_id},
    )
    assert reply.status_code == 201
    reply_data = reply.json()
    assert reply_data["reply_to_id"] == parent_id
    assert reply_data["reply_to"] == {
        "id": parent_id,
        "sender": "alice",
        "content": "",
        "attachment_name": "notes.txt",
    }


def test_user_profile_updates(client: TestClient) -> None:
    alice = register_user(client, "alice")
    headers = auth_headers(alice["access_token"])

    # Invalid hex color rejected
    bad = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"avatar_color": "not-a-color"},
    )
    assert bad.status_code == 422

    updated = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"bio": "Building OnlineChat", "avatar_color": "#10B981"},
    )
    assert updated.status_code == 200
    assert updated.json()["bio"] == "Building OnlineChat"
    assert updated.json()["avatar_color"] == "#10b981"

    me = client.get("/api/auth/me", headers=headers).json()
    assert me["bio"] == "Building OnlineChat"
    assert me["avatar_color"] == "#10b981"
