from __future__ import annotations

import pytest

from app.config import Settings
from app.schemas import (
    ConversationCreate,
    ConversationMessage,
    ConversationUpdate,
    KnowledgeBaseCreate,
    KnowledgeBaseUpdate,
)
from app.store import WorkspaceStore


@pytest.fixture
def store(tmp_path) -> WorkspaceStore:
    settings = Settings(data_dir=tmp_path)
    settings.prepare_directories()
    return WorkspaceStore(settings)


def test_knowledge_bases_are_listed_most_recently_updated_first(store):
    first = store.create_knowledge_base(KnowledgeBaseCreate(name="产品手册"))
    second = store.create_knowledge_base(KnowledgeBaseCreate(name="研究论文"))

    store.update_knowledge_base(first.id, KnowledgeBaseUpdate(description="全部版本"))

    listed = store.list_knowledge_bases()
    assert [item.id for item in listed] == [first.id, second.id]
    assert listed[0].description == "全部版本"


def test_conversations_are_scoped_to_their_knowledge_base(store):
    first = store.create_knowledge_base(KnowledgeBaseCreate(name="第一个库"))
    second = store.create_knowledge_base(KnowledgeBaseCreate(name="第二个库"))
    conversation = store.create_conversation(first.id, ConversationCreate(title="第一轮"))

    assert [item.id for item in store.list_conversations(first.id)] == [conversation.id]
    assert store.list_conversations(second.id) == []
    assert store.get_conversation(second.id, conversation.id) is None
    assert store.knowledge_base_of_conversation(conversation.id) == first.id


def test_conversation_messages_round_trip(store):
    record = store.create_knowledge_base(KnowledgeBaseCreate(name="知识库"))
    conversation = store.create_conversation(record.id, ConversationCreate(title="新对话"))

    updated = store.update_conversation(
        record.id,
        conversation.id,
        ConversationUpdate(
            title="季度营收",
            messages=[
                ConversationMessage(id="m1", role="user", content="营收多少？"),
                ConversationMessage(id="m2", role="assistant", content="见资料 [1]。"),
            ],
        ),
    )

    assert updated is not None
    assert updated.title == "季度营收"
    assert [item.role for item in updated.messages] == ["user", "assistant"]
    assert store.list_conversations(record.id)[0].message_count == 2


def test_deleting_a_knowledge_base_clears_conversations_and_files(store):
    record = store.create_knowledge_base(KnowledgeBaseCreate(name="待删除"))
    conversation = store.create_conversation(record.id, ConversationCreate(title="对话"))
    upload = store.uploads_dir(record.id) / "report.md"
    upload.write_text("原文件", encoding="utf-8")

    removed = store.delete_knowledge_base(record.id)

    assert removed == [conversation.id]
    assert not store.root(record.id).exists()
    assert not upload.exists()
    assert store.get_knowledge_base(record.id) is None
    assert store.list_knowledge_bases() == []
    assert store.knowledge_base_of_conversation(conversation.id) is None


def test_deleting_one_conversation_keeps_the_knowledge_base(store):
    record = store.create_knowledge_base(KnowledgeBaseCreate(name="知识库"))
    kept = store.create_conversation(record.id, ConversationCreate(title="保留"))
    dropped = store.create_conversation(record.id, ConversationCreate(title="删除"))

    assert store.delete_conversation(record.id, dropped.id) is True
    assert store.delete_conversation(record.id, dropped.id) is False
    assert [item.id for item in store.list_conversations(record.id)] == [kept.id]
    assert store.get_knowledge_base(record.id) is not None


def test_identifiers_must_be_uuids(store):
    with pytest.raises(ValueError, match="无效的标识符"):
        store.root("../escape")
    assert store.knowledge_base_of_conversation("../escape") is None
