"""
Test Suite verifying fixes for all issues discovered in session 65a43224-7928-48be-9d0d-ef1fb394a703:
1. Bare numeric model resolution ("8500", "9500", "3100", "3700")
2. Contextual ellipsis attribute carryover ("How about 9500" inherits thickness query)
3. "Yes" loop elimination: affirmative answers to quotation offers transition cleanly to lead capture
4. Media inquiry for Luster / Canvas rolls ("Do you have alister paper in stock?", "buy 44\" Luster paper")
5. Multi-model comparison ink volumes ("What colume of inks does these printer have as a replacement cartridge?")
"""

import pytest
from agent.orchestrator import orchestrator
from domain.conversation_state import ConversationState
from catalog.catalogue_loader import catalogue_loader
from conversation.pre_classification_resolver import PreClassificationResolver


def test_bare_model_number_and_ellipsis_thickness():
    sid = "test_audit_65a43224_ellipsis"
    state = ConversationState(session_id=sid)

    # Turn 1: Ask about thickness on 8500
    res1 = orchestrator.process_turn(
        "What will be the minimum and maximum thickness of the paper for SC-P8500D",
        session_id=sid,
        state=state
    )
    assert any(k in res1["reply"].lower() for k in ["0.07", "0.8", "1.5"])

    # Turn 2: Ellipsis query "How about 9500" should inherit media_thickness
    res2 = orchestrator.process_turn(
        "How about 9500",
        session_id=sid,
        state=state
    )
    # Must report SC-P9500 media thickness (0.08 mm to 1.5 mm)
    assert "9500" in res2["reply"]
    assert "0.08" in res2["reply"] and "1.5" in res2["reply"]
    assert "thickness" in res2["reply"].lower()


def test_yes_loop_lead_capture_progression():
    sid = "test_audit_65a43224_yes_loop"
    state = ConversationState(session_id=sid)
    state.active_product = catalogue_loader.get_by_id("epson-sc-p9500")
    state.active_product_id = "epson-sc-p9500"
    state.last_assistant_response = (
        "The Epson SureColor SC-P9500 supports media thickness from 0.08 mm to 1.5 mm.\n\n"
        "Would you like to review full technical specifications or request an official quotation for the Epson SureColor SC-P9500?"
    )

    # Customer replies "Yes"
    res1 = orchestrator.process_turn("Yes", session_id=sid, state=state)
    assert "quotation" in res1["reply"].lower()
    # Must request contact details (lead capture), NOT repeat "Would you like an official quotation...?"
    assert any(k in res1["reply"].lower() for k in ["name", "email", "phone", "contact"])
    assert state.awaiting_field == "contact_info"

    # If customer says "Yes please" again while awaiting contact info, guide them politely without looping
    res2 = orchestrator.process_turn("Yes please", session_id=sid, state=state)
    assert any(k in res2["reply"].lower() for k in ["email", "phone", "contact", "call"])


def test_luster_photo_paper_inquiry():
    sid = "test_audit_65a43224_luster"
    state = ConversationState(session_id=sid)
    state.active_product = catalogue_loader.get_by_id("epson-sc-p9500")
    state.active_product_id = "epson-sc-p9500"

    # Typo: "Do you have alister paper in stock?"
    res1 = orchestrator.process_turn("Do you have alister paper in stock?", session_id=sid, state=state)
    assert "luster" in res1["reply"].lower()
    assert len(res1.get("consumable_cards", [])) >= 1
    assert any("c13s042083" in str(c.get("sku", "")).lower() for c in res1["consumable_cards"])

    # Explicit: "I wish to buy 44” Luster paper, do you deal with this media"
    res2 = orchestrator.process_turn("I wish to buy 44” Luster paper, do you deal with this media", session_id=sid, state=state)
    assert "luster" in res2["reply"].lower()
    assert "44" in res2["reply"]
    assert len(res2.get("consumable_cards", [])) >= 1


def test_multi_model_comparison_ink_volumes():
    sid = "test_audit_65a43224_compare_inks"
    state = ConversationState(session_id=sid)

    # Turn 1: Comparison between T3100 and T3700D
    res1 = orchestrator.process_turn("What is difference between T3100 and T3700D?", session_id=sid, state=state)
    assert getattr(state, "compared_products", None) and len(state.compared_products) >= 2

    # Turn 2: "What colume of inks does these printer have as a replacement cartridge?"
    res2 = orchestrator.process_turn("What colume of inks does these printer have as a replacement cartridge?", session_id=sid, state=state)
    
    reply_low = res2["reply"].lower()
    # Must mention BOTH models
    assert "3700" in reply_low
    assert "3100" in reply_low
    # Must mention cartridge volumes for SC-T3700D (350ml or 700ml)
    assert "700" in reply_low or "350" in reply_low
    # Must mention cartridge volumes for SC-T3100 (26ml, 50ml, or 80ml)
    assert "80" in reply_low or "50" in reply_low or "26" in reply_low
    # Must attach consumables
    assert len(res2.get("consumable_cards", [])) >= 2

