"""Return-event ingest with lineage (G3).

Source: the operational case store (returns joined to orders, POS for store returns and OMS
for e-commerce returns). Each run stages raw events in `staging_return_events`, validates them
(known SKU, known store, reason present), publishes valid rows to `enriched_return_events`
(with product category) and records a batch in `ingest_batches` with a `batch_id` of the form
B-<mode>-NNN-<sha1-10>. About 2% synthetic defective rows are injected so rejects are visible.

Modes: sample_1m (last month, 25% of rows, 1 batch), historic_1y (12 months, 4 chronological batches of equal size),
microbatch_nrt (10% of last week's rows, 3 batches, salted per run so successive runs differ).
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import datetime, timedelta, timezone

from .db import J, dumps, execute, executemany, q, q1
from .knowledge import ensure_schema

MODES = {"sample_1m": "1 month sample, 25% of rows, 1 batch",
         "historic_1y": "12 months history, 4 chronological batches",
         "microbatch_nrt": "near-real-time micro-batches, 10% of last week, 3 batches"}
SOURCE = "case store returns feed (POS + OMS)"


class IngestError(Exception):
    pass


def _h(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)


def _source_rows(start: datetime, end: datetime) -> list[dict]:
    rows = q("""SELECT r.id AS return_id, r.order_id, r.sku, r.store_id, r.channel, r.reason_code, r.created_at AS event_ts
                FROM returns r WHERE NOT r.is_validation AND r.created_at >= %s AND r.created_at < %s
                ORDER BY r.created_at, r.id""", (start, end))
    for r in rows:
        r["source_system"] = "POS" if r["channel"] == "store" else "OMS"
        r["event_type"] = "return_registered"
        r["event_ts"] = r["event_ts"].isoformat()
    return rows


def _defects(rows: list[dict], rng: random.Random) -> list[dict]:
    """About 2% defective copies (min 1 when the batch has 3+ rows): unknown SKU, unknown store or missing reason."""
    if len(rows) < 3:
        return []
    n = max(1, round(len(rows) * 0.02))
    out = []
    for i in range(n):
        bad = dict(rng.choice(rows))
        kind = rng.choice(["sku", "store", "reason"])
        if kind == "sku":
            bad["sku"] = f"{bad['sku'][:7]}9{rng.randint(100, 999)}"
        elif kind == "store":
            bad["store_id"] = rng.choice(["STR-404", "MUM-09", "BLR-07"])
        else:
            bad["reason_code"] = None
        bad["event_type"] = "return_registered_resend"
        out.append(bad)
    return out


def _validate(row: dict, skus: dict, stores: set) -> str | None:
    if not row.get("reason_code"):
        return "missing reason_code"
    if row.get("sku") not in skus:
        return f"unknown SKU {row.get('sku')}"
    if row.get("store_id") not in stores:
        return f"unknown store {row.get('store_id')}"
    return None


def _run_batch(mode: str, rows: list[dict], start: datetime, end: datetime, rng: random.Random, triggered_by: str) -> dict:
    staged = rows + _defects(rows, rng)
    rng.shuffle(staged)
    digest = hashlib.sha1(json.dumps(staged, sort_keys=True, default=str).encode()).hexdigest()
    n = (q1("SELECT count(*)::int AS n FROM ingest_batches")["n"] or 0) + 1
    batch_id = f"B-{mode}-{n:03d}-{digest[:10]}"
    started = datetime.now(timezone.utc)
    execute("""INSERT INTO ingest_batches (batch_id, mode, status, source, sha1, started_at, window_start, window_end, triggered_by)
               VALUES (%s,%s,'running',%s,%s,%s,%s,%s,%s)""", (batch_id, mode, SOURCE, digest, started, start, end, triggered_by))
    skus = {r["sku"]: r["category"] for r in q("SELECT sku, category FROM products")}
    stores = {r["id"] for r in q("SELECT id FROM stores")}
    staging, enriched = [], []
    for row in staged:
        err = _validate(row, skus, stores)
        staging.append((batch_id, J(row), err is None, err))
        if err is None:
            enriched.append((batch_id, row["return_id"], row["order_id"], row["sku"], skus[row["sku"]], row["store_id"],
                             row["channel"], row["reason_code"], row["event_ts"]))
    executemany("INSERT INTO staging_return_events (batch_id, payload, valid, error) VALUES (%s,%s,%s,%s)", staging)
    executemany("""INSERT INTO enriched_return_events (batch_id, return_id, order_id, sku, category, store_id, channel, reason_code, event_ts)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", enriched)
    rejected = len(staged) - len(enriched)
    execute("""UPDATE ingest_batches SET status=%s, rows_staged=%s, rows_published=%s, rows_rejected=%s, finished_at=now()
               WHERE batch_id=%s""", ("published_with_rejects" if rejected else "published", len(staged), len(enriched), rejected, batch_id))
    execute("INSERT INTO audit_events (return_id, actor, actor_type, event, detail) VALUES (NULL, 'ingest', 'system', 'ingest_batch_published', %s)",
            (dumps({"batch_id": batch_id, "mode": mode, "staged": len(staged), "published": len(enriched), "rejected": rejected}),))
    return get_batch(batch_id, sample=False)


def run(mode: str, triggered_by: str = "system") -> list[dict]:
    if mode not in MODES:
        raise IngestError(f"Unknown mode {mode}; use one of {', '.join(MODES)}")
    ensure_schema()
    now = datetime.now(timezone.utc)
    run_no = q1("SELECT count(*)::int AS n FROM ingest_batches WHERE mode=%s", (mode,))["n"]
    rng = random.Random(f"{mode}-{run_no}")
    out = []
    if mode == "historic_1y":
        # 12-month window split into 4 chronological batches of equal row count (the case store holds
        # ~6 months of history, so calendar quarters would leave the oldest batches empty).
        start, end = now - timedelta(days=365), now + timedelta(seconds=1)
        rows = _source_rows(start, end)
        size = math.ceil(len(rows) / 4) if rows else 0
        for i in range(4):
            part = rows[i * size:(i + 1) * size]
            s = start if i == 0 else datetime.fromisoformat(part[0]["event_ts"]) if part else end
            e = datetime.fromisoformat(rows[(i + 1) * size]["event_ts"]) if (i + 1) * size < len(rows) else end
            out.append(_run_batch(mode, part, s, e, rng, triggered_by))
    elif mode == "sample_1m":
        s, e = now - timedelta(days=30), now + timedelta(seconds=1)
        rows = [r for r in _source_rows(s, e) if _h(r["return_id"] + str(run_no)) % 4 == 0]
        out.append(_run_batch(mode, rows, s, e, rng, triggered_by))
    else:
        start = now - timedelta(days=7)
        step = timedelta(days=7 / 3)
        for i in range(3):
            s, e = start + step * i, (start + step * (i + 1) if i < 2 else now + timedelta(seconds=1))
            rows = _source_rows(s, e)
            k = max(1, math.ceil(len(rows) * 0.10)) if rows else 0
            rows = sorted(rows, key=lambda r: _h(f"{r['return_id']}-{run_no}"))[:k]
            out.append(_run_batch(mode, rows, s, e, rng, triggered_by))
    return out


def ensure_initial() -> list[dict]:
    """Seed rule: run historic_1y once if no batches exist."""
    ensure_schema()
    if q1("SELECT count(*)::int AS n FROM ingest_batches")["n"]:
        return []
    return run("historic_1y", "seed")


# ------------------------------------------------------------------ read

_COLS = """batch_id, mode, status, source, rows_staged, rows_published, rows_rejected, started_at, finished_at, sha1,
           window_start, window_end, triggered_by,
           round(extract(epoch FROM (finished_at - started_at)) * 1000)::int AS duration_ms"""


def list_batches(limit: int = 200) -> list[dict]:
    return q(f"SELECT {_COLS} FROM ingest_batches ORDER BY started_at DESC, batch_id DESC LIMIT %s", (limit,))


def get_batch(batch_id: str, sample: bool = True) -> dict | None:
    b = q1(f"SELECT {_COLS} FROM ingest_batches WHERE batch_id=%s", (batch_id,))
    if not b or not sample:
        return b
    b["staged_sample"] = q("SELECT id, payload, valid, error FROM staging_return_events WHERE batch_id=%s AND valid ORDER BY id LIMIT 10", (batch_id,))
    b["rejected_rows"] = q("SELECT id, payload, valid, error FROM staging_return_events WHERE batch_id=%s AND NOT valid ORDER BY id", (batch_id,))
    lc = q1("""SELECT count(DISTINCT e.return_id)::int AS returns,
                      count(DISTINCT r.id)::int AS case_records,
                      count(DISTINCT e.category)::int AS categories
               FROM enriched_return_events e LEFT JOIN returns r ON r.id=e.return_id WHERE e.batch_id=%s""", (batch_id,))
    vectors = q1("SELECT count(*)::int AS n FROM knowledge_chunks WHERE batch_id=%s", (batch_id,))["n"]
    b["lineage"] = {"source": SOURCE, "staged": b["rows_staged"], "rejected": b["rows_rejected"], "enriched": b["rows_published"],
                    "distinct_returns": lc["returns"], "case_records": lc["case_records"], "categories": lc["categories"],
                    "vector_chunks": vectors,
                    "by_category": q("SELECT category, count(*)::int AS n FROM enriched_return_events WHERE batch_id=%s GROUP BY 1 ORDER BY 2 DESC", (batch_id,)),
                    "rejects_by_error": q("""SELECT split_part(error, ' ', 1) || ' ' || split_part(error, ' ', 2) AS error, count(*)::int AS n
                                             FROM staging_return_events WHERE batch_id=%s AND NOT valid GROUP BY 1 ORDER BY 2 DESC""", (batch_id,))}
    return b


def lineage(return_id: str) -> dict:
    rows = q("""SELECT b.batch_id, b.mode, b.status, b.started_at, 'published' AS outcome, e.event_ts, e.published_at, NULL AS error
                FROM enriched_return_events e JOIN ingest_batches b ON b.batch_id=e.batch_id WHERE e.return_id=%s
                UNION ALL
                SELECT b.batch_id, b.mode, b.status, b.started_at, 'rejected', (s.payload->>'event_ts')::timestamptz, NULL, s.error
                FROM staging_return_events s JOIN ingest_batches b ON b.batch_id=s.batch_id
                WHERE s.payload->>'return_id'=%s AND NOT s.valid
                ORDER BY started_at DESC""", (return_id, return_id))
    return {"return_id": return_id, "batches": rows}
