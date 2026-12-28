from collections import defaultdict
from pathlib import Path
from typing import Any, Protocol

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "init.sql"
AVATAR_PALETTE = [
    "#3b82f6",
    "#8b5cf6",
    "#ec4899",
    "#10b981",
    "#f59e0b",
    "#06b6d4",
    "#ef4444",
    "#6366f1",
]


def default_avatar_color(username: str) -> str:
    return AVATAR_PALETTE[sum(ord(ch) for ch in username) % len(AVATAR_PALETTE)]


class RoomAlreadyExistsError(Exception):
    """Raised when attempting to create a room with a name that already exists."""


class UserAlreadyExistsError(Exception):
    """Raised when attempting to register a username that already exists."""


class ChatRepository(Protocol):
    def open(self) -> None: ...
    def close(self) -> None: ...
    def init_schema(self) -> None: ...
    def ping(self) -> bool: ...
    def create_user(self, username: str, password_hash: str) -> dict[str, Any]: ...
    def get_user_by_username(self, username: str) -> dict[str, Any] | None: ...
    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None: ...
    def update_user_profile(
        self, user_id: int, bio: str | None = None, avatar_color: str | None = None
    ) -> dict[str, Any] | None: ...
    def list_users(self) -> list[dict[str, Any]]: ...
    def list_rooms(self, user_id: int | None = None) -> list[dict[str, Any]]: ...
    def get_room(self, room_id: int) -> dict[str, Any] | None: ...
    def create_room(self, name: str, description: str = "") -> dict[str, Any]: ...
    def is_room_member(self, room_id: int, user_id: int) -> bool: ...
    def get_room_member_ids(self, room_id: int) -> list[int]: ...
    def get_or_create_dm(
        self, current_user_id: int, other_user_id: int
    ) -> dict[str, Any]: ...
    def list_dms(self, user_id: int) -> list[dict[str, Any]]: ...
    def mark_room_read(
        self,
        room_id: int,
        user_id: int,
        last_read_message_id: int | None = None,
    ) -> dict[str, Any]: ...
    def get_room_reads(self, room_id: int) -> list[dict[str, Any]]: ...
    def list_messages(
        self,
        room_id: int,
        limit: int = 50,
        before_id: int | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def get_message(self, message_id: int) -> dict[str, Any] | None: ...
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
    ) -> dict[str, Any]: ...
    def update_message(self, message_id: int, content: str) -> dict[str, Any] | None: ...
    def delete_message(self, message_id: int) -> bool: ...
    def toggle_reaction(
        self, message_id: int, user_id: int, emoji: str
    ) -> list[dict[str, Any]]: ...


class PostgresRepository:
    def __init__(self, database_url: str) -> None:
        self._database_url = database_url
        self._pool: ConnectionPool | None = None

    def open(self) -> None:
        if self._pool is None:
            self._pool = ConnectionPool(
                conninfo=self._database_url,
                min_size=1,
                max_size=10,
                kwargs={"row_factory": dict_row},
                open=True,
            )

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def _require_pool(self) -> ConnectionPool:
        if self._pool is None:
            self.open()
        assert self._pool is not None
        return self._pool

    def init_schema(self) -> None:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
            conn.commit()

    def ping(self) -> bool:
        try:
            pool = self._require_pool()
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            return True
        except Exception:
            return False

    def create_user(self, username: str, password_hash: str) -> dict[str, Any]:
        pool = self._require_pool()
        color = default_avatar_color(username)
        try:
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO users (username, password_hash, avatar_color)
                        VALUES (%s, %s, %s)
                        RETURNING id, username, bio, avatar_color, created_at
                        """,
                        (username, password_hash, color),
                    )
                    user = cur.fetchone()
                conn.commit()
                assert user is not None
                return user
        except UniqueViolation as exc:
            raise UserAlreadyExistsError(
                f"Username '{username}' is already taken"
            ) from exc

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, username, password_hash, bio, avatar_color, created_at
                    FROM users
                    WHERE username = %s
                    """,
                    (username,),
                )
                return cur.fetchone()

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, username, bio, avatar_color, created_at
                    FROM users
                    WHERE id = %s
                    """,
                    (user_id,),
                )
                return cur.fetchone()

    def update_user_profile(
        self, user_id: int, bio: str | None = None, avatar_color: str | None = None
    ) -> dict[str, Any] | None:
        updates: list[str] = []
        params: list[Any] = []
        if bio is not None:
            updates.append("bio = %s")
            params.append(bio)
        if avatar_color is not None:
            updates.append("avatar_color = %s")
            params.append(avatar_color)
        if not updates:
            return self.get_user_by_id(user_id)

        params.append(user_id)
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    UPDATE users
                    SET {", ".join(updates)}
                    WHERE id = %s
                    RETURNING id, username, bio, avatar_color, created_at
                    """,
                    tuple(params),
                )
                user = cur.fetchone()
            conn.commit()
            return user

    def list_users(self) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, username, bio, avatar_color, created_at
                    FROM users
                    ORDER BY username ASC
                    """
                )
                return list(cur.fetchall())

    def _attach_room_activity(
        self, cur: Any, rooms: list[dict[str, Any]], user_id: int | None
    ) -> list[dict[str, Any]]:
        if not rooms:
            return rooms
        room_ids = [r["id"] for r in rooms]

        cur.execute(
            """
            SELECT DISTINCT ON (room_id)
                id, room_id, sender, content, attachment_name, created_at
            FROM messages
            WHERE room_id = ANY(%s)
            ORDER BY room_id, created_at DESC, id DESC
            """,
            (room_ids,),
        )
        last_by_room = {
            row["room_id"]: {
                "id": row["id"],
                "sender": row["sender"],
                "content": row["content"]
                or (f"📎 {row['attachment_name']}" if row["attachment_name"] else ""),
                "created_at": row["created_at"],
            }
            for row in cur.fetchall()
        }

        unread_by_room: dict[int, int] = {}
        if user_id is not None:
            cur.execute(
                """
                SELECT m.room_id, COUNT(*)::int AS unread_count
                FROM messages m
                LEFT JOIN room_reads rr
                    ON rr.room_id = m.room_id AND rr.user_id = %s
                WHERE m.room_id = ANY(%s)
                  AND m.id > COALESCE(rr.last_read_message_id, 0)
                  AND COALESCE(m.user_id, -1) <> %s
                GROUP BY m.room_id
                """,
                (user_id, room_ids, user_id),
            )
            unread_by_room = {
                row["room_id"]: row["unread_count"] for row in cur.fetchall()
            }

        for room in rooms:
            room["last_message"] = last_by_room.get(room["id"])
            room["unread_count"] = unread_by_room.get(room["id"], 0)
        return rooms

    def list_rooms(self, user_id: int | None = None) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, description, is_dm, created_at
                    FROM rooms
                    WHERE is_dm = FALSE
                    ORDER BY id ASC
                    """
                )
                rooms = list(cur.fetchall())
                return self._attach_room_activity(cur, rooms, user_id)

    def get_room(self, room_id: int) -> dict[str, Any] | None:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, description, is_dm, created_at
                    FROM rooms
                    WHERE id = %s
                    """,
                    (room_id,),
                )
                return cur.fetchone()

    def create_room(self, name: str, description: str = "") -> dict[str, Any]:
        pool = self._require_pool()
        try:
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO rooms (name, description, is_dm)
                        VALUES (%s, %s, FALSE)
                        RETURNING id, name, description, is_dm, created_at
                        """,
                        (name, description),
                    )
                    room = cur.fetchone()
                conn.commit()
                assert room is not None
                room["unread_count"] = 0
                room["last_message"] = None
                return room
        except UniqueViolation as exc:
            raise RoomAlreadyExistsError(f"Room '{name}' already exists") from exc

    def is_room_member(self, room_id: int, user_id: int) -> bool:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 1
                    FROM room_members
                    WHERE room_id = %s AND user_id = %s
                    """,
                    (room_id, user_id),
                )
                return cur.fetchone() is not None

    def get_room_member_ids(self, room_id: int) -> list[int]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT user_id
                    FROM room_members
                    WHERE room_id = %s
                    ORDER BY user_id ASC
                    """,
                    (room_id,),
                )
                return [row["user_id"] for row in cur.fetchall()]

    def get_or_create_dm(
        self, current_user_id: int, other_user_id: int
    ) -> dict[str, Any]:
        low_id, high_id = sorted((current_user_id, other_user_id))
        dm_key = f"{low_id}:{high_id}"
        dm_name = f"dm-{low_id}-{high_id}"
        pool = self._require_pool()

        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, is_dm, created_at
                    FROM rooms
                    WHERE dm_key = %s
                    """,
                    (dm_key,),
                )
                room = cur.fetchone()
                if room is None:
                    cur.execute(
                        """
                        INSERT INTO rooms (name, description, is_dm, dm_key)
                        VALUES (%s, '', TRUE, %s)
                        ON CONFLICT (dm_key) DO UPDATE SET dm_key = EXCLUDED.dm_key
                        RETURNING id, name, is_dm, created_at
                        """,
                        (dm_name, dm_key),
                    )
                    room = cur.fetchone()
                    assert room is not None

                cur.execute(
                    """
                    INSERT INTO room_members (room_id, user_id)
                    VALUES (%s, %s), (%s, %s)
                    ON CONFLICT (room_id, user_id) DO NOTHING
                    """,
                    (room["id"], current_user_id, room["id"], other_user_id),
                )
                cur.execute(
                    "SELECT id, username, bio, avatar_color FROM users WHERE id = %s",
                    (other_user_id,),
                )
                other_user = cur.fetchone()
            conn.commit()
            assert other_user is not None
            dm_room = {
                "id": room["id"],
                "name": room["name"],
                "is_dm": True,
                "other_user": other_user,
                "created_at": room["created_at"],
            }
            with pool.connection() as conn2:
                with conn2.cursor() as cur2:
                    self._attach_room_activity(cur2, [dm_room], current_user_id)
            return dm_room

    def list_dms(self, user_id: int) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        r.id,
                        r.name,
                        r.is_dm,
                        r.created_at,
                        u.id AS other_id,
                        u.username AS other_username,
                        u.bio AS other_bio,
                        u.avatar_color AS other_avatar_color
                    FROM rooms r
                    JOIN room_members rm_me
                        ON rm_me.room_id = r.id AND rm_me.user_id = %s
                    JOIN room_members rm_other
                        ON rm_other.room_id = r.id AND rm_other.user_id <> %s
                    JOIN users u
                        ON u.id = rm_other.user_id
                    WHERE r.is_dm = TRUE
                    ORDER BY r.created_at DESC, r.id DESC
                    """,
                    (user_id, user_id),
                )
                rows = cur.fetchall()
                dms = [
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "is_dm": row["is_dm"],
                        "created_at": row["created_at"],
                        "other_user": {
                            "id": row["other_id"],
                            "username": row["other_username"],
                            "bio": row["other_bio"],
                            "avatar_color": row["other_avatar_color"],
                        },
                    }
                    for row in rows
                ]
                self._attach_room_activity(cur, dms, user_id)
                dms.sort(
                    key=lambda d: (
                        d["last_message"]["created_at"]
                        if d["last_message"]
                        else d["created_at"]
                    ),
                    reverse=True,
                )
                return dms

    def mark_room_read(
        self,
        room_id: int,
        user_id: int,
        last_read_message_id: int | None = None,
    ) -> dict[str, Any]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                target_id = last_read_message_id
                if target_id is None:
                    cur.execute(
                        "SELECT COALESCE(MAX(id), 0) AS max_id FROM messages WHERE room_id = %s",
                        (room_id,),
                    )
                    row = cur.fetchone()
                    target_id = row["max_id"] if row else 0

                cur.execute(
                    """
                    INSERT INTO room_reads (room_id, user_id, last_read_message_id, read_at)
                    VALUES (%s, %s, %s, NOW())
                    ON CONFLICT (room_id, user_id) DO UPDATE
                    SET last_read_message_id = GREATEST(
                            room_reads.last_read_message_id,
                            EXCLUDED.last_read_message_id
                        ),
                        read_at = NOW()
                    RETURNING room_id, user_id, last_read_message_id, read_at
                    """,
                    (room_id, user_id, target_id),
                )
                receipt = cur.fetchone()
                cur.execute(
                    "SELECT username FROM users WHERE id = %s",
                    (user_id,),
                )
                user_row = cur.fetchone()
            conn.commit()
            assert receipt is not None
            receipt["username"] = user_row["username"] if user_row else ""
            return receipt

    def get_room_reads(self, room_id: int) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT rr.user_id, u.username, rr.last_read_message_id, rr.read_at
                    FROM room_reads rr
                    JOIN users u ON u.id = rr.user_id
                    WHERE rr.room_id = %s
                    ORDER BY rr.read_at DESC
                    """,
                    (room_id,),
                )
                return list(cur.fetchall())

    def _fetch_reactions_by_message(
        self, cur: Any, message_ids: list[int]
    ) -> dict[int, list[dict[str, Any]]]:
        if not message_ids:
            return {}
        cur.execute(
            """
            SELECT mr.message_id, mr.emoji, u.username
            FROM message_reactions mr
            JOIN users u ON u.id = mr.user_id
            WHERE mr.message_id = ANY(%s)
            ORDER BY mr.created_at ASC, mr.id ASC
            """,
            (message_ids,),
        )
        grouped: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        for row in cur.fetchall():
            grouped[row["message_id"]][row["emoji"]].append(row["username"])

        result: dict[int, list[dict[str, Any]]] = {}
        for msg_id, emoji_map in grouped.items():
            result[msg_id] = [
                {"emoji": emoji, "count": len(users), "users": users}
                for emoji, users in emoji_map.items()
            ]
        return result

    def _hydrate_messages(
        self, cur: Any, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        if not rows:
            return []
        reactions_map = self._fetch_reactions_by_message(cur, [m["id"] for m in rows])
        hydrated: list[dict[str, Any]] = []
        for row in rows:
            reply_to = None
            if row.get("reply_to_id") and row.get("reply_sender") is not None:
                reply_to = {
                    "id": row["reply_to_id"],
                    "sender": row["reply_sender"],
                    "content": row["reply_content"] or "",
                    "attachment_name": row["reply_attachment_name"],
                }
            hydrated.append(
                {
                    "id": row["id"],
                    "room_id": row["room_id"],
                    "user_id": row["user_id"],
                    "sender": row["sender"],
                    "content": row["content"],
                    "reply_to_id": row["reply_to_id"],
                    "reply_to": reply_to,
                    "attachment_url": row["attachment_url"],
                    "attachment_name": row["attachment_name"],
                    "attachment_type": row["attachment_type"],
                    "edited_at": row["edited_at"],
                    "created_at": row["created_at"],
                    "reactions": reactions_map.get(row["id"], []),
                }
            )
        return hydrated

    def list_messages(
        self,
        room_id: int,
        limit: int = 50,
        before_id: int | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        conditions = ["m.room_id = %s"]
        params: list[Any] = [room_id]

        if before_id is not None:
            conditions.append("m.id < %s")
            params.append(before_id)

        cleaned_query = query.strip() if query else ""
        if cleaned_query:
            pattern = f"%{cleaned_query}%"
            conditions.append(
                "(m.content ILIKE %s OR m.sender ILIKE %s OR COALESCE(m.attachment_name, '') ILIKE %s)"
            )
            params.extend([pattern, pattern, pattern])

        where_clause = " AND ".join(conditions)
        params.append(limit)

        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT *
                    FROM (
                        SELECT
                            m.id,
                            m.room_id,
                            m.user_id,
                            m.sender,
                            m.content,
                            m.reply_to_id,
                            m.attachment_url,
                            m.attachment_name,
                            m.attachment_type,
                            m.edited_at,
                            m.created_at,
                            p.sender AS reply_sender,
                            p.content AS reply_content,
                            p.attachment_name AS reply_attachment_name
                        FROM messages m
                        LEFT JOIN messages p ON p.id = m.reply_to_id
                        WHERE {where_clause}
                        ORDER BY m.created_at DESC, m.id DESC
                        LIMIT %s
                    ) AS recent
                    ORDER BY created_at ASC, id ASC
                    """,
                    tuple(params),
                )
                return self._hydrate_messages(cur, list(cur.fetchall()))

    def get_message(self, message_id: int) -> dict[str, Any] | None:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        m.id,
                        m.room_id,
                        m.user_id,
                        m.sender,
                        m.content,
                        m.reply_to_id,
                        m.attachment_url,
                        m.attachment_name,
                        m.attachment_type,
                        m.edited_at,
                        m.created_at,
                        p.sender AS reply_sender,
                        p.content AS reply_content,
                        p.attachment_name AS reply_attachment_name
                    FROM messages m
                    LEFT JOIN messages p ON p.id = m.reply_to_id
                    WHERE m.id = %s
                    """,
                    (message_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                return self._hydrate_messages(cur, [row])[0]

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
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO messages (
                        room_id,
                        user_id,
                        sender,
                        content,
                        reply_to_id,
                        attachment_url,
                        attachment_name,
                        attachment_type
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        room_id,
                        user_id,
                        sender,
                        content,
                        reply_to_id,
                        attachment_url,
                        attachment_name,
                        attachment_type,
                    ),
                )
                inserted = cur.fetchone()
                assert inserted is not None
                cur.execute(
                    """
                    SELECT
                        m.id,
                        m.room_id,
                        m.user_id,
                        m.sender,
                        m.content,
                        m.reply_to_id,
                        m.attachment_url,
                        m.attachment_name,
                        m.attachment_type,
                        m.edited_at,
                        m.created_at,
                        p.sender AS reply_sender,
                        p.content AS reply_content,
                        p.attachment_name AS reply_attachment_name
                    FROM messages m
                    LEFT JOIN messages p ON p.id = m.reply_to_id
                    WHERE m.id = %s
                    """,
                    (inserted["id"],),
                )
                row = cur.fetchone()
                assert row is not None
                hydrated = self._hydrate_messages(cur, [row])[0]
            conn.commit()
            return hydrated

    def update_message(self, message_id: int, content: str) -> dict[str, Any] | None:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE messages
                    SET content = %s, edited_at = NOW()
                    WHERE id = %s
                    RETURNING id
                    """,
                    (content, message_id),
                )
                updated = cur.fetchone()
                if updated is None:
                    conn.rollback()
                    return None
                cur.execute(
                    """
                    SELECT
                        m.id,
                        m.room_id,
                        m.user_id,
                        m.sender,
                        m.content,
                        m.reply_to_id,
                        m.attachment_url,
                        m.attachment_name,
                        m.attachment_type,
                        m.edited_at,
                        m.created_at,
                        p.sender AS reply_sender,
                        p.content AS reply_content,
                        p.attachment_name AS reply_attachment_name
                    FROM messages m
                    LEFT JOIN messages p ON p.id = m.reply_to_id
                    WHERE m.id = %s
                    """,
                    (message_id,),
                )
                row = cur.fetchone()
                assert row is not None
                hydrated = self._hydrate_messages(cur, [row])[0]
            conn.commit()
            return hydrated

    def delete_message(self, message_id: int) -> bool:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM messages WHERE id = %s RETURNING id",
                    (message_id,),
                )
                deleted = cur.fetchone() is not None
            conn.commit()
            return deleted

    def toggle_reaction(
        self, message_id: int, user_id: int, emoji: str
    ) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM message_reactions
                    WHERE message_id = %s AND user_id = %s AND emoji = %s
                    RETURNING id
                    """,
                    (message_id, user_id, emoji),
                )
                removed = cur.fetchone() is not None
                if not removed:
                    cur.execute(
                        """
                        INSERT INTO message_reactions (message_id, user_id, emoji)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (message_id, user_id, emoji) DO NOTHING
                        """,
                        (message_id, user_id, emoji),
                    )
                reactions_map = self._fetch_reactions_by_message(cur, [message_id])
            conn.commit()
            return reactions_map.get(message_id, [])
