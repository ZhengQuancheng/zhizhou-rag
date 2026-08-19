from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlparse
from uuid import uuid4

import httpx
from agno.knowledge.content import Content
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reader.text_reader import TextReader
from bs4 import BeautifulSoup
from docx import Document as DocxDocument
from fastapi import HTTPException, UploadFile
from pypdf import PdfReader

from app.config import Settings
from app.knowledge import knowledge_manager
from app.schemas import DocumentItem
from app.store import store

SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".pdf", ".docx", ".csv", ".json", ".html", ".htm"}

# Ranges an ingest must never reach: the loopback and link-local blocks that expose this host and
# cloud metadata endpoints, RFC1918/ULA intranets, and CGNAT space used by overlays like Tailscale.
# `ip.is_global` is deliberately not used, because it also rejects 198.18.0.0/15 — the benchmarking
# block that transparent proxies (Clash, sing-box) hand out as synthetic fake-IP DNS answers, which
# would make every public domain unreachable behind such a proxy.
BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.168.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)


def is_blocked_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return any(ip.version == network.version and ip in network for network in BLOCKED_NETWORKS)


def _guard_index_size(text: str, label: str, settings: Settings) -> None:
    estimated = max(1, -(-len(text) // max(settings.chunk_size, 1)))
    if estimated > settings.max_document_chunks:
        raise HTTPException(
            status_code=413,
            detail=(
                f"{label} 约需 {estimated} 个分块，超过单份资料上限 "
                f"{settings.max_document_chunks}。请拆分后分批导入。"
            ),
        )


def _safe_filename(name: str) -> str:
    basename = Path(name).name.strip()
    cleaned = re.sub(r"[^\w.\-()\u4e00-\u9fff ]+", "_", basename, flags=re.UNICODE)
    return cleaned[:180] or "document.txt"


def extract_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持 {suffix or '无扩展名'} 文件")

    if suffix == ".pdf":
        reader = PdfReader(BytesIO(content))
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    elif suffix == ".docx":
        document = DocxDocument(BytesIO(content))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    else:
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            decoded = content.decode("gb18030")
        if suffix in {".html", ".htm"}:
            text = BeautifulSoup(decoded, "html.parser").get_text("\n", strip=True)
        else:
            text = decoded

    normalized = re.sub(r"\n{4,}", "\n\n\n", text).strip()
    if not normalized:
        raise ValueError("文件中没有提取到可索引文本")
    return normalized


def content_to_item(content: Content) -> DocumentItem:
    metadata = content.metadata or {}
    status = content.status.value if hasattr(content.status, "value") else str(content.status or "unknown")
    return DocumentItem(
        id=content.id or "",
        name=content.name or str(metadata.get("source_name") or "未命名文档"),
        kind=str(metadata.get("source_kind") or "file"),
        status=status,
        size=content.size or metadata.get("size"),
        created_at=content.created_at,
        source_url=metadata.get("source_url"),
        error=content.status_message,
    )


async def _find_content(knowledge: Knowledge, predicate: Callable[[Content], bool]) -> Content:
    contents, _ = await knowledge.aget_content(
        limit=1000,
        page=1,
        sort_by="updated_at",
        sort_order="desc",
    )
    match = next((content for content in contents if predicate(content)), None)
    if match is None:
        raise RuntimeError("资料已处理，但未能读取对应的知识库记录")
    return match


async def ingest_upload(
    knowledge_base_id: str, file: UploadFile, settings: Settings
) -> DocumentItem:
    filename = _safe_filename(file.filename or "document.txt")
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"不支持 {suffix or '无扩展名'} 文件")

    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail=f"单个文件不能超过 {settings.max_upload_mb} MB")
    if not content:
        raise HTTPException(status_code=400, detail="不能上传空文件")

    try:
        text = extract_text(filename, content)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"解析 {filename} 失败：{exc}") from exc

    _guard_index_size(text, filename, settings)
    knowledge = knowledge_manager.get(knowledge_base_id)
    stored_name = f"{uuid4().hex}-{filename}"
    stored_path = store.uploads_dir(knowledge_base_id) / stored_name
    stored_path.write_bytes(content)
    metadata = {
        "source_name": filename,
        "source_kind": "file",
        "stored_name": stored_name,
        "size": len(content),
    }
    try:
        await knowledge_manager.insert(
            knowledge_base_id,
            name=filename,
            description=f"用户上传的 {suffix.removeprefix('.').upper()} 文件",
            text_content=text,
            metadata=metadata,
            reader=TextReader(chunk_size=settings.chunk_size),
            upsert=True,
        )
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise

    inserted = await _find_content(
        knowledge,
        lambda item: (item.metadata or {}).get("stored_name") == stored_name,
    )
    return content_to_item(inserted)


def _ensure_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=400, detail="只支持有效的 HTTP/HTTPS 地址")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="URL 不能包含用户名或密码")

    try:
        default_port = 443 if parsed.scheme == "https" else 80
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or default_port)}
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail="无法解析网页域名") from exc
    for address in addresses:
        if is_blocked_address(address):
            raise HTTPException(
                status_code=400,
                detail=f"不允许访问本机或内网地址（{parsed.hostname} 解析到 {address}）",
            )


async def ingest_url(
    knowledge_base_id: str, url: str, name: str | None, settings: Settings
) -> DocumentItem:
    try:
        current_url = url
        raw = b""
        content_type = ""
        final_url = url
        async with httpx.AsyncClient(follow_redirects=False, timeout=20.0) as client:
            for _ in range(6):
                _ensure_public_url(current_url)
                next_url: str | None = None
                async with client.stream(
                    "GET",
                    current_url,
                    headers={"User-Agent": "AgnoRAG/1.0"},
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise HTTPException(status_code=422, detail="网页重定向缺少目标地址")
                        next_url = urljoin(current_url, location)
                    else:
                        response.raise_for_status()
                        chunks: list[bytes] = []
                        size = 0
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > settings.max_upload_bytes:
                                raise HTTPException(
                                    status_code=413,
                                    detail=f"网页内容不能超过 {settings.max_upload_mb} MB",
                                )
                            chunks.append(chunk)
                        raw = b"".join(chunks)
                        content_type = response.headers.get("content-type", "")
                        final_url = str(response.url)
                if next_url is None:
                    break
                current_url = next_url
            else:
                raise HTTPException(status_code=422, detail="网页重定向次数过多")
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=422, detail=f"抓取网页失败：{exc}") from exc

    if "html" in content_type:
        soup = BeautifulSoup(raw, "html.parser")
        for element in soup(["script", "style", "noscript", "svg"]):
            element.decompose()
        title = soup.title.get_text(strip=True) if soup.title else None
        text = soup.get_text("\n", strip=True)
    elif content_type.startswith("text/") or "json" in content_type:
        title = None
        text = raw.decode("utf-8", errors="replace")
    else:
        raise HTTPException(status_code=415, detail="该 URL 不是可解析的网页或文本资源")

    text = re.sub(r"\n{4,}", "\n\n\n", text).strip()
    if not text:
        raise HTTPException(status_code=422, detail="网页中没有提取到可索引文本")

    knowledge = knowledge_manager.get(knowledge_base_id)
    display_name = (name or title or urlparse(final_url).hostname or "网页资料")[:160]
    _guard_index_size(text, display_name, settings)
    await knowledge_manager.insert(
        knowledge_base_id,
        name=display_name,
        description=f"从 {final_url} 导入的网页",
        text_content=text,
        metadata={
            "source_name": display_name,
            "source_kind": "url",
            "source_url": final_url,
            "size": len(raw),
        },
        reader=TextReader(chunk_size=settings.chunk_size),
        upsert=True,
    )
    inserted = await _find_content(
        knowledge,
        lambda item: (item.metadata or {}).get("source_url") == final_url,
    )
    return content_to_item(inserted)


async def delete_document(knowledge_base_id: str, content_id: str) -> None:
    """Remove a source, the vectors it produced and its stored original file."""
    knowledge = knowledge_manager.get(knowledge_base_id)
    content = await knowledge.aget_content_by_id(content_id)
    if content is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    metadata = content.metadata or {}
    await knowledge_manager.remove_content(knowledge_base_id, content_id, metadata)
    stored_name = metadata.get("stored_name")
    if isinstance(stored_name, str):
        (store.uploads_dir(knowledge_base_id) / Path(stored_name).name).unlink(missing_ok=True)


def stored_file_path(knowledge_base_id: str, content: Content) -> Path:
    stored_name = (content.metadata or {}).get("stored_name")
    if not isinstance(stored_name, str):
        raise HTTPException(status_code=404, detail="该来源没有本地原文件")
    path = store.uploads_dir(knowledge_base_id) / Path(stored_name).name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="原文件已丢失")
    return path
