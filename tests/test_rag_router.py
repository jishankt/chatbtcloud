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


def test_rerank_hits_caps_and_logs(caplog):
    from rag.reranker import rerank_hits

    fake_hits = [
        {"sku": "A1", "title": "Office Printer Basic", "text": "slow monochrome", "score": 0.62},
        {"sku": "A2", "title": "Office Laser 50k", "text": "best printer for office under 50k fast", "score": 0.61},
        {"sku": "A3", "title": "Photo Studio", "text": "fine art canvas", "score": 0.65},
        {"sku": "A4", "title": "Event Booth", "text": "dye sub", "score": 0.63},
    ]
    with caplog.at_level("INFO"):
        top = rerank_hits("best printer for office under 50k", fake_hits, top_k=2)
    assert len(top) == 2
    assert any("RERANK: in=4 out=2" in rec.message for rec in caplog.records)


def test_router_reranks_when_4_or_more_dense_hits():
    fake_hits = [
        {"sku": f"S{i}", "title": f"Printer {i}", "text": "office printer", "score": 0.7 - i * 0.01}
        for i in range(5)
    ]
    with mock.patch("rag.router.hierarchical_retriever.tier4", return_value=[]), \
         mock.patch("rag.router._dense_search", return_value=fake_hits), \
         mock.patch("rag.router.RERANK_ENABLED", True):
        res = route_and_retrieve("best printer for office", intent="product_specific")
    assert res.tier == "dense"
    assert len(res.records) == 3
    assert res.reranked is True


def test_infer_rag_intent_and_record_rag_turn(tmp_path):
    from rag import router

    assert router.infer_rag_intent("showroom evide?") == "showroom"
    assert router.infer_rag_intent("Epson undo?") == "brand_info"
    assert router.infer_rag_intent("only photo and technical?") == "category_list"
    assert router.infer_rag_intent("Epson warranty ethra varsham?") == "warranty"
    assert router.infer_rag_intent("best printer for office under 50k") == "product_specific"

    log_file = tmp_path / "rag_turns.jsonl"
    with mock.patch.object(router, "_RAG_LOG_PATH", log_file):
        res = router.route_and_retrieve("showroom evide?", intent="showroom")
        router.record_rag_turn(res, final_answer="Our Dubai showroom is in Al Quoz.")
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert '"tier": "tier1"' in content
    assert '"final_answer": "Our Dubai showroom is in Al Quoz."' in content


def test_rag_text_viewer_lists_and_formats():
    from rag.rag_text_viewer import get_rag_document_text, list_rag_documents

    docs = list_rag_documents()
    ids = {d["id"] for d in docs}
    assert {"tier1_company", "tier2_brands", "tier3_categories", "tier4_products", "products_dense"} <= ids

    t4 = get_rag_document_text("tier4_products")
    assert t4["exists"] is True
    assert t4["record_count"] == 72
    assert "SC-T3700E" in t4["text"]
    assert "Warranty: 12-month on-site" in t4["text"]


def test_relevance_cross_check_catches_mismatches_and_validates():
    from validators.relevance_cross_check import check_query_reply_alignment, reconcile_with_rag_llm

    r1 = check_query_reply_alignment(
        "what is the memory capacity of cx 02",
        "Verified print roll capacities: 400 prints per roll.",
        source="route:product_spec_attribute",
    )
    assert not r1.ok
    assert r1.reason == "missing_requested_concept:memory_storage"

    r2 = check_query_reply_alignment(
        "does Citizen CX-02 support macOS?",
        "Here are the verified specifications and key features for the Citizen CX-02...",
        source="route:model_detail",
    )
    assert not r2.ok
    assert r2.reason == "generic_spec_dump_for_specific_question"

    r_ok = check_query_reply_alignment(
        "does Citizen CX-02 support macOS?",
        "Yes, the Citizen CX-02 supports Windows 10/11 and macOS.",
        source="route:product_spec_attribute",
    )
    assert r_ok.ok

    class _FakeOllama:
        def __init__(self, reply_text):
            self._reply = reply_text

        def compose(self, **kwargs):
            return {"success": True, "response": self._reply}

    bad_txt, bad_ok = reconcile_with_rag_llm(
        "how many nozzles does SC-T7700DL have?",
        "Here are the verified specifications...",
        source="route:model_detail",
        ollama_client=_FakeOllama("It costs AED 999999 and has 9999 nozzles."),
        reason="generic_spec_dump_for_specific_question",
    )
    assert not bad_ok

    good_txt, good_ok = reconcile_with_rag_llm(
        "how many nozzles does SC-T7700DL have?",
        "Here are the verified specifications...",
        source="route:model_detail",
        ollama_client=_FakeOllama("The Epson SC-T7700DL has 1,600 Nozzles per Color."),
        reason="generic_spec_dump_for_specific_question",
    )
    assert good_ok
    assert "1,600" in good_txt

    r_price = check_query_reply_alignment(
        "cheapest citizen photo printer",
        "We carry Citizen dye-sublimation printers: CZ-01, CX-02, CY-02, CX-02W.",
        source="qualification:category_prompt",
    )
    assert not r_price.ok
    assert r_price.reason == "missing_requested_concept:price_cheapest"

    r_weight = check_query_reply_alignment(
        "weight of citizen cz-01",
        "Citizen CZ-01 prints 4x6 in 18.8 seconds.",
        source="route:product_spec_attribute",
    )
    assert not r_weight.ok
    assert r_weight.reason == "missing_requested_concept:weight_lightest"

    r_dpi = check_query_reply_alignment(
        "resolution of sc-t3700e",
        "Epson SC-T3700E is a 24-inch technical printer.",
        source="route:model_detail",
    )
    assert not r_dpi.ok
    assert r_dpi.reason == "missing_requested_concept:resolution_dpi"

    captured_prompts = []

    class _HistOllama:
        def compose(self, **kwargs):
            captured_prompts.append(kwargs["messages"][-1]["content"])
            return {"success": True, "response": "The Epson SC-T7700DL has 1,600 Nozzles per Color."}

    _, hist_ok = reconcile_with_rag_llm(
        "how many nozzles does it have?",
        "Here are the verified specifications for SC-T7700DL...",
        source="route:model_detail",
        ollama_client=_HistOllama(),
        reason="generic_spec_dump_for_specific_question",
        recent_history=[
            {"role": "user", "content": "tell me about SC-T7700DL"},
            {"role": "assistant", "content": "SC-T7700DL is a 44-inch technical printer."},
        ],
    )
    assert hist_ok
    assert "RECENT_CONVERSATION:" in captured_prompts[0]
    assert "tell me about SC-T7700DL" in captured_prompts[0]

    r_reset = check_query_reply_alignment(
        'But i need mazimum width of 24"',
        "Please select your application. Office, CAD, Photo...",
        source="unified:clarify",
    )
    assert not r_reset.ok
    assert r_reset.reason == "unexpected_category_reset"

    r_neg = check_query_reply_alignment(
        "What do you feel, the passports size photos falling in cad catagory??",
        "Kepler Tech supplies the Epson SureColor T-Series for CAD.",
        source="route:cad",
    )
    assert not r_neg.ok
    assert r_neg.reason == "misrouted_negated_category"

    r_comp = check_query_reply_alignment(
        "Which one is better?",
        "The Citizen CX-02 features verified print speeds: 8.4s.",
        source="route:product_spec_attribute",
    )
    assert not r_comp.ok
    assert r_comp.reason == "comparison_needs_both_models"

    from validators.relevance_cross_check import sanitize_llm_reply
    assert sanitize_llm_reply("This printer offers high quality at an affordable price of .") == "This printer offers high quality."

    r_canon = check_query_reply_alignment(
        "Which one is better?",
        "You might want to consider the Canon PIXMA Pro-10S Mark II and Epson SC-P700.",
        source="recommendation:catalogue_list",
    )
    assert not r_canon.ok
    assert r_canon.reason == "unverified_brand_hallucination"

    r_rep = check_query_reply_alignment(
        "Why you sending the same answer in mutiple time",
        "The Epson SureColor SC-P8500D is not suitable for 6x8 photos.",
        source="unified:answer",
    )
    assert not r_rep.ok
    assert r_rep.reason == "repetition_complaint_needs_apology"

    r_why = check_query_reply_alignment(
        "Technical CAD. I need to print 36-inch architectural drawings. Which models would you recommend and why?",
        "The Epson SureColor SC-T5405 provides a maximum print resolution of 2,400 x 1,200 DPI.",
        source="unified:answer",
    )
    assert not r_why.ok
    assert r_why.reason == "recommendation_missing_rationale"

    r_tbl_choice = check_query_reply_alignment(
        "For low-volume 36-inch architectural drawings, choose either the SC-T5100 or SC-T5405 and explain why.",
        "Here is a side-by-side comparison of Epson SureColor SC-T5100 and Epson SureColor SC-T5405.\n| Specification | SC-T5100 | SC-T5405 |\n| :--- | :--- | :--- |",
        source="route:comparison",
    )
    assert not r_tbl_choice.ok
    assert r_tbl_choice.reason == "comparison_needs_choice_rationale"


def test_comparison_sc_t5100_ink_row_has_no_html_amp():
    from catalog.catalogue_loader import catalogue_loader
    from catalog.comparison_engine import build_comparison_data, format_comparison_markdown_table

    p1 = catalogue_loader.get_by_id("epson-sc-t5100")
    p2 = catalogue_loader.get_by_id("epson-sc-t5405")
    assert p1 and p2
    cdata = build_comparison_data([p1, p2])
    md = format_comparison_markdown_table([p1, p2], cdata)
    assert "&amp;" not in md
    for row in cdata.get("criteria", []):
        for v in (row.get("values") or {}).values():
            assert "&amp;" not in str(v)





