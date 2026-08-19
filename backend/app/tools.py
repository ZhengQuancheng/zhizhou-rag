from __future__ import annotations

from agno.run import RunContext
from agno.tools import Toolkit

from app.knowledge import knowledge_manager
from app.store import store


def _knowledge_base_id(run_context: RunContext) -> str:
    """Map the AG-UI thread to the knowledge base that owns the conversation."""
    conversation_id = run_context.session_id
    knowledge_base_id = (
        store.knowledge_base_of_conversation(conversation_id) if conversation_id else None
    )
    if knowledge_base_id is None:
        raise ValueError("当前对话没有绑定知识库，请在界面中新建或选择一个知识库。")
    return knowledge_base_id


class KnowledgeTools(Toolkit):
    def __init__(self) -> None:
        super().__init__(
            name="knowledge_base",
            tools=[self.search_knowledge_base, self.list_knowledge_documents],
        )

    def search_knowledge_base(self, run_context: RunContext, query: str, limit: int = 6) -> str:
        """Retrieve the passages of the current knowledge base that answer a question.

        Call this before answering anything about the user's documents. Send a focused,
        self-contained query; run it several times with different wording when one pass is
        not enough. Only this conversation's knowledge base is visible.

        Args:
            query: A specific question or topic to retrieve, not the whole conversation.
            limit: How many passages to return, from 1 to 20.
        """
        knowledge_base_id = _knowledge_base_id(run_context)
        hits = knowledge_manager.search(knowledge_base_id, query, max(1, min(limit, 20)))
        if not hits:
            return "未检索到相关资料。请告诉用户知识库中没有足够依据，不要凭常识作答。"
        blocks = []
        for index, hit in enumerate(hits, 1):
            origin = hit.get("source_url") or "本地文件"
            blocks.append(f"[{index}] {hit['name']}（{origin}）\n{hit['excerpt']}")
        return "\n\n".join(blocks)

    def list_knowledge_documents(self, run_context: RunContext) -> str:
        """List the sources currently indexed in this conversation's knowledge base."""
        knowledge_base_id = _knowledge_base_id(run_context)
        knowledge = knowledge_manager.get(knowledge_base_id)
        contents, total = knowledge.get_content(limit=200, page=1, sort_by="created_at", sort_order="desc")
        if not total:
            return "当前知识库还没有任何资料。"
        names = [content.name or "未命名资料" for content in contents]
        return f"共 {total} 份资料：\n" + "\n".join(f"- {name}" for name in names)
