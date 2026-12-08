"""
Regression test for session 67c3d498-eba1-4e55-953c-810910ba5279:
User query:
'hi, i need to start a priting business in dubai which is key focus to print artworks, can you suggest the best printer model that should i buy'

Requirements:
1. Category must resolve to 'photography_large_format' (Fine art & artwork reproduction).
2. Must NOT prompt generic 'What type of printing solution are you looking for (e.g. Photo & Event, Technical CAD, or Office)?'
3. Must recommend verified Epson SureColor SC-P Series fine-art printers (SC-P900, SC-P7500, SC-P9500).
4. Must highlight UltraChrome PRO10/PRO12 pigment inks, archival longevity, and Pantone gamut.
5. Must return product cards for SC-P900, SC-P7500, and SC-P9500.
"""

import pytest
from domain.conversation_state import ConversationState
from agent.orchestrator import orchestrator


def test_artwork_printing_business_startup():
    sid = "test_artwork_startup_regression"
    state = ConversationState(session_id=sid)
    msg = "hi, i need to start a priting business in dubai which is key focus to print artworks, can you suggest the best printer model that should i buy"

    res = orchestrator.process_turn(msg, session_id=sid, state=state)
    reply = res["reply"]
    source = res["source"]

    # 1. Verification of routing and category
    assert source == "route:artwork_business_startup"
    assert state.category == "photography_large_format"

    # 2. Must not ask generic category prompt
    assert "What type of printing solution are you looking for" not in reply

    # 3. Must recommend key fine art models
    assert "SC-P900" in reply
    assert "SC-P7500" in reply
    assert "SC-P9500" in reply
    assert "UltraChrome" in reply

    # 4. Product cards must be attached
    card_ids = [c["id"] for c in res.get("product_cards", [])]
    assert "epson-sc-p900" in card_ids
    assert "epson-sc-p7500" in card_ids
    assert "epson-sc-p9500" in card_ids

