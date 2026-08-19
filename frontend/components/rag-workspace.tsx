"use client";

import {
  UseAgentUpdate,
  useAgent,
  useCopilotKit,
} from "@copilotkit/react-core/v2";
import {
  BookOpenText,
  Check,
  ChevronLeft,
  Database,
  Layers,
  LoaderCircle,
  Menu,
  MessageSquarePlus,
  MessageSquareText,
  PanelRight,
  Pencil,
  Plus,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { KeyboardEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { SourcePanel } from "@/components/knowledge-panel";
import { MarkdownMessage } from "@/components/markdown-message";
import { conversationApi, knowledgeBaseApi, systemApi } from "@/lib/api";
import type {
  ConversationMessage,
  ConversationSummary,
  Health,
  KnowledgeBase,
  PublicConfig,
} from "@/lib/types";

type Toast = { kind: "success" | "error"; message: string } | null;
type AgentMessage = { id?: string; role?: string; content?: unknown };

const STARTERS = [
  "归纳这个知识库的核心内容，按主题组织并标注来源。",
  "知识库中有哪些关键结论、数字或决策？逐条列出并引用出处。",
  "比较不同资料对同一主题的观点，指出一致与冲突之处。",
];

function extractText(content: unknown): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((part) => {
        if (typeof part === "string") return part;
        if (part && typeof part === "object" && "text" in part) return String(part.text ?? "");
        return "";
      })
      .join("");
  }
  if (content && typeof content === "object" && "text" in content) {
    return String((content as { text?: unknown }).text ?? "");
  }
  return "";
}

function visibleMessages(messages: readonly AgentMessage[]): ConversationMessage[] {
  return messages
    .filter((message) => message.role === "user" || message.role === "assistant")
    .map((message) => ({
      id: message.id ?? crypto.randomUUID(),
      role: message.role === "user" ? ("user" as const) : ("assistant" as const),
      content: extractText(message.content),
    }))
    .filter((message) => message.content.trim());
}

export function RagWorkspace() {
  const { copilotkit } = useCopilotKit();
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([]);
  const [currentBaseId, setCurrentBaseId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [currentConversationId, setCurrentConversationId] = useState<string | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [prompt, setPrompt] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyLabel, setBusyLabel] = useState<string | null>(null);
  const [toast, setToast] = useState<Toast>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const threadRef = useRef<HTMLDivElement | null>(null);
  const runningRef = useRef(false);

  const { agent, isReady } = useAgent({
    agentId: `rag_agent_${currentConversationId ?? "bootstrap"}`,
    runtimeAgentId: "rag_agent",
    threadId: currentConversationId ?? "rag-bootstrap",
    updates: [UseAgentUpdate.OnMessagesChanged, UseAgentUpdate.OnRunStatusChanged],
    throttleMs: 45,
  });
  type AgentMessageList = Parameters<typeof agent.setMessages>[0];

  const notify = useCallback((kind: "success" | "error", message: string) => {
    setToast({ kind, message });
    window.setTimeout(() => setToast(null), 4200);
  }, []);

  // Clearing the thread first keeps the loader from asking the new base for the old base's chat.
  const selectKnowledgeBase = useCallback((baseId: string | null) => {
    setCurrentConversationId(null);
    setConversations([]);
    setCurrentBaseId(baseId);
  }, []);

  // A stable identity matters: the source panel refetches whenever this callback changes.
  const syncDocumentCount = useCallback(
    (total: number) => {
      setKnowledgeBases((items) =>
        items.map((item) => (item.id === currentBaseId ? { ...item, document_count: total } : item))
      );
    },
    [currentBaseId]
  );

  const currentBase = useMemo(
    () => knowledgeBases.find((item) => item.id === currentBaseId) ?? null,
    [knowledgeBases, currentBaseId]
  );
  const currentConversation = useMemo(
    () => conversations.find((item) => item.id === currentConversationId) ?? null,
    [conversations, currentConversationId]
  );

  const timeline = (agent.messages as AgentMessage[])
    .map((message, index) => ({ message, index, content: extractText(message.content) }))
    .filter(
      ({ message, content }) =>
        (message.role === "user" || message.role === "assistant") && content.trim()
    );

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      try {
        const [configData, healthData, bases] = await Promise.all([
          systemApi.config(),
          systemApi.health(),
          knowledgeBaseApi.list(),
        ]);
        if (!active) return;
        setConfig(configData);
        setHealth(healthData);
        if (bases.length) {
          setKnowledgeBases(bases);
          setCurrentBaseId(bases[0].id);
        } else {
          const created = await knowledgeBaseApi.create("我的知识库", "默认知识库");
          if (!active) return;
          setKnowledgeBases([created]);
          setCurrentBaseId(created.id);
        }
      } catch (error) {
        if (!active) return;
        notify("error", error instanceof Error ? error.message : "工作台初始化失败");
      } finally {
        if (active) setLoading(false);
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, [notify]);

  // Every knowledge base keeps its own chat list; opening one always lands on a usable thread.
  useEffect(() => {
    if (!currentBaseId) return;
    let active = true;
    async function loadConversations(baseId: string) {
      try {
        const existing = await conversationApi.list(baseId);
        if (!active) return;
        if (existing.length) {
          setConversations(existing);
          setCurrentConversationId(existing[0].id);
          return;
        }
        const created = await conversationApi.create(baseId);
        if (!active) return;
        setConversations([
          {
            id: created.id,
            knowledge_base_id: created.knowledge_base_id,
            title: created.title,
            message_count: 0,
            created_at: created.created_at,
            updated_at: created.updated_at,
          },
        ]);
        setCurrentConversationId(created.id);
      } catch (error) {
        if (!active) return;
        notify("error", error instanceof Error ? error.message : "对话列表加载失败");
      }
    }
    void loadConversations(currentBaseId);
    return () => {
      active = false;
    };
  }, [currentBaseId, notify]);

  useEffect(() => {
    if (!currentBaseId || !currentConversationId) return;
    let active = true;
    async function loadMessages(baseId: string, conversationId: string) {
      try {
        const conversation = await conversationApi.get(baseId, conversationId);
        if (!active) return;
        agent.setMessages(conversation.messages as AgentMessageList);
      } catch {
        if (active) agent.setMessages([] as AgentMessageList);
      }
    }
    void loadMessages(currentBaseId, currentConversationId);
    return () => {
      active = false;
    };
  }, [agent, currentBaseId, currentConversationId]);

  useEffect(() => {
    const node = threadRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [agent.messages, agent.isRunning]);

  useEffect(() => {
    runningRef.current = agent.isRunning;
  }, [agent.isRunning]);

  useEffect(() => {
    return () => {
      if (runningRef.current) agent.abortRun();
    };
  }, [agent]);

  async function refreshKnowledgeBases() {
    try {
      setKnowledgeBases(await knowledgeBaseApi.list());
    } catch {
      // The sidebar keeps the last known list; the next action reports any real failure.
    }
  }

  async function createKnowledgeBase() {
    const name = window.prompt("知识库名称", "新知识库")?.trim();
    if (!name) return;
    setBusyLabel("创建知识库");
    try {
      const created = await knowledgeBaseApi.create(name);
      setKnowledgeBases((items) => [created, ...items]);
      selectKnowledgeBase(created.id);
      setSidebarOpen(false);
      notify("success", `知识库“${created.name}”已创建`);
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "创建失败");
    } finally {
      setBusyLabel(null);
    }
  }

  async function renameKnowledgeBase(record: KnowledgeBase) {
    const name = window.prompt("知识库名称", record.name)?.trim();
    if (!name || name === record.name) return;
    try {
      const updated = await knowledgeBaseApi.update(record.id, { name });
      setKnowledgeBases((items) => items.map((item) => (item.id === record.id ? updated : item)));
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "重命名失败");
    }
  }

  async function deleteKnowledgeBase(record: KnowledgeBase) {
    const confirmed = window.confirm(
      `删除知识库“${record.name}”？\n\n其中的 ${record.document_count} 份资料、全部向量、${record.conversation_count} 个对话和原文件都会被永久清除，且无法恢复。`
    );
    if (!confirmed) return;
    setBusyLabel("删除知识库");
    try {
      await knowledgeBaseApi.remove(record.id);
      const remaining = knowledgeBases.filter((item) => item.id !== record.id);
      setKnowledgeBases(remaining);
      if (currentBaseId === record.id) {
        selectKnowledgeBase(remaining[0]?.id ?? null);
        if (!remaining.length) {
          const created = await knowledgeBaseApi.create("我的知识库", "默认知识库");
          setKnowledgeBases([created]);
          selectKnowledgeBase(created.id);
        }
      }
      notify("success", "知识库及其全部数据已清除");
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "删除失败");
    } finally {
      setBusyLabel(null);
    }
  }

  async function createConversation() {
    if (!currentBaseId) return;
    try {
      const created = await conversationApi.create(currentBaseId);
      setConversations((items) => [
        {
          id: created.id,
          knowledge_base_id: created.knowledge_base_id,
          title: created.title,
          message_count: 0,
          created_at: created.created_at,
          updated_at: created.updated_at,
        },
        ...items,
      ]);
      setCurrentConversationId(created.id);
      setPrompt("");
      setSidebarOpen(false);
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "新建对话失败");
    }
  }

  async function renameConversation(conversation: ConversationSummary) {
    const title = window.prompt("对话名称", conversation.title)?.trim();
    if (!title || title === conversation.title || !currentBaseId) return;
    try {
      await conversationApi.update(currentBaseId, conversation.id, { title });
      setConversations((items) =>
        items.map((item) => (item.id === conversation.id ? { ...item, title } : item))
      );
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "重命名失败");
    }
  }

  async function deleteConversation(conversation: ConversationSummary) {
    if (!currentBaseId) return;
    if (!window.confirm(`删除对话“${conversation.title}”？该对话的历史会被清除。`)) return;
    try {
      await conversationApi.remove(currentBaseId, conversation.id);
      const remaining = conversations.filter((item) => item.id !== conversation.id);
      setConversations(remaining);
      if (currentConversationId === conversation.id) {
        if (remaining.length) {
          setCurrentConversationId(remaining[0].id);
        } else {
          await createConversation();
        }
      }
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "删除失败");
    }
  }

  async function submitPrompt(text?: string) {
    const question = (text ?? prompt).trim();
    if (!question || agent.isRunning || !currentBaseId || !currentConversationId) return;
    if (!isReady) {
      notify("error", "AG-UI 智能体仍在连接，请稍后重试。");
      return;
    }
    const baseId = currentBaseId;
    const conversationId = currentConversationId;
    const nextTitle =
      currentConversation && currentConversation.title === "新对话"
        ? question.replace(/[#*`]/g, "").slice(0, 24)
        : currentConversation?.title;

    setPrompt("");
    agent.addMessage({ id: crypto.randomUUID(), role: "user", content: question });
    if (nextTitle && nextTitle !== currentConversation?.title) {
      setConversations((items) =>
        items.map((item) => (item.id === conversationId ? { ...item, title: nextTitle } : item))
      );
    }

    try {
      await copilotkit.runAgent({ agent });
      await conversationApi.update(baseId, conversationId, {
        title: nextTitle,
        messages: visibleMessages(agent.messages as AgentMessage[]),
      });
      void refreshKnowledgeBases();
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "智能体生成失败");
    }
  }

  function composerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      void submitPrompt();
    }
  }

  if (loading) {
    return (
      <main className="loading-screen">
        <div className="brand__mark" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <LoaderCircle className="spin" size={18} />
        <span>正在建立知识库工作台</span>
      </main>
    );
  }

  const servicesReady = health?.status === "ok";

  return (
    <main
      className={`workspace${sidebarOpen ? " workspace--sidebar" : ""}${
        sourcesOpen ? " workspace--sources" : ""
      }`}
    >
      <aside className="library">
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
          <button className="mobile-close" onClick={() => setSidebarOpen(false)} aria-label="关闭侧栏">
            <X size={16} />
          </button>
        </div>

        <button className="library__new" type="button" onClick={() => void createKnowledgeBase()} disabled={Boolean(busyLabel)}>
          <Plus size={15} /> 新建知识库
        </button>

        <div className="library__label">
          <Layers size={12} /> 知识库
        </div>
        <nav className="base-list" aria-label="知识库列表">
          {knowledgeBases.map((record) => (
            <div
              className={`base-item${record.id === currentBaseId ? " base-item--active" : ""}`}
              key={record.id}
            >
              <button
                className="base-item__main"
                type="button"
                onClick={() => {
                  if (!agent.isRunning) selectKnowledgeBase(record.id);
                }}
                disabled={agent.isRunning}
              >
                <Database size={14} />
                <span>
                  <strong>{record.name}</strong>
                  <small>
                    {record.document_count} 份资料 · {record.conversation_count} 个对话
                  </small>
                </span>
              </button>
              <div className="base-item__actions">
                <button type="button" onClick={() => void renameKnowledgeBase(record)} aria-label="重命名知识库">
                  <Pencil size={12} />
                </button>
                <button type="button" onClick={() => void deleteKnowledgeBase(record)} aria-label="删除知识库">
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          ))}
        </nav>

        <div className="library__label library__label--split">
          <span>
            <MessageSquareText size={12} /> 当前知识库的对话
          </span>
          <button type="button" onClick={() => void createConversation()} aria-label="新建对话">
            <MessageSquarePlus size={14} />
          </button>
        </div>
        <nav className="chat-list" aria-label="对话列表">
          {conversations.length === 0 ? (
            <p className="chat-list__empty">还没有对话</p>
          ) : (
            conversations.map((conversation) => (
              <div
                className={`chat-item${
                  conversation.id === currentConversationId ? " chat-item--active" : ""
                }`}
                key={conversation.id}
              >
                <button
                  className="chat-item__main"
                  type="button"
                  onClick={() => {
                    if (!agent.isRunning) {
                      setCurrentConversationId(conversation.id);
                      setSidebarOpen(false);
                    }
                  }}
                  disabled={agent.isRunning}
                >
                  <span>{conversation.title}</span>
                </button>
                <div className="chat-item__actions">
                  <button type="button" onClick={() => void renameConversation(conversation)} aria-label="重命名对话">
                    <Pencil size={11} />
                  </button>
                  <button type="button" onClick={() => void deleteConversation(conversation)} aria-label="删除对话">
                    <Trash2 size={11} />
                  </button>
                </div>
              </div>
            ))
          )}
        </nav>

        <div className="library__footer">
          <Link href="/settings">
            <Settings2 size={14} /> 模型与检索配置
          </Link>
          <div className={`health-row${servicesReady ? " health-row--ready" : ""}`}>
            <span className="health-dot" />
            <div>
              <strong>{servicesReady ? "服务就绪" : "检查服务配置"}</strong>
              <small>{config?.model ?? "未配置"}</small>
            </div>
          </div>
        </div>
      </aside>

      <section className="chat-shell" aria-label="知识库问答">
        <header className="chat-header">
          <button className="mobile-menu" onClick={() => setSidebarOpen(true)} aria-label="打开侧栏">
            <Menu size={16} />
          </button>
          <div className="chat-header__title">
            <p className="eyebrow">GROUNDED ANSWERS</p>
            <h1>{currentConversation?.title ?? "与知识库对话"}</h1>
          </div>
          <div className="chat-header__meta">
            <span>
              <ShieldCheck size={14} /> 基于资料回答
            </span>
            <span>
              <BookOpenText size={14} /> 自动引用来源
            </span>
            <button className="mobile-menu" onClick={() => setSourcesOpen(true)} aria-label="打开资料面板">
              <PanelRight size={16} />
            </button>
          </div>
        </header>

        <div className="chat-thread" ref={threadRef}>
          {timeline.length === 0 ? (
            <div className="chat-empty">
              <div className="chat-empty__orbit">
                <Sparkles size={22} />
              </div>
              <h2>
                在「{currentBase?.name ?? "知识库"}」中提问，
                <br />
                我只依据这里的资料回答。
              </h2>
              <p>先在右侧上传文件或导入网页，答案会经过向量检索与重排，并在结论后标注来源编号。</p>
              <div className="chat-empty__starters">
                {STARTERS.map((starter) => (
                  <button key={starter} type="button" onClick={() => void submitPrompt(starter)}>
                    {starter}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="chat-messages">
              {timeline.map(({ message, index, content }) => (
                <article
                  className={`message message--${message.role}`}
                  key={`${message.id ?? message.role}-${index}`}
                >
                  <div className="message__avatar">
                    {message.role === "user" ? "你" : <Sparkles size={14} />}
                  </div>
                  <div className="message__body">
                    <div className="message__label">{message.role === "user" ? "你" : "知舟"}</div>
                    {message.role === "assistant" ? (
                      <MarkdownMessage>{content}</MarkdownMessage>
                    ) : (
                      <p>{content}</p>
                    )}
                  </div>
                </article>
              ))}
              {agent.isRunning && (
                <div className="thinking">
                  <span />
                  <span />
                  <span />
                  正在检索知识库并生成答案
                </div>
              )}
            </div>
          )}
        </div>

        <div className="composer-area">
          {busyLabel && (
            <div className="busy-label">
              <LoaderCircle className="spin" size={12} /> {busyLabel}
            </div>
          )}
          <div className="composer">
            <textarea
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={composerKeyDown}
              placeholder={`向「${currentBase?.name ?? "知识库"}」提问…`}
              rows={1}
            />
            {agent.isRunning ? (
              <button
                className="send-button send-button--stop"
                type="button"
                onClick={() => agent.abortRun()}
                aria-label="停止生成"
              >
                <Square size={14} />
              </button>
            ) : (
              <button
                className="send-button"
                type="button"
                onClick={() => void submitPrompt()}
                disabled={!prompt.trim()}
                aria-label="发送"
              >
                <Send size={14} />
              </button>
            )}
          </div>
          <div className="composer-hint">
            <span>Ctrl / ⌘ + Enter 发送</span>
            <span>答案依据知识库资料 · 仍请复核关键结论</span>
          </div>
        </div>
      </section>

      <div className="sources-mobile-head">
        <button type="button" onClick={() => setSourcesOpen(false)}>
          <ChevronLeft size={14} /> 返回
        </button>
      </div>
      <SourcePanel
        knowledgeBaseId={currentBaseId}
        knowledgeBaseName={currentBase?.name ?? "知识库"}
        config={config}
        onNotify={notify}
        onDocumentsChanged={syncDocumentCount}
      />

      {(sidebarOpen || sourcesOpen) && (
        <button
          className="scrim"
          type="button"
          aria-label="关闭面板"
          onClick={() => {
            setSidebarOpen(false);
            setSourcesOpen(false);
          }}
        />
      )}

      {toast && (
        <div className={`toast toast--${toast.kind}`} role="status">
          {toast.kind === "success" ? <Check size={15} /> : <X size={15} />}
          <span>{toast.message}</span>
          <button type="button" onClick={() => setToast(null)} aria-label="关闭提示">
            <X size={13} />
          </button>
        </div>
      )}
    </main>
  );
}
