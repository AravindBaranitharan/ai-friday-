-- ReCircle AI v1.2 data-platform DDL (stream A: knowledge assets, ingest lineage).
-- Idempotent and additive: applied at API start-up and by `python3 -m app.seed_v12_data`.
-- Never drops tables; safe to run against a seeded database.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS knowledge_assets (
  id text PRIMARY KEY,
  type text NOT NULL,
  title text NOT NULL,
  version text NOT NULL DEFAULT 'v1.0',
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','generated','vectorised')),
  source text NOT NULL DEFAULT '',
  chunk_count int NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  vectorised_at timestamptz
);
ALTER TABLE knowledge_assets ADD COLUMN IF NOT EXISTS description text NOT NULL DEFAULT '';
ALTER TABLE knowledge_assets ADD COLUMN IF NOT EXISTS generated_at timestamptz;
ALTER TABLE knowledge_assets ADD COLUMN IF NOT EXISTS embedding_space text;

CREATE TABLE IF NOT EXISTS knowledge_chunks (
  id text PRIMARY KEY,
  asset_id text NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
  seq int NOT NULL,
  text text NOT NULL,
  embedding vector(384),
  batch_id text
);
-- Additive columns: source clause reference (e.g. POL-APP-003), heading, category scope.
ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS ref text;
ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS title text NOT NULL DEFAULT '';
ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS category text NOT NULL DEFAULT 'general';
CREATE INDEX IF NOT EXISTS knowledge_chunks_asset_idx ON knowledge_chunks(asset_id, seq);

CREATE TABLE IF NOT EXISTS ingest_batches (
  batch_id text PRIMARY KEY,
  mode text NOT NULL CHECK (mode IN ('sample_1m','historic_1y','microbatch_nrt')),
  status text NOT NULL DEFAULT 'running',
  source text NOT NULL,
  rows_staged int NOT NULL DEFAULT 0,
  rows_published int NOT NULL DEFAULT 0,
  rows_rejected int NOT NULL DEFAULT 0,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  sha1 text NOT NULL
);
ALTER TABLE ingest_batches ADD COLUMN IF NOT EXISTS window_start timestamptz;
ALTER TABLE ingest_batches ADD COLUMN IF NOT EXISTS window_end timestamptz;
ALTER TABLE ingest_batches ADD COLUMN IF NOT EXISTS triggered_by text NOT NULL DEFAULT 'system';

CREATE TABLE IF NOT EXISTS staging_return_events (
  id bigserial PRIMARY KEY,
  batch_id text NOT NULL REFERENCES ingest_batches(batch_id) ON DELETE CASCADE,
  payload jsonb NOT NULL,
  valid boolean NOT NULL,
  error text
);
CREATE INDEX IF NOT EXISTS staging_return_events_batch_idx ON staging_return_events(batch_id);

CREATE TABLE IF NOT EXISTS enriched_return_events (
  id bigserial PRIMARY KEY,
  batch_id text NOT NULL REFERENCES ingest_batches(batch_id) ON DELETE CASCADE,
  return_id text, order_id text, sku text, category text, store_id text, channel text, reason_code text,
  event_ts timestamptz,
  published_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS enriched_return_events_batch_idx ON enriched_return_events(batch_id);
CREATE INDEX IF NOT EXISTS enriched_return_events_return_idx ON enriched_return_events(return_id);
