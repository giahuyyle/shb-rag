from datetime import date, datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class DocumentCategory(str, Enum):
    POLICY = "policy"
    PROCEDURE = "procedure"
    REGULATION = "regulation"
    CIRCULAR = "circular"
    CONTRACT_TEMPLATE = "contract_template"
    OTHER = "other"


class RegulatoryStatus(str, Enum):
    UNKNOWN = "unknown"
    DRAFT = "draft"
    EFFECTIVE = "effective"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"


class ErrorItem(BaseModel):
    code: str
    message: str
    details: list[dict[str, str]] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    error: ErrorItem


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "shb-rag-api"
    version: str = "0.2.0"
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


class DocumentCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    category: DocumentCategory = DocumentCategory.OTHER
    issuer: str | None = Field(default=None, max_length=255)
    version: str | None = Field(default=None, max_length=64)
    effective_date: date | None = None
    regulatory_status: RegulatoryStatus = RegulatoryStatus.UNKNOWN
    tags: list[str] = Field(default_factory=list, max_length=30)
    notes: str | None = Field(default=None, max_length=2_000)

    @field_validator("title", "issuer", "version", "notes")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tags: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for tag in tags:
            cleaned = tag.strip()
            key = cleaned.casefold()
            if cleaned and key not in seen:
                normalized.append(cleaned[:64])
                seen.add(key)
        return normalized


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    category: DocumentCategory | None = None
    issuer: str | None = Field(default=None, max_length=255)
    version: str | None = Field(default=None, max_length=64)
    effective_date: date | None = None
    regulatory_status: RegulatoryStatus | None = None
    tags: list[str] | None = Field(default=None, max_length=30)
    notes: str | None = Field(default=None, max_length=2_000)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Title must not be null.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title must not be blank.")
        return cleaned

    @field_validator("category", "regulatory_status")
    @classmethod
    def required_enums_must_not_be_null(cls, value):
        if value is None:
            raise ValueError("This field must not be null.")
        return value

    @field_validator("issuer", "version", "notes")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tags: list[str] | None) -> list[str] | None:
        if tags is None:
            return None
        return DocumentCreate.normalize_tags(tags)


class DocumentMetadata(BaseModel):
    id: str
    title: str
    filename: str
    media_type: str
    size_bytes: int = Field(ge=0)
    sha256: str | None = None
    uploaded_at: datetime
    updated_at: datetime
    source: Literal["seeded_fixture", "user_upload"]
    status: Literal["available_mock", "not_indexed"]
    category: DocumentCategory = DocumentCategory.OTHER
    issuer: str | None = None
    version: str | None = None
    effective_date: date | None = None
    regulatory_status: RegulatoryStatus = RegulatoryStatus.UNKNOWN
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None
    fictional: bool
    has_file: bool


class DocumentListResponse(BaseModel):
    documents: list[DocumentMetadata]
    total: int = Field(ge=0)
    mock: Literal[True] = True
