"""
Comprehensive Regression Test Suite for Kepler Tech Hardware Portfolio Vocabulary Matrix.
Tests all 6 product categories:
1. Photography & Fine Art Reproduction (photography_large_format)
2. Technical CAD, Architecture, Engineering & GIS (technical_large_format)
3. Dye-Sublimation Merchandise & Apparel (dye_sublimation)
4. Office Enterprise & Business Documents (office_printer)
5. Dedicated Document & Book Scanners (scanners)
6. Instant Event & Photo Booth Printers (citizen_photo)
"""

import pytest
from conversation.normalizer import normalize_category
from conversation.requirement_extractor import classify_category
from domain.conversation_state import ConversationState
from agent.orchestrator import orchestrator


class TestCategoryVocabularyMatrix:
    """Verifies that normalizer and classifier accurately identify each category across diverse phrasing and typos."""

    # ──────────────────────────────────────────────────────────────────────────
    # 1. Photography & Fine Art Reproduction (photography_large_format)
    # ──────────────────────────────────────────────────────────────────────────
    @pytest.mark.parametrize("query", [
        "hi, i need to start a priting business in dubai which is key focus to print artworks",
        "looking for a high-end giclee canvas printer for my art studio",
        "we need a printer that supports 1.5mm cotton rag fine art paper and archival inks",
        "can you suggest an artist prints printer for museum quality gallery reproductions",
        "i need epson sc-p900 for limited edition fineart photography",
    ])
    def test_photography_large_format_vocabulary(self, query):
        cat = normalize_category(query)
        assert cat == "photography_large_format", f"Failed for query: {query}"

    # ──────────────────────────────────────────────────────────────────────────
    # 2. Technical CAD, Architecture & Engineering (technical_large_format)
    # ──────────────────────────────────────────────────────────────────────────
    @pytest.mark.parametrize("query", [
        "we are an engineering office looking for a wide format plottaer for blueprints",
        "need a CAD printer for printing architectural floor plans and building elevations",
        "looking for an A0 plotter that can handle MEP schematics and HVAC drawings",
        "we need a technical plotter printer with integrated scanner for plan markups",
        "epson surecolor sc-t5400m 36 inch plotter",
    ])
    def test_technical_large_format_vocabulary(self, query):
        cat = normalize_category(query)
        assert cat == "technical_large_format", f"Failed for query: {query}"

    # ──────────────────────────────────────────────────────────────────────────
    # 3. Dye-Sublimation, Apparel & Custom Merchandise (dye_sublimation)
    # ──────────────────────────────────────────────────────────────────────────
    @pytest.mark.parametrize("query", [
        "i want to start a custom mug printing and t-shirt merchandise business",
        "looking for a dye sublimation printer for sportswear jerseys and apparel",
        "need a desktop setup for heat transfer and promotional gift printing in dubai",
        "we need a dy sublimation printer for polyester tshirts and ceramic mugs",
        "epson surecolor sc-f100 desktop sublimation printer",
    ])
    def test_dye_sublimation_vocabulary(self, query):
        cat = normalize_category(query)
        assert cat == "dye_sublimation", f"Failed for query: {query}"

    # ──────────────────────────────────────────────────────────────────────────
    # 4. Office Enterprise & Business Document Printing (office_printer)
    # ──────────────────────────────────────────────────────────────────────────
    @pytest.mark.parametrize("query", [
        "need a heavy-duty office copier to replace our old laser machine in our law firm",
        "looking for an A3 multifunction office printer for printing 1000 invoices and contracts daily",
        "need an offic pribter for high-volume corporate document printing",
        "departmental heat-free multifunction printer for school exam papers and office reports",
        "epson workforce enterprise am-c5000 50 ppm business printer",
    ])
    def test_office_printer_vocabulary(self, query):
        cat = normalize_category(query)
        assert cat == "office_printer", f"Failed for query: {query}"

    # ──────────────────────────────────────────────────────────────────────────
    # 5. Dedicated Document Scanners (scanners)
    # ──────────────────────────────────────────────────────────────────────────
    @pytest.mark.parametrize("query", [
        "i asked for a professional document scanner not a multifunction printer",
        "we need to digitize 5,000 documents per day in our archiving bureau",
        "looking for an A3 flatbed scanner with ADF for bound records and legal files",
        "standalone duplex document scannr with optical resolution of 600 dpi",
        "epson workforce ds-60000 high-speed departmental scanner",
    ])
    def test_scanners_vocabulary(self, query):
        cat = normalize_category(query)
        assert cat == "scanners", f"Failed for query: {query}"

    # ──────────────────────────────────────────────────────────────────────────
    # 6. Instant Event & Photo Booth Printing (citizen_photo)
    # ──────────────────────────────────────────────────────────────────────────
    @pytest.mark.parametrize("query", [
        "portable photo printer for wedding photobooths and 2x6 strip prints in Dubai",
        "looking for an instant dye-sub photo printer for party booths and 4x6 prints",
        "we need a citzen cx-02 photo printer for events",
        "citizen cz-01 compact portable event photo printer",
        "photo booth kiosk printer for instant red carpet party prints",
    ])
    def test_citizen_photo_vocabulary(self, query):
        cat = normalize_category(query)
        assert cat == "citizen_photo", f"Failed for query: {query}"


class TestEndToEndOrchestratorResolution:
    """Verifies that the full conversational pipeline produces verified models without generic fallback loops."""

    def test_artwork_startup_no_generic_loop(self):
        sid = "test_matrix_artwork"
        state = ConversationState(session_id=sid)
        msg = "hi, i need to start a priting business in dubai which is key focus to print artworks, can you suggest the best printer model that should i buy"
        res = orchestrator.process_turn(msg, session_id=sid, state=state)

        assert state.category == "photography_large_format"
        assert "What type of printing solution are you looking for" not in res["reply"]
        assert "SC-P900" in res["reply"] or "SC-P7500" in res["reply"]
        assert len(res.get("product_cards", [])) > 0

    def test_cad_plotter_no_generic_loop(self):
        sid = "test_matrix_cad"
        state = ConversationState(session_id=sid)
        msg = "we are an architectural engineering firm in Dubai and we need a 36-inch CAD plotter for printing blueprints"
        res = orchestrator.process_turn(msg, session_id=sid, state=state)

        assert state.category == "technical_large_format"
        assert "What type of printing solution are you looking for" not in res["reply"]
        assert "T5100" in res["reply"] or "T5400" in res["reply"] or "SC-T" in res["reply"]

    def test_sublimation_merchandise_no_generic_loop(self):
        sid = "test_matrix_sublimation"
        state = ConversationState(session_id=sid)
        msg = "i want to buy a sublimation printer for printing custom mugs and t-shirts in dubai"
        res = orchestrator.process_turn(msg, session_id=sid, state=state)

        assert state.category == "dye_sublimation"
        assert "What type of printing solution are you looking for" not in res["reply"]
        assert "SC-F100" in res["reply"] or "SC-F500" in res["reply"] or "F100" in res["reply"]

    def test_document_scanner_correction_no_generic_loop(self):
        sid = "test_matrix_scanner"
        state = ConversationState(session_id=sid)
        state.category = "office_printer"
        state.awaiting_field = "daily_volume"
        msg = "I asked for a professional document scanner, not a multifunction printer. Why did you recommend the AM-C5000? Do you have dedicated A3 document scanners in your catalogue? Please show me three models with ADF scanning speed, optical resolution, daily duty cycle and prices."
        res = orchestrator.process_turn(msg, session_id=sid, state=state)

        assert state.category == "scanners"
        assert "For A3 office multifunction printing with integrated scanning" not in res["reply"]
        assert "DS-60000" in res["reply"]
        assert "DS-70000" in res["reply"]
        assert "DS-30000" in res["reply"]

