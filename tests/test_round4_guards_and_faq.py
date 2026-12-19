"""Round 4: confirmed-fact FAQ answers, fabrication guards and LLM-gating behaviour."""
import pytest

from agent.orchestrator import (
    Orchestrator, _llm_reader_needed, _ungrounded_aed_amounts, _PLACEHOLDER_RE, OOS_FIXED_REPLY,
)
from domain.conversation_state import ConversationState

_o = Orchestrator()


def ask(q):
    st = ConversationState(session_id=f"r4_{abs(hash(q))}")
    return _o.process_turn(q, session_id=st.session_id, state=st)


@pytest.mark.parametrize("q,key,needle", [
    ("whatsapp number", "whatsapp", "+971 4 323 1008"),
    ("how can I contact sales", "contact", "sales@keplertech.ae"),
    ("do you provide training", "training", "included with on-site plotter installation"),
    ("can I pay in installments", "installments", "installment options are available"),
])
def test_confirmed_facts_answered_deterministically(q, key, needle):
    r = ask(q)
    assert r["source"] == f"route:faq:{key}" and needle in r["reply"]


@pytest.mark.parametrize("q", ["do you deliver to Abu Dhabi", "delivery time", "return policy"])
def test_delivery_and_returns_are_served_by_the_policy_engine_not_the_llm(q):
    r = ask(q)
    assert not r["source"].startswith("route:faq:"), r["source"]
    assert r["source"] != "unified:clarify", (q, r["source"], r["reply"])


@pytest.mark.parametrize("q", ["CX-02 not printing", "how to install CZ-01 driver", "CY-02 error light"])
def test_troubleshooting_never_invents_steps(q):
    r = ask(q)
    assert r["source"] == "route:faq:troubleshooting"
    assert "don't want to guess" in r["reply"] and "Download" not in r["reply"]


def test_no_volume_discount_claim_anywhere():
    import pathlib
    src = pathlib.Path("agent/orchestrator.py").read_text(encoding="utf-8")
    assert "qualifies for corporate package savings" not in src


def test_ungrounded_prices_are_detected_but_published_and_small_amounts_are_not():
    assert _ungrounded_aed_amounts("CX-02: AED 1,250 and CX-02W: AED 1,450") == [1250.0, 1450.0]
    assert _ungrounded_aed_amounts("The CX-02 is AED 4,385.00 (Excl. VAT); delivery AED 10; AED 0.61 per print") == []


def test_placeholders_are_detected():
    assert _PLACEHOLDER_RE.search("• Dimensions: [Insert dimensions if available]")


def test_llm_reader_is_skipped_for_deterministic_turns_but_kept_for_open_questions():
    for q in ["hi", "thanks", "price of CX-02", "compare t3100 and t5100", "CX2.4x6", "whatsapp number",
              "CX-02 not printing", "who is the president of USA"]:
        assert _llm_reader_needed(q, q.lower()) is False, q
    for q in ["I need a printer for printing wedding photos on location",
              "we run an architecture firm and need something for our drawings"]:
        assert _llm_reader_needed(q, q.lower()) is True, q


def test_out_of_scope_fixed_reply_names_only_our_range():
    assert "Epson and Citizen" in OOS_FIXED_REPLY and "Dell" not in OOS_FIXED_REPLY
