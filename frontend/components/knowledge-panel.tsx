"use client";

import {
  ChevronDown,
  ExternalLink,
  FileText,
  Globe2,
  Link2,
  LoaderCircle,
  Plus,
  RefreshCw,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { ChangeEvent, DragEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { documentApi, documentDownloadUrl } from "@/lib/api";
import type { DocumentItem, PublicConfig } from "@/lib/types";

function formatBytes(value?: number | null) {
  if (!value) return "—";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}

function formatDate(timestamp?: number | null) {
  if (!timestamp) return "刚刚";
  const milliseconds = timestamp < 10_000_000_000 ? timestamp * 1000 : timestamp;
  return new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" }).format(milliseconds);
}

type SourcePanelProps = {
  knowledgeBaseId: string | null;
  knowledgeBaseName: string;
  config: PublicConfig | null;
  onNotify: (kind: "success" | "error", message: string) => void;
  onDocumentsChanged: (total: number) => void;
};

export function SourcePanel({
  knowledgeBaseId,
  knowledgeBaseName,
  config,
  onNotify,
  onDocumentsChanged,
}: SourcePanelProps) {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [showUrl, setShowUrl] = useState(false);
  const [url, setUrl] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    if (!knowledgeBaseId) {
      setDocuments([]);
      return;
    }
    setLoading(true);
    try {
      const data = await documentApi.list(knowledgeBaseId);
      setDocuments(data.items);
      onDocumentsChanged(data.total);
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "无法读取资料列表");
    } finally {
      setLoading(false);
    }
  }, [knowledgeBaseId, onDocumentsChanged, onNotify]);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void refresh());
    return () => window.cancelAnimationFrame(frame);
  }, [refresh]);

  async function uploadFiles(files: File[]) {
    if (!knowledgeBaseId || !files.length || busy) return;
    setBusy(true);
    try {
      const created = await documentApi.upload(knowledgeBaseId, files);
      onNotify("success", `已完成 ${created.length} 份资料的索引`);
      await refresh();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "上传失败");
    } finally {
      setBusy(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    void uploadFiles(Array.from(event.target.files ?? []));
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void uploadFiles(Array.from(event.dataTransfer.files));
  }

  async function submitUrl(event: FormEvent) {
    event.preventDefault();
    if (!knowledgeBaseId || !url.trim() || busy) return;
    setBusy(true);
    try {
      await documentApi.addUrl(knowledgeBaseId, url.trim());
      setUrl("");
      setShowUrl(false);
      onNotify("success", "网页已加入知识库");
      await refresh();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "网页导入失败");
    } finally {
      setBusy(false);
    }
  }

  async function removeDocument(document: DocumentItem) {
    if (!knowledgeBaseId) return;
    if (!window.confirm(`从“${knowledgeBaseName}”移除“${document.name}”？其向量会一并删除。`)) return;
    try {
      await documentApi.remove(knowledgeBaseId, document.id);
      onNotify("success", "资料及其向量已删除");
      await refresh();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "删除失败");
    }
  }

  return (
    <aside className="source-panel" aria-label="知识库资料">
      <header className="source-panel__head">
        <div>
          <p className="eyebrow">SOURCES</p>
          <h2>{knowledgeBaseName}</h2>
        </div>
        <button
          className="icon-button"
          type="button"
          onClick={() => void refresh()}
          disabled={!knowledgeBaseId}
          aria-label="刷新资料列表"
        >
          <RefreshCw size={15} className={loading ? "spin" : ""} />
        </button>
      </header>

      <div
        className={`dropzone${dragging ? " dropzone--active" : ""}`}
        onDragEnter={() => setDragging(true)}
        onDragLeave={() => setDragging(false)}
        onDragOver={(event) => event.preventDefault()}
        onDrop={onDrop}
      >
        <input
          ref={fileInput}
          type="file"
          multiple
          accept={config?.supported_extensions.join(",")}
          onChange={onFileChange}
          hidden
        />
        <div className="dropzone__icon">
          {busy ? <LoaderCircle className="spin" size={19} /> : <UploadCloud size={19} />}
        </div>
        <div>
          <strong>{busy ? "正在解析并建立索引…" : "拖入资料，或点击上传"}</strong>
          <span>PDF、DOCX、Markdown、TXT 等 · 最大 {config?.max_upload_mb ?? 15} MB</span>
        </div>
        <button
          type="button"
          onClick={() => fileInput.current?.click()}
          disabled={busy || !knowledgeBaseId}
          aria-label="选择文件"
        >
          <Plus size={15} />
        </button>
      </div>

      <button className="url-toggle" type="button" onClick={() => setShowUrl((value) => !value)}>
        <Link2 size={14} />
        从网页导入
        <ChevronDown size={13} className={showUrl ? "rotate" : ""} />
      </button>
      {showUrl && (
        <form className="url-form" onSubmit={submitUrl}>
          <label htmlFor="source-url" className="sr-only">
            网页地址
          </label>
          <input
            id="source-url"
            type="url"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="https://example.com/article"
            required
          />
          <button type="submit" disabled={busy || !knowledgeBaseId} aria-label="导入网页">
            {busy ? <LoaderCircle className="spin" size={15} /> : <Plus size={15} />}
          </button>
        </form>
      )}

      <div className="document-count">
        <span>已索引资料</span>
        <span>{documents.length}</span>
      </div>

      <div className="document-list">
        {loading && !documents.length ? (
          <div className="document-empty">
            <LoaderCircle className="spin" size={17} />
            读取资料…
          </div>
        ) : documents.length === 0 ? (
          <div className="document-empty">
            <FileText size={23} />
            <strong>这个知识库还是空的</strong>
            <span>先上传一份资料，再开始提问</span>
          </div>
        ) : (
          documents.map((document) => (
            <article className="document-card" key={document.id}>
              <div className={`document-card__icon document-card__icon--${document.kind}`}>
                {document.kind === "url" ? <Globe2 size={15} /> : <FileText size={15} />}
              </div>
              <div className="document-card__body">
                {document.kind === "url" && document.source_url ? (
                  <a href={document.source_url} target="_blank" rel="noreferrer" title={document.name}>
                    {document.name} <ExternalLink size={11} />
                  </a>
                ) : (
                  <a
                    href={knowledgeBaseId ? documentDownloadUrl(knowledgeBaseId, document.id) : "#"}
                    title={document.name}
                  >
                    {document.name}
                  </a>
                )}
                <span>
                  {formatBytes(document.size)} · {formatDate(document.created_at)}
                </span>
              </div>
              <button
                className="document-card__delete"
                type="button"
                onClick={() => void removeDocument(document)}
                aria-label={`删除 ${document.name}`}
              >
                <Trash2 size={13} />
              </button>
            </article>
          ))
        )}
      </div>
    </aside>
  );
}
