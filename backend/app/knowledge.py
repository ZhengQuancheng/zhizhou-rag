from __future__ import annotations

import shutil
import threading
from contextlib import suppress
from pathlib import Path
from typing import Any

from agno.db.sqlite import SqliteDb
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lancedb import LanceDb

from app.config import Settings, get_settings
from app.embedder import CompatibleEmbedder
from app.reranker import CompatibleReranker


class KnowledgeBaseManager:
    """Give every knowledge base a physically isolated LanceDB table and content index."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._cache: dict[str, Knowledge] = {}
        self._lock = threading.RLock()

    def _root(self, knowledge_base_id: str) -> Path:
        return self.settings.knowledge_bases_dir / knowledge_base_id

    def configure(self, settings: Settings) -> None:
        """Apply new provider settings without touching compatible on-disk indexes."""
        with self._lock:
            self.settings = settings
            self._cache.clear()

    def _build_embedder(self) -> CompatibleEmbedder:
        return CompatibleEmbedder(
            id=self.settings.embedding_model_id,
            dimensions=self.settings.embedding_dimensions,
            api_key=self.settings.embedding_api_key,
            base_url=self.settings.embedding_base_url,
            enable_batch=True,
            batch_size=32,
            send_dimensions=self.settings.embedding_send_dimensions,
        )

    def _build_reranker(self) -> CompatibleReranker:
        return CompatibleReranker(
            model=self.settings.reranker_model_id,
            api_key=self.settings.reranker_api_key,
            base_url=self.settings.reranker_base_url,
            top_n=self.settings.reranker_top_n,
        )

    def get(self, knowledge_base_id: str) -> Knowledge:
        with self._lock:
            cached = self._cache.get(knowledge_base_id)
            if cached is not None:
                return cached
            root = self._root(knowledge_base_id)
            root.mkdir(parents=True, exist_ok=True)
            knowledge = Knowledge(
                name=f"knowledge-base-{knowledge_base_id}",
                description="用户上传文件和网页组成的私有知识库",
                vector_db=LanceDb(
                    uri=str(root / "lancedb"),
                    table_name="documents",
                    embedder=self._build_embedder(),
                    reranker=self._build_reranker(),
                ),
                contents_db=SqliteDb(
                    db_file=str(root / "contents.db"),
                    knowledge_table="contents",
                ),
                max_results=self.settings.retrieval_candidates,
            )
            self._cache[knowledge_base_id] = knowledge
            return knowledge

    async def document_count(self, knowledge_base_id: str) -> int:
        if not (self._root(knowledge_base_id) / "contents.db").is_file():
            return 0
        _, total = await self.get(knowledge_base_id).aget_content(limit=1, page=1)
        return total

    def search(self, knowledge_base_id: str, query: str, limit: int) -> list[dict[str, Any]]:
        documents = self.get(knowledge_base_id).search(query=query, max_results=limit)
        results: list[dict[str, Any]] = []
        for document in documents:
            metadata = document.meta_data or {}
            results.append(
                {
                    "name": document.name or str(metadata.get("source_name") or "未命名来源"),
                    "excerpt": (document.content or "")[:1800],
                    "score": document.reranking_score,
                    "source_url": metadata.get("source_url"),
                    "chunk": metadata.get("chunk"),
                }
            )
        return results

    @staticmethod
    def _vector_count(knowledge: Knowledge) -> int | None:
        table = getattr(knowledge.vector_db, "table", None)
        if table is None:
            return None
        with suppress(Exception):
            return int(table.count_rows())
        return None

    async def remove_content(
        self, knowledge_base_id: str, content_id: str, metadata: dict[str, Any]
    ) -> int:
        """Delete one content record together with every vector chunk it produced."""
        knowledge = self.get(knowledge_base_id)
        before = self._vector_count(knowledge)
        await knowledge.aremove_content_by_id(content_id)
        after = self._vector_count(knowledge)
        removed = before - after if before is not None and after is not None else 0
        if removed:
            return removed

        # LanceDB only matches rows whose payload carries this content_id; fall back to the
        # source metadata so a partially written batch cannot leave orphan vectors behind.
        selector = {
            key: metadata[key] for key in ("stored_name", "source_url") if metadata.get(key)
        }
        if selector and knowledge.vector_db is not None:
            with suppress(Exception):
                knowledge.remove_vectors_by_metadata(selector)
            final = self._vector_count(knowledge)
            if before is not None and final is not None:
                removed = before - final
        return removed

    def drop(self, knowledge_base_id: str) -> None:
        """Release cached handles so the whole knowledge base directory can be removed."""
        with self._lock:
            knowledge = self._cache.pop(knowledge_base_id, None)
            if knowledge is not None and knowledge.vector_db is not None:
                with suppress(Exception):
                    knowledge.vector_db.drop()
            root = self._root(knowledge_base_id)
            if root.is_dir():
                shutil.rmtree(root, ignore_errors=True)


knowledge_manager = KnowledgeBaseManager()
