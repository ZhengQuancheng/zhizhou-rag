from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

ConversationRole = Literal["user", "assistant"]


class DocumentItem(BaseModel):
    id: str
    name: str
    kind: str
    status: str
    size: int | None = None
    created_at: int | None = None
    source_url: str | None = None
    error: str | None = None


class DocumentList(BaseModel):
    items: list[DocumentItem]
    total: int


class UrlIngestRequest(BaseModel):
    url: HttpUrl
    name: str | None = Field(default=None, max_length=160)


class KnowledgeBase(BaseModel):
    id: str
    name: str
    description: str = ""
    created_at: datetime
    updated_at: datetime
    document_count: int = 0
    conversation_count: int = 0


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=400)

    @field_validator("name", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=400)

    @field_validator("name", "description")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class ConversationMessage(BaseModel):
    id: str
    role: ConversationRole
    content: str


class Conversation(BaseModel):
    id: str
    knowledge_base_id: str
    title: str
    messages: list[ConversationMessage] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ConversationSummary(BaseModel):
    id: str
    knowledge_base_id: str
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class ConversationCreate(BaseModel):
    title: str = Field(default="新对话", min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return value.strip() or "新对话"


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    messages: list[ConversationMessage] | None = None

    @field_validator("title")
    @classmethod
    def strip_optional_title(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=6, ge=1, le=20)


class SearchHit(BaseModel):
    name: str
    excerpt: str
    score: float | None = None
    source_url: str | None = None
    chunk: int | None = None


class PublicConfig(BaseModel):
    app_name: str
    model: str
    embedding_model: str
    reranker_model: str
    max_upload_mb: int
    supported_extensions: list[str]
    credentials: dict[str, bool]


class HealthResponse(BaseModel):
    status: str
    services: dict[str, str]


class RuntimeSettingsView(BaseModel):
    main_model_base_url: str
    main_model_id: str
    embedding_base_url: str
    embedding_model_id: str
    embedding_dimensions: int
    embedding_send_dimensions: bool
    reranker_base_url: str
    reranker_model_id: str
    retrieval_candidates: int
    reranker_top_n: int
    chunk_size: int
    credentials: dict[str, bool]
    document_count: int
    embedding_locked: bool


class RuntimeSettingsUpdate(BaseModel):
    main_model_base_url: str = Field(min_length=8, max_length=500)
    main_model_id: str = Field(min_length=1, max_length=200)
    main_model_api_key: str | None = Field(default=None, max_length=1000, repr=False)

    embedding_base_url: str = Field(min_length=8, max_length=500)
    embedding_api_key: str | None = Field(default=None, max_length=1000, repr=False)
    embedding_model_id: str = Field(min_length=1, max_length=200)
    embedding_dimensions: int = Field(ge=1, le=8192)
    embedding_send_dimensions: bool = False

    reranker_base_url: str = Field(min_length=8, max_length=500)
    reranker_api_key: str | None = Field(default=None, max_length=1000, repr=False)
    reranker_model_id: str = Field(min_length=1, max_length=200)

    retrieval_candidates: int = Field(ge=1, le=100)
    reranker_top_n: int = Field(ge=1, le=50)
    chunk_size: int = Field(ge=200, le=20_000)

    @field_validator("main_model_base_url", "embedding_base_url", "reranker_base_url")
    @classmethod
    def validate_provider_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        if not normalized.startswith(("http://", "https://")):
            raise ValueError("服务地址必须以 http:// 或 https:// 开头")
        return normalized

    @field_validator("main_model_id", "embedding_model_id", "reranker_model_id")
    @classmethod
    def strip_model_id(cls, value: str) -> str:
        return value.strip()

    @field_validator("main_model_api_key", "embedding_api_key", "reranker_api_key", mode="before")
    @classmethod
    def normalize_optional_key(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @model_validator(mode="after")
    def validate_retrieval_window(self) -> RuntimeSettingsUpdate:
        if self.reranker_top_n > self.retrieval_candidates:
            raise ValueError("重排保留数量不能大于初始召回数量")
        return self


class ConnectionTestResult(BaseModel):
    component: Literal["main_model", "embedding", "reranker"]
    ok: bool
    message: str
    latency_ms: int
