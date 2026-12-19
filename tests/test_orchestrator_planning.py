"""Unit tests for the explicit orchestrator planning step (STEP 4)."""

import json
from unittest import mock

from agent.orchestrator import build_execution_plan


def test_valid_plan_returns_parsed_plan():
    mock_client = mock.MagicMock()
    mock_client.compose.return_value = {
        "success": True,
        "response": json.dumps({
            "intent": "price_inquiry",
            "needs_tools": True,
            "tools": ["price_lookup", "invented_tool"],
            "steps": ["lookup_price", "reply"],
        }),
    }
    plan = build_execution_plan("price of CX-02", ollama_client=mock_client)
    assert plan["intent"] == "price_inquiry"
    assert plan["needs_tools"] is True
    assert plan["tools"] == ["price_lookup"]
    assert mock_client.compose.call_count == 1


def test_invalid_plan_retries_once_then_succeeds():
    mock_client = mock.MagicMock()
    mock_client.compose.side_effect = [
        {"success": True, "response": "not valid json"},
        {
            "success": True,
            "response": json.dumps({
                "intent": "spec_inquiry",
                "needs_tools": True,
                "tools": ["spec_lookup"],
                "steps": ["fetch_specs"],
            }),
        },
    ]
    plan = build_execution_plan("speed of CX-02", ollama_client=mock_client)
    assert plan["intent"] == "spec_inquiry"
    assert plan["tools"] == ["spec_lookup"]
    assert mock_client.compose.call_count == 2


def test_invalid_plan_twice_falls_back_to_no_tool_plan():
    mock_client = mock.MagicMock()
    mock_client.compose.side_effect = [
        {"success": True, "response": "bad 1"},
        {"success": True, "response": "bad 2"},
    ]
    plan = build_execution_plan("hello", ollama_client=mock_client)
    assert plan == {
        "intent": "other",
        "needs_tools": False,
        "tools": [],
        "steps": ["direct_response"],
    }
    assert mock_client.compose.call_count == 2


def test_plan_is_derived_without_llm_when_turn_reader_was_deterministic():
    """A skipped LLM turn reader must not trigger a second LLM planner call."""
    from agent.orchestrator import build_execution_plan
    from conversation.understanding import understand_turn

    class Boom:
        def compose(self, *a, **k):
            raise AssertionError("planner must not call the LLM when pre_turn_und exists")

    und = understand_turn("price of CX-02", allow_llm=False)
    plan = build_execution_plan("price of CX-02", ollama_client=Boom(), pre_turn_und=und)
    assert plan["intent"] and isinstance(plan["tools"], list)
