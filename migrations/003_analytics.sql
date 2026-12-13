CREATE TABLE IF NOT EXISTS query_logs (
  id                   bigserial PRIMARY KEY,
  created_at           timestamptz NOT NULL DEFAULT now(),
  project_id           integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  user_id              integer REFERENCES users(id) ON DELETE SET NULL,
  user_role            text NOT NULL CHECK (user_role IN ('admin', 'suporte', 'cliente')),
  prompt_profile       text NOT NULL CHECK (prompt_profile IN ('cliente', 'suporte')),
  question             text NOT NULL,
  question_embedding   vector(1024),
  keywords             text[] NOT NULL DEFAULT '{}',
  retrieved_chunk_ids  bigint[] NOT NULL DEFAULT '{}',
  cited_chunk_ids      bigint[] NOT NULL DEFAULT '{}',
  cited_doc_ids        integer[] NOT NULL DEFAULT '{}',
  provider             text,
  model                text,
  ttft_ms              integer,
  total_ms             integer,
  abstained            boolean NOT NULL DEFAULT false,
  error_code           text,
  feedback             smallint CHECK (feedback IN (-1, 1)),
  feedback_comment     text
);

CREATE INDEX IF NOT EXISTS query_logs_created_idx ON query_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS query_logs_project_created_idx ON query_logs (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS query_logs_role_idx ON query_logs (user_role);
CREATE INDEX IF NOT EXISTS query_logs_keywords_gin_idx ON query_logs USING gin (keywords);
