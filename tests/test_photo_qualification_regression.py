"""
Regression tests for photo printer qualification, mobile apostrophe formatting,
desktop selection, and history persistence deduplication.
"""

import unittest
from agent.orchestrator import orchestrator
from domain.conversation_state import ConversationState
from persistence.state_repository import StateRepository


class TestPhotoQualificationRegression(unittest.TestCase):
    def test_turn1_and_desktop_selection(self):
        """User saying 'desktop one' immediately resolves to SC-P700 without repeating question."""
        state = ConversationState(session_id="test_reg_desktop_selection")
        t1 = orchestrator.process_turn("hello i want to buy a new epson photo printer", session_id=state.session_id, state=state)
        self.assertEqual(state.awaiting_field, "photography_print_width")

        t2 = orchestrator.process_turn("i think desktop one is perfect", session_id=state.session_id, state=state)
        self.assertIsNone(state.awaiting_field)
        self.assertIn("Epson SureColor SC-P700", t2["reply"])
        self.assertIn("3,400.00", t2["reply"])
        self.assertTrue(any(c.get("id") == "epson-sc-p700" for c in t2.get("product_cards", [])))

    def test_apostrophe_13_inch_selection(self):
        """User typing 13' resolves immediately to SC-P700."""
        state = ConversationState(session_id="test_reg_13_quote")
        orchestrator.process_turn("hello i want to buy a new epson photo printer", session_id=state.session_id, state=state)
        self.assertEqual(state.awaiting_field, "photography_print_width")

        t2 = orchestrator.process_turn("13'", session_id=state.session_id, state=state)
        self.assertIsNone(state.awaiting_field)
        self.assertIn("Epson SureColor SC-P700", t2["reply"])
        self.assertTrue(any(c.get("id") == "epson-sc-p700" for c in t2.get("product_cards", [])))

    def test_apostrophe_17_inch_selection(self):
        """User typing 17' resolves immediately to SC-P900."""
        state = ConversationState(session_id="test_reg_17_quote")
        orchestrator.process_turn("hello i want to buy a new epson photo printer", session_id=state.session_id, state=state)
        self.assertEqual(state.awaiting_field, "photography_print_width")

        t2 = orchestrator.process_turn("17'", session_id=state.session_id, state=state)
        self.assertIsNone(state.awaiting_field)
        self.assertIn("Epson SureColor SC-P900", t2["reply"])
        self.assertTrue(any(c.get("id") == "epson-sc-p900" for c in t2.get("product_cards", [])))

    def test_merge_histories_no_duplication_on_markdown(self):
        """merge_histories must not duplicate entries when markdown bolding differs."""
        base = [
            {"role": "user", "content": "hello i want to buy a new epson photo printer"},
            {"role": "assistant", "content": "Understood! Kepler supplies official **Epson SureColor SC-P Series**."},
        ]
        incoming = [
            {"role": "user", "content": "hello i want to buy a new epson photo printer"},
            {"role": "assistant", "content": "Understood! Kepler supplies official Epson SureColor SC-P Series."},
            {"role": "user", "content": "i think desktop one is perfect"},
            {"role": "assistant", "content": "For 13″ desktop photo printing, we recommend SC-P700."},
        ]
        merged = StateRepository.merge_histories(base, incoming)
        # Should have exactly 4 turns, NOT 6
        self.assertEqual(len(merged), 4)


if __name__ == "__main__":
    unittest.main()

