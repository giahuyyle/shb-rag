from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ErrorItem(BaseModel):
    code: str
    message: str
    details: list[dict[str, str]] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    error: ErrorItem


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "shb-rag-api"
    version: str = "0.1.0"
    mock: Literal[True] = True


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4_000)
    conversation_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question must not be blank.")
        return cleaned


class Citation(BaseModel):
    document_id: str
    title: str
    version: str
    effective_date: date
    clause: str
    page: int | None = Field(default=None, ge=1)
    excerpt: str


class RegulatoryWarning(BaseModel):
    code: str
    title: str
    message: str
    severity: Literal["info", "warning", "critical"]


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    warnings: list[RegulatoryWarning] = Field(default_factory=list)
    conversation_id: UUID
    mock: Literal[True] = True


class DocumentMetadata(BaseModel):
    id: str
    title: str
    filename: str
    media_type: str
    size_bytes: int = Field(ge=0)
    uploaded_at: datetime
    source: Literal["seeded_fixture", "user_upload"]
    status: Literal["available_mock", "not_indexed"]
    version: str | None = None
    effective_date: date | None = None
    fictional: Literal[True] = True


class DocumentListResponse(BaseModel):
    documents: list[DocumentMetadata]
    total: int = Field(ge=0)
    mock: Literal[True] = True

