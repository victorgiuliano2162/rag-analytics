export type UserRole = "admin" | "suporte" | "cliente";
export type PromptProfile = "cliente" | "suporte";
export type Visibility = "public" | "internal";
export type SourceKind = "local" | "s3" | "gcs";

export interface ProjectOut {
  id: number;
  slug: string;
  name: string;
  description: string;
  is_active: boolean;
  source_kind: SourceKind;
  public_docs_count: number;
  internal_docs_count: number;
  last_ingested_at: string | null;
}

export interface UserMeOut {
  id: number;
  email: string;
  name: string;
  role: UserRole;
  projects: ProjectOut[];
}

export interface SourceImageRef {
  url: string;
  alt: string;
}

export interface SourceItem {
  n: number;
  chunk_id: number;
  doc_id: number;
  title: string;
  doc: string;
  source_type: string;
  visibility: Visibility;
  snippet: string;
  score: number;
  cosine_sim: number;
  images: SourceImageRef[];
}

export interface DiagramItem {
  chunk_id: number;
  title: string;
  mermaid: string;
}

export interface ChatDoneMetrics {
  provider: string;
  model: string;
  ttft_ms: number | null;
  total_ms: number | null;
}

export interface ChatDoneEvent {
  query_id: number;
  used: number[];
  abstained: boolean;
  short_circuited: boolean;
  profile: PromptProfile;
  metrics: ChatDoneMetrics;
}

export interface ChunkDetailOut {
  id: number;
  project_slug: string;
  doc_key: string;
  doc_title: string;
  ordinal: number;
  heading_path: string;
  source_type: string;
  visibility: Visibility;
  content: string;
  metadata: Record<string, unknown>;
}

export interface DocumentOut {
  id: number;
  doc_key: string;
  title: string;
  source_path: string;
  source_type: string;
  visibility: Visibility;
  chunk_count: number;
  ingested_at: string;
}

export interface UserOut {
  id: number;
  email: string;
  name: string;
  role: UserRole;
  is_active: boolean;
  project_slugs: string[];
  created_at: string;
  last_login_at: string | null;
}

export interface GeminiSettingsOut {
  configured: boolean;
  source: "db" | "env" | "none";
  key_hint: string;
  model: string;
  updated_at: string | null;
  updated_by_email: string | null;
}

export interface ProjectSourceOut {
  project_slug: string;
  source_kind: SourceKind;
  source_config: Record<string, unknown>;
  credentials_configured: boolean;
  credentials_hint: string;
  updated_at: string | null;
  updated_by_email: string | null;
}

export interface ReindexStatusOut {
  project_slug: string;
  status: "idle" | "running" | "completed" | "failed";
  started_at: string | null;
  finished_at: string | null;
  ingested_docs: number;
  total_chunks: number;
  error: string | null;
}

export interface AuditLogOut {
  id: number;
  created_at: string;
  actor_email: string | null;
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
}

export interface AnalyticsOverview {
  total_queries: number;
  unique_users: number;
  abstention_rate: number;
  error_rate: number;
  positive_feedback: number;
  negative_feedback: number;
  approval_rate: number | null;
  p50_ttft_ms: number | null;
  p50_total_ms: number | null;
  by_project: Array<{ slug: string; name: string; count: number }>;
  by_role: Array<{ role: string; count: number }>;
  by_provider: Array<{ provider: string; count: number }>;
}

export interface WordCloudItem {
  term: string;
  frequency: number;
  abstained_count: number;
  negative_count: number;
}

export interface QuestionSample {
  query_id: number;
  question: string;
  project_slug: string;
  user_role: string;
  abstained: boolean;
  feedback: number | null;
  created_at: string;
}

export interface QuestionSegment {
  cluster_id: number;
  representative_question: string;
  count: number;
  share_pct: number;
  abstention_rate: number;
  negative_feedback_rate: number;
  positive_feedback_rate: number;
  top_projects: string[];
  role_breakdown: Record<string, number>;
  sample_questions: QuestionSample[];
}

export interface TimeSeriesPoint {
  bucket: string;
  total: number;
  abstained: number;
  errors: number;
  p50_total_ms: number | null;
}

export interface TopDocumentItem {
  doc_key: string;
  title: string;
  visibility: string;
  project_slug: string;
  citations: number;
}

export interface QueryLogItem {
  id: number;
  created_at: string;
  project_slug: string;
  user_role: string;
  prompt_profile: string;
  question: string;
  provider: string | null;
  model: string | null;
  ttft_ms: number | null;
  total_ms: number | null;
  abstained: boolean;
  error_code: string | null;
  feedback: number | null;
  feedback_comment: string | null;
}
