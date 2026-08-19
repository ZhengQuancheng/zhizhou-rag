from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Literal

from agno.os.interfaces.agui import AGUI
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response

from app.config import get_settings, save_runtime_config
from app.documents import (
    SUPPORTED_EXTENSIONS,
    content_to_item,
    delete_document,
    ingest_upload,
    ingest_url,
    stored_file_path,
)
from app.knowledge import knowledge_manager
from app.rag import get_runtime
from app.schemas import (
    ConnectionTestResult,
    Conversation,
    ConversationCreate,
    ConversationSummary,
    ConversationUpdate,
    DocumentItem,
    DocumentList,
    HealthResponse,
    KnowledgeBase,
    KnowledgeBaseCreate,
    KnowledgeBaseUpdate,
    PublicConfig,
    RuntimeSettingsUpdate,
    RuntimeSettingsView,
    SearchHit,
    SearchRequest,
    UrlIngestRequest,
)
from app.store import store

logger = logging.getLogger("zhizhou_rag.api")

settings = get_settings()
runtime = get_runtime()

app = FastAPI(
    title=f"{settings.app_name} API",
    description="Agno + AG-UI RAG backend",
    version="0.2.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(AGUI(agent=runtime.agent).get_router())


async def _require_knowledge_base(knowledge_base_id: str) -> KnowledgeBase:
    try:
        record = store.get_knowledge_base(knowledge_base_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    record.document_count = await knowledge_manager.document_count(record.id)
    return record


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    statuses = runtime.provider_status()
    healthy = all(value in {"configured", "ready"} for value in statuses.values())
    return HealthResponse(status="ok" if healthy else "degraded", services=statuses)


@app.get("/api/config", response_model=PublicConfig)
async def public_config() -> PublicConfig:
    active = runtime.settings
    return PublicConfig(
        app_name=active.app_name,
        model=active.main_model_id,
        embedding_model=active.embedding_model_id,
        reranker_model=active.reranker_model_id,
        max_upload_mb=active.max_upload_mb,
        supported_extensions=sorted(SUPPORTED_EXTENSIONS),
        credentials={
            "main_model": bool(active.main_model_api_key),
            "embedding": bool(active.embedding_api_key),
            "reranker": bool(active.reranker_api_key),
        },
    )


async def _runtime_settings_view() -> RuntimeSettingsView:
    active = runtime.settings
    document_count = await runtime.document_count()
    return RuntimeSettingsView(
        main_model_base_url=active.main_model_base_url,
        main_model_id=active.main_model_id,
        embedding_base_url=active.embedding_base_url,
        embedding_model_id=active.embedding_model_id,
        embedding_dimensions=active.embedding_dimensions,
        embedding_send_dimensions=active.embedding_send_dimensions,
        reranker_base_url=active.reranker_base_url,
        reranker_model_id=active.reranker_model_id,
        retrieval_candidates=active.retrieval_candidates,
        reranker_top_n=active.reranker_top_n,
        chunk_size=active.chunk_size,
        credentials={
            "main_model": bool(active.main_model_api_key),
            "embedding": bool(active.embedding_api_key),
            "reranker": bool(active.reranker_api_key),
        },
        document_count=document_count,
        embedding_locked=document_count > 0,
    )


@app.get("/api/settings", response_model=RuntimeSettingsView)
async def get_runtime_settings() -> RuntimeSettingsView:
    return await _runtime_settings_view()


@app.put("/api/settings", response_model=RuntimeSettingsView)
async def update_runtime_settings(payload: RuntimeSettingsUpdate) -> RuntimeSettingsView:
    try:
        await runtime.apply_settings(payload)
        save_runtime_config(
            runtime.settings,
            {
                "main_model_api_key": payload.main_model_api_key,
                "embedding_api_key": payload.embedding_api_key,
                "reranker_api_key": payload.reranker_api_key,
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return await _runtime_settings_view()


@app.post("/api/settings/test/{component}", response_model=ConnectionTestResult)
async def test_runtime_component(
    component: Literal["main_model", "embedding", "reranker"],
) -> ConnectionTestResult:
    try:
        return await runtime.test_component(component)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接测试失败：{exc}") from exc


@app.get("/api/knowledge-bases", response_model=list[KnowledgeBase])
async def list_knowledge_bases() -> list[KnowledgeBase]:
    records = store.list_knowledge_bases()
    for record in records:
        record.document_count = await knowledge_manager.document_count(record.id)
    return records


@app.post("/api/knowledge-bases", response_model=KnowledgeBase, status_code=201)
async def create_knowledge_base(payload: KnowledgeBaseCreate) -> KnowledgeBase:
    record = store.create_knowledge_base(payload)
    logger.info("Created knowledge base %s", record.id)
    return record


@app.get("/api/knowledge-bases/{knowledge_base_id}", response_model=KnowledgeBase)
async def get_knowledge_base(knowledge_base_id: str) -> KnowledgeBase:
    return await _require_knowledge_base(knowledge_base_id)


@app.put("/api/knowledge-bases/{knowledge_base_id}", response_model=KnowledgeBase)
async def update_knowledge_base(
    knowledge_base_id: str, payload: KnowledgeBaseUpdate
) -> KnowledgeBase:
    await _require_knowledge_base(knowledge_base_id)
    record = store.update_knowledge_base(knowledge_base_id, payload)
    if record is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    record.document_count = await knowledge_manager.document_count(record.id)
    return record


@app.delete("/api/knowledge-bases/{knowledge_base_id}", status_code=204)
async def remove_knowledge_base(knowledge_base_id: str) -> Response:
    await _require_knowledge_base(knowledge_base_id)
    for conversation in store.list_conversations(knowledge_base_id):
        runtime.db.delete_session(conversation.id)
    # Drop the LanceDB handle first so no open table keeps the directory alive.
    knowledge_manager.drop(knowledge_base_id)
    store.delete_knowledge_base(knowledge_base_id)
    logger.info("Deleted knowledge base %s with all documents, vectors and chats", knowledge_base_id)
    return Response(status_code=204)


@app.get("/api/knowledge-bases/{knowledge_base_id}/documents", response_model=DocumentList)
async def list_documents(knowledge_base_id: str) -> DocumentList:
    await _require_knowledge_base(knowledge_base_id)
    contents, total = await knowledge_manager.get(knowledge_base_id).aget_content(
        limit=200,
        page=1,
        sort_by="created_at",
        sort_order="desc",
    )
    return DocumentList(items=[content_to_item(content) for content in contents], total=total)


@app.post(
    "/api/knowledge-bases/{knowledge_base_id}/documents",
    response_model=list[DocumentItem],
    status_code=201,
)
async def upload_documents(
    knowledge_base_id: str, files: Annotated[list[UploadFile], File(...)]
) -> list[DocumentItem]:
    await _require_knowledge_base(knowledge_base_id)
    if not files:
        raise HTTPException(status_code=400, detail="请选择至少一个文件")
    results = [
        await ingest_upload(knowledge_base_id, file, runtime.settings) for file in files
    ]
    store.touch_knowledge_base(knowledge_base_id)
    return results


@app.post(
    "/api/knowledge-bases/{knowledge_base_id}/documents/url",
    response_model=DocumentItem,
    status_code=201,
)
async def add_url(knowledge_base_id: str, payload: UrlIngestRequest) -> DocumentItem:
    await _require_knowledge_base(knowledge_base_id)
    item = await ingest_url(knowledge_base_id, str(payload.url), payload.name, runtime.settings)
    store.touch_knowledge_base(knowledge_base_id)
    return item


@app.delete(
    "/api/knowledge-bases/{knowledge_base_id}/documents/{content_id}",
    status_code=204,
)
async def remove_document(knowledge_base_id: str, content_id: str) -> Response:
    await _require_knowledge_base(knowledge_base_id)
    await delete_document(knowledge_base_id, content_id)
    store.touch_knowledge_base(knowledge_base_id)
    logger.info("Deleted document %s and its vectors from %s", content_id, knowledge_base_id)
    return Response(status_code=204)


@app.get(
    "/api/knowledge-bases/{knowledge_base_id}/documents/{content_id}/download",
    response_class=FileResponse,
)
async def download_document(knowledge_base_id: str, content_id: str) -> FileResponse:
    await _require_knowledge_base(knowledge_base_id)
    content = await knowledge_manager.get(knowledge_base_id).aget_content_by_id(content_id)
    if content is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    path = stored_file_path(knowledge_base_id, content)
    return FileResponse(path=path, filename=content.name or "document")


@app.post("/api/knowledge-bases/{knowledge_base_id}/search", response_model=list[SearchHit])
async def search_preview(knowledge_base_id: str, payload: SearchRequest) -> list[SearchHit]:
    await _require_knowledge_base(knowledge_base_id)
    results = await asyncio.to_thread(
        knowledge_manager.search, knowledge_base_id, payload.query, payload.limit
    )
    return [SearchHit.model_validate(result) for result in results]


@app.get(
    "/api/knowledge-bases/{knowledge_base_id}/conversations",
    response_model=list[ConversationSummary],
)
async def list_conversations(knowledge_base_id: str) -> list[ConversationSummary]:
    await _require_knowledge_base(knowledge_base_id)
    return store.list_conversations(knowledge_base_id)


@app.post(
    "/api/knowledge-bases/{knowledge_base_id}/conversations",
    response_model=Conversation,
    status_code=201,
)
async def create_conversation(knowledge_base_id: str, payload: ConversationCreate) -> Conversation:
    await _require_knowledge_base(knowledge_base_id)
    return store.create_conversation(knowledge_base_id, payload)


@app.get(
    "/api/knowledge-bases/{knowledge_base_id}/conversations/{conversation_id}",
    response_model=Conversation,
)
async def get_conversation(knowledge_base_id: str, conversation_id: str) -> Conversation:
    await _require_knowledge_base(knowledge_base_id)
    try:
        conversation = store.get_conversation(knowledge_base_id, conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return conversation


@app.put(
    "/api/knowledge-bases/{knowledge_base_id}/conversations/{conversation_id}",
    response_model=Conversation,
)
async def update_conversation(
    knowledge_base_id: str, conversation_id: str, payload: ConversationUpdate
) -> Conversation:
    await _require_knowledge_base(knowledge_base_id)
    try:
        conversation = store.update_conversation(knowledge_base_id, conversation_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return conversation


@app.delete(
    "/api/knowledge-bases/{knowledge_base_id}/conversations/{conversation_id}",
    status_code=204,
)
async def remove_conversation(knowledge_base_id: str, conversation_id: str) -> Response:
    await _require_knowledge_base(knowledge_base_id)
    try:
        deleted = store.delete_conversation(knowledge_base_id, conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="对话不存在")
    runtime.db.delete_session(conversation_id)
    return Response(status_code=204)
