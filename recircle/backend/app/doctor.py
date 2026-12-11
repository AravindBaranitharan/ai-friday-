"""Gateway doctor (G8): probes the OpenAI-compatible gateway (LiteLLM) configuration.

Checks: key present, /models reachable, each configured model listed, reviewer family differs
from the agent model family, embeddings call works, and (only with probe=True) a 1-token chat
completion returns the `x-litellm-response-cost` spend header. Without a key every remote
check is "skip" with a clear detail. The doctor never raises.
"""
from __future__ import annotations

import time

from . import config, llm


def _c(cid: str, label: str, status: str, detail: str) -> dict:
    return {"id": cid, "label": label, "status": status, "detail": detail}


def run(probe: bool = False) -> dict:
    key = config.live_enabled()
    checks = [_c("DR-01", "API key present", "pass" if key else "warn",
                 "LLM_API_KEY is set" if key else "LLM_API_KEY is empty: agents run their deterministic fallback")]
    models = {"LLM_MODEL": config.LLM_MODEL, "LLM_VISION_MODEL": config.LLM_VISION_MODEL,
              "REVIEW_MODEL": config.REVIEW_MODEL, "EMBED_MODEL": config.EMBED_MODEL}
    no_key = "Skipped: no API key configured"

    listed: set[str] | None = None
    if not key:
        checks.append(_c("DR-02", "Gateway /models reachable", "skip", no_key))
    else:
        t0 = time.perf_counter()
        try:
            listed = {m.id for m in llm.client().models.list()}
            checks.append(_c("DR-02", "Gateway /models reachable", "pass",
                             f"{len(listed)} models listed in {int((time.perf_counter() - t0) * 1000)} ms ({config.LLM_BASE_URL or 'api.openai.com'})"))
        except Exception as exc:  # noqa: BLE001
            checks.append(_c("DR-02", "Gateway /models reachable", "fail", f"{type(exc).__name__}: {str(exc)[:160]}"))

    for i, (var, name) in enumerate(models.items(), 3):
        label = f"{var} listed ({name or 'not set'})"
        if not name:
            checks.append(_c(f"DR-{i:02d}", label, "warn" if var == "REVIEW_MODEL" else "fail", f"{var} is not set"))
        elif not key:
            checks.append(_c(f"DR-{i:02d}", label, "skip", no_key))
        elif listed is None:
            checks.append(_c(f"DR-{i:02d}", label, "skip", "Skipped: model list unavailable"))
        else:
            ok = name in listed or name.split("/")[-1] in {m.split("/")[-1] for m in listed}
            checks.append(_c(f"DR-{i:02d}", label, "pass" if ok else "fail",
                             f"{name} is available on the gateway" if ok else f"{name} not in the gateway model list"))

    fam_main, fam_rev = llm.model_family(config.LLM_MODEL), llm.model_family(config.REVIEW_MODEL)
    if not config.REVIEW_MODEL:
        checks.append(_c("DR-07", "Reviewer model family differs", "warn", "REVIEW_MODEL not set: assurance runs deterministic checks only"))
    else:
        ok = fam_rev != fam_main and fam_rev != "unknown"
        checks.append(_c("DR-07", "Reviewer model family differs", "pass" if ok else ("warn" if fam_rev == "unknown" else "fail"),
                         f"LLM_MODEL {config.LLM_MODEL} ({fam_main}) vs REVIEW_MODEL {config.REVIEW_MODEL} ({fam_rev})"))

    if not key:
        checks.append(_c("DR-08", "Embeddings call works", "skip", no_key + "; local 384-dim hashed embedding in use"))
    else:
        try:
            resp = llm.client().embeddings.create(model=config.EMBED_MODEL, input=["doctor probe"], dimensions=config.EMBED_DIM)
            dim = len(resp.data[0].embedding)
            checks.append(_c("DR-08", "Embeddings call works", "pass" if dim == config.EMBED_DIM else "warn",
                             f"{config.EMBED_MODEL} returned {dim} dimensions (expected {config.EMBED_DIM})"))
        except Exception as exc:  # noqa: BLE001
            checks.append(_c("DR-08", "Embeddings call works", "warn",
                             f"{type(exc).__name__}: {str(exc)[:160]} (optional: local hashed embedding is used instead)"))

    if not probe:
        checks.append(_c("DR-09", "Spend header on 1-token probe", "skip", "Run with ?probe=1 to send a 1-token completion"))
    elif not key:
        checks.append(_c("DR-09", "Spend header on 1-token probe", "skip", no_key))
    else:
        try:
            raw = llm.client().chat.completions.with_raw_response.create(
                model=config.LLM_MODEL, max_tokens=1, messages=[{"role": "user", "content": "ping"}])
            header = raw.headers.get(llm.SPEND_HEADER)
            checks.append(_c("DR-09", "Spend header on 1-token probe", "pass" if header not in (None, "") else "warn",
                             f"{llm.SPEND_HEADER}: {header}" if header not in (None, "") else
                             f"{llm.SPEND_HEADER} absent: cost falls back to list prices"))
        except Exception as exc:  # noqa: BLE001
            checks.append(_c("DR-09", "Spend header on 1-token probe", "fail", f"{type(exc).__name__}: {str(exc)[:160]}"))

    return {"mode": llm.mode(), "base_url_set": bool(config.LLM_BASE_URL), "key_set": key,
            "models": models, "families": {"text": fam_main, "review": fam_rev}, "checks": checks}
