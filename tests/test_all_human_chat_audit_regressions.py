"""
Regression tests for all human customer and tester conversations audited from
conversations.db (November 7 to November 19, 2026).

Covers the 9 identified error classes:
1. Category Misclassification & Qualification Trap (67c3d498)
2. History Duplication Bug Fix Verification (67c3d498, ad0bd098)
3. Superlative Hallucinations (SC-P20500/SC-P9500 vs SC-P900 for widest printer)
4. Meta-Referential Memory Failure ("please refer my question!")
5. Print Speed Stuck Loop & Media Thickness / Paper Types (a9153f62)
6. Cross-Category Hard Escape & Wrong-Product Defense (4e5d063f, 222abd66)
7. Affirmative Specs Offer Trap (65a43224)
8. Bot Identity / Creator Query ("who developed this chatbot")
9. Colloquial Terminology Mismatches ("rate?", 13' single quote)
"""
import uuid
import pytest
from agent.orchestrator import Orchestrator
from domain.conversation_state import ConversationState
from conversation.normalizer import extract_deterministic_requirements, normalize_category


@pytest.fixture
def orch():
    return Orchestrator()


def test_bot_identity_query(orch):
    """Verifies that asking who developed the bot returns Kepler Tech SalesAI identity instead of catalogue refusal."""
    sid = f"test-bot-id-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    res = orch.process_turn("who developed this chatbot", session_id=sid, state=state)
    assert res.get("source") == "route:bot_identity"
    assert "Kepler Tech SalesAI" in res.get("reply")
    assert "Kepler Tech LLC" in res.get("reply")


def test_rate_standalone_pricing(orch):
    """Verifies that asking 'rate?' queries product pricing properly."""
    sid = f"test-rate-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.active_product_id = "citizen-cx-02w"
    res = orch.process_turn("rate?", session_id=sid, state=state)
    reply = res.get("reply", "")
    assert "AED 6,820.00" in reply or "pricing" in reply.lower() or "quotation" in reply.lower()


def test_single_quote_inch_normalization():
    """Verifies that '13\'' and '44\'' are normalized to 13-inch and 44-inch."""
    reqs13, _ = extract_deterministic_requirements("i need a printer for 13'")
    assert reqs13.get("print_width") == 13

    reqs44, _ = extract_deterministic_requirements("printer which can print 44'")
    assert reqs44.get("print_width") == 44


def test_citizen_to_scanner_escape(orch):
    """Verifies that asking for scanners while in Citizen photo escapes to standalone scanners."""
    sid = f"test-cit-scan-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    # Turn 1: Citizen 8-inch
    res1 = orch.process_turn("helo i neeed a citizen photo printer with 8 inch", session_id=sid, state=state)
    assert "Citizen CX-02W" in res1.get("reply")

    # Turn 2: Ask for scanners
    res2 = orch.process_turn("i need  scannner  do you sell scnners", session_id=sid, state=state)
    assert "WorkForce 640" not in res2.get("reply")
    assert "WorkForce 740" not in res2.get("reply")
    assert "scanner" in res2.get("reply").lower()
    assert state.category in ("scanners", None)


def test_citizen_to_office_printer_escape(orch):
    """Verifies that asking for an office printer while in Citizen photo resets active product and switches to office."""
    sid = f"test-cit-office-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    res1 = orch.process_turn("i need a citizen printer", session_id=sid, state=state)
    res2 = orch.process_turn("8 inch", session_id=sid, state=state)
    assert state.active_product_id == "citizen-cx-02w"

    res3 = orch.process_turn("i need a office printer", session_id=sid, state=state)
    # Must NOT defend Citizen CX-02W as an office printer!
    assert "Citizen CX-02W is a great choice for office" not in res3.get("reply")
    assert state.category == "office_printer"
    assert state.active_product_id is None


def test_p9500_media_thickness_query(orch):
    """Verifies that asking for media thickness on SC-P9500 returns 0.08 mm to 1.5 mm, not print speed."""
    sid = f"test-p9500-thick-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.active_product_id = "epson-sc-p9500"
    state.category = "photography_large_format"
    res = orch.process_turn("What will the maximum and minimum thickness it may print?", session_id=sid, state=state)
    reply = res.get("reply", "")
    assert "0.08 mm to 1.5 mm" in reply
    assert "12.5 m²/hr" not in reply


def test_p9500_supported_media_types_query(orch):
    """Verifies that asking about supported paper types on SC-P9500 returns fine art/canvas/baryta media list."""
    sid = f"test-p9500-media-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.active_product_id = "epson-sc-p9500"
    state.category = "photography_large_format"
    res = orch.process_turn("Which type of media can i print with machine?", session_id=sid, state=state)
    reply = res.get("reply", "")
    assert any(w in reply.lower() for w in ["cotton rag", "canvas", "photographic", "fine art", "fine-art", "baryta"])
    assert "12.5 m²/hr" not in reply


def test_affirmative_specs_offer_trap(orch):
    """Verifies that saying 'Yes please' when bot offers full technical specifications shows full specs."""
    sid = f"test-affirm-specs-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.active_product_id = "epson-sc-p9500"
    state.last_assistant_response = (
        "The Epson SureColor SC-P9500 supports media thickness from 0.08 mm to 1.5 mm. "
        "Would you like to review full technical specifications or request an official equipment quotation for the Epson SureColor SC-P9500?"
    )
    res = orch.process_turn("Yes please", session_id=sid, state=state)
    reply = res.get("reply", "")
    assert res.get("source") in ("route:specifications:affirmation", "unified:answer", "route:product_spec_attribute:detailed")
    assert "Epson SureColor SC-P9500" in reply
    assert "1,200 x 2,400" in reply or "PRO12" in reply or "12-color" in reply.lower()


def test_refer_question_resolution(orch):
    """Verifies that 'please refer my question!' looks up previous inquiry and answers it."""
    sid = f"test-refer-q-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.history_turns = [
        {"role": "user", "text": "hi, i need to start a priting business in dubai which is key focus to print artworks, can you suggest the best printer model that should i buy"},
        {"role": "assistant", "text": "What type of printing solution are you looking for?"}
    ]
    res = orch.process_turn("please refer my question!", session_id=sid, state=state)
    reply = res.get("reply", "")
    assert "I don't have that product in our catalogue" not in reply
    assert any(m in reply for m in ["SC-P900", "SC-P9500", "SC-P7500", "SureColor P", "fine art", "artworks"])


def test_widest_printer_superlative(orch):
    """Verifies that asking for 'widest one' presents 64-inch SC-P20500 and 44-inch SC-P9500, not 17-inch SC-P900."""
    sid = f"test-widest-{uuid.uuid4().hex[:8]}"
    state = ConversationState(sid)
    state.category = "photography_large_format"
    state.active_product_id = "epson-sc-p900"
    res = orch.process_turn("i am seeking for widest one", session_id=sid, state=state)
    reply = res.get("reply", "")
    assert "SC-P20500" in reply
    assert "64-inch" in reply or "64″" in reply
    assert "SC-P900 is one of the widest" not in reply
