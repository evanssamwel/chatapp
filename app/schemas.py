import re
from datetime import datetime
from pydantic import BaseModel, Field, field_validator

USERNAME_PATTERN = re.compile(r"^[a-z0-9_-]{2,32}$")


class AuthCredentials(BaseModel):
    username: str = Field(..., min_length=2, max_length=32)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not USERNAME_PATTERN.match(cleaned):
            raise ValueError(
                "Username must be 2-32 chars using letters, numbers, '_' or '-'"
            )
        return cleaned


class UserOut(BaseModel):
    id: int
    username: str
    created_at: datetime


class AuthTokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RoomCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str = Field(default="", max_length=255)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.strip().lower().replace(" ", "-")
        if not cleaned:
            raise ValueError("Room name cannot be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        return value.strip()


class LastMessagePreview(BaseModel):
    id: int
    sender: str
    content: str
    created_at: datetime


class RoomOut(BaseModel):
    id: int
    name: str
    description: str
    is_dm: bool = False
    unread_count: int = 0
    last_message: LastMessagePreview | None = None
    created_at: datetime


class DMCreate(BaseModel):
    username: str = Field(..., min_length=2, max_length=32)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()


class DMUserSummary(BaseModel):
    id: int
    username: str


class DMRoomOut(BaseModel):
    id: int
    name: str
    is_dm: bool = True
    other_user: DMUserSummary
    unread_count: int = 0
    last_message: LastMessagePreview | None = None
    created_at: datetime


class RoomReadRequest(BaseModel):
    last_read_message_id: int | None = Field(default=None, ge=0)


class ReadReceiptOut(BaseModel):
    user_id: int
    username: str
    last_read_message_id: int
    read_at: datetime


class ReactionSummary(BaseModel):
    emoji: str
    count: int
    users: list[str]


class ReactionToggle(BaseModel):
    emoji: str = Field(..., min_length=1, max_length=16)

    @field_validator("emoji")
    @classmethod
    def strip_emoji(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Emoji cannot be blank")
        return cleaned


class ReactionResponse(BaseModel):
    message_id: int
    reactions: list[ReactionSummary]


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be blank")
        return cleaned


class MessageUpdate(MessageCreate):
    pass


class MessageOut(BaseModel):
    id: int
    room_id: int
    user_id: int | None = None
    sender: str
    content: str
    edited_at: datetime | None = None
    created_at: datetime
    reactions: list[ReactionSummary] = Field(default_factory=list)
