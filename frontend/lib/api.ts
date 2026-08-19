import type {
  ConnectionTestResult,
  Conversation,
  ConversationMessage,
  ConversationSummary,
  DocumentItem,
  DocumentList,
  Health,
  KnowledgeBase,
  PublicConfig,
  RuntimeSettings,
  RuntimeSettingsUpdate,
} from "@/lib/types";

async function parseError(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: string };
    return payload.detail ?? `请求失败（${response.status}）`;
  } catch {
    return `请求失败（${response.status}）`;
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { ...init, cache: "no-store" });
  if (!response.ok) throw new Error(await parseError(response));
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function json(body: unknown): RequestInit {
  return { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

const base = (knowledgeBaseId: string) =>
  `/backend/knowledge-bases/${encodeURIComponent(knowledgeBaseId)}`;

export function documentDownloadUrl(knowledgeBaseId: string, documentId: string): string {
  return `${base(knowledgeBaseId)}/documents/${encodeURIComponent(documentId)}/download`;
}

export const systemApi = {
  config: () => request<PublicConfig>("/backend/config"),
  health: () => request<Health>("/backend/health"),
  settings: () => request<RuntimeSettings>("/backend/settings"),
  saveSettings: (settings: RuntimeSettingsUpdate) =>
    request<RuntimeSettings>("/backend/settings", { method: "PUT", ...json(settings) }),
  testComponent: (component: ConnectionTestResult["component"]) =>
    request<ConnectionTestResult>(`/backend/settings/test/${component}`, { method: "POST" }),
};

export const knowledgeBaseApi = {
  list: () => request<KnowledgeBase[]>("/backend/knowledge-bases"),
  create: (name: string, description = "") =>
    request<KnowledgeBase>("/backend/knowledge-bases", {
      method: "POST",
      ...json({ name, description }),
    }),
  update: (id: string, patch: { name?: string; description?: string }) =>
    request<KnowledgeBase>(base(id), { method: "PUT", ...json(patch) }),
  remove: (id: string) => request<void>(base(id), { method: "DELETE" }),
};

export const documentApi = {
  list: (knowledgeBaseId: string) => request<DocumentList>(`${base(knowledgeBaseId)}/documents`),
  upload: (knowledgeBaseId: string, files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<DocumentItem[]>(`${base(knowledgeBaseId)}/documents`, {
      method: "POST",
      body: form,
    });
  },
  addUrl: (knowledgeBaseId: string, url: string) =>
    request<DocumentItem>(`${base(knowledgeBaseId)}/documents/url`, {
      method: "POST",
      ...json({ url }),
    }),
  remove: (knowledgeBaseId: string, documentId: string) =>
    request<void>(`${base(knowledgeBaseId)}/documents/${encodeURIComponent(documentId)}`, {
      method: "DELETE",
    }),
};

export const conversationApi = {
  list: (knowledgeBaseId: string) =>
    request<ConversationSummary[]>(`${base(knowledgeBaseId)}/conversations`),
  create: (knowledgeBaseId: string, title = "新对话") =>
    request<Conversation>(`${base(knowledgeBaseId)}/conversations`, {
      method: "POST",
      ...json({ title }),
    }),
  get: (knowledgeBaseId: string, conversationId: string) =>
    request<Conversation>(
      `${base(knowledgeBaseId)}/conversations/${encodeURIComponent(conversationId)}`
    ),
  update: (
    knowledgeBaseId: string,
    conversationId: string,
    patch: { title?: string; messages?: ConversationMessage[] }
  ) =>
    request<Conversation>(
      `${base(knowledgeBaseId)}/conversations/${encodeURIComponent(conversationId)}`,
      { method: "PUT", ...json(patch) }
    ),
  remove: (knowledgeBaseId: string, conversationId: string) =>
    request<void>(
      `${base(knowledgeBaseId)}/conversations/${encodeURIComponent(conversationId)}`,
      { method: "DELETE" }
    ),
};
