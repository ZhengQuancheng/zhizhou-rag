from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Literal

from agno.os.interfaces.agui import AGUI
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.config import get_settings, save_runtime_config
from app.documents import SUPPORTED_EXTENSIONS, content_to_item, ingest_upload, ingest_url
from app.rag import get_runtime
from app.schemas import (
    ConnectionTestResult,
    DocumentItem,
    DocumentList,
    HealthResponse,
    PublicConfig,
    RuntimeSettingsUpdate,
    RuntimeSettingsView,
    SearchHit,
    SearchRequest,
    UrlIngestRequest,
)

settings = get_settings()
runtime = get_runtime()

app = FastAPI(
    title=f"{settings.app_name} API",
    description="Agno + AG-UI RAG backend",
    version="0.1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(AGUI(agent=runtime.agent).get_router())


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


@app.post(
    "/api/settings/test/{component}",
    response_model=ConnectionTestResult,
)
async def test_runtime_component(
    component: Literal["main_model", "embedding", "reranker"],
) -> ConnectionTestResult:
    try:
        return await runtime.test_component(component)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接测试失败：{exc}") from exc


@app.get("/api/documents", response_model=DocumentList)
async def list_documents() -> DocumentList:
    contents, total = await runtime.knowledge.aget_content(
        limit=200,
        page=1,
        sort_by="created_at",
        sort_order="desc",
    )
    return DocumentList(items=[content_to_item(content) for content in contents], total=total)


@app.post("/api/documents", response_model=list[DocumentItem], status_code=201)
async def upload_documents(files: Annotated[list[UploadFile], File(...)]) -> list[DocumentItem]:
    if not files:
        raise HTTPException(status_code=400, detail="请选择至少一个文件")
    results: list[DocumentItem] = []
    for file in files:
        results.append(await ingest_upload(file, runtime, runtime.settings))
    return results


@app.post("/api/documents/url", response_model=DocumentItem, status_code=201)
async def add_url(payload: UrlIngestRequest) -> DocumentItem:
    return await ingest_url(str(payload.url), payload.name, runtime, runtime.settings)


@app.delete("/api/documents/{content_id}", status_code=204)
async def delete_document(content_id: str) -> None:
    content = await runtime.knowledge.aget_content_by_id(content_id)
    if content is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    metadata = content.metadata or {}
    await runtime.knowledge.aremove_content_by_id(content_id)
    stored_name = metadata.get("stored_name")
    if isinstance(stored_name, str):
        (settings.uploads_dir / Path(stored_name).name).unlink(missing_ok=True)


@app.get("/api/documents/{content_id}/download", response_class=FileResponse)
async def download_document(content_id: str) -> FileResponse:
    content = await runtime.knowledge.aget_content_by_id(content_id)
    if content is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    stored_name = (content.metadata or {}).get("stored_name")
    if not isinstance(stored_name, str):
        raise HTTPException(status_code=404, detail="该来源没有本地原文件")
    path = settings.uploads_dir / Path(stored_name).name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="原文件已丢失")
    return FileResponse(path=path, filename=content.name or "document")


@app.post("/api/search", response_model=list[SearchHit])
async def search_preview(payload: SearchRequest) -> list[SearchHit]:
    results = await asyncio.to_thread(runtime.search_preview, payload.query, payload.limit)
    return [SearchHit.model_validate(result) for result in results]
