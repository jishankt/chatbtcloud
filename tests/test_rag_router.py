"""Unit tests for unified intent-driven RAG router (STEP 2)."""

from unittest import mock

from rag.router import route_and_retrieve, extract_sku


def test_extract_sku():
    assert extract_sku("I need CZ-MS46 price") == "CZ-MS46"
    assert extract_sku("hello there") is None


def test_sku_hit_prefers_exact_lookup():
    res = route_and_retrieve("CZ-MS46", intent="other")
    assert res.tier == "tier4"
    assert res.sku == "CZ-MS46"
    assert len(res.records) == 1


def test_sku_miss_falls_through_to_intent():
    with mock.patch("rag.router.rag_retriever.get_by_sku", return_value=None), \
         mock.patch("rag.router.hierarchical_retriever.tier4_lookup", return_value=None):
        res = route_and_retrieve("CZ-MS46 warranty", intent="warranty")
        assert res.tier == "tier1"


def test_tier1_company_warranty_delivery_showroom():
    for intent in ("company_info", "warranty", "delivery", "showroom"):
        res = route_and_retrieve("tell me details", intent=intent)
        assert res.tier == "tier1"
        assert res.records


def test_tier2_brand_info():
    res = route_and_retrieve("Epson undo?", intent="brand_info")
    assert res.tier == "tier2"
    assert res.records


def test_tier3_category_list():
    res = route_and_retrieve("only photo and technical?", intent="category_list")
    assert res.tier == "tier3"
    assert res.records


def test_product_specific_uses_tier4_or_dense():
    res = route_and_retrieve("Citizen CX-02 speed", intent="product_specific")
    assert res.tier in ("tier4", "dense")
    assert res.records


def test_fallback_merges_tier1_and_dense():
    res = route_and_retrieve("something vague", intent="unknown_intent")
    assert res.tier == "merged"
    assert res.records


def test_dense_cutoff_rejects_noise_and_filters_brand():
    from rag.retriever import rag_retriever
    noise_hi = rag_retriever.search_with_filter("hi", top_k=3, min_score=0.60)
    noise_wx = rag_retriever.search_with_filter("weather in Dubai", top_k=3, min_score=0.60)
    assert noise_hi == []
    assert noise_wx == []

    epson_hits = rag_retriever.search_with_filter(
        "36 inch CAD plotter for blueprints",
        top_k=3,
        min_score=0.60,
        metadata_filter={"brand": "Epson"},
    )
    assert epson_hits
    for h in epson_hits:
        assert "epson" in h["brand"].lower()
        assert h["score"] >= 0.60
        assert h["sku"]

