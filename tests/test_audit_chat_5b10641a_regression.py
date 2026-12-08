"""
Test Suite verifying universal fixes for session 5b10641a-6c13-4242-b971-3d1daad8f4fd failure modes:
1. Turn 0: Open-ended 'start a professional printing business in Dubai' qualifies business verticals without hallucinating fake models ('WorkForce 2100').
2. Turn 4: Architectural 36" CAD MFP recommendation honors AED 15,000 budget and presents SC-T5400M along with SC-T5100 budget alternative.
3. Turn 8: Multi-intent commercial inquiry (SC-T5400M price + VAT + delivery + installation + warranty + 2-unit discount) answers all operational terms.
4. Turn 12: Customer declining contact details does NOT get hijacked by showroom regex, respects privacy, and provides full pricing & operational breakdown.
5. Standalone operational inquiries (VAT, delivery, installation, warranty).
"""

import pytest
from agent.orchestrator import orchestrator
from domain.conversation_state import ConversationState
from catalog.catalogue_loader import catalogue_loader


def test_turn0_printing_business_startup_qualification():
    sid = "test_audit_5b10641a_turn0"
    state = ConversationState(session_id=sid)

    msg = "Hi, I'm planning to start a professional printing business in Dubai. Can you recommend a suitable printer and tell me the approximate investment?"
    res = orchestrator.process_turn(msg, session_id=sid, state=state)

    reply = res["reply"]
    source = res["source"]

    # Must NOT hallucinate non-existent models or arbitrary pricing
    assert "WorkForce 2100" not in reply
    assert "workforce 2100" not in reply.lower()

    # Must provide grounded qualification across core Kepler Tech verticals
    assert "Dye-Sublimation" in reply or "Sublimation" in reply
    assert "Photo Booth" in reply or "Citizen" in reply
    assert "CAD" in reply or "Architectural" in reply
    assert "Office" in reply or "WF-C5890" in reply
    assert source == "route:business_startup_qualification"


def test_turn4_cad_36inch_mfp_budget_qualification():
    sid = "test_audit_5b10641a_turn4"
    state = ConversationState(session_id=sid)
    state.category = "technical_large_format"

    msg = "I prefer a 36-inch multifunction printer because I also need to scan architectural drawings. My maximum budget is AED 15,000. Please recommend the best available models, show their actual prices and explain which one you would choose for my business."
    res = orchestrator.process_turn(msg, session_id=sid, state=state)

    reply = res["reply"]

    # Primary recommendation: SC-T5400M
    assert "SC-T5400M" in reply
    # Must explain budget reality: SC-T5400M is Price on Request (~18,500 - 21,500)
    assert any(k in reply for k in ["Price on Request", "18,500", "21,500"])
    # Must offer SC-T5100 as the 36" alternative within the AED 15,000 budget
    assert "SC-T5100" in reply
    assert "9,700" in reply


def test_turn8_sc_t5400m_compound_pricing_and_operational_terms():
    sid = "test_audit_5b10641a_turn8"
    state = ConversationState(session_id=sid)
    state.active_product = catalogue_loader.get_by_id("epson-sc-t5400m")
    state.active_product_id = "epson-sc-t5400m"

    msg = "Thank you. What is your best final price for the Epson SC-T5400M in Dubai? Does the price include VAT, delivery, installation and warranty? Can you also offer a discount if I purchase two units?"
    res = orchestrator.process_turn(msg, session_id=sid, state=state)

    reply = res["reply"]

    # Pricing
    assert any(k in reply for k in ["Price on Request", "18,500", "21,500"])
    # VAT (5% standard UAE VAT)
    assert "VAT" in reply and "5%" in reply
    # Delivery (Flat AED 10 across UAE)
    assert "AED 10" in reply or "flat" in reply.lower()
    # Installation (certified engineers)
    assert "installation" in reply.lower() or "on-site" in reply.lower()
    # Warranty (24-Month on-site warranty)
    assert "warranty" in reply.lower() or "24-month" in reply.lower()
    # Two units / discount
    assert any(k in reply.lower() for k in ["two", "discount", "volume"])


def test_turn12_declining_contact_details_no_showroom_hijack():
    sid = "test_audit_5b10641a_turn12"
    state = ConversationState(session_id=sid)
    state.active_product = catalogue_loader.get_by_id("epson-sc-t5400m")
    state.active_product_id = "epson-sc-t5400m"
    state.awaiting_field = "contact_info"

    msg = "I don't want to share my personal contact details yet. Can you at least provide an estimated price range for two Epson SC-T5400M printers, explain the VAT, delivery and installation charges, and tell me what warranty is included?"
    res = orchestrator.process_turn(msg, session_id=sid, state=state)

    reply = res["reply"]
    source = res["source"]

    # CRITICAL: Must NOT dump showroom address
    assert "route:business_info:showroom" != source
    assert "D79, Khalid Bin Waleed Road" not in reply

    # Must respectfully acknowledge declined contact details
    assert any(k in reply.lower() for k in ["no problem", "don't need to share", "respect", "pricing transparency"])

    # Must provide the operational breakdown
    assert any(k in reply for k in ["18,500", "21,500", "36,000", "41,000", "Price on Request"])
    assert "VAT" in reply and "5%" in reply
    assert "AED 10" in reply
    assert "installation" in reply.lower() or "on-site" in reply.lower()
    assert "24-month" in reply.lower() or "warranty" in reply.lower()

    # State awaiting_field must be cleared
    assert state.awaiting_field != "contact_info"


def test_standalone_operational_policies():
    sid = "test_ops_standalone"

    # VAT
    s1 = ConversationState(session_id=sid + "_vat")
    r1 = orchestrator.process_turn("Does the price include VAT?", session_id=sid + "_vat", state=s1)
    assert "5%" in r1["reply"] and "exclusive" in r1["reply"].lower()

    # Delivery
    s2 = ConversationState(session_id=sid + "_deliv")
    r2 = orchestrator.process_turn("How much is delivery in Dubai?", session_id=sid + "_deliv", state=s2)
    assert "AED 10" in r2["reply"]

    # Installation
    s3 = ConversationState(session_id=sid + "_install")
    r3 = orchestrator.process_turn("How long does installation take?", session_id=sid + "_install", state=s3)
    assert any(k in r3["reply"] for k in ["1 to 2 business days", "1–2 business days", "certified engineer"])

    # Warranty
    s4 = ConversationState(session_id=sid + "_warr")
    r4 = orchestrator.process_turn("What warranty is included?", session_id=sid + "_warr", state=s4)
    assert any(k in r4["reply"] for k in ["1-Year", "24-Month", "manufacturer warranty"])

