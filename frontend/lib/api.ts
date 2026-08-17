import type {
  ConnectionTestResult,
  DocumentItem,
  DocumentList,
  Health,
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

export const ragApi = {
  getDocuments: () => request<DocumentList>("/backend/documents"),
  getConfig: () => request<PublicConfig>("/backend/config"),
  getHealth: () => request<Health>("/backend/health"),
  getSettings: () => request<RuntimeSettings>("/backend/settings"),
  saveSettings: (settings: RuntimeSettingsUpdate) =>
    request<RuntimeSettings>("/backend/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(settings),
    }),
  testComponent: (component: ConnectionTestResult["component"]) =>
    request<ConnectionTestResult>(`/backend/settings/test/${component}`, { method: "POST" }),
  upload: (files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<DocumentItem[]>("/backend/documents", { method: "POST", body: form });
  },
  addUrl: (url: string) =>
    request<DocumentItem>("/backend/documents/url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }),
  remove: (id: string) => request<void>(`/backend/documents/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
