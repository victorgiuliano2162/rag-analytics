CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = 'pt_unaccent') THEN
    CREATE TEXT SEARCH CONFIGURATION pt_unaccent (COPY = pg_catalog.portuguese);
    ALTER TEXT SEARCH CONFIGURATION pt_unaccent
      ALTER MAPPING FOR hword, hword_part, word
      WITH unaccent, portuguese_stem;
  END IF;
END
$$;

CREATE TABLE IF NOT EXISTS projects (
  id            serial PRIMARY KEY,
  slug          text UNIQUE NOT NULL,
  name          text NOT NULL,
  description   text NOT NULL DEFAULT '',
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS documents (
  id            serial PRIMARY KEY,
  project_id    integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  doc_key       text NOT NULL,
  title         text NOT NULL DEFAULT '',
  source_path   text NOT NULL,
  source_type   text NOT NULL,
  visibility    text NOT NULL DEFAULT 'public'
                CHECK (visibility IN ('public', 'internal')),
  content_hash  text NOT NULL,
  ingested_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, doc_key)
);

CREATE TABLE IF NOT EXISTS chunks (
  id            bigserial PRIMARY KEY,
  project_id    integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  document_id   integer NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  ordinal       integer NOT NULL,
  doc_title     text NOT NULL DEFAULT '',
  heading_path  text NOT NULL DEFAULT '',
  source_type   text NOT NULL,
  visibility    text NOT NULL DEFAULT 'public'
                CHECK (visibility IN ('public', 'internal')),
  content       text NOT NULL,
  metadata      jsonb NOT NULL DEFAULT '{}'::jsonb,
  embedding     vector(1024) NOT NULL,
  tsv           tsvector,
  UNIQUE (document_id, ordinal)
);

CREATE OR REPLACE FUNCTION chunks_update_tsv() RETURNS trigger AS $$
BEGIN
  NEW.tsv :=
    setweight(to_tsvector('pt_unaccent', coalesce(NEW.doc_title, '') || ' ' || coalesce(NEW.heading_path, '')), 'A') ||
    setweight(to_tsvector('pt_unaccent', coalesce(NEW.content, '')), 'B') ||
    setweight(to_tsvector('simple', coalesce(NEW.content, '')), 'C');
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS chunks_tsv_trigger ON chunks;
CREATE TRIGGER chunks_tsv_trigger
  BEFORE INSERT OR UPDATE OF doc_title, heading_path, content
  ON chunks
  FOR EACH ROW
  EXECUTE FUNCTION chunks_update_tsv();

CREATE INDEX IF NOT EXISTS documents_project_idx ON documents (project_id);
CREATE INDEX IF NOT EXISTS chunks_project_vis_idx ON chunks (project_id, visibility);
CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON chunks USING gin (tsv);
