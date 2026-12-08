"""
Test regression test cases for live user chats:
1. '24 and 44 inchs' (typo 'inchs' + compound width handling)
2. 'what about 66 inchs' (catalogue ceiling guard > 64 inches)
3. 'I need to buy a Epson photo printer.' at session start (format qualification)
4. 'I need to buy a Epson photo printer.' when model is active (purchase / quotation assistance)
"""

import pytest
from conversation.dialogue_state import DialogueState, ReferentResolver
from conversation.understanding import understand_turn
from conversation.policy import PolicyEngine, PolicyAction
from conversation.response_plan import ResponsePlanBuilder
from conversation.product_flows import resolve_flowchart_step


def test_typo_inchs_and_multi_width():
    state = DialogueState(session_id="test-typo-multi")
    state.category = "photography_large_format"
    step = resolve_flowchart_step("photography_large_format", state.confirmed_slots, text="24 and 44 inchs")
    assert "24″" in step.question and "44″" in step.question
    assert "epson-sc-p6500d" in [step.target_product_id] + step.supporting_product_ids
    assert any("p8500" in pid or "p9500" in pid for pid in [step.target_product_id] + step.supporting_product_ids)


def test_catalogue_ceiling_guard_66_inches():
    state = DialogueState(session_id="test-ceiling")
    state.category = "photography_large_format"
    step = resolve_flowchart_step("photography_large_format", state.confirmed_slots, text="what about 66 inchs")
    assert "64 inches" in step.question
    assert "66" in step.question or "66" in step.explanation
    assert step.target_product_id == "epson-sc-p20500"


def test_purchase_intent_broad_start():
    state = DialogueState(session_id="test-buy-start")
    und = understand_turn("I need to buy a Epson photo printer.")
    res = ReferentResolver.resolve_turn(und, state)
    dec = PolicyEngine.decide(res, state)
    plan = ResponsePlanBuilder.build(dec, res, state)
    assert dec.action == PolicyAction.CLARIFY
    assert "13″ Desktop" in str(plan.chips)
    assert "64″ High-Volume" in str(plan.chips)


def test_purchase_intent_active_focus():
    state = DialogueState(session_id="test-buy-active")
    state.confirmed_slots["_leaf_product_id"] = "epson-sc-p20500"
    state.confirmed_slots["_flowchart_leaf_reached"] = True
    state.category = "photography_large_format"
    state.active_product_id = "epson-sc-p20500"
    state.last_user_message = "i need to know the price?"

    und = understand_turn("I need to buy a Epson photo printer.")
    res = ReferentResolver.resolve_turn(und, state)
    dec = PolicyEngine.decide(res, state)
    plan = ResponsePlanBuilder.build(dec, res, state)
    assert dec.action == PolicyAction.ANSWER
    assert "quotation" in plan.formatted_reply.lower() or "quote" in plan.formatted_reply.lower()
    assert "SC P20500" in plan.formatted_reply or "SC-P20500" in plan.formatted_reply
    # Ensure DPI is not hallucinated/repeated
    assert "DPI" not in plan.formatted_reply

