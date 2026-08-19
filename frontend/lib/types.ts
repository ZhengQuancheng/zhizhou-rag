export type DocumentItem = {
  id: string;
  name: string;
  kind: "file" | "url";
  status: "processing" | "completed" | "failed" | string;
  size?: number | null;
  created_at?: number | null;
  source_url?: string | null;
  error?: string | null;
};

export type DocumentList = {
  items: DocumentItem[];
  total: number;
};

export type KnowledgeBase = {
  id: string;
  name: string;
  description: string;
  created_at: string;
  updated_at: string;
  document_count: number;
  conversation_count: number;
};

export type ConversationRole = "user" | "assistant";

export type ConversationMessage = {
  id: string;
  role: ConversationRole;
  content: string;
};

export type Conversation = {
  id: string;
  knowledge_base_id: string;
  title: string;
  messages: ConversationMessage[];
  created_at: string;
  updated_at: string;
};

export type ConversationSummary = {
  id: string;
  knowledge_base_id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
};

export type PublicConfig = {
  app_name: string;
  model: string;
  embedding_model: string;
  reranker_model: string;
  max_upload_mb: number;
  supported_extensions: string[];
  credentials: Record<string, boolean>;
};

export type Health = {
  status: "ok" | "degraded";
  services: Record<string, string>;
};

export type RuntimeSettings = {
  main_model_base_url: string;
  main_model_id: string;
  embedding_base_url: string;
  embedding_model_id: string;
  embedding_dimensions: number;
  embedding_send_dimensions: boolean;
  reranker_base_url: string;
  reranker_model_id: string;
  retrieval_candidates: number;
  reranker_top_n: number;
  chunk_size: number;
  credentials: Record<string, boolean>;
  document_count: number;
  embedding_locked: boolean;
};

export type RuntimeSettingsUpdate = Omit<
  RuntimeSettings,
  "credentials" | "document_count" | "embedding_locked"
> & {
  main_model_api_key?: string | null;
  embedding_api_key?: string | null;
  reranker_api_key?: string | null;
};

export type ConnectionTestResult = {
  component: "main_model" | "embedding" | "reranker";
  ok: boolean;
  message: string;
  latency_ms: number;
};
