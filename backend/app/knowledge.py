from __future__ import annotations

import asyncio
import json
import shutil
import threading
from contextlib import suppress
from functools import partial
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
        self._write_locks: dict[str, asyncio.Lock] = {}

    def _write_lock(self, knowledge_base_id: str) -> asyncio.Lock:
        with self._lock:
            return self._write_locks.setdefault(knowledge_base_id, asyncio.Lock())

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

    async def insert(self, knowledge_base_id: str, **kwargs: Any) -> None:
        """Index content in a worker thread so the API stays responsive while it runs.

        Agno's async insert embeds concurrently but still writes to LanceDB synchronously, which
        stalls every other request for the whole run — long enough on a large source to make the
        server look hung. Serialising per knowledge base keeps concurrent uploads off one table.
        """
        knowledge = self.get(knowledge_base_id)
        async with self._write_lock(knowledge_base_id):
            await asyncio.to_thread(partial(knowledge.insert, **kwargs))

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
        # LanceDB scans and rewrites the table here, so keep it off the event loop too.
        async with self._write_lock(knowledge_base_id):
            return await asyncio.to_thread(self._remove_content, knowledge, content_id, metadata)

    @staticmethod
    def _matches(payload: dict[str, Any], content_id: str, metadata: dict[str, Any]) -> bool:
        if payload.get("content_id") == content_id:
            return True
        # Chunks written before a content_id was recorded can only be matched by their source, so
        # fall back to it rather than leaving orphan vectors that would still surface in search.
        chunk_metadata = payload.get("meta_data") or {}
        return any(
            metadata.get(key) and chunk_metadata.get(key) == metadata[key]
            for key in ("stored_name", "source_url")
        )

    def _remove_content(
        self, knowledge: Knowledge, content_id: str, metadata: dict[str, Any]
    ) -> int:
        """Drop a source's vectors in one table rewrite, then its content-index row.

        Agno's own removal issues a separate LanceDB delete per matching row, so a source with
        thousands of chunks becomes thousands of full-table rewrites and appears to hang. One
        batched `id IN (...)` predicate per pass keeps deletion proportional to the table instead.
        """
        # Vectors go first and errors are not swallowed: dropping the content row while its
        # chunks survive would leave them retrievable with no way left to address them.
        removed = self._delete_vectors(knowledge, content_id, metadata)
        contents_db = knowledge.contents_db
        if contents_db is not None:
            contents_db.delete_knowledge_content(content_id)
        return removed

    def _delete_vectors(
        self, knowledge: Knowledge, content_id: str, metadata: dict[str, Any]
    ) -> int:
        table = getattr(knowledge.vector_db, "table", None)
        if table is None:
            return 0
        total = int(table.count_rows())
        if not total:
            return 0
        rows = table.search().select(["id", "payload"]).limit(total).to_list()
        doomed = [
            row["id"]
            for row in rows
            if self._matches(json.loads(row["payload"]), content_id, metadata)
        ]
        for start in range(0, len(doomed), 512):
            quoted = ", ".join(f"'{identifier}'" for identifier in doomed[start : start + 512])
            table.delete(f"id IN ({quoted})")
        return len(doomed)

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
