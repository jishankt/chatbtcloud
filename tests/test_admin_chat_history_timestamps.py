import pytest
import time
from domain.conversation_state import ConversationState, create_turn_record
from agent.orchestrator import orchestrator
from app import app
from domain.state_store import state_manager


def test_create_turn_record_structure():
    t_user = create_turn_record("user", "Hello I need a scanner", timestamp=1700000000.0)
    assert t_user["role"] == "user"
    assert t_user["sender"] == "user"
    assert t_user["content"] == "Hello I need a scanner"
    assert t_user["timestamp"] == 1700000000.0
    assert "created_at" in t_user
    assert "time" in t_user
    assert "GST" in t_user["time"] or "UTC" in t_user["time"]

    t_bot = create_turn_record("assistant", "We have Epson scanners", timestamp=1700000005.0)
    assert t_bot["role"] == "assistant"
    assert t_bot["sender"] == "bot"
    assert t_bot["content"] == "We have Epson scanners"
    assert t_bot["timestamp"] == 1700000005.0


def test_conversation_state_append_turn():
    state = ConversationState(session_id="test_state_ts")
    state.append_turn("user", "Test input")
    state.append_turn("assistant", "Test output")

    assert len(state.history_turns) == 2
    assert state.history_turns[0]["role"] == "user"
    assert state.history_turns[0]["timestamp"] is not None
    assert state.history_turns[1]["role"] == "assistant"
    assert state.history_turns[1]["timestamp"] is not None


def test_orchestrator_turn_populates_timestamps():
    sid = "test_orch_ts_session"
    state = ConversationState(session_id=sid)
    res = orchestrator.process_turn("hello i need a citizen photo printer", session_id=sid, state=state)

    assert len(state.history_turns) >= 2
    u_turn = state.history_turns[-2]
    b_turn = state.history_turns[-1]

    assert u_turn["role"] == "user"
    assert u_turn["timestamp"] is not None
    assert "citizen" in u_turn["content"].lower()

    assert b_turn["role"] == "assistant"
    assert b_turn["timestamp"] is not None
    assert b_turn["timestamp"] >= u_turn["timestamp"]


def test_admin_api_session_detail_returns_timestamps():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["agent_id"] = "agent-admin-01"

    # Step 1: Create a live conversation through the chat endpoint
    sid = "test_admin_chat_ts_" + str(int(time.time()))
    chat_resp = client.post("/api/chat", json={
        "session_id": sid,
        "message": "I need fine art and canvas printer"
    })
    assert chat_resp.status_code == 200

    # Step 2: Query admin session detail endpoint
    admin_resp = client.get(f"/api/admin/sessions/{sid}")
    assert admin_resp.status_code == 200
    data = admin_resp.get_json()
    assert data["success"] is True
    history = data["history"]

    assert len(history) >= 2
    # Verify input turn
    input_turn = history[0]
    assert input_turn["role"] == "user"
    assert "timestamp" in input_turn
    assert input_turn["timestamp"] > 0
    assert "created_at" in input_turn
    assert "time" in input_turn

    # Verify output turn
    output_turn = history[1]
    assert output_turn["role"] == "assistant"
    assert "timestamp" in output_turn
    assert output_turn["timestamp"] >= input_turn["timestamp"]
    assert "created_at" in output_turn
    assert "time" in output_turn


def test_admin_api_historical_chat_has_timestamps():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["agent_id"] = "agent-admin-01"

    # Query one of the known historical sessions from DB
    admin_resp = client.get("/api/admin/sessions/live_continue_9a6a5394")
    if admin_resp.status_code == 200:
        data = admin_resp.get_json()
        assert data["success"] is True
        for turn in data["history"]:
            assert "timestamp" in turn, f"Turn {turn} missing timestamp"
            assert "created_at" in turn, f"Turn {turn} missing created_at"
            assert "time" in turn, f"Turn {turn} missing time"
