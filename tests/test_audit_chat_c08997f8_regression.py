"""
Regression tests for session c08997f8-5b55-4029-b3eb-a2842d4f0450:
1. Turn 0: 'looking for a professional document scanner for my office in Dubai. I need to scan around 5,000 documents per day, including A4 and A3 papers... budget is AED 8,000'
   - Must NOT match '5000' to Epson AM-C5000 printer!
   - Must NOT classify under office_printer.
   - Must recommend dedicated A3 document scanners (DS-60000, DS-70000, DS-30000).
   - Must recommend DS-60000 for 5,000 docs/day and AED 8,000 budget.
2. Turn 4: 'I asked for a professional document scanner, not a multifunction printer. Why did you recommend the AM-C5000? Do you have dedicated A3 document scanners in your catalogue? Please show me three models with ADF scanning speed, optical resolution, daily duty cycle and prices.'
   - Must apologize for AM-C5000 confusion and explain why it was mentioned.
   - Must confirm Kepler Tech carries dedicated A3 document scanners.
   - Must present 3 models: DS-60000, DS-70000, DS-30000.
   - Must specify ADF scanning speed, optical resolution, daily duty cycle, and prices.
   - Must NOT trap user in 'For A3 office multifunction printing... what is your estimated daily page volume?'.
"""

import pytest
from domain.conversation_state import ConversationState
from agent.orchestrator import orchestrator
from catalog.alias_index import alias_index


def test_turn0_scanner_not_hijacked_by_5000_alias():
    # Verify alias_index does not treat "5,000 documents per day" as AM-C5000
    msg = "I need to scan around 5,000 documents per day, including A4 and A3 papers. My budget is AED 8,000."
    m = alias_index.resolve(msg)
    assert m.product is None or "am-c5000" not in m.product.get("id", "")


def test_turn0_scanner_recommendation():
    sid = "test_c08997f8_turn0"
    state = ConversationState(session_id=sid)
    msg = "Hi, I'm looking for a professional document scanner for my office in Dubai. I need to scan around 5,000 documents per day, including A4 and A3 papers. Can you recommend 3 suitable scanner models, compare their scanning speed, resolution, features and actual prices? My budget is AED 8,000."

    res = orchestrator.process_turn(msg, session_id=sid, state=state)
    reply = res["reply"]
    source = res["source"]

    assert "AM-C5000" not in reply or "printer" not in reply.lower()
    assert "DS-60000" in reply
    assert "DS-70000" in reply
    assert "DS-30000" in reply
    assert "40 ppm" in reply
    assert "600" in reply
    assert "5,000" in reply
    assert state.category == "scanners"
    assert source == "route:dedicated_a3_document_scanners"


def test_turn4_correction_and_a3_scanners():
    sid = "test_c08997f8_turn4"
    state = ConversationState(session_id=sid)
    # Simulate prior state trapped in office_printer
    state.category = "office_printer"
    state.awaiting_field = "daily_volume"
    state.active_product_id = "epson-am-c5000"

    msg = "I asked for a professional document scanner, not a multifunction printer. Why did you recommend the AM-C5000? Do you have dedicated A3 document scanners in your catalogue? Please show me three models with ADF scanning speed, optical resolution, daily duty cycle and prices."

    res = orchestrator.process_turn(msg, session_id=sid, state=state)
    reply = res["reply"]
    source = res["source"]

    # Must NOT repeat MFP qualification question
    assert "For A3 office multifunction printing" not in reply
    assert state.awaiting_field != "daily_volume"

    # Must explain why AM-C5000 was mentioned
    assert any(k in reply.lower() for k in ["apologies", "confusion", "mistakenly", "am-c5000"])

    # Must confirm dedicated A3 document scanners
    assert "dedicated" in reply.lower() and "scanner" in reply.lower()

    # Must show 3 models with required attributes
    assert "DS-60000" in reply
    assert "DS-70000" in reply
    assert "DS-30000" in reply
    assert "ADF Scanning Speed" in reply
    assert "Optical Resolution" in reply
    assert "Daily Duty Cycle" in reply
    assert any(k in reply for k in ["Price on Request", "AED 7,500", "AED 8,000"])

    # Must return UI product cards
    cards = res.get("product_cards", [])
    card_ids = [c.get("id") for c in cards]
    assert "epson-workforce-ds-60000" in card_ids
    assert "epson-workforce-ds-70000" in card_ids
    assert "epson-workforce-ds-30000" in card_ids
    assert state.category == "scanners"

