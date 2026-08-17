"use client";

import {
  Check,
  ChevronDown,
  ExternalLink,
  FileText,
  Globe2,
  Link2,
  LoaderCircle,
  Plus,
  RefreshCw,
  Settings2,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import Link from "next/link";
import { ChangeEvent, DragEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { ragApi } from "@/lib/api";
import type { DocumentItem, Health, PublicConfig } from "@/lib/types";
import { StatusDot } from "@/components/status-dot";

type Toast = { kind: "success" | "error"; message: string } | null;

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

export function KnowledgePanel() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [showUrl, setShowUrl] = useState(false);
  const [url, setUrl] = useState("");
  const [toast, setToast] = useState<Toast>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const notify = useCallback((next: Toast) => {
    setToast(next);
    window.setTimeout(() => setToast(null), 4200);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [documentData, configData, healthData] = await Promise.all([
        ragApi.getDocuments(),
        ragApi.getConfig(),
        ragApi.getHealth(),
      ]);
      setDocuments(documentData.items);
      setConfig(configData);
      setHealth(healthData);
    } catch (error) {
      notify({ kind: "error", message: error instanceof Error ? error.message : "无法连接后端" });
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void refresh());
    return () => window.cancelAnimationFrame(frame);
  }, [refresh]);

  async function uploadFiles(files: File[]) {
    if (!files.length || busy) return;
    setBusy(true);
    try {
      const created = await ragApi.upload(files);
      notify({ kind: "success", message: `已完成 ${created.length} 份资料的索引` });
      await refresh();
    } catch (error) {
      notify({ kind: "error", message: error instanceof Error ? error.message : "上传失败" });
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
    if (!url.trim() || busy) return;
    setBusy(true);
    try {
      await ragApi.addUrl(url.trim());
      setUrl("");
      setShowUrl(false);
      notify({ kind: "success", message: "网页已加入知识库" });
      await refresh();
    } catch (error) {
      notify({ kind: "error", message: error instanceof Error ? error.message : "网页导入失败" });
    } finally {
      setBusy(false);
    }
  }

  async function removeDocument(document: DocumentItem) {
    if (!window.confirm(`从知识库移除“${document.name}”？`)) return;
    try {
      await ragApi.remove(document.id);
      setDocuments((items) => items.filter((item) => item.id !== document.id));
      notify({ kind: "success", message: "资料已移除" });
    } catch (error) {
      notify({ kind: "error", message: error instanceof Error ? error.message : "删除失败" });
    }
  }

  const servicesReady = health?.status === "ok";

  return (
    <aside className="knowledge-panel" aria-label="知识库管理">
      <div className="brand">
        <div className="brand__mark" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <div>
          <div className="brand__name">知舟</div>
          <div className="brand__caption">RAG WORKSPACE</div>
        </div>
      </div>

      <div className="knowledge-heading">
        <div>
          <p className="eyebrow">KNOWLEDGE</p>
          <h2>知识库</h2>
        </div>
        <div className="knowledge-heading__actions">
          <Link className="icon-button" href="/settings" aria-label="模型与检索配置">
            <Settings2 size={16} />
          </Link>
          <button className="icon-button" type="button" onClick={() => void refresh()} aria-label="刷新知识库">
            <RefreshCw size={16} className={loading ? "spin" : ""} />
          </button>
        </div>
      </div>

      <div
        className={`dropzone ${dragging ? "dropzone--active" : ""}`}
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
        <div className="dropzone__icon">{busy ? <LoaderCircle className="spin" size={21} /> : <UploadCloud size={21} />}</div>
        <div>
          <strong>{busy ? "正在解析并建立索引…" : "拖入资料，或点击上传"}</strong>
          <span>PDF、DOCX、Markdown、TXT 等 · 最大 {config?.max_upload_mb ?? 15} MB</span>
        </div>
        <button type="button" onClick={() => fileInput.current?.click()} disabled={busy} aria-label="选择文件">
          <Plus size={16} />
        </button>
      </div>

      <button className="url-toggle" type="button" onClick={() => setShowUrl((value) => !value)}>
        <Link2 size={15} />
        从网页导入
        <ChevronDown size={14} className={showUrl ? "rotate" : ""} />
      </button>
      {showUrl && (
        <form className="url-form" onSubmit={submitUrl}>
          <label htmlFor="source-url" className="sr-only">网页地址</label>
          <input
            id="source-url"
            type="url"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="https://example.com/article"
            required
          />
          <button type="submit" disabled={busy} aria-label="导入网页">
            {busy ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />}
          </button>
        </form>
      )}

      <div className="document-count">
        <span>已索引资料</span>
        <span>{documents.length}</span>
      </div>

      <div className="document-list">
        {loading ? (
          <div className="document-empty"><LoaderCircle className="spin" size={18} />读取知识库…</div>
        ) : documents.length === 0 ? (
          <div className="document-empty">
            <FileText size={25} />
            <strong>知识库还是空的</strong>
            <span>先上传一份资料，再开始提问</span>
          </div>
        ) : (
          documents.map((document) => (
            <article className="document-card" key={document.id}>
              <div className={`document-card__icon document-card__icon--${document.kind}`}>
                {document.kind === "url" ? <Globe2 size={16} /> : <FileText size={16} />}
              </div>
              <div className="document-card__body">
                {document.kind === "url" && document.source_url ? (
                  <a href={document.source_url} target="_blank" rel="noreferrer" title={document.name}>
                    {document.name} <ExternalLink size={11} />
                  </a>
                ) : (
                  <a href={`/backend/documents/${encodeURIComponent(document.id)}/download`} title={document.name}>
                    {document.name}
                  </a>
                )}
                <span>{formatBytes(document.size)} · {formatDate(document.created_at)}</span>
              </div>
              <button
                className="document-card__delete"
                type="button"
                onClick={() => void removeDocument(document)}
                aria-label={`删除 ${document.name}`}
              >
                <Trash2 size={14} />
              </button>
            </article>
          ))
        )}
      </div>

      <div className="panel-footer">
        <StatusDot ready={servicesReady} label={servicesReady ? "服务就绪" : "检查服务配置"} />
        <div className="model-summary">
          <span>生成</span><strong>{config?.model ?? "未配置"}</strong>
          <span>检索</span><strong>{config?.embedding_model ?? "未配置"}</strong>
        </div>
      </div>

      {toast && (
        <div className={`toast toast--${toast.kind}`} role="status">
          {toast.kind === "success" ? <Check size={16} /> : <X size={16} />}
          <span>{toast.message}</span>
          <button type="button" onClick={() => setToast(null)} aria-label="关闭提示"><X size={14} /></button>
        </div>
      )}
    </aside>
  );
}
