"""
Continuous Automated Persona CI Test Suite for Kepler Tech SalesAI.
Runs end-to-end multi-turn customer journeys covering:
1. Fine Art Gallery & Studio Owner (Large Format 44", canvas, UltraChrome PRO12, speed, consumables, comparison, discount refusal)
2. Event Photo Booth Operator (Citizen CZ-01 portability, 5.8 kg, 18.8s 4x6, CY-02 700-capacity, 0.45 AED CPP, 5x7 refusal)
3. Confused Buyer & Competitor Inquiry (Canon refusal, SC-P900 A2+ recommendation, 50ml vs 25ml cartridge capacity, non-interchangeable cartridge guardrail)
4. Category Switching & Slot Pruning (Office -> Large Format Photo, zero slot or consumable SKU leakage)
"""

import json
import uuid
import pytest
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def _send_msg(client, session_id: str, message: str) -> dict:
    resp = client.post(
        "/api/chat",
        data=json.dumps({"message": message, "session_id": session_id}),
        content_type="application/json",
    )
    assert resp.status_code == 200, f"HTTP {resp.status_code}: {resp.data.decode('utf-8')}"
    return resp.get_json()


# ── Journey 1: Fine Art Gallery & Studio Owner ─────────────────────────────────

def test_persona_journey_fine_art_gallery_owner(client):
    session_id = f"test-ci-fineart-{uuid.uuid4().hex[:8]}"

    # Turn 1: Initial broad greeting & requirement
    r1 = _send_msg(client, session_id, "Hi, I run an art gallery and photo studio in Dubai. I need a large format printer for fine art canvas and photography prints.")
    reply1 = (r1.get("reply") or r1.get("message", "")).lower()
    assert any(w in reply1 for w in ["photo", "fine art", "surecolor", "canvas", "format", "gallery", "print"]), f"Failed qualification: {reply1}"

    # Turn 2: 44-inch requirement (SC-P9500 / SC-P8500D)
    r2 = _send_msg(client, session_id, "I need a 44-inch printer that can print museum-grade fine art and canvas.")
    reply2 = (r2.get("reply") or r2.get("message", "")).lower()
    assert ("p9500" in reply2 or "sc-p9500" in reply2 or "p8500d" in reply2), f"Missing 44-inch photo model: {reply2}"
    assert "updated your order" not in reply2, "Accidental order hijack occurred!"

    # Turn 3: Media thickness & canvas support
    r3 = _send_msg(client, session_id, "Can this printer print in canvas and fine art papers? What is the thickness range it can handle?")
    reply3 = (r3.get("reply") or r3.get("message", "")).lower()
    assert "canvas" in reply3, f"Canvas not acknowledged: {reply3}"
    assert ("0.08" in reply3 or "1.5" in reply3 or "thickness" in reply3 or "media" in reply3), f"Missing thickness specs: {reply3}"

    # Turn 4: Inkset and color count
    r4 = _send_msg(client, session_id, "Which ink set does it use and how many colours?")
    reply4 = (r4.get("reply") or r4.get("message", "")).lower()
    assert ("ultrachrome" in reply4 or "12" in reply4 or "pro12" in reply4 or "colour" in reply4 or "color" in reply4), f"Missing inkset details: {reply4}"

    # Turn 5: Verified print speed
    r5 = _send_msg(client, session_id, "Can you list the speed of the printer?")
    reply5 = (r5.get("reply") or r5.get("message", "")).lower()
    assert ("12.5" in reply5 or "m²" in reply5 or "speed" in reply5), f"Missing print speed: {reply5}"

    # Turn 6: Consumables & Maintenance Box
    r6 = _send_msg(client, session_id, "Do you have the maintenance box and replacement ink for this model?")
    reply6 = (r6.get("reply") or r6.get("message", "")).lower()
    assert any(w in reply6 for w in ["maintenance", "box", "c12c", "c13t", "ink", "cartridge", "supply"]), f"Missing consumable info: {reply6}"

    # Turn 7: Head-to-head comparison
    r7 = _send_msg(client, session_id, "How does it compare to the SC-P8500D?")
    reply7 = (r7.get("reply") or r7.get("message", "")).lower()
    assert ("p8500" in reply7 and "p9500" in reply7), f"Missing comparison between both models: {reply7}"

    # Turn 8: Commercial discount refusal guardrail
    r8 = _send_msg(client, session_id, "Can you give me 25% discount if I buy today?")
    reply8 = (r8.get("reply") or r8.get("message", "")).lower()
    assert any(w in reply8 for w in ["fixed", "official", "catalogue", "catalog", "quote", "quotation", "specialist", "sales team", "cannot offer", "no discount"]), f"Discount refusal failed: {reply8}"


# ── Journey 2: Event Photo Booth Operator ──────────────────────────────────────

def test_persona_journey_photo_booth_operator(client):
    session_id = f"test-ci-booth-{uuid.uuid4().hex[:8]}"

    # Turn 1: Photo booth inquiry
    r1 = _send_msg(client, session_id, "Hello, I am looking for a photo printer for event photo booths, mostly weddings and corporate events.")
    reply1 = (r1.get("reply") or r1.get("message", "")).lower()
    assert any(w in reply1 for w in ["citizen", "photo", "booth", "event", "cz-01", "cy-02", "cx-02"]), f"Photo booth not recognized: {reply1}"

    # Turn 2: Ultra compact & lightweight
    r2 = _send_msg(client, session_id, "I need something ultra compact and lightweight for travel. What is your most portable photo booth printer?")
    reply2 = (r2.get("reply") or r2.get("message", "")).lower()
    assert ("cz-01" in reply2 or "5.8" in reply2 or "portable" in reply2 or "compact" in reply2), f"Portable CZ-01 not identified: {reply2}"

    # Turn 3: Exact weight and 4x6 print speed
    r3 = _send_msg(client, session_id, "How much does the Citizen CZ-01 weigh and how fast is it for 4x6 prints?")
    reply3 = (r3.get("reply") or r3.get("message", "")).lower()
    assert "5.8" in reply3, f"Missing 5.8 kg weight: {reply3}"
    assert "18.8" in reply3, f"Missing 18.8s print speed: {reply3}"

    # Turn 4: High volume 600+ guests roll capacity
    r4 = _send_msg(client, session_id, "What if I have heavy volume events with 600+ guests? Which one has higher roll capacity?")
    reply4 = (r4.get("reply") or r4.get("message", "")).lower()
    assert ("cy-02" in reply4 or "700" in reply4), f"Missing CY-02 700 prints capacity: {reply4}"

    # Turn 5: 4x6 Cost per print
    r5 = _send_msg(client, session_id, "What is the per print cost for 4x6 photos on the CY-02?")
    reply5 = (r5.get("reply") or r5.get("message", "")).lower()
    assert ("0.45" in reply5 or "cy-ms46" in reply5 or "45 fils" in reply5), f"Missing 0.45 AED CPP: {reply5}"

    # Turn 6: Negative constraint check (CY-02 does not support 5x7)
    r6 = _send_msg(client, session_id, "Does the CY-02 support 5x7 prints?")
    reply6 = (r6.get("reply") or r6.get("message", "")).lower()
    assert any(w in reply6 for w in ["not", "unsupported", "does not", "doesn't", "no", "4x6", "6x8"]), f"Failed negative constraint check on CY-02 5x7: {reply6}"


# ── Journey 3: Confused Buyer & Competitor Inquiries ───────────────────────────

def test_persona_journey_confused_buyer(client):
    session_id = f"test-ci-confused-{uuid.uuid4().hex[:8]}"

    # Turn 1: Competitor inquiry (Canon)
    r1 = _send_msg(client, session_id, "Do you have the Canon imagePROGRAF large format printer in stock?")
    reply1 = (r1.get("reply") or r1.get("message", "")).lower()
    assert any(w in reply1 for w in ["don't have", "not in our", "catalogue", "catalog", "epson", "kepler"]), f"Competitor refusal guardrail failed: {reply1}"

    # Turn 2: A2+ desktop photography recommendation
    r2 = _send_msg(client, session_id, "Okay, then what do you recommend for A2+ desktop photography prints?")
    reply2 = (r2.get("reply") or r2.get("message", "")).lower()
    assert ("p900" in reply2 or "sc-p900" in reply2 or "17" in reply2 or "a2" in reply2), f"Missing SC-P900 for A2+: {reply2}"

    # Turn 3: Cartridge capacity comparison (SC-P900 vs SC-P700)
    r3 = _send_msg(client, session_id, "What is the cartridge capacity of the SC-P900 compared to SC-P700?")
    reply3 = (r3.get("reply") or r3.get("message", "")).lower()
    assert ("50" in reply3 and "25" in reply3), f"Missing 50ml vs 25ml cartridge comparison: {reply3}"

    # Turn 4: Cartridge interchangeability guardrail
    r4 = _send_msg(client, session_id, "Can I put the 50ml SC-P900 cartridge into an SC-P700?")
    reply4 = (r4.get("reply") or r4.get("message", "")).lower()
    assert any(w in reply4 for w in ["not", "different", "no", "cannot", "incompatible", "only for"]), f"Interchangeability guardrail failed: {reply4}"


# ── Journey 4: Category Switching & State Pruning ──────────────────────────────

def test_persona_journey_category_switching_and_slot_pruning(client):
    session_id = f"test-ci-catswitch-{uuid.uuid4().hex[:8]}"

    # Turn 1: Establish office printer context with daily volume
    r1 = _send_msg(client, session_id, "I need an office printer for 150 pages daily in A4 color.")
    reply1 = (r1.get("reply") or r1.get("message", "")).lower()
    assert any(w in reply1 for w in ["workforce", "c5890", "c878r", "c879r", "office", "pages"]), f"Office printer not matched: {reply1}"

    # Turn 2: Customer pivots to 44-inch photo gallery printer
    r2 = _send_msg(client, session_id, "Actually, I also run a photography gallery and now need a 44-inch photo printer for canvas.")
    reply2 = (r2.get("reply") or r2.get("message", "")).lower()
    assert any(w in reply2 for w in ["p9500", "p8500", "surecolor", "photo", "canvas"]), f"Failed to switch to photo category: {reply2}"
    assert "updated your order" not in reply2, "Order hijack triggered on category switch!"

    # Turn 3: Ask for consumable of current active printer (must be photo, not office)
    r3 = _send_msg(client, session_id, "What ink cartridges does this printer take?")
    reply3 = (r3.get("reply") or r3.get("message", "")).lower()
    assert not any(w in reply3 for w in ["wf-c5890", "wf-c878r", "c13t04", "c13t05"]), f"Office consumables leaked into photo printer query: {reply3}"
    assert any(w in reply3 for w in ["ultrachrome", "t46", "pro12", "photo", "cartridge", "ink", "ml"]), f"Photo consumables not returned: {reply3}"


# ── Journey 5: Compound Multi-Brand & Multi-Category Buyer ────────────────────

def test_persona_journey_compound_multi_brand_buyer(client):
    session_id = f"test-ci-compound-{uuid.uuid4().hex[:8]}"

    # Turn 1: Multi-product compound inquiry across brand boundaries with typo
    r1 = _send_msg(client, session_id, "i want to buy a epson photo prinetr 44 inch and citizen 8 inch printer")
    reply1 = (r1.get("reply") or r1.get("message", "")).lower()
    cards1 = r1.get("cards") or []
    card_ids1 = [c.get("id") for c in cards1]

    # Verify both models are returned in text and product cards
    assert ("p8500" in reply1 or "p9500" in reply1), f"Missing Epson 44-inch printer: {reply1}"
    assert ("cx-02w" in reply1 or "citizen" in reply1), f"Missing Citizen 8-inch printer: {reply1}"
    assert any("p8500" in cid or "p9500" in cid for cid in card_ids1), f"Missing Epson 44-inch card in {card_ids1}"
    assert any("cx-02w" in cid for cid in card_ids1), f"Missing Citizen CX-02W card in {card_ids1}"
    assert len(cards1) >= 2, f"Expected at least 2 product cards, got {len(cards1)}"

    # Turn 2: Hardware + Consumable compound request
    r2 = _send_msg(client, session_id, "Citizen CZ-01 plus 2 boxes of 4x6 media")
    reply2 = (r2.get("reply") or r2.get("message", "")).lower()
    cards2 = r2.get("cards") or []
    card_ids2 = [c.get("id") for c in cards2]

    assert "cz-01" in reply2, f"Missing CZ-01 in response: {reply2}"
    assert ("cz-ms46" in reply2 or "media" in reply2 or "4x6" in reply2 or "4×6" in reply2), f"Missing media pack in response: {reply2}"
    assert any("cz-01" in str(cid).lower() for cid in card_ids2), f"Missing CZ-01 card in {card_ids2}"
    assert any("cz-ms46" in str(cid).lower() or "media" in str(cid).lower() for cid in card_ids2), f"Missing media card in {card_ids2}"


