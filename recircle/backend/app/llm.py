"""LLM gateway: OpenAI-compatible client (works against a LiteLLM gateway), JSON-mode calls,
budget governor pre-flight, retries with backoff, Pydantic schema check with one repair call,
deterministic fallback, prompt ledger, token / cost accounting and embeddings.

Every agent goes through `call_json`:
  1. no API key (or force_fallback)        -> deterministic fallback, mode="fallback";
  2. governor pre-flight refuses the call  -> deterministic fallback, mode="budget_blocked";
  3. live call: up to 2 retries on transport errors / 429 / 5xx (backoff LLM_RETRY_BACKOFF, default 2 s, 8 s);
  4. output validated against the agent's Pydantic schema; invalid -> exactly one repair call;
     still invalid -> deterministic fallback with schema_ok=false.
Cost uses the gateway's `x-litellm-response-cost` header when present, else list prices.
Each call writes one `prompt_ledger` row. Nothing here can change a safety or refund
decision: agents merge LLM output through their own guards.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass, field

from pydantic import ValidationError

from . import config, governor, ledger
from .agents.schemas import SCHEMAS

PRICES = governor.PRICES  # kept for backwards compatibility
SPEND_HEADER = "x-litellm-response-cost"

_client = None
_sleep = time.sleep  # patched in tests


def client():
    global _client
    if _client is None and config.live_enabled():
        from openai import OpenAI

        _client = OpenAI(api_key=config.LLM_API_KEY, base_url=config.LLM_BASE_URL, timeout=config.LLM_TIMEOUT_S, max_retries=0)
    return _client


def mode() -> str:
    return "live" if config.live_enabled() else "fallback"


def cost(model: str, tokens_in: int, tokens_out: int) -> float:
    p_in, p_out = governor.price(model)
    return round(tokens_in / 1e6 * p_in + tokens_out / 1e6 * p_out, 6)


FAMILY_PREFIXES = (
    (("gpt", "o1", "o3", "o4", "chatgpt", "text-embedding", "davinci"), "openai"),
    (("claude", "sonnet", "opus", "haiku", "anthropic"), "anthropic"),
    (("deepseek",), "deepseek"),
    (("llama", "meta-llama"), "meta"),
    (("kimi", "moonshot"), "moonshot"),
    (("gemini", "gemma"), "google"),
    (("mistral", "mixtral", "codestral"), "mistral"),
    (("qwen",), "alibaba"),
    (("grok",), "xai"),
)


def model_family(name: str | None) -> str | None:
    """Model family from the name prefix (provider path and region prefixes ignored)."""
    if not name:
        return None
    n = name.lower().split("/")[-1]
    n = re.sub(r"^(us|eu|apac|global)\.", "", n)
    n = re.sub(r"^(anthropic|meta|amazon|google|openai|deepseek|moonshotai|mistralai)\.", lambda m: m.group(1) + "-", n)
    for prefixes, fam in FAMILY_PREFIXES:
        if n.startswith(prefixes):
            return fam
    return "unknown"


@dataclass
class CallMeta:
    mode: str = "fallback"          # live | fallback | budget_blocked
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0
    error: str | None = None
    retries: int = 0
    schema_ok: bool | None = None
    repaired: bool = False
    envelope: str = "build"
    blocked_reason: str | None = None
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------- transport with retries

def _retryable(exc: Exception) -> bool:
    try:
        import openai
    except ImportError:  # pragma: no cover
        return False
    if isinstance(exc, (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError)):
        return True  # APITimeoutError is a subclass of APIConnectionError
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and (status == 429 or status >= 500)


def _chat(model: str, messages: list, max_tokens: int, meta: CallMeta, json_mode: bool = True) -> str:
    """One logical completion with up to len(LLM_RETRY_BACKOFF) retries. Accumulates usage and cost on meta."""
    backoff = list(config.LLM_RETRY_BACKOFF)[:2]
    kwargs = {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    attempt = 0
    while True:
        try:
            completions = client().chat.completions
            raw = getattr(completions, "with_raw_response", None)
            if raw is not None:
                raw_resp = raw.create(**kwargs)
                headers = getattr(raw_resp, "headers", {}) or {}
                resp = raw_resp.parse()
            else:  # client without raw-response support
                headers, resp = {}, completions.create(**kwargs)
            break
        except Exception as exc:  # noqa: BLE001
            if attempt < len(backoff) and _retryable(exc):
                _sleep(backoff[attempt])
                attempt += 1
                meta.retries += 1
                continue
            raise
    t_in = resp.usage.prompt_tokens if getattr(resp, "usage", None) else 0
    t_out = resp.usage.completion_tokens if getattr(resp, "usage", None) else 0
    meta.tokens_in += t_in
    meta.tokens_out += t_out
    header_cost = headers.get(SPEND_HEADER) if hasattr(headers, "get") else None
    try:
        c = float(header_cost) if header_cost not in (None, "") else None
    except (TypeError, ValueError):
        c = None
    meta.extra["cost_source"] = "gateway_header" if c is not None else "list_price"
    meta.cost_usd = round(meta.cost_usd + (c if c is not None else cost(model, t_in, t_out)), 6)
    return resp.choices[0].message.content or ""


def _validate(content: str, schema) -> tuple[dict | None, str | None]:
    try:
        out = json.loads(content or "")
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc.msg}"
    if not isinstance(out, dict):
        return None, "output is not a JSON object"
    if schema is not None:
        try:
            schema.model_validate(out)
        except ValidationError as exc:
            errs = "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()[:5])
            return None, f"schema: {errs}"
    return out, None


def _prompt_chars(messages: list) -> int:
    n = 0
    for m in messages:
        c = m["content"]
        n += len(c) if isinstance(c, str) else sum(len(p.get("text", "")) + 3000 for p in c)  # ~3k chars per image part
    return n


def call_json(system_prompt: str, payload: dict, fallback: dict, *, model: str | None = None,
              force_fallback: bool = False, agent: str | None = None, schema=None, max_tokens: int | None = None,
              envelope: str | None = None) -> tuple[dict, CallMeta]:
    """Ask the model for a JSON object. Returns (output, meta). On any failure returns the fallback."""
    t0 = time.perf_counter()
    pinfo = ledger.prompt_info(system_prompt, agent)
    agent = pinfo["agent"]
    meta = CallMeta(envelope=envelope or governor.envelope_for(agent))
    schema = schema or SCHEMAS.get(agent)
    model = model or config.LLM_MODEL
    out = dict(fallback)
    try:
        if force_fallback or not config.live_enabled():
            return out, meta
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "Case context (JSON):\n" + json.dumps(payload, default=str)
             + "\n\nDeterministic baseline proposal you may refine (JSON):\n" + json.dumps(fallback, default=str)
             + "\n\nRespond with a single JSON object using exactly the output schema in your instructions."},
        ]
        max_tokens = max_tokens or config.LLM_MAX_TOKENS
        meta.model = model
        ok, reason = governor.preflight(meta.envelope, governor.estimate(_prompt_chars(messages), max_tokens, model))
        if not ok:
            meta.mode, meta.blocked_reason = "budget_blocked", reason
            return out, meta
        try:
            content = _chat(model, messages, max_tokens, meta)
            parsed, err = _validate(content, schema)
            if err:
                # exactly one repair call
                spec = json.dumps(schema.model_json_schema()) if schema is not None else "a single JSON object"
                repair = messages + [
                    {"role": "assistant", "content": content[:4000]},
                    {"role": "user", "content": f"Your previous reply was not valid ({err}). Return valid JSON for this schema, "
                                                f"and nothing else:\n{spec}"},
                ]
                ok, reason = governor.preflight(meta.envelope, meta.cost_usd + governor.estimate(_prompt_chars(repair), max_tokens, model))
                if not ok:
                    meta.mode, meta.schema_ok, meta.blocked_reason, meta.error = "budget_blocked", False, reason, err
                    return out, meta
                meta.repaired = True
                content = _chat(model, repair, max_tokens, meta)
                parsed, err2 = _validate(content, schema)
                if err2:
                    meta.mode, meta.schema_ok, meta.error = "fallback", False, f"after repair: {err2}"
                    return out, meta
            meta.mode, meta.schema_ok = "live", True
            return parsed, meta
        except Exception as exc:  # noqa: BLE001 - any failure degrades to deterministic fallback
            meta.mode = "fallback"
            meta.error = f"{type(exc).__name__}: {str(exc)[:200]}"
            return out, meta
    finally:
        meta.latency_ms = int((time.perf_counter() - t0) * 1000)
        ledger.record(agent=agent, prompt=pinfo, meta=meta, envelope=meta.envelope,
                      model_family=model_family(meta.model))


VISION_PROMPT = ("You describe visible condition of returned retail products. Return JSON {\"findings\": [short phrases]}. "
                 "Describe only what is visible; never certify safety.")


def vision_findings(image_b64: str, mime: str, label: str) -> tuple[list[str], CallMeta]:
    """Live only: ask the vision model for short visible-condition findings of an uploaded photo."""
    t0 = time.perf_counter()
    agent = "product_inspection_vision"
    pinfo = ledger.prompt_info(VISION_PROMPT, agent)
    meta = CallMeta(envelope=governor.envelope_for(agent))
    findings: list[str] = []
    try:
        if not config.live_enabled():
            return findings, meta
        model = meta.model = config.LLM_VISION_MODEL
        messages = [
            {"role": "system", "content": VISION_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": f"Photo label: {label}. List up to 5 visible condition findings."},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}},
            ]},
        ]
        ok, reason = governor.preflight(meta.envelope, governor.estimate(_prompt_chars(messages), 300, model))
        if not ok:
            meta.mode, meta.blocked_reason = "budget_blocked", reason
            return findings, meta
        try:
            parsed, err = _validate(_chat(model, messages, 300, meta), SCHEMAS[agent])
            if err:
                meta.mode, meta.schema_ok, meta.error = "fallback", False, err
                return findings, meta
            meta.mode, meta.schema_ok = "live", True
            findings = [str(f) for f in parsed.get("findings", [])][:5]
            return findings, meta
        except Exception as exc:  # noqa: BLE001
            meta.mode, meta.error = "fallback", str(exc)[:200]
            return findings, meta
    finally:
        meta.latency_ms = int((time.perf_counter() - t0) * 1000)
        ledger.record(agent=agent, prompt=pinfo, meta=meta, envelope=meta.envelope, model_family=model_family(meta.model))


# ---------------------------------------------------------------- embeddings

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = set("a an the and or of to in on for with is are be by as at from it this that any all must may not no".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def hashed_embedding(text: str, dim: int = config.EMBED_DIM) -> list[float]:
    """Local deterministic 384-dim hashed bag-of-words (+ bigrams) embedding, L2-normalised."""
    words = [_stem(w) for w in _TOKEN.findall(text.lower()) if w not in _STOP]
    feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
    v = [0.0] * dim
    for f in feats:
        h = int(hashlib.md5(f.encode()).hexdigest(), 16)
        v[h % dim] += 1.0 if (h >> 9) & 1 else -1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed(texts: list[str], prefer: str | None = None) -> tuple[list[list[float]], str]:
    """Embed texts. prefer='hashed' forces the local embedding (used to stay in the same
    vector space as stored rows). Returns (vectors, embedding_space)."""
    if prefer != "hashed" and config.live_enabled():
        try:
            resp = client().embeddings.create(model=config.EMBED_MODEL, input=texts, dimensions=config.EMBED_DIM)
            return [d.embedding for d in resp.data], f"remote:{config.EMBED_MODEL}"
        except Exception:  # noqa: BLE001
            pass
    return [hashed_embedding(t) for t in texts], "hashed"
