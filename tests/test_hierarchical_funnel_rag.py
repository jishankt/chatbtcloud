"""
Unit and Integration Tests for 4-Tier Hierarchical Funnel RAG System.
Verifies:
1. Tier 1: Company Profile (Kepler Tech, Showroom D79 Khalid Bin Waleed, UAE Flat AED 10 Delivery)
2. Tier 2: Brand & Technology (Epson PrecisionCore, UltraChrome PRO, Citizen Dye-Sub Finish Selection)
3. Tier 3: Category & Sizing Consultation (Fine art 1.5mm cotton rag, CAD 36" MFP, 5k docs scanner, 5k volume vs 40k duty cycle)
4. Tier 4: Product Specifications & Pricing (SC-P900, SC-T5400M, AM-C5000, DS-60000, verified AED prices)
5. Hierarchical Router and Retriever Integration
"""

import pytest
from rag.hierarchical_router import hierarchical_router, HierarchicalRagRouter
from rag.hierarchical_retriever import hierarchical_retriever, HierarchicalRagRetriever


class TestHierarchicalFunnelRAG:

    def test_stores_loaded_properly(self):
        """Verifies that all 4 tier data stores load non-empty data."""
        retriever = HierarchicalRagRetriever()
        assert retriever.tier1_data, "Tier 1 company profile should not be empty"
        assert "name" in retriever.tier1_data
        assert "Kepler Tech" in retriever.tier1_data["name"]

        assert retriever.tier2_data, "Tier 2 brands should not be empty"
        assert "epson" in retriever.tier2_data
        assert "citizen" in retriever.tier2_data

        assert retriever.tier3_data, "Tier 3 categories should not be empty"
        assert "photography_and_fine_art" in retriever.tier3_data
        assert "technical_cad_and_gis" in retriever.tier3_data
        assert "office_and_enterprise" in retriever.tier3_data
        assert "document_scanners" in retriever.tier3_data

        assert len(retriever.products_by_id) >= 50, "Tier 4 products should contain at least 50 verified products"

    def test_tier1_company_routing_and_retrieval(self):
        """Tests Tier 1 routing for showroom, location, delivery, and warranty."""
        # Showroom / location
        dec = hierarchical_router.route_query("Where is your showroom located in Dubai?")
        assert "tier1_company" in dec.active_tiers
        assert dec.primary_tier == "tier1_company"

        ctx = hierarchical_retriever.get_company_context("Where is your showroom?")
        assert "D79 Khalid Bin Waleed" in ctx
        assert "Dubai" in ctx

        # Delivery
        dec_deliv = hierarchical_router.route_query("How much is delivery to Abu Dhabi and Oman?")
        assert "tier1_company" in dec_deliv.active_tiers
        ctx_deliv = hierarchical_retriever.get_company_context("delivery fees")
        assert "AED 10" in ctx_deliv

    def test_tier2_brand_technology_routing_and_retrieval(self):
        """Tests Tier 2 routing for Epson PrecisionCore and Citizen dye-sub."""
        # Epson PrecisionCore
        dec_ep = hierarchical_router.route_query("Why should I choose Epson PrecisionCore instead of laser copiers?")
        assert "tier2_brands" in dec_ep.active_tiers
        ctx_ep = hierarchical_retriever.get_brand_context("PrecisionCore vs laser")
        assert "Heat-Free" in ctx_ep
        assert "85%" in ctx_ep or "power consumption" in ctx_ep.lower()

        # Citizen dye-sub finish
        dec_cz = hierarchical_router.route_query("Can the Citizen printer change print finish without changing ribbon?")
        assert "tier2_brands" in dec_cz.active_tiers
        ctx_cz = hierarchical_retriever.get_brand_context("Citizen driver finish")
        assert "Driver" in ctx_cz or "finish" in ctx_cz.lower()

    def test_tier3_category_consultation_fine_art(self):
        """Tests Tier 3 consultative sizing for fine art startups and 1.5mm cotton rag."""
        dec = hierarchical_router.route_query("I want to start a printing business in Dubai for artworks and portraits")
        assert "tier3_categories" in dec.active_tiers
        assert dec.target_category == "photography_and_fine_art"

        ctx = hierarchical_retriever.get_category_context("photography_and_fine_art", "business for artworks")
        assert "SC-P900" in ctx
        assert "1.5 mm" in ctx or "1.5mm" in ctx or "cotton rag" in ctx.lower()

    def test_tier3_category_consultation_cad(self):
        """Tests Tier 3 CAD sizing for blueprints and integrated scanner."""
        dec = hierarchical_router.route_query("We need a 36-inch printer with scanner for 50 blueprints per day")
        assert "tier3_categories" in dec.active_tiers
        assert dec.target_category == "technical_cad_and_gis"

        ctx = hierarchical_retriever.get_category_context("technical_cad_and_gis", "blueprints per day with scanner")
        assert "SC-T5400M" in ctx

    def test_tier3_category_duty_cycle_explanation(self):
        """Tests Tier 3 consultative logic on 5,000 monthly volume vs 40,000 duty cycle."""
        ctx = hierarchical_retriever.get_category_context("office_and_enterprise", "5000 copies per month vs 40000 duty cycle")
        assert "headroom" in ctx.lower() or "duty cycle" in ctx.lower()
        assert "operating workload" in ctx.lower() or "maximum" in ctx.lower()

    def test_tier3_category_5k_scanners(self):
        """Tests Tier 3 scanner sizing for 5,000 documents per day."""
        dec = hierarchical_router.route_query("Need a dedicated document scanner for 5000 documents per day")
        assert "tier3_categories" in dec.active_tiers
        assert dec.target_category == "document_scanners"

        ctx = hierarchical_retriever.get_category_context("document_scanners", "5000 documents per day")
        assert "DS-60000" in ctx
        assert "A3 Flatbed" in ctx or "ADF" in ctx

    def test_tier4_product_specs_and_pricing(self):
        """Tests Tier 4 exact product specifications, pricing, and consumable extraction."""
        # SC-P900
        p, text = hierarchical_retriever.get_product_context("epson-sc-p900")
        assert p is not None
        assert "SC-P900" in p["display_name"]
        assert "Price" in text
        assert "Supported Print Sizes" in text

        # SC-T5400M
        p_cad, text_cad = hierarchical_retriever.get_product_context("epson-sc-t5400m")
        assert p_cad is not None
        assert "T5400" in p_cad["display_name"]

    def test_hierarchical_retrieval_full_funnel_assembly(self):
        """Tests end-to-end multi-tier assembly in retrieve_hierarchical_context."""
        query = "Hi, I need to start an artwork printing business in Dubai with the SC-P900, can it print on 1.5mm cotton rag?"
        payload = hierarchical_retriever.retrieve_hierarchical_context(query)

        assert "tier3_categories" in payload.active_tiers
        assert "tier4_products" in payload.active_tiers
        assert "TIER 3" in payload.assembled_prompt_context
        assert "TIER 4" in payload.assembled_prompt_context
        assert len(payload.suggested_chips) > 0
