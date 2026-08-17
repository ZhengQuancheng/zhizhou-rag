import json

import pytest
from pydantic import ValidationError

from app.config import Settings, load_runtime_config, save_runtime_config
from app.schemas import RuntimeSettingsUpdate


def test_settings_strip_provider_url_slashes(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        main_model_base_url="https://chat.example.com/v1/",
        embedding_base_url="https://embedding.example.com/v1/embeddings/",
        reranker_base_url="https://reranker.example.com/v1/rerank/",
    )
    assert settings.main_model_base_url == "https://chat.example.com/v1"
    assert settings.embedding_base_url == "https://embedding.example.com/v1/embeddings"
    assert settings.reranker_base_url == "https://reranker.example.com/v1/rerank"
    assert settings.max_upload_bytes == settings.max_upload_mb * 1024 * 1024


def test_runtime_config_persists_overrides_without_copying_environment_secrets(
    tmp_path, monkeypatch
):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("RAG_RUNTIME_CONFIG_FILE", str(config_file))
    settings = Settings(
        data_dir=tmp_path,
        main_model_id="chat-test",
        main_model_api_key="environment-chat-key",
        embedding_api_key="environment-embedding-key",
        reranker_api_key="environment-reranker-key",
    )

    save_runtime_config(
        settings,
        {
            "main_model_api_key": None,
            "embedding_api_key": None,
            "reranker_api_key": None,
        },
    )

    payload = json.loads(config_file.read_text(encoding="utf-8"))
    assert payload["main_model_id"] == "chat-test"
    assert "main_model_api_key" not in payload
    assert "embedding_api_key" not in payload
    assert "reranker_api_key" not in payload
    assert config_file.stat().st_mode & 0o777 == 0o600


def test_runtime_config_keeps_an_explicit_secret_replacement(tmp_path, monkeypatch):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("RAG_RUNTIME_CONFIG_FILE", str(config_file))
    settings = Settings(data_dir=tmp_path)

    save_runtime_config(
        settings,
        {
            "main_model_api_key": "replacement",
            "embedding_api_key": None,
            "reranker_api_key": None,
        },
    )
    save_runtime_config(
        settings,
        {
            "main_model_api_key": None,
            "embedding_api_key": None,
            "reranker_api_key": None,
        },
    )

    assert load_runtime_config()["main_model_api_key"] == "replacement"


def test_legacy_provider_config_is_migrated_to_independent_models(tmp_path, monkeypatch):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("RAG_RUNTIME_CONFIG_FILE", str(config_file))
    config_file.write_text(
        json.dumps(
            {
                "deepseek_base_url": "https://legacy-chat.example.com/v1",
                "deepseek_model": "legacy-chat",
                "siliconflow_base_url": "https://legacy-ai.example.com/v1",
                "siliconflow_api_key": "legacy-shared-key",
                "embedding_model": "legacy-embedding",
                "reranker_model": "legacy-reranker",
            }
        ),
        encoding="utf-8",
    )

    migrated = load_runtime_config()

    assert migrated["main_model_id"] == "legacy-chat"
    assert migrated["embedding_model_id"] == "legacy-embedding"
    assert migrated["embedding_base_url"] == "https://legacy-ai.example.com/v1/embeddings"
    assert migrated["reranker_base_url"] == "https://legacy-ai.example.com/v1/rerank"
    assert migrated["embedding_api_key"] == "legacy-shared-key"
    assert migrated["reranker_api_key"] == "legacy-shared-key"


def test_legacy_full_reranker_endpoint_is_preserved_during_migration(tmp_path, monkeypatch):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("RAG_RUNTIME_CONFIG_FILE", str(config_file))
    config_file.write_text(
        json.dumps({"reranker_endpoint": "https://reranker.example.com/v2/rerank"}),
        encoding="utf-8",
    )

    migrated = load_runtime_config()

    assert migrated["reranker_base_url"] == "https://reranker.example.com/v2/rerank"


def test_runtime_settings_reject_top_n_larger_than_candidate_count():
    with pytest.raises(ValidationError, match="重排保留数量不能大于初始召回数量"):
        RuntimeSettingsUpdate(
            main_model_base_url="https://chat.example.com/v1",
            main_model_id="chat-model",
            embedding_base_url="https://embedding.example.com/v1/embeddings",
            embedding_model_id="embedding-model",
            embedding_dimensions=1024,
            reranker_base_url="https://reranker.example.com/v1/rerank",
            reranker_model_id="reranker-model",
            retrieval_candidates=3,
            reranker_top_n=4,
            chunk_size=1800,
        )
