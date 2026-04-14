from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


class ErrorResponse(BaseModel):
    code: str
    message: str
    detail: Any = None


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MeResponse(BaseModel):
    id: int
    email: EmailStr
    created_at: datetime


class APIKeyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class APIKeyCreateResponse(BaseModel):
    id: int
    name: str
    key: str
    created_at: datetime


class APIKeyItem(BaseModel):
    id: int
    name: str
    created_at: datetime
    revoked_at: datetime | None


class KnowledgeBaseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class KnowledgeBaseUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class KnowledgeBaseResponse(BaseModel):
    id: int
    name: str
    description: str | None
    created_at: datetime


class DocumentResponse(BaseModel):
    id: int
    filename: str
    status: str
    chunk_count: int
    created_at: datetime
    error_msg: str | None


class SessionCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SessionResponse(BaseModel):
    id: int
    kb_id: int
    title: str
    summary: str | None
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    id: int
    role: str
    content: str
    sources: list[dict[str, Any]] | None
    created_at: datetime


class ChatRequest(BaseModel):
    question: str = Field(min_length=1)


class ChatResponse(BaseModel):
    answer: str
    sources: list[dict[str, Any]]


class FeedbackRequest(BaseModel):
    rating: Literal[1, -1]


class STTResponse(BaseModel):
    text: str


class TTSRequest(BaseModel):
    text: str = Field(min_length=1)


class KBStatsResponse(BaseModel):
    kb_id: int
    total_messages: int
    feedback_count: int
    positive_feedback_rate: float
    avg_response_time_ms: float
