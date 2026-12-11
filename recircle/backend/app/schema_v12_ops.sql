-- ReCircle AI v1.2 ops DDL (Stream B: governor, prompt ledger, decision assurance).
-- Idempotent: applied at API startup and after seeding. Never drops data.
CREATE TABLE IF NOT EXISTS prompt_ledger (
  id bigserial PRIMARY KEY,
  ts timestamptz NOT NULL DEFAULT now(),
  return_id text,                      -- no FK: the ledger outlives demo cases
  agent text NOT NULL,
  prompt_id text, prompt_version text, template_sha256 text, git_commit text,
  model text, model_family text,
  mode text NOT NULL,                  -- live | fallback | budget_blocked
  tokens_in int NOT NULL DEFAULT 0, tokens_out int NOT NULL DEFAULT 0,
  cost_usd double precision NOT NULL DEFAULT 0, latency_ms int NOT NULL DEFAULT 0,
  retries int NOT NULL DEFAULT 0,
  schema_ok boolean,                   -- NULL when no model output was evaluated
  repaired boolean NOT NULL DEFAULT false,
  envelope text NOT NULL DEFAULT 'build',
  blocked_reason text,
  error text
);
CREATE INDEX IF NOT EXISTS prompt_ledger_ts_idx ON prompt_ledger(ts DESC);
CREATE INDEX IF NOT EXISTS prompt_ledger_env_idx ON prompt_ledger(envelope);

ALTER TABLE returns ADD COLUMN IF NOT EXISTS assurance jsonb;
