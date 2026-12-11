"""Populate v1.2 data-platform content without touching existing data. Run: python3 -m app.seed_v12_data [--force]

- applies schema_v12_data.sql (idempotent, additive)
- knowledge assets: migrates `policies` into KA-RET-POLICY, generates the five synthetic assets,
  vectorises all six (skips assets already vectorised unless --force)
- runs the historic_1y ingest once if no batches exist
"""
import sys

from . import ingest, knowledge


def main(force: bool = False) -> None:
    assets = knowledge.build_all(force=force)
    for a in assets:
        print(f"  {a['id']:<24} {a['status']:<11} chunks={a['chunk_count']}")
    batches = ingest.ensure_initial()
    for b in batches:
        print(f"  {b['batch_id']}  staged={b['rows_staged']} published={b['rows_published']} rejected={b['rows_rejected']}")
    if not batches:
        print("  ingest: batches already present, historic_1y not re-run")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
