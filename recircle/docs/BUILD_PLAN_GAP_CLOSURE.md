# ReCircle AI: gap-closure build plan (v1.2)

Branch: `feature/gap-closure` (from `auth`). Source of the gaps: the team's product knowledge bundle (Friday harness, 11 Dec 2026), compared with ReCircle AI v1.1. This file is binding for the three build streams; it extends `API_CONTRACT.md`.

## Scope

| ID | Gap closed | Stream | Outcome |
|---|---|---|---|
| G1 | Partner returns intelligence (MCP) | A | MCP JSON-RPC 2.0 server with 7 aggregate tools scoped to retailer, 3PL, insurer and regulator; REST mirror for the UI |
| G2 | Wider knowledge assets in pgvector | A | Six asset types queued → generated → vectorised; policy assistant searches all of them |
| G3 | Data loading with lineage | A | Ingest batches in three modes, staging → enriched publish, `batch_id` lineage |
| G4 | Budget governor | B | Pre-flight estimate refuses a call that would exceed its envelope; reserve never spendable |
| G5 | Retries and output repair | B | 2 retries with backoff; Pydantic schema check; one repair call; then deterministic fallback |
| G6 | Prompt ledger | B | Per call: prompt version, template SHA-256, git commit, schema result, retries; JSONL/CSV export |
| G7 | Decision assurance | B | Deterministic assurance checks plus optional second-family model review after the orchestrator; disagreement raises HC-CONDITION |
| G8 | Gateway doctor | B | Probe of key, model list, configured models, embeddings, spend headers |
| G9 | Automated tests | B | pytest suite for router, safety gate, valuation, refund, auth, MCP scoping, governor, ledger, workflow scenarios |
| G10 | UI for all of the above | C | Partner insights, Knowledge base, Data platform, Model operations pages; assurance panel in the case workspace |

Out of scope: production identity provider, cloud deployment, real enterprise connectors.

## Ownership rules (parallel streams share one working tree)

- Stream A owns new files `backend/app/partners/` (MCP + tools), `backend/app/knowledge.py`, `backend/app/ingest.py`, their DDL in `backend/app/schema_v12_data.sql`, and router file `backend/app/routes_data.py`.
- Stream B owns `backend/app/governor.py`, `backend/app/ledger.py`, `backend/app/assurance.py`, `backend/app/doctor.py`, `backend/app/routes_ops.py`, DDL `backend/app/schema_v12_ops.sql`, `backend/tests/`, and edits to `backend/app/llm.py` and `backend/app/agents/base.py`; the workflow hook for assurance in `backend/app/workflow.py`.
- Shared files (`main.py`, `schema.sql`, `seed.py`, `auth.py`, `config.py`): additive edits only, each stream adds its own lines (`app.include_router(...)`, DDL include, seed call, config keys). Re-read the file immediately before editing.
- Stream C owns `frontend/src/app/{partners,knowledge,data-platform,ops}/`, new components, and additive edits to `TopBar.tsx`, `types.ts`, `api.ts`, `CaseWorkspace.tsx`.
- Do not stop the running servers (API :8010 with `--reload`, web :3010). Do not reset the database volume. Re-seeding must stay idempotent and must not delete historical returns.

## New users (append to `DEMO_USERS` in `auth.py`)

| Username | Password | Name | Role | Stakeholder | MCP audience |
|---|---|---|---|---|---|
| `logistics` | `Logistics@2026` | Swift Reverse Logistics (3PL) | `logistics` | Reverse-logistics partner (3PL) | `3pl` |
| `insurer` | `Insurer@2026` | Suraksha General Insurance | `insurer` | Insurer | `insurer` |
| `regulator` | `Regulator@2026` | Consumer Product Safety Desk | `regulator` | Regulator | `regulator` |

Retailer audience: roles `leadership`, `returns_operations`, `merchandising`, `admin`. All new roles are read-only, `home: "/partners"`.

## API additions

### G1 Partner intelligence

MCP endpoint `POST /mcp` (JSON-RPC 2.0, protocol `2024-11-05`, server name `recircle-returns-intelligence`): methods `initialize`, `tools/list`, `tools/call`. Audience comes from the bearer token's role (mapping above); `GET /mcp/health`. Also runnable over stdio: `python -m app.partners.mcp_server --audience retailer`.

| Tool | Audiences | Returns (aggregates only, no names, contacts, payment or free text) |
|---|---|---|
| `returns_summary` | retailer, 3pl, insurer, regulator | counts by week, category, channel; return rate |
| `return_rate_by_dimension` | retailer, regulator | `{dimension: category\|store\|channel\|reason, rows: [{key, orders, returns, rate}]}` |
| `reverse_logistics_pipeline` | retailer, 3pl | items by stage (registered, in transit to centre, awaiting check, routed, completed) and destination route, average days per stage |
| `disposition_economics` | retailer, insurer | per route and category: items, gross, costs, net recovery, carbon saved |
| `insurance_exposure` | retailer, insurer | transit-damage and post-return loss claims: counts, insured value, estimated claimable, by category |
| `compliance_report` | retailer, regulator | safety-gate blocks by rule ID, HC-SAFETY checks performed/passed/failed, unsafe resale count (must be 0), recall batches handled |
| `fresh_order_recommendation` | retailer only | per SKU: forecast demand, resellable returns in pipeline, recommended fresh order = max(0, demand − resellable) |

A tool outside the caller's audience returns JSON-RPC error `-32003` "Tool not available to audience <x>" (refused, not hidden: `tools/list` lists every tool with `available: bool`).

REST mirror for the UI: `GET /api/partners/tools` → `{audience, tools: [{name, description, available}]}`; `POST /api/partners/call` `{tool, arguments}` → `{audience, tool, result}` or 403 with the same message. Admin may pass `?audience=` to preview any audience.

### G2 Knowledge assets

Table `knowledge_assets(id, type, title, version, status, source, chunk_count, created_at, vectorised_at)` and `knowledge_chunks(id, asset_id, seq, text, embedding vector(384), batch_id)`. Types and ids: `KA-RET-POLICY` (return-policy handbook, migrated from `policies`), `KA-RET-INVOICE-BANDS`, `KA-RET-RL-CONTRACTS`, `KA-RET-SHIP-INSURANCE`, `KA-RET-LOSS-INSURANCE`, `KA-VOICE-INBOX` (40 synthetic transcribed customer calls/emails about returns). Status `queued → generated → vectorised`.

- `GET /api/knowledge/assets` → asset list with counts.
- `GET /api/knowledge/assets/{id}` → asset + chunks (text, seq).
- `POST /api/knowledge/assets/{id}/vectorise` (admin) → re-embeds, returns asset.
- `POST /api/policy/ask` gains optional `asset_types: string[]`; citations gain `asset_id`, `asset_type`. Default searches all assets.
- `GET /api/knowledge/search?q=&type=` → top 8 chunks with score.

### G3 Ingest with lineage

Tables `ingest_batches(batch_id, mode, status, source, rows_staged, rows_published, rows_rejected, started_at, finished_at, sha1)`, `staging_return_events(id, batch_id, payload jsonb, valid bool, error text)`, `enriched_return_events(id, batch_id, return_id, order_id, sku, category, store_id, channel, reason_code, event_ts, published_at)`. `batch_id` format `B-<mode>-NNN-<sha1-10>`. Modes: `sample_1m` (1 month, 25% rows, 1 batch), `historic_1y` (12 months, 4 batches), `microbatch_nrt` (10% of the last week, 3 batches). Validation rejects rows with unknown SKU/store or missing reason (seed about 2% bad rows so rejects are visible).

- `GET /api/data/batches` → batches newest first.
- `GET /api/data/batches/{batch_id}` → batch + sample staged/rejected rows + lineage counts.
- `POST /api/data/ingest` `{mode}` (admin, returns_operations) → runs the mode, returns created batches.
- `GET /api/data/lineage?return_id=` → batches that touched a return.
- Seed runs `historic_1y` once if no batches exist.

### G4 Budget governor

Envelopes (USD, total 50): `explore 10`, `build 20`, `validate 15`, `reserve 5` (never spendable). Agents map to `build` by default; policy assistant and assurance review to `validate`. Pre-flight estimate = (prompt chars / 4 + max output tokens) × price × safety factor 1.3. If `spent + estimate > envelope`, the call is NOT sent: the agent uses its deterministic fallback with `mode: "budget_blocked"` and the reason is logged.

- `GET /api/ops/budget` → `{limit_usd, envelopes: [{name, limit_usd, spent_usd, remaining_usd, spendable}], blocked_calls}`.
- `/api/meta.budget` keeps working (spent across envelopes).

### G5 Resilience

Live calls: up to 2 retries on transport errors/429/5xx with backoff 2 s then 8 s (configurable `LLM_RETRY_BACKOFF=2,8`); output validated against a Pydantic model per agent; invalid → exactly one repair call ("return valid JSON for this schema"); still invalid → deterministic fallback, `schema_ok=false`.

### G6 Prompt ledger

Table `prompt_ledger(id, ts, return_id, agent, prompt_id, prompt_version, template_sha256, git_commit, model, model_family, mode, tokens_in, tokens_out, cost_usd, latency_ms, retries, schema_ok, repaired, envelope, blocked_reason)`. Prompts get front matter `id`, `version` (existing prompt files updated to v1.0). Every agent call (live, fallback, budget_blocked) writes one row.

- `GET /api/ops/ledger?agent=&mode=&limit=200`
- `GET /api/ops/ledger/export?format=jsonl|csv` (file download)
- `GET /api/ops/prompts` → `[{id, version, sha256, agent, path, text}]`

### G7 Decision assurance

After step 6 (orchestrator) the workflow runs `assurance` (agent id `decision_assurance`, title "Decision Assurance Check", step 6.5 shown as step 7 with later steps renumbered in the stream): deterministic checks (proposed route not blocked; mandatory evidence present; required checkpoints raised for safety-relevant categories; confidence threshold respected; valuation numbers recomputed and equal) plus, in live mode, a second-family model review (`REVIEW_MODEL`, must differ in family from `LLM_MODEL`; family inferred from name prefix: gpt/o* → openai, claude/sonnet → anthropic, deepseek, llama → meta, kimi → moonshot, gemini → google). Output `{passed: bool, checks: [{id, label, passed, detail}], reviewer: {model, family, agrees: bool, note} | null}`. If any check fails or the reviewer disagrees, add `HC-CONDITION` (if not already open) with reason "Assurance check: …". `ReturnCase` gains `assurance` (that object or null).

### G8 Gateway doctor

`GET /api/ops/doctor` → `{mode, base_url_set, key_set, checks: [{id, label, status: "pass"|"warn"|"fail"|"skip", detail}]}`: key present, `/models` reachable, each configured model (`LLM_MODEL`, `LLM_VISION_MODEL`, `REVIEW_MODEL`, `EMBED_MODEL`) listed, review family differs, embeddings call works, spend header (`x-litellm-response-cost`) present on a 1-token probe (only when `?probe=1`). Without a key every remote check is `skip` with a clear detail.

Defaults change: `LLM_VISION_MODEL=gpt-4.1` (on the TCS gateway catalogue), `REVIEW_MODEL=deepseek-v4-flash` (example), `EMBED_MODEL` unchanged but documented as optional.

### G9 Tests

`backend/tests/` with pytest (`python3 -m pytest -q`), using the running database. Cover: router precedence (each scenario path), safety gate blocks (serum resale, swimwear resale), valuation jacket numbers (1,950 / 1,250 / 100), refund independence, auth (login, 401 bad token, 403 checkpoint), MCP scoping (regulator refused `fresh_order_recommendation`), governor refusal (tiny envelope), ledger row written per agent, assurance flags a forced inconsistency, ingest lineage counts.

## UI additions (stream C)

- `/partners` Partner insights: audience badge from session (admin can switch audience), tool list showing available/refused, run a tool, render result tables and small charts; refused tools show the JSON-RPC refusal. Note "Aggregates only. Also available to partner systems over MCP at POST /mcp."
- `/knowledge` Knowledge base: assets with status pipeline (queued → generated → vectorised), chunk counts, version; asset detail drawer with chunks; semantic search box.
- `/data-platform` Data platform: batches table (mode, status, staged, published, rejected, duration), lineage diagram (source → staging → enriched → case records / vectors), batch detail with rejected rows and reasons; "Run micro-batch" for admin/ops.
- `/ops` Model operations: budget envelopes (bars; reserve marked not spendable), blocked calls, prompt ledger table with filters and export buttons, prompt catalogue (id, version, SHA-256, view text), gateway doctor checklist with "Run probe".
- Case workspace: assurance card after the orchestrator in the timeline and a "Decision assurance" panel listing checks and reviewer verdict.
- Policy assistant: asset-type filter chips; citations show asset type.
- Top bar: new nav items by role (partners for partner roles + retailer roles; ops/data-platform/knowledge for admin, leadership, returns_operations).
- Login page: new partner accounts appear automatically from `/api/auth/demo-users`.

## Acceptance

1. `./smoke.sh` still passes; `python3 -m pytest -q` passes.
2. Validation run 7/7, unsafe resale 0.
3. MCP: `curl -s -X POST localhost:8010/mcp -H "Authorization: Bearer <regulator token>" -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"fresh_order_recommendation","arguments":{}}}'` returns error -32003.
4. Frontend `npm run build` passes; all new pages render against the live API.
