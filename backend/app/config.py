from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
RUNTIME_CONFIG_FIELDS = {
    "main_model_base_url",
    "main_model_id",
    "embedding_base_url",
    "embedding_model_id",
    "embedding_dimensions",
    "embedding_send_dimensions",
    "reranker_base_url",
    "reranker_model_id",
    "retrieval_candidates",
    "reranker_top_n",
    "chunk_size",
}
SECRET_CONFIG_FIELDS = {"main_model_api_key", "embedding_api_key", "reranker_api_key"}

LEGACY_RUNTIME_FIELD_MAP = {
    "deepseek_base_url": "main_model_base_url",
    "deepseek_model": "main_model_id",
    "embedding_model": "embedding_model_id",
    "reranker_model": "reranker_model_id",
    "deepseek_api_key": "main_model_api_key",
}


class Settings(BaseSettings):
    """Runtime configuration loaded from environment and local UI overrides."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "知舟 RAG"
    app_env: str = "development"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    frontend_origin: str = "http://localhost:3000"

    main_model_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("MAIN_MODEL_API_KEY", "DEEPSEEK_API_KEY"),
    )
    main_model_base_url: str = Field(
        default="https://api.deepseek.com",
        validation_alias=AliasChoices(
            "MAIN_MODEL_BASE_URL", "DEEPSEEK_BASE_URL", "DEEPSEEK_API_BASE", "DEEPSEEK_URL"
        ),
    )
    main_model_id: str = Field(
        default="deepseek-v4-flash",
        validation_alias=AliasChoices("MAIN_MODEL_ID", "DEEPSEEK_MODEL"),
    )

    embedding_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("EMBEDDING_API_KEY", "SILICONFLOW_API_KEY"),
    )
    embedding_base_url: str = Field(
        default="https://api.siliconflow.cn/v1/embeddings",
        validation_alias=AliasChoices(
            "EMBEDDING_BASE_URL", "SILICONFLOW_BASE_URL", "SILICONFLOW_API_BASE", "SILICONFLOW_URL"
        ),
    )
    embedding_model_id: str = Field(
        default="BAAI/bge-m3",
        validation_alias=AliasChoices("EMBEDDING_MODEL_ID", "EMBEDDING_MODEL"),
    )
    embedding_dimensions: int = 1024
    embedding_send_dimensions: bool = False

    reranker_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("RERANKER_API_KEY", "SILICONFLOW_API_KEY"),
    )
    reranker_base_url: str = Field(
        default="https://api.siliconflow.cn/v1/rerank",
        validation_alias=AliasChoices(
            "RERANKER_BASE_URL", "SILICONFLOW_BASE_URL", "SILICONFLOW_API_BASE", "SILICONFLOW_URL"
        ),
    )
    reranker_model_id: str = Field(
        default="BAAI/bge-reranker-v2-m3",
        validation_alias=AliasChoices("RERANKER_MODEL_ID", "RERANKER_MODEL"),
    )

    retrieval_candidates: int = 12
    reranker_top_n: int = 6
    chunk_size: int = 1800
    max_upload_mb: int = 15
    # Byte limits say little about indexing cost: a 14 MB plain-text file is small to download but
    # embeds into thousands of chunks and takes hours. Cap the chunk count so oversized sources
    # fail immediately with an explanation instead of appearing to hang.
    max_document_chunks: int = 1200

    data_dir: Path = ROOT_DIR / "data"

    @field_validator("main_model_base_url", "embedding_base_url", "reranker_base_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def knowledge_bases_dir(self) -> Path:
        return self.data_dir / "knowledge-bases"

    @property
    def sqlite_file(self) -> Path:
        return self.data_dir / "rag.db"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def prepare_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.knowledge_bases_dir.mkdir(parents=True, exist_ok=True)


def get_runtime_config_file() -> Path:
    configured = os.environ.get("RAG_RUNTIME_CONFIG_FILE")
    return Path(configured).expanduser() if configured else ROOT_DIR / "data" / "runtime-config.json"


def load_runtime_config() -> dict[str, Any]:
    path = get_runtime_config_file()
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    migrated = {
        key: value
        for key, value in payload.items()
        if key in RUNTIME_CONFIG_FIELDS or key in SECRET_CONFIG_FIELDS
    }
    for legacy_field, replacement in LEGACY_RUNTIME_FIELD_MAP.items():
        if replacement not in migrated and legacy_field in payload:
            migrated[replacement] = payload[legacy_field]

    legacy_endpoint = payload.get("reranker_endpoint")
    if isinstance(legacy_endpoint, str):
        migrated.setdefault("reranker_base_url", legacy_endpoint.rstrip("/"))

    siliconflow_base_url = payload.get("siliconflow_base_url")
    if isinstance(siliconflow_base_url, str):
        provider_base_url = siliconflow_base_url.rstrip("/")
        migrated.setdefault("embedding_base_url", f"{provider_base_url}/embeddings")
        migrated.setdefault("reranker_base_url", f"{provider_base_url}/rerank")
    siliconflow_api_key = payload.get("siliconflow_api_key")
    if isinstance(siliconflow_api_key, str):
        migrated.setdefault("embedding_api_key", siliconflow_api_key)
        migrated.setdefault("reranker_api_key", siliconflow_api_key)
    return migrated


def save_runtime_config(settings: Settings, secret_updates: dict[str, str | None]) -> None:
    path = get_runtime_config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = load_runtime_config()
    payload = {field: getattr(settings, field) for field in sorted(RUNTIME_CONFIG_FIELDS)}
    for field in SECRET_CONFIG_FIELDS:
        replacement = secret_updates.get(field)
        if replacement:
            payload[field] = replacement
        elif field in existing:
            payload[field] = existing[field]

    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)
    path.chmod(0o600)


@lru_cache
def get_settings() -> Settings:
    # Preserve the old full Reranker endpoint setting.
    legacy_endpoint = os.environ.get("RERANKER_ENDPOINT")
    if legacy_endpoint:
        os.environ.setdefault("RERANKER_BASE_URL", legacy_endpoint.rstrip("/"))

    # Upgrade the old shared provider base URL to independent full endpoints.
    legacy_provider_base_url = next(
        (
            value
            for name in ("SILICONFLOW_BASE_URL", "SILICONFLOW_API_BASE", "SILICONFLOW_URL")
            if (value := os.environ.get(name))
        ),
        None,
    )
    if legacy_provider_base_url:
        provider_base_url = legacy_provider_base_url.rstrip("/")
        os.environ.setdefault("EMBEDDING_BASE_URL", f"{provider_base_url}/embeddings")
        os.environ.setdefault("RERANKER_BASE_URL", f"{provider_base_url}/rerank")
    settings = Settings(**load_runtime_config())
    settings.prepare_directories()
    return settings
