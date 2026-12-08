"""
Unit and integration test suite for the latency check-in and 'Continue' flow:
- Proactive check-in when a query takes time to compile
- Customer says 'Continue' -> system takes time and gives full detailed answer
- Customer says 'Ask another question' -> system clears continuation and invites new question
- Customer asks brand new question directly -> system prunes continuation and answers new query
"""

import pytest
from domain.conversation_state import ConversationState
from catalog.catalogue_loader import catalogue_loader
from conversation.pre_classification_resolver import PreClassificationResolver
from agent.orchestrator import orchestrator


def test_continue_signal_authorization():
    state = ConversationState(session_id="test_continue_auth")
    state.awaiting_field = "continue_confirmation"
    state.pending_continuation_query = "What is difference between T3100 and T3700D and what volume of inks do they use?"
    
    # Customer says "Continue"
    res = PreClassificationResolver.resolve("continue", "Continue", state)
    assert res.handled is True
    assert res.source == "route:continue_authorized"
    assert state.awaiting_field is None
    assert state.continuation_requested is True


def test_continue_synonyms_authorization():
    synonyms = ["yes continue", "take your time", "take time", "please continue", "wait", "go ahead"]
    for word in synonyms:
        state = ConversationState(session_id=f"test_synonym_{word}")
        state.awaiting_field = "continue_confirmation"
        state.pending_continuation_query = "Compare SC-P8500D and SC-P9500"
        
        res = PreClassificationResolver.resolve(word, word, state)
        assert res.handled is True
        assert res.source == "route:continue_authorized"
        assert state.continuation_requested is True


def test_cancel_signal_clearing():
    state = ConversationState(session_id="test_cancel_flow")
    state.awaiting_field = "continue_confirmation"
    state.pending_continuation_query = "Compare SC-P8500D and SC-P9500"
    
    res = PreClassificationResolver.resolve("ask another question", "Ask another question", state)
    assert res.handled is True
    assert res.source == "route:cancel_continuation"
    assert state.awaiting_field is None
    assert state.pending_continuation_query is None
    assert state.continuation_requested is False
    assert "What other printer" in res.reply or "explore" in res.reply


def test_continue_end_to_end_orchestrator():
    sid = "test_continue_e2e"
    state = ConversationState(session_id=sid)
    
    # Simulate a state waiting for continuation confirmation
    state.awaiting_field = "continue_confirmation"
    state.pending_continuation_query = "What is difference between T3100 and T3700D?"
    
    # Customer confirms "Continue"
    res = orchestrator.process_turn("Continue", session_id=sid, state=state)
    
    # Must deliver the comparison for both T3100 and T3700D
    reply_l = res["reply"].lower()
    assert "3100" in reply_l
    assert "3700" in reply_l
    assert len(res.get("product_cards", [])) >= 2

