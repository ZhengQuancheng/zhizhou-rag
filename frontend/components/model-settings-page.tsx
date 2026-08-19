"use client";

import {
  AlertTriangle,
  ArrowLeft,
  BrainCircuit,
  Check,
  CheckCircle2,
  DatabaseZap,
  Eye,
  EyeOff,
  KeyRound,
  ListFilter,
  LoaderCircle,
  RotateCcw,
  Save,
  Server,
  SlidersHorizontal,
  Sparkles,
  TestTube2,
  X,
} from "lucide-react";
import Link from "next/link";
import { FormEvent, ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import { systemApi } from "@/lib/api";
import type { ConnectionTestResult, RuntimeSettings, RuntimeSettingsUpdate } from "@/lib/types";

type TestComponent = ConnectionTestResult["component"];
type Notice = { kind: "success" | "error"; message: string } | null;

const EMPTY_FORM: RuntimeSettingsUpdate = {
  main_model_base_url: "https://api.deepseek.com",
  main_model_id: "deepseek-v4-flash",
  embedding_base_url: "https://api.siliconflow.cn/v1/embeddings",
  embedding_model_id: "BAAI/bge-m3",
  embedding_dimensions: 1024,
  embedding_send_dimensions: false,
  reranker_base_url: "https://api.siliconflow.cn/v1/rerank",
  reranker_model_id: "BAAI/bge-reranker-v2-m3",
  retrieval_candidates: 12,
  reranker_top_n: 6,
  chunk_size: 1800,
  main_model_api_key: null,
  embedding_api_key: null,
  reranker_api_key: null,
};

function toForm(settings: RuntimeSettings): RuntimeSettingsUpdate {
  return {
    main_model_base_url: settings.main_model_base_url,
    main_model_id: settings.main_model_id,
    embedding_base_url: settings.embedding_base_url,
    embedding_model_id: settings.embedding_model_id,
    embedding_dimensions: settings.embedding_dimensions,
    embedding_send_dimensions: settings.embedding_send_dimensions,
    reranker_base_url: settings.reranker_base_url,
    reranker_model_id: settings.reranker_model_id,
    retrieval_candidates: settings.retrieval_candidates,
    reranker_top_n: settings.reranker_top_n,
    chunk_size: settings.chunk_size,
    main_model_api_key: null,
    embedding_api_key: null,
    reranker_api_key: null,
  };
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="settings-field">
      <span className="settings-field__label">{label}</span>
      {children}
      {hint && <span className="settings-field__hint">{hint}</span>}
    </label>
  );
}

function SecretInput({
  value,
  onChange,
  configured,
  id,
}: {
  value: string;
  onChange: (value: string) => void;
  configured: boolean;
  id: string;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="secret-input">
      <KeyRound size={15} aria-hidden="true" />
      <input
        id={id}
        type={visible ? "text" : "password"}
        autoComplete="new-password"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={configured ? "已安全配置 · 留空保持不变" : "输入 API Key"}
      />
      <button
        type="button"
        onClick={() => setVisible((current) => !current)}
        aria-label={visible ? "隐藏 API Key" : "显示 API Key"}
      >
        {visible ? <EyeOff size={15} /> : <Eye size={15} />}
      </button>
    </div>
  );
}

function TestButton({
  component,
  dirty,
  testing,
  result,
  onTest,
}: {
  component: TestComponent;
  dirty: boolean;
  testing: boolean;
  result?: ConnectionTestResult;
  onTest: (component: TestComponent) => void;
}) {
  return (
    <div className="connection-test">
      {result && (
        <span className="connection-test__result">
          <CheckCircle2 size={13} /> {result.message} · {result.latency_ms} ms
        </span>
      )}
      <button
        className="test-button"
        type="button"
        disabled={dirty || testing}
        title={dirty ? "请先保存更改" : "使用当前已保存配置发送一次最小请求"}
        onClick={() => onTest(component)}
      >
        {testing ? <LoaderCircle className="spin" size={14} /> : <TestTube2 size={14} />}
        {dirty ? "保存后测试" : testing ? "测试中" : "测试连接"}
      </button>
    </div>
  );
}

export function ModelSettingsPage() {
  const [saved, setSaved] = useState<RuntimeSettings | null>(null);
  const [form, setForm] = useState<RuntimeSettingsUpdate>(EMPTY_FORM);
  const [mainModelKey, setMainModelKey] = useState("");
  const [embeddingKey, setEmbeddingKey] = useState("");
  const [rerankerKey, setRerankerKey] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState<TestComponent | null>(null);
  const [testResults, setTestResults] = useState<Partial<Record<TestComponent, ConnectionTestResult>>>({});
  const [notice, setNotice] = useState<Notice>(null);

  const load = useCallback(async () => {
    try {
      const settings = await systemApi.settings();
      setSaved(settings);
      setForm(toForm(settings));
    } catch (error) {
      setNotice({ kind: "error", message: error instanceof Error ? error.message : "配置加载失败" });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void load());
    return () => window.cancelAnimationFrame(frame);
  }, [load]);

  const dirty = useMemo(() => {
    if (!saved) return false;
    return (
      JSON.stringify(form) !== JSON.stringify(toForm(saved)) ||
      Boolean(mainModelKey.trim()) ||
      Boolean(embeddingKey.trim()) ||
      Boolean(rerankerKey.trim())
    );
  }, [embeddingKey, form, mainModelKey, rerankerKey, saved]);

  function patch<K extends keyof RuntimeSettingsUpdate>(key: K, value: RuntimeSettingsUpdate[K]) {
    setForm((current) => ({ ...current, [key]: value }));
    setTestResults({});
  }

  function reset() {
    if (!saved) return;
    setForm(toForm(saved));
    setMainModelKey("");
    setEmbeddingKey("");
    setRerankerKey("");
    setNotice(null);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setNotice(null);
    try {
      const next = await systemApi.saveSettings({
        ...form,
        main_model_api_key: mainModelKey.trim() || null,
        embedding_api_key: embeddingKey.trim() || null,
        reranker_api_key: rerankerKey.trim() || null,
      });
      setSaved(next);
      setForm(toForm(next));
      setMainModelKey("");
      setEmbeddingKey("");
      setRerankerKey("");
      setTestResults({});
      setNotice({ kind: "success", message: "配置已保存并应用到后续请求" });
    } catch (error) {
      setNotice({ kind: "error", message: error instanceof Error ? error.message : "配置保存失败" });
    } finally {
      setSaving(false);
    }
  }

  async function testConnection(component: TestComponent) {
    setTesting(component);
    setNotice(null);
    try {
      const result = await systemApi.testComponent(component);
      setTestResults((current) => ({ ...current, [component]: result }));
    } catch (error) {
      setNotice({ kind: "error", message: error instanceof Error ? error.message : "连接测试失败" });
    } finally {
      setTesting(null);
    }
  }

  if (loading) {
    return (
      <main className="settings-loading">
        <div className="brand__mark" aria-hidden="true"><span /><span /><span /></div>
        <LoaderCircle className="spin" size={19} />
        <span>正在读取运行配置…</span>
      </main>
    );
  }

  return (
    <main className="settings-page">
      <header className="settings-topbar">
        <Link href="/" className="settings-back"><ArrowLeft size={16} />返回工作台</Link>
        <div className="settings-brand">
          <div className="brand__mark" aria-hidden="true"><span /><span /><span /></div>
          <span>知舟 RAG</span>
        </div>
        <span className={`save-state ${dirty ? "save-state--dirty" : ""}`}>
          <span />{dirty ? "有未保存更改" : "配置已同步"}
        </span>
      </header>

      <form className="settings-content" onSubmit={save}>
        <section className="settings-hero">
          <div>
            <p className="eyebrow">MODEL CONTROL</p>
            <h1>模型与检索配置</h1>
            <p>三个模型独立连接各自的兼容服务。保存后立即应用到新的问答与入库请求。</p>
          </div>
          <div className="settings-hero__summary">
            <div><span>资料数量</span><strong>{saved?.document_count ?? 0}</strong></div>
            <div><span>初始召回</span><strong>{form.retrieval_candidates}</strong></div>
            <div><span>最终上下文</span><strong>{form.reranker_top_n}</strong></div>
          </div>
        </section>

        {notice && (
          <div className={`settings-notice settings-notice--${notice.kind}`} role="status">
            {notice.kind === "success" ? <Check size={16} /> : <AlertTriangle size={16} />}
            <span>{notice.message}</span>
            <button type="button" onClick={() => setNotice(null)} aria-label="关闭提示"><X size={14} /></button>
          </div>
        )}

        <section className="settings-card settings-card--accent-main">
          <div className="settings-card__header">
            <div className="settings-card__title">
              <span className="settings-card__icon"><BrainCircuit size={20} /></span>
              <div><p>GENERATION</p><h2>主模型</h2><span>负责理解问题并基于检索上下文生成最终答案</span></div>
            </div>
            <div className="provider-state">
              <span className={saved?.credentials.main_model ? "provider-state--ready" : "provider-state--missing"} />
              {saved?.credentials.main_model ? "API Key 已配置" : "API Key 未设置"}
            </div>
          </div>
          <div className="settings-grid settings-grid--three">
            <Field label="模型名称 / ID" hint="填写服务端实际暴露的模型标识">
              <div className="input-shell"><Sparkles size={15} /><input value={form.main_model_id} onChange={(event) => patch("main_model_id", event.target.value)} required /></div>
            </Field>
            <Field label="服务地址" hint="OpenAI Chat Completions 兼容 API 的基础 URL">
              <div className="input-shell"><Server size={15} /><input type="url" value={form.main_model_base_url} onChange={(event) => patch("main_model_base_url", event.target.value)} required /></div>
            </Field>
            <Field label="API Key" hint="留空保持当前值；无需鉴权的本地服务可不填">
              <SecretInput id="main-model-key" value={mainModelKey} onChange={setMainModelKey} configured={Boolean(saved?.credentials.main_model)} />
            </Field>
          </div>
          <TestButton component="main_model" dirty={dirty} testing={testing === "main_model"} result={testResults.main_model} onTest={testConnection} />
        </section>

        <div className="settings-columns">
          <section className="settings-card settings-card--accent-embedding">
            <div className="settings-card__header">
              <div className="settings-card__title">
                <span className="settings-card__icon"><DatabaseZap size={20} /></span>
                <div><p>RETRIEVAL</p><h2>Embedding</h2><span>把文档与问题转换为可检索向量</span></div>
              </div>
              <div className="provider-state">
                <span className={saved?.credentials.embedding ? "provider-state--ready" : "provider-state--missing"} />
                {saved?.credentials.embedding ? "API Key 已配置" : "API Key 未设置"}
              </div>
            </div>
            {saved?.embedding_locked && (
              <div className="embedding-warning"><AlertTriangle size={15} /><span>知识库已有 {saved.document_count} 份资料。为避免向量不兼容，模型、地址和维度已锁定；清空资料后可修改。</span></div>
            )}
            <div className="settings-grid">
              <Field label="模型名称 / ID">
                <div className="input-shell"><Sparkles size={15} /><input value={form.embedding_model_id} disabled={saved?.embedding_locked} onChange={(event) => patch("embedding_model_id", event.target.value)} required /></div>
              </Field>
              <Field label="向量维度" hint="必须与模型实际输出完全一致">
                <div className="input-shell"><SlidersHorizontal size={15} /><input type="number" min={1} max={8192} value={form.embedding_dimensions} disabled={saved?.embedding_locked} onChange={(event) => patch("embedding_dimensions", Number(event.target.value))} required /></div>
              </Field>
              <Field label="请求维度参数" hint="部分 OpenAI 模型需要发送 dimensions；BAAI 等固定维度模型通常不需要">
                <div className="input-shell"><SlidersHorizontal size={15} /><select value={form.embedding_send_dimensions ? "true" : "false"} onChange={(event) => patch("embedding_send_dimensions", event.target.value === "true")}><option value="false">不发送 dimensions</option><option value="true">发送 dimensions</option></select></div>
              </Field>
              <Field label="完整请求地址" hint="填写 Embeddings endpoint，例如 https://api.siliconflow.cn/v1/embeddings">
                <div className="input-shell"><Server size={15} /><input type="url" value={form.embedding_base_url} disabled={saved?.embedding_locked} onChange={(event) => patch("embedding_base_url", event.target.value)} required /></div>
              </Field>
              <Field label="API Key" hint="与 Reranker 完全独立；留空保持当前值">
                <SecretInput id="embedding-key" value={embeddingKey} onChange={setEmbeddingKey} configured={Boolean(saved?.credentials.embedding)} />
              </Field>
            </div>
            <TestButton component="embedding" dirty={dirty} testing={testing === "embedding"} result={testResults.embedding} onTest={testConnection} />
          </section>

          <section className="settings-card settings-card--accent-reranker">
            <div className="settings-card__header">
              <div className="settings-card__title">
                <span className="settings-card__icon"><ListFilter size={20} /></span>
                <div><p>PRECISION</p><h2>Reranker</h2><span>对初始结果二次排序，筛选最终上下文</span></div>
              </div>
              <div className="provider-state"><span className={saved?.credentials.reranker ? "provider-state--ready" : "provider-state--missing"} />{saved?.credentials.reranker ? "API Key 已配置" : "API Key 未设置"}</div>
            </div>
            <div className="settings-grid">
              <Field label="模型名称 / ID">
                <div className="input-shell"><Sparkles size={15} /><input value={form.reranker_model_id} onChange={(event) => patch("reranker_model_id", event.target.value)} required /></div>
              </Field>
              <Field label="完整请求地址" hint="填写 Rerank endpoint，例如 https://api.cohere.com/v1/rerank">
                <div className="input-shell"><Server size={15} /><input type="url" value={form.reranker_base_url} onChange={(event) => patch("reranker_base_url", event.target.value)} required /></div>
              </Field>
              <Field label="API Key" hint="与 Embedding 完全独立；留空保持当前值">
                <SecretInput id="reranker-key" value={rerankerKey} onChange={setRerankerKey} configured={Boolean(saved?.credentials.reranker)} />
              </Field>
              <div className="settings-grid settings-grid--two-compact">
                <Field label="初始召回数量" hint="向量搜索候选数">
                  <div className="input-shell"><ListFilter size={15} /><input type="number" min={1} max={100} value={form.retrieval_candidates} onChange={(event) => patch("retrieval_candidates", Number(event.target.value))} required /></div>
                </Field>
                <Field label="重排保留数量" hint="发送给主模型的片段数">
                  <div className="input-shell"><CheckCircle2 size={15} /><input type="number" min={1} max={50} value={form.reranker_top_n} onChange={(event) => patch("reranker_top_n", Number(event.target.value))} required /></div>
                </Field>
              </div>
              <Field label="文档分块大小" hint="仅影响之后新导入的资料；建议中文资料使用 1200–2500">
                <div className="input-shell"><SlidersHorizontal size={15} /><input type="number" min={200} max={20000} step={100} value={form.chunk_size} onChange={(event) => patch("chunk_size", Number(event.target.value))} required /></div>
              </Field>
            </div>
            <TestButton component="reranker" dirty={dirty} testing={testing === "reranker"} result={testResults.reranker} onTest={testConnection} />
          </section>
        </div>

        <footer className="settings-actions">
          <div><AlertTriangle size={15} /><span>配置保存在本机 <code>data/runtime-config.json</code>，API Key 不会发送到前端。</span></div>
          <button className="reset-button" type="button" disabled={!dirty || saving} onClick={reset}><RotateCcw size={15} />撤销更改</button>
          <button className="save-button" type="submit" disabled={!dirty || saving}>{saving ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}{saving ? "正在应用…" : "保存并应用"}</button>
        </footer>
      </form>
    </main>
  );
}
