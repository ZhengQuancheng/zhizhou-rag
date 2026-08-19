from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass
from typing import Any

import pytest
from agno.knowledge.embedder.base import Embedder
from agno.knowledge.reader.text_reader import TextReader

from app.config import Settings
from app.knowledge import KnowledgeBaseManager

DIMENSIONS = 8


@dataclass
class StubEmbedder(Embedder):
    """Deterministic offline embedder so vector plumbing can be tested without a provider."""

    id: str = "stub-embedder"
    dimensions: int | None = DIMENSIONS

    @staticmethod
    def _vector(text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [digest[index] / 255 for index in range(DIMENSIONS)]

    def get_embedding(self, text: str) -> list[float]:
        return self._vector(text)

    def get_embedding_and_usage(self, text: str) -> tuple[list[float], dict[str, Any] | None]:
        return self._vector(text), None

    async def async_get_embedding(self, text: str) -> list[float]:
        return self._vector(text)

    async def async_get_embedding_and_usage(
        self, text: str
    ) -> tuple[list[float], dict[str, Any] | None]:
        return self._vector(text), None

    def get_embeddings_batch_and_usage(
        self, texts: list[str]
    ) -> tuple[list[list[float]], list[dict[str, Any] | None]]:
        return [self._vector(text) for text in texts], [None] * len(texts)

    async def async_get_embeddings_batch_and_usage(
        self, texts: list[str]
    ) -> tuple[list[list[float]], list[dict[str, Any] | None]]:
        return [self._vector(text) for text in texts], [None] * len(texts)


@pytest.fixture
def manager(tmp_path, monkeypatch) -> KnowledgeBaseManager:
    settings = Settings(data_dir=tmp_path, embedding_dimensions=DIMENSIONS)
    settings.prepare_directories()
    instance = KnowledgeBaseManager(settings)
    monkeypatch.setattr(instance, "_build_embedder", StubEmbedder)
    monkeypatch.setattr(instance, "_build_reranker", lambda: None)
    return instance


async def _insert(manager: KnowledgeBaseManager, knowledge_base_id: str, name: str, stored_name: str):
    await manager.insert(
        knowledge_base_id,
        name=name,
        text_content=f"{name} 的正文内容，用于检索测试。" * 40,
        metadata={"source_name": name, "source_kind": "file", "stored_name": stored_name},
        reader=TextReader(chunk_size=200),
        upsert=True,
    )
    contents, _ = await manager.get(knowledge_base_id).aget_content(limit=50, page=1)
    return next(item for item in contents if (item.metadata or {}).get("stored_name") == stored_name)


async def test_removing_a_document_also_removes_its_vectors(manager):
    knowledge_base_id = "11111111-1111-4111-8111-111111111111"
    content = await _insert(manager, knowledge_base_id, "报告.md", "stored-report.md")

    knowledge = manager.get(knowledge_base_id)
    assert manager._vector_count(knowledge) > 0

    removed = await manager.remove_content(knowledge_base_id, content.id, content.metadata or {})

    assert removed > 0
    assert manager._vector_count(knowledge) == 0
    assert await manager.document_count(knowledge_base_id) == 0
    assert manager.search(knowledge_base_id, "正文内容", limit=5) == []


async def test_removing_a_many_chunk_document_stays_fast(manager):
    """A source with many chunks must be deleted in a few rewrites, not one per chunk."""
    knowledge_base_id = "55555555-5555-4555-8555-555555555555"
    await manager.get(knowledge_base_id).ainsert(
        name="长文.md",
        text_content="\n\n".join(f"第 {index} 段的正文内容。" * 12 for index in range(90)),
        metadata={"source_name": "长文.md", "source_kind": "file", "stored_name": "stored-long.md"},
        reader=TextReader(chunk_size=200),
        upsert=True,
    )
    knowledge = manager.get(knowledge_base_id)
    contents, _ = await knowledge.aget_content(limit=5, page=1)
    content = contents[0]
    chunks = manager._vector_count(knowledge)
    assert chunks > 50, f"预期产生大量分块，实际 {chunks}"

    deletes = 0
    original = knowledge.vector_db.table.delete

    def counting_delete(where: str):
        nonlocal deletes
        deletes += 1
        return original(where)

    knowledge.vector_db.table.delete = counting_delete
    removed = await manager.remove_content(knowledge_base_id, content.id, content.metadata or {})
    knowledge.vector_db.table.delete = original

    assert removed == chunks
    assert manager._vector_count(knowledge) == 0
    assert deletes <= 1 + chunks // 512, f"{chunks} 个分块用了 {deletes} 次删除，应当批量处理"


async def test_removing_one_document_keeps_the_other_vectors(manager):
    knowledge_base_id = "22222222-2222-4222-8222-222222222222"
    kept = await _insert(manager, knowledge_base_id, "保留.md", "stored-kept.md")
    removed_content = await _insert(manager, knowledge_base_id, "删除.md", "stored-removed.md")

    knowledge = manager.get(knowledge_base_id)
    before = manager._vector_count(knowledge)

    await manager.remove_content(knowledge_base_id, removed_content.id, removed_content.metadata or {})

    after = manager._vector_count(knowledge)
    assert 0 < after < before
    remaining, total = await knowledge.aget_content(limit=50, page=1)
    assert total == 1
    assert remaining[0].id == kept.id


async def test_indexing_does_not_block_the_event_loop(manager):
    """A slow embedder must not stall unrelated requests while a source is being indexed."""
    knowledge_base_id = "44444444-4444-4444-8444-444444444444"
    ticks = 0

    async def heartbeat() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    class SlowEmbedder(StubEmbedder):
        def get_embeddings_batch_and_usage(self, texts):
            time.sleep(0.3)
            return super().get_embeddings_batch_and_usage(texts)

        def get_embedding_and_usage(self, text):
            time.sleep(0.3)
            return super().get_embedding_and_usage(text)

    manager._build_embedder = SlowEmbedder
    pulse = asyncio.create_task(heartbeat())
    try:
        await _insert(manager, knowledge_base_id, "慢速.md", "stored-slow.md")
    finally:
        pulse.cancel()

    assert ticks > 5, f"事件循环在建索引期间被阻塞（仅推进 {ticks} 次）"


async def test_dropping_a_knowledge_base_removes_its_whole_directory(manager):
    knowledge_base_id = "33333333-3333-4333-8333-333333333333"
    await _insert(manager, knowledge_base_id, "资料.md", "stored-doc.md")
    root = manager.settings.knowledge_bases_dir / knowledge_base_id
    assert root.is_dir()

    manager.drop(knowledge_base_id)

    assert not root.exists()
