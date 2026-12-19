"""Deterministic Citizen / order / stock behaviours found in the manual QA pass."""
import re

import pytest

from agent.orchestrator import Orchestrator
from domain.conversation_state import ConversationState

_o = Orchestrator()


def ask(q, focus=None):
    st = ConversationState(session_id=f"r3_{abs(hash((q, focus)))}")
    if focus:
        st.set_canonical_focus(focus)
    return _o.process_turn(q, session_id=st.session_id, state=st)


@pytest.mark.parametrize("q,pid", [
    ("does CX-02 have wifi", "citizen-cx-02"),
    ("does CX-02W have wifi", "citizen-cx-02w"),
    ("CX-02 il wifi undo", "citizen-cx-02"),
])
def test_citizen_wifi_is_answered_yes_no(q, pid):
    r = ask(q)
    assert r["source"] == "route:product_spec_attribute:connectivity"
    assert r["reply"].startswith("No,") and "Wi-Fi" in r["reply"] and "USB 2.0" in r["reply"]


def test_citizen_bluetooth_is_not_asserted_without_data():
    r = ask("does CZ-01 support bluetooth")
    assert "not listed" in r["reply"] and "USB 2.0" in r["reply"]


def test_connectivity_route_ignores_comparisons():
    assert ask("compare cx-02 and cz-01 wifi")["source"] == "route:comparison"


@pytest.mark.parametrize("q,expect", [
    ("how many prints per roll CX-02", "800 prints per box"),
    ("CY-02 roll yield", "1,400 prints per box"),
    ("CZ-01 4x6 prints per box", "300 prints per box"),
])
def test_citizen_media_yield(q, expect):
    r = ask(q)
    assert r["source"] == "route:consumables:media_yield" and expect in r["reply"]


def test_cost_per_print_still_goes_to_cost_route_and_uses_display_name():
    r = ask("cost per print CX-02")
    assert r["source"] == "route:consumables:cost_per_print"
    assert "citizen-cx-02 " not in r["reply"] and "Citizen CX-02" in r["reply"]


@pytest.mark.parametrize("q", ["CX2.6x8 price", "CY-MS68 price", "CZ-MS46 cost"])
def test_media_sku_price_uses_direct_sku_route(q):
    r = ask(q)
    assert r["source"] == "route:consumables:direct_sku"
    assert re.search(r"Official price: AED [\d,]+\.\d{2}", r["reply"])


def test_how_to_place_order_never_confirms_an_order():
    r = ask("how to place order")
    assert r["source"] == "route:order_process"
    assert "Reference #" not in r["reply"] and "confirmed" not in r["reply"].lower()


def test_confirm_order_without_product_asks_which_model():
    r = ask("confirm order")
    assert r["source"] == "route:order_needs_product"
    assert "48291" not in r["reply"]


def test_confirm_order_uses_real_lead_reference_not_hardcoded():
    r = ask("confirm order", focus="citizen-cx-02")
    assert r["source"] == "route:order_confirmed"
    assert "48291" not in r["reply"] and "Citizen CX-02" in r["reply"]


def test_stock_question_never_claims_availability():
    r = ask("is CX-02 in stock")
    assert r["source"] == "route:stock_availability"
    assert "actively stocked" not in r["reply"] and "can't see live" in r["reply"]
    assert "Citizen CX-02" in r["reply"]


def test_competitor_stock_question_goes_to_competitor_route():
    assert ask("Do you have the Canon imagePROGRAF in stock?")["source"] == "unified:competitor"
