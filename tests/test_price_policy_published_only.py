"""Regression: prices are stated only when published on the website (price_resolver)."""
import re

from agent.orchestrator import _published_price_str
from catalog.catalogue_loader import catalogue_loader
from catalog.price_resolver import price_resolver
from conversation.pre_classification_resolver import PreClassificationResolver
from domain.conversation_state import ConversationState

_THOUSANDS = re.compile(r"\b\d{1,3}(?:,\d{3})+\b")


def _unpublished_ids():
    return [p["id"] for p in catalogue_loader.get_all() if not _published_price_str(p)]


def test_published_price_helper_matches_resolver():
    p = catalogue_loader.get_by_id("citizen-cx-02")
    assert _published_price_str(p) == "AED 4,385.00 (Excl. VAT)"


def test_more_features_never_leaks_unpublished_price():
    ids = _unpublished_ids()
    assert ids, "expected at least one product without a published price"
    for pid in ids[:5]:
        st = ConversationState(session_id=f"pp_{pid}")
        st.set_canonical_focus(pid)
        res = PreClassificationResolver.resolve("tell me more details", "tell me more details", st)
        if res.handled and res.source == "route:product_spec_attribute:detailed":
            assert "Official Price" not in res.reply, (pid, res.reply)
