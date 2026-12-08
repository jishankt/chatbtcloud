"""
Comprehensive test suite verifying the LLM-First Conversational Sales Architecture implementation:
1. Volume number '5000 mono copies per day' is recognized as high-volume workload, NOT hijacked as AM-C5000 model alias.
2. Duty cycle query returns verified duty cycle without cluttered spec dumps (no weight, dimensions, duplicate brands).
3. 'How does it match?' question receives consultative conversational explanation, not robotic spec repetition.
4. History deduplication correctly normalizes typos like 'pritner' / 'prnter'.
"""

import uuid
import pytest
from domain.conversation_state import ConversationState
from agent.orchestrator import Orchestrator
from catalog.catalogue_resolver import find_mentioned_catalogue_products
from catalog.alias_index import alias_index
from persistence.state_repository import StateRepository


@pytest.fixture(scope="module")
def orch():
    return Orchestrator()


def test_5000_mono_copies_volume_not_aliased_to_amc5000(orch):
    """Verifies that 5000 mono copies is treated as page volume, not product alias."""
    query = "seeking a printer that can print 5000 mono copies per day, can you suggest the best printer?"
    
    # 1. Check resolver and alias index
    prods = find_mentioned_catalogue_products(query)
    assert len(prods) == 0, f"Expected 0 mentioned products, got: {[p['id'] for p in prods]}"
    
    alias_match = alias_index.resolve(query)
    assert alias_match.product is None, f"Expected None from alias index, got: {alias_match.product}"
    
    # 2. Check orchestrator execution
    sid = f"test-vol-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    res = orch.process_turn(query, session_id=sid, state=state)
    
    # Must NOT route to route:model_detail for AM-C5000
    assert res.get("source") != "route:model_detail"
    
    # State should extract daily or monthly volume
    reqs = state.requirements or {}
    assert reqs.get("daily_volume") == 5000 or reqs.get("exact_daily_volume") == 5000 or reqs.get("monthly_volume") == 125000


def test_duty_cycle_query_clean_spec(orch):
    """Verifies that asking for duty cycle returns duty cycle without weight/dimensions dump or duplicate brands."""
    sid = f"test-duty-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.active_product_id = "epson-am-c5000"
    state.category = "office_printer"
    state.requirements["buyer_pace"] = "technical"
    
    res = orch.process_turn("what will be the duty cycle for this printer?", session_id=sid, state=state)
    reply = res.get("reply", "")
    
    # Must contain duty cycle information
    assert "duty cycle" in reply.lower() or "40,000" in reply or "7,000" in reply
    
    # Must NOT dump irrelevant physical dimensions or weight
    assert "Weight: 124.3 kg" not in reply
    assert "Dimensions: 55.5" not in reply
    # Must NOT have duplicate brand keys
    assert not ("brands: Epson" in reply and "Brand: Epson" in reply)


def test_how_does_it_match_conversational_explanation(orch):
    """Verifies that 'how does it match?' is answered consultatively, not with a robotic spec repetition."""
    sid = f"test-match-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.active_product_id = "epson-am-c5000"
    state.category = "office_printer"
    
    history = [
        {"role": "user", "content": "seeking a printer that can print 5000 mono copies per day, can you suggest the best printer?"},
        {"role": "assistant", "content": "For office printing, we reviewed the Epson WorkForce Enterprise AM-C5000."},
        {"role": "user", "content": "what will be the duty cycle for this printer?"},
        {"role": "assistant", "content": "Operational volume & duty cycle: Recommended duty cycle: 7,000 to 40,000 pages per month."}
    ]
    
    msg = "my request is 5000 copies per month and you are suggesting 40,000 duty cycle printer, how does it match?"
    res = orch.process_turn(msg, session_id=sid, state=state, history=history)
    reply = res.get("reply", "")
    
    # Reply must address the match or duty cycle
    assert any(w in reply.lower() for w in ["duty cycle", "40,000", "5,000", "capacity", "month", "match"])
    # Must NOT be the old raw spec table dump
    assert "brands: Epson" not in reply
    assert "Weight: 124.3 kg" not in reply


def test_typo_history_deduplication():
    """Verifies that merge_histories does not duplicate turns when minor typos exist."""
    base = [
        {"role": "user", "content": "seeking a printer that can print 5000 mono copies per day, can you suggest the best printer?"},
        {"role": "assistant", "content": "For office printing, here are our recommended models."}
    ]
    incoming = [
        {"role": "user", "content": "seeking a printer that can print 5000 mono copies per day, can you suggest the best pritner?"},
        {"role": "assistant", "content": "For office printing, here are our recommended models."}
    ]
    merged = StateRepository.merge_histories(base, incoming)
    # Merged history must have 2 turns, not 4!
    assert len(merged) == 2, f"Expected 2 turns, but got {len(merged)}"

