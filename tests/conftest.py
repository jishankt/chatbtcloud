"""Shared test setup.

The /api/chat route refuses with 503 "server down" when the LLM server (Ollama) is
unreachable. Route tests are about routing/security/state logic, not about the
server being up, so by default they run as if the LLM server is reachable.
Tests that exercise the server-down behaviour opt out with the `llm_down` marker
fixture (see tests/test_server_down.py).
"""
import pytest


@pytest.fixture(autouse=True)
def _llm_server_reachable(request, monkeypatch):
    if "llm_down" in request.fixturenames:
        return
    try:
        import app as app_module
        monkeypatch.setattr(app_module.ollama_client, "is_reachable", lambda *a, **k: True, raising=False)
    except Exception:
        pass


@pytest.fixture
def llm_down(monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module.ollama_client, "is_reachable", lambda *a, **k: False, raising=False)
    return app_module
