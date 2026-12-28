from pathlib import Path
from typing import Any, Protocol

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "init.sql"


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
    def list_users(self) -> list[dict[str, Any]]: ...
    def list_rooms(self) -> list[dict[str, Any]]: ...
    def get_room(self, room_id: int) -> dict[str, Any] | None: ...
    def create_room(self, name: str, description: str = "") -> dict[str, Any]: ...
    def list_messages(self, room_id: int, limit: int = 50) -> list[dict[str, Any]]: ...
    def create_message(
        self,
        room_id: int,
        sender: str,
        content: str,
        user_id: int | None = None,
    ) -> dict[str, Any]: ...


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
        try:
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO users (username, password_hash)
                        VALUES (%s, %s)
                        RETURNING id, username, created_at
                        """,
                        (username, password_hash),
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
                    SELECT id, username, password_hash, created_at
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
                    SELECT id, username, created_at
                    FROM users
                    WHERE id = %s
                    """,
                    (user_id,),
                )
                return cur.fetchone()

    def list_users(self) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, username, created_at
                    FROM users
                    ORDER BY username ASC
                    """
                )
                return list(cur.fetchall())

    def list_rooms(self) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, description, created_at
                    FROM rooms
                    ORDER BY id ASC
                    """
                )
                return list(cur.fetchall())

    def get_room(self, room_id: int) -> dict[str, Any] | None:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, description, created_at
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
                        INSERT INTO rooms (name, description)
                        VALUES (%s, %s)
                        RETURNING id, name, description, created_at
                        """,
                        (name, description),
                    )
                    room = cur.fetchone()
                conn.commit()
                assert room is not None
                return room
        except UniqueViolation as exc:
            raise RoomAlreadyExistsError(f"Room '{name}' already exists") from exc

    def list_messages(self, room_id: int, limit: int = 50) -> list[dict[str, Any]]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, room_id, user_id, sender, content, created_at
                    FROM (
                        SELECT id, room_id, user_id, sender, content, created_at
                        FROM messages
                        WHERE room_id = %s
                        ORDER BY created_at DESC, id DESC
                        LIMIT %s
                    ) AS recent
                    ORDER BY created_at ASC, id ASC
                    """,
                    (room_id, limit),
                )
                return list(cur.fetchall())

    def create_message(
        self,
        room_id: int,
        sender: str,
        content: str,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        pool = self._require_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO messages (room_id, user_id, sender, content)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id, room_id, user_id, sender, content, created_at
                    """,
                    (room_id, user_id, sender, content),
                )
                message = cur.fetchone()
            conn.commit()
            assert message is not None
            return message
