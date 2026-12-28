from datetime import datetime
from pydantic import BaseModel, Field, field_validator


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


class RoomOut(BaseModel):
    id: int
    name: str
    description: str
    created_at: datetime


class MessageCreate(BaseModel):
    sender: str = Field(..., min_length=1, max_length=64)
    content: str = Field(..., min_length=1, max_length=2000)

    @field_validator("sender", "content")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class MessageOut(BaseModel):
    id: int
    room_id: int
    sender: str
    content: str
    created_at: datetime
