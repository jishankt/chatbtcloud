"""
Comprehensive Regression Tests for Session dbf3fcbd-13ec-440f-b298-fe76c0c2d6a3 Fixes:
1. Turn 2: Suppress redundant & contradictory qualification format question once CZ-01 / ultra-compact is selected.
2. Turn 3: Format multi-value specifications (print speeds) into clean, human-readable bullet points with bold keys.
3. Turn 4: State verified catalogue list price directly (AED 3,200.00 Excl. VAT) instead of deflecting to website.
4. Active closing stage and quotation chips upon price inquiries.
5. Universal pricing support across CAD (SC-T3100), Photo (SC-P900), Office (WF-C5890), and Scanners (DS-32000 Quote-on-Request).
"""

import unittest
import uuid
from agent.orchestrator import Orchestrator
from domain.conversation_state import ConversationState


class TestCitizenAuditSessionFixes(unittest.TestCase):
    def setUp(self):
        self.orchestrator = Orchestrator()

    def test_end_to_end_audit_session_dbf3fcbd(self):
        """Replay exact 4-turn customer journey from session dbf3fcbd-13ec-440f-b298-fe76c0c2d6a3."""
        session_id = f"test_reg_audit_{uuid.uuid4().hex[:8]}"

        # Turn 1: Brand discovery
        r1 = self.orchestrator.process_turn("hello i need citizen photo printer", session_id=session_id)
        reply1 = r1.get("reply", "")
        self.assertIn("Citizen CZ-01", reply1)
        self.assertIn("Citizen CX-02", reply1)
        self.assertIn("Citizen CX-02W", reply1)
        state1 = r1.get("state")
        self.assertIsNotNone(state1.pending_question)

        # Turn 2: Form factor selection -> CZ-01 ultra-compact
        r2 = self.orchestrator.process_turn("i want ultra compact", session_id=session_id)
        reply2 = r2.get("reply", "")
        self.assertIn("Citizen CZ-01", reply2)
        # MUST NOT re-ask contradictory format question asking for 6x8 or 8x12
        self.assertNotIn("What format fits your photo booth: 4×6″, 6×8″, or 8×12″?", reply2)
        self.assertNotIn("What format fits your photo booth", reply2)
        state2 = r2.get("state")
        self.assertEqual(state2.active_product_id, "citizen-cz-01")
        self.assertIsNone(state2.pending_question)

        # Turn 3: Print speed specification
        r3 = self.orchestrator.process_turn("what is the print speed of this", session_id=session_id)
        reply3 = r3.get("reply", "")
        self.assertIn("CZ-01", reply3)
        # Specs must be formatted as clean bullet points, not raw semicolon text
        self.assertIn("• ", reply3)
        self.assertIn("4×4″", reply3)
        self.assertIn("16.3s", reply3)
        self.assertNotIn('4x4": 16.3s; 4x6": 18.8s', reply3)
        self.assertNotIn('16.3s;', reply3)

        # Turn 4: Price inquiry
        r4 = self.orchestrator.process_turn("i want to know the price?", session_id=session_id)
        reply4 = r4.get("reply", "")
        # Must state the verified catalogue list price
        self.assertIn("3,200.00", reply4)
        self.assertIn("AED", reply4)
        # Must NOT deflect to checking website
        self.assertNotIn("Commercial details are not provided directly in this chat", reply4)
        self.assertNotIn("check our official website at https://www.keplertechllc.com/", reply4)
        # Must provide commercial lead closing chips
        chips = r4.get("suggested_chips", [])
        self.assertTrue(any("Quote" in c or "Quotation" in c for c in chips))

    def test_universal_priced_models(self):
        """Verified catalogue list prices are stated for SC-T3100, SC-P900, and WF-C5890."""
        # CAD Plotter
        r_t3100 = self.orchestrator.process_turn("what is the price of sc-t3100", session_id=f"test_price_t3100_{uuid.uuid4().hex[:8]}")
        self.assertIn("3,880.00", r_t3100.get("reply", ""))
        self.assertIn("AED", r_t3100.get("reply", ""))

        # Photo Printer
        r_p900 = self.orchestrator.process_turn("what is the price of sc-p900", session_id=f"test_price_p900_{uuid.uuid4().hex[:8]}")
        self.assertIn("4,880.00", r_p900.get("reply", ""))
        self.assertIn("AED", r_p900.get("reply", ""))

        # Office Multifunction
        r_c5890 = self.orchestrator.process_turn("what is the price of epson wf-c5890", session_id=f"test_price_c5890_{uuid.uuid4().hex[:8]}")
        self.assertIn("1,656.00", r_c5890.get("reply", ""))
        self.assertIn("AED", r_c5890.get("reply", ""))

    def test_quote_on_request_model(self):
        """Enterprise/production equipment without list price states quote-on-request and offers commercial quotation."""
        r_ds32000 = self.orchestrator.process_turn("what is the price of ds-32000", session_id=f"test_price_ds32000_{uuid.uuid4().hex[:8]}")
        reply = r_ds32000.get("reply", "")
        self.assertTrue("on request" in reply.lower() or "quote" in reply.lower() or "quotation" in reply.lower())
        self.assertNotIn("Commercial details are not provided directly in this chat", reply)


if __name__ == "__main__":
    unittest.main()
