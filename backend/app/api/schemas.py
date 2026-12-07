import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class RegisterIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=10, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("invalid email")
        return v


class LoginIn(BaseModel):
    email: str
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: Optional[uuid.UUID] = None
    stream: bool = False


class ChatOut(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    answer: str
    agents: list[dict]
    mode: str
    citations: list[dict]
    gaps: list[str]
    request_id: str


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    updated_at: datetime
    model_config = {"from_attributes": True}


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    agents_used: list
    citations: list
    created_at: datetime
    model_config = {"from_attributes": True}


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    category: Optional[str] = Field(default=None, max_length=60)
    ttl_days: Optional[int] = Field(default=None, ge=1, le=3650)


class MemoryOut(BaseModel):
    id: uuid.UUID
    content: str
    category: Optional[str]
    expires_at: Optional[datetime]
    model_config = {"from_attributes": True}


class FeedbackIn(BaseModel):
    message_id: Optional[uuid.UUID] = None
    rating: int = Field(ge=-1, le=1)
    comment: Optional[str] = Field(default=None, max_length=2000)


class SettingsIO(BaseModel):
    display_name: Optional[str] = None
    country: Optional[str] = None
    allow_cloud_llm: bool = False
    allow_memory: bool = False
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    embed_provider: Optional[str] = None
    embed_model: Optional[str] = None


class DocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    version: int
    status: str
    error: Optional[str]
    created_at: datetime
    model_config = {"from_attributes": True}
