"""
Regression test suite for human/live chat audit session 3a2244ba-0eae-416a-b3bd-d8f1aec370c8.

Verified Bugs Remediated:
1. Product sticky trap on 'CX-02' when user requests 'CY-02':
   - "i also need cy o2 details" (letter-O typo)
   - "i said CY-02"
   - "i want more details about CY-02"
   - "i also need cy 02 details"
2. Residual slot poisoning on switching category from citizen_photo to office_printer:
   - Residual 'product_line': 'citizen' previously caused 0 office printers to match,
     leading to hallucination of invented 'Epson WorkForce 210'.
   - Fix ensures switch_category clears brand/model slots, allowing WF-C5890 to be recommended.
3. Model hallucination guard in ResponseComposer:
   - Ensures unapproved models like 'WorkForce 210' are rejected by _validate_composed_text.
4. History turns message duplication guard:
   - Ensures turn history is strictly 1 user + 1 assistant turn per interaction.
"""

import pytest
import re
from domain.conversation_state import ConversationState
from catalog.catalogue_loader import catalogue_loader
from catalog.catalogue_filter import catalogue_filter
from conversation.pre_classification_resolver import PreClassificationResolver
from agent.response_composer import ResponseComposer
from domain.response_context import ResponseContext, VerifiedEvidenceBundle


def test_cy02_resolution_when_cx02_was_active():
    """Verify that when CX-02 is the active product, explicit requests for CY-02 switch focus to CY-02."""
    state = ConversationState(session_id="test_cy02_switch")
    state.category = "citizen_photo"
    state.active_product = catalogue_loader.get_by_id("citizen-cx-02")
    state.active_product_id = "citizen-cx-02"

    queries = [
        ("i also need cy o2 details", "i also need cy o2 details"),
        ("i said cy-02", "i said CY-02"),
        ("i want more details about cy-02", "i want more details about CY-02"),
        ("i also need cy 02 details", "i also need cy 02 details"),
    ]

    for msg_l, raw in queries:
        # Reset to CX-02 to verify that sticky trap does not occur
        state.active_product = catalogue_loader.get_by_id("citizen-cx-02")
        state.active_product_id = "citizen-cx-02"

        res = PreClassificationResolver.resolve(msg_l, raw, state)
        assert res.handled is True, f"Query '{raw}' should be handled"
        assert state.active_product is not None
        assert state.active_product.get("id") == "citizen-cy-02", (
            f"Query '{raw}' failed to switch active product to CY-02; got: {state.active_product.get('id')}"
        )
        assert res.product_cards and res.product_cards[0].get("id") == "citizen-cy-02"
        assert "CY-02" in res.reply


def test_category_switch_clears_citizen_product_line():
    """Verify that switching from citizen_photo to office_printer cleanses product_line and matches WF-C5890."""
    state = ConversationState(session_id="test_cat_switch")
    state.category = "citizen_photo"
    state.requirements["category"] = "citizen_photo"
    state.requirements["product_line"] = "citizen"
    state.requirements["print_sizes"] = ["6x8", "4x6"]
    state.requirements["print_size"] = "6x8"

    # User switches category to office_printer
    state.switch_category("office_printer")
    assert "product_line" not in state.requirements or state.requirements["product_line"] != "citizen"
    assert state.requirements.get("brand") == "Epson"
    assert "print_sizes" not in state.requirements

    # Customer specifies A4 and 100 pages per day
    state.requirements["paper_size"] = "a4"
    state.requirements["daily_volume"] = 100

    matched, blocking = catalogue_filter.filter_and_rank("office_printer", None, state.requirements)
    assert len(matched) > 0, f"Expected matched office printers but got 0. Blocking: {blocking}"
    top_model = matched[0]
    assert top_model["id"] == "epson-wf-c5890-dwf"
    assert top_model["price"] == 1656.0


def test_response_composer_rejects_hallucinated_model():
    """Verify that _validate_composed_text catches hallucinated 'WorkForce 210'."""
    composer = ResponseComposer()
    context = ResponseContext(
        original_message="i need an a4 printer for 100 pages per day",
        normalized_message="i need an a4 printer for 100 pages per day",
        intent="RECOMMENDATION",
        conversation_stage="recommending",
        response_goal="recommend",
    )
    context.verified_evidence = VerifiedEvidenceBundle()

    hallucinated_reply = (
        "The Epson WorkForce 210 is a compact A4 printer designed for high-volume, "
        "low-intervention printing. It can handle up to 150 pages per day."
    )

    is_valid, violations = composer._validate_composed_text(hallucinated_reply, context)
    assert is_valid is False
    assert any("210" in v or "unapproved_model" in v for v in violations), (
        f"Expected violation for WorkForce 210, got: {violations}"
    )


def test_approved_model_passes_validation():
    """Verify that approved models like WF-C5890 pass response validation without false positives."""
    composer = ResponseComposer()
    context = ResponseContext(
        original_message="i need an a4 printer for 100 pages per day",
        normalized_message="i need an a4 printer for 100 pages per day",
        intent="RECOMMENDATION",
        conversation_stage="recommending",
        response_goal="recommend",
    )
    wf_c5890 = catalogue_loader.get_by_id("epson-wf-c5890-dwf")
    context.verified_evidence = VerifiedEvidenceBundle(active_product=wf_c5890)

    valid_reply = (
        "For your daily volume of 100 pages in A4 format, we recommend the **Epson WorkForce Pro WF-C5890**. "
        "It delivers fast print speeds up to 25 ipm with high-yield ink packs."
    )

    is_valid, violations = composer._validate_composed_text(valid_reply, context)
    assert is_valid is True, f"Approved model WF-C5890 should be valid, but got: {violations}"


def test_turn_history_no_duplication():
    """Verify that state.history_turns records exactly 1 user turn and 1 assistant turn per interaction."""
    from agent.orchestrator import orchestrator

    state = ConversationState(session_id="test_history_dedup")
    state.category = "citizen_photo"
    history = []

    res = orchestrator.process_turn(
        raw_message="hello i need a citizen printer",
        session_id=state.session_id,
        history=history,
        state=state,
    )

    assert len(state.history_turns) == 2, f"Expected exactly 2 turns, got {len(state.history_turns)}"
    assert state.history_turns[0]["role"] == "user"
    assert state.history_turns[1]["role"] == "assistant"
    # Ensure assistant turn matches the returned reply
    assert state.history_turns[1]["content"] == res["reply"]


def test_p700_speed_and_print_cost_not_hijacked_by_commercial_boilerplate():
    """Verify that 'i want the print speed and print cost?' on active SC-P700 is NOT hijacked into generic commercial boilerplate."""
    from agent.orchestrator import orchestrator

    state = ConversationState(session_id="test_p700_speed_cost")
    p700 = catalogue_loader.get_by_id("epson-sc-p700")
    state.active_product = p700
    state.active_product_id = "epson-sc-p700"
    state.set_canonical_focus("epson-sc-p700")
    state.category = "photography_large_format"
    state.pending_question = {"text": "Would you like technical specifications or an official commercial quote?", "slot": "next_step"}

    # 1. PreClassificationResolver must NOT intercept as guardrail:commercial_policy
    pre_res = PreClassificationResolver.resolve("i want the print speed and print cost?", "i want the print speed and print cost?", state)
    assert pre_res.source != "guardrail:commercial_policy"

    # 2. Full orchestrator turn must return SC-P700 speed & price/cost details
    res = orchestrator.process_turn("i want the print speed and print cost?", session_id=state.session_id, state=state)
    assert res["source"] != "guardrail:commercial_policy"
    assert "90 sec" in res["reply"] or "150 sec" in res["reply"]
    assert "3,400" in res["reply"] or "SC-P700" in res["reply"]

