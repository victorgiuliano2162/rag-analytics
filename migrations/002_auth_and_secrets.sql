CREATE TABLE IF NOT EXISTS users (
  id             serial PRIMARY KEY,
  email          text UNIQUE NOT NULL,
  name           text NOT NULL,
  password_hash  text NOT NULL,
  role           text NOT NULL CHECK (role IN ('admin', 'suporte', 'cliente')),
  is_active      boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  last_login_at  timestamptz
);

CREATE TABLE IF NOT EXISTS user_projects (
  user_id     integer NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  project_id  integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  PRIMARY KEY (user_id, project_id)
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash    text PRIMARY KEY,
  user_id       integer NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at    timestamptz NOT NULL DEFAULT now(),
  expires_at    timestamptz NOT NULL,
  last_seen_at  timestamptz NOT NULL DEFAULT now(),
  user_agent    text NOT NULL DEFAULT '',
  ip_address    text NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS project_sources (
  project_id     integer PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  source_kind    text NOT NULL DEFAULT 'local'
                 CHECK (source_kind IN ('local', 's3', 'gcs')),
  source_config  jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_by     integer REFERENCES users(id) ON DELETE SET NULL,
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app_secrets (
  key              text PRIMARY KEY,
  encrypted_value  bytea NOT NULL,
  key_hint         text NOT NULL,
  metadata         jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_by       integer REFERENCES users(id) ON DELETE SET NULL,
  updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_logs (
  id             bigserial PRIMARY KEY,
  created_at     timestamptz NOT NULL DEFAULT now(),
  actor_user_id  integer REFERENCES users(id) ON DELETE SET NULL,
  action         text NOT NULL,
  target_type    text NOT NULL,
  target_id      text NOT NULL,
  details        jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS answer_cache (
  key             text PRIMARY KEY,
  project_id      integer REFERENCES projects(id) ON DELETE CASCADE,
  prompt_profile  text NOT NULL,
  provider        text NOT NULL,
  model           text NOT NULL,
  answer          text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);
CREATE INDEX IF NOT EXISTS sessions_expires_idx ON sessions (expires_at);
CREATE INDEX IF NOT EXISTS audit_logs_created_idx ON audit_logs (created_at DESC);
