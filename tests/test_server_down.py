"""When the LLM server is down, /api/chat must say so plainly (503), not guess."""


def test_chat_returns_server_down_message(llm_down):
    client = llm_down.app.test_client()
    r = client.post("/api/chat", json={"message": "I need a 24 inch CAD printer"})
    assert r.status_code == 503
    body = r.get_json()
    assert body["error"] == "server_down"
    assert "server down" in body["reply"].lower()
    assert body["cards"] == []


def test_human_escalation_still_works_when_server_down(llm_down):
    client = llm_down.app.test_client()
    r = client.post("/api/chat", json={"message": "I want to talk to a human agent"})
    assert r.status_code != 503


def test_chat_works_when_server_up(monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module.ollama_client, "is_reachable", lambda *a, **k: True, raising=False)
    r = app_module.app.test_client().post("/api/chat", json={"message": "hi"})
    assert r.status_code == 200
