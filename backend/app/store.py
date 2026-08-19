from __future__ import annotations

import json
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from app.config import Settings, get_settings
from app.schemas import (
    Conversation,
    ConversationCreate,
    ConversationSummary,
    ConversationUpdate,
    KnowledgeBase,
    KnowledgeBaseCreate,
    KnowledgeBaseUpdate,
)

MAX_STORED_MESSAGES = 400


def now_utc() -> datetime:
    return datetime.now(UTC)


class WorkspaceStore:
    """Atomic JSON store: every knowledge base owns one self-contained directory."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.RLock()

    @staticmethod
    def _validated_id(value: str) -> str:
        try:
            return str(UUID(value))
        except ValueError as exc:
            raise ValueError("无效的标识符") from exc

    def root(self, knowledge_base_id: str) -> Path:
        return self.settings.knowledge_bases_dir / self._validated_id(knowledge_base_id)

    def uploads_dir(self, knowledge_base_id: str) -> Path:
        path = self.root(knowledge_base_id) / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _meta_path(self, knowledge_base_id: str) -> Path:
        return self.root(knowledge_base_id) / "knowledge-base.json"

    def _conversations_dir(self, knowledge_base_id: str) -> Path:
        return self.root(knowledge_base_id) / "conversations"

    def _conversation_path(self, knowledge_base_id: str, conversation_id: str) -> Path:
        return self._conversations_dir(knowledge_base_id) / f"{self._validated_id(conversation_id)}.json"

    @staticmethod
    def _write_atomic(path: Path, payload: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(path)

    def list_knowledge_bases(self) -> list[KnowledgeBase]:
        results: list[KnowledgeBase] = []
        with self._lock:
            for path in self.settings.knowledge_bases_dir.glob("*/knowledge-base.json"):
                try:
                    record = KnowledgeBase.model_validate_json(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                record.conversation_count = len(list((path.parent / "conversations").glob("*.json")))
                results.append(record)
        return sorted(results, key=lambda item: item.updated_at, reverse=True)

    def get_knowledge_base(self, knowledge_base_id: str) -> KnowledgeBase | None:
        path = self._meta_path(knowledge_base_id)
        if not path.is_file():
            return None
        with self._lock:
            record = KnowledgeBase.model_validate_json(path.read_text(encoding="utf-8"))
        record.conversation_count = len(list(self._conversations_dir(knowledge_base_id).glob("*.json")))
        return record

    def save_knowledge_base(self, record: KnowledgeBase) -> KnowledgeBase:
        payload = json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
        with self._lock:
            self._write_atomic(self._meta_path(record.id), payload)
        return record

    def create_knowledge_base(self, request: KnowledgeBaseCreate) -> KnowledgeBase:
        timestamp = now_utc()
        record = KnowledgeBase(
            id=str(uuid4()),
            name=request.name,
            description=request.description,
            created_at=timestamp,
            updated_at=timestamp,
        )
        self._conversations_dir(record.id).mkdir(parents=True, exist_ok=True)
        return self.save_knowledge_base(record)

    def update_knowledge_base(
        self, knowledge_base_id: str, request: KnowledgeBaseUpdate
    ) -> KnowledgeBase | None:
        record = self.get_knowledge_base(knowledge_base_id)
        if record is None:
            return None
        updates: dict[str, object] = {"updated_at": now_utc()}
        if request.name:
            updates["name"] = request.name
        if request.description is not None:
            updates["description"] = request.description
        return self.save_knowledge_base(record.model_copy(update=updates))

    def touch_knowledge_base(self, knowledge_base_id: str) -> None:
        record = self.get_knowledge_base(knowledge_base_id)
        if record is not None:
            self.save_knowledge_base(record.model_copy(update={"updated_at": now_utc()}))

    def delete_knowledge_base(self, knowledge_base_id: str) -> list[str]:
        """Remove the whole knowledge base directory and report its conversation ids."""
        root = self.root(knowledge_base_id)
        if not root.is_dir():
            return []
        conversation_ids = [item.id for item in self.list_conversations(knowledge_base_id)]
        with self._lock:
            shutil.rmtree(root, ignore_errors=True)
        return conversation_ids

    def list_conversations(self, knowledge_base_id: str) -> list[ConversationSummary]:
        results: list[ConversationSummary] = []
        with self._lock:
            for path in self._conversations_dir(knowledge_base_id).glob("*.json"):
                try:
                    conversation = Conversation.model_validate_json(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                results.append(
                    ConversationSummary(
                        id=conversation.id,
                        knowledge_base_id=conversation.knowledge_base_id,
                        title=conversation.title,
                        message_count=len(conversation.messages),
                        created_at=conversation.created_at,
                        updated_at=conversation.updated_at,
                    )
                )
        return sorted(results, key=lambda item: item.updated_at, reverse=True)

    def get_conversation(self, knowledge_base_id: str, conversation_id: str) -> Conversation | None:
        path = self._conversation_path(knowledge_base_id, conversation_id)
        if not path.is_file():
            return None
        with self._lock:
            return Conversation.model_validate_json(path.read_text(encoding="utf-8"))

    def save_conversation(self, conversation: Conversation) -> Conversation:
        payload = json.dumps(conversation.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
        path = self._conversation_path(conversation.knowledge_base_id, conversation.id)
        with self._lock:
            self._write_atomic(path, payload)
        return conversation

    def create_conversation(self, knowledge_base_id: str, request: ConversationCreate) -> Conversation:
        timestamp = now_utc()
        conversation = Conversation(
            id=str(uuid4()),
            knowledge_base_id=self._validated_id(knowledge_base_id),
            title=request.title,
            created_at=timestamp,
            updated_at=timestamp,
        )
        self.touch_knowledge_base(knowledge_base_id)
        return self.save_conversation(conversation)

    def update_conversation(
        self, knowledge_base_id: str, conversation_id: str, request: ConversationUpdate
    ) -> Conversation | None:
        conversation = self.get_conversation(knowledge_base_id, conversation_id)
        if conversation is None:
            return None
        updates: dict[str, object] = {"updated_at": now_utc()}
        if request.title:
            updates["title"] = request.title
        if request.messages is not None:
            updates["messages"] = request.messages[-MAX_STORED_MESSAGES:]
        self.touch_knowledge_base(knowledge_base_id)
        return self.save_conversation(conversation.model_copy(update=updates))

    def delete_conversation(self, knowledge_base_id: str, conversation_id: str) -> bool:
        path = self._conversation_path(knowledge_base_id, conversation_id)
        if not path.is_file():
            return False
        with self._lock:
            path.unlink(missing_ok=True)
        self.touch_knowledge_base(knowledge_base_id)
        return True

    def knowledge_base_of_conversation(self, conversation_id: str) -> str | None:
        """Resolve the owning knowledge base for an AG-UI thread id."""
        try:
            filename = f"{self._validated_id(conversation_id)}.json"
        except ValueError:
            return None
        for path in self.settings.knowledge_bases_dir.glob(f"*/conversations/{filename}"):
            return path.parent.parent.name
        return None


store = WorkspaceStore()
