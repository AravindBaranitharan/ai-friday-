"""Shared fixtures: in-process FastAPI TestClient against the real (seeded) Postgres database.
Every case a test creates is tracked and deleted at the end of the session, with its audit
events and prompt-ledger rows. Seeded history is never touched."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import config, ledger, llm, scenarios  # noqa: E402
from app.db import execute  # noqa: E402
from app.main import app  # noqa: E402

PYTEST_RETURN_ID = "PYTEST-LLM"
_created: list[str] = []


@pytest.fixture(scope="session", autouse=True)
def _fallback_and_cleanup():
    # Deterministic fallback mode regardless of the local .env; no SSE pauses.
    saved = (config.LLM_API_KEY, config.SSE_STEP_DELAY)
    config.LLM_API_KEY = ""
    yield
    config.LLM_API_KEY = saved[0]
    if _created:
        execute("DELETE FROM audit_events WHERE return_id = ANY(%s)", (_created,))
        execute("DELETE FROM returns WHERE id = ANY(%s)", (_created,))
    execute("DELETE FROM prompt_ledger WHERE return_id = ANY(%s) OR return_id = %s", (_created, PYTEST_RETURN_ID))


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def scenario_map(client):
    return {s["id"]: s for s in client.get("/api/scenarios").json()}


@pytest.fixture(scope="session")
def make_case(client, scenario_map):
    def _make(scenario_id: str, *, assess: bool = True) -> dict:
        body = scenarios.to_return_body(scenario_map[scenario_id])
        r = client.post("/api/returns", json=body)
        assert r.status_code == 200, r.text
        cid = r.json()["id"]
        _created.append(cid)
        if not assess:
            return r.json()
        r = client.post(f"/api/returns/{cid}/assess")
        assert r.status_code == 200, r.text
        return r.json()
    return _make


@pytest.fixture(scope="session")
def token(client):
    def _token(username: str, password: str) -> str:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        return r.json()["token"]
    return _token


@pytest.fixture
def ledger_scope():
    """Bind ledger rows written by direct llm calls to a test id so cleanup can remove them."""
    tok = ledger._current_return.set(PYTEST_RETURN_ID)
    yield PYTEST_RETURN_ID
    ledger._current_return.reset(tok)


class _Usage:
    def __init__(self, i, o):
        self.prompt_tokens, self.completion_tokens = i, o


class _Resp:
    def __init__(self, content):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})()})()]
        self.usage = _Usage(100, 20)


class _Raw:
    def __init__(self, content, headers):
        self._content, self.headers = content, headers

    def parse(self):
        return _Resp(self._content)


class FakeClient:
    """OpenAI-compatible fake: `script` is a list of str (content) or Exception, consumed per call."""

    def __init__(self, script, headers=None):
        self.script, self.calls, self.headers = list(script), [], headers or {}
        outer = self

        class _WithRaw:
            def create(self, **kw):
                outer.calls.append(kw)
                item = outer.script.pop(0)
                if isinstance(item, Exception):
                    raise item
                return _Raw(item, outer.headers)

        class _Completions:
            with_raw_response = _WithRaw()

        self.chat = type("Chat", (), {"completions": _Completions()})()


@pytest.fixture
def live_fake(monkeypatch):
    """Switch the gateway to 'live' with a fake client; sleeps recorded instead of slept."""
    sleeps: list[float] = []

    def _install(script, headers=None):
        fake = FakeClient(script, headers)
        monkeypatch.setattr(config, "LLM_API_KEY", "test-key")
        monkeypatch.setattr(llm, "_client", fake)
        monkeypatch.setattr(llm, "_sleep", lambda s: sleeps.append(s))
        fake.sleeps = sleeps
        return fake
    return _install
