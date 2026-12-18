from nlp.normalizer import normalize_text


def test_citizen_media_skus_are_not_expanded_by_alias_rules():
    # CX2.4x6 is a media part number; it must not turn into "CX-02.4x6"
    for sku in ("CX2.4x6", "CX2.6X8", "CY-MS46", "CX2W 812"):
        out = normalize_text(f"i need {sku}")["normalized_text"]
        assert sku.lower() in out.lower(), (sku, out)


def test_consumable_sku_message_is_detected_before_unified_layer():
    from agent.orchestrator import _is_direct_consumable_sku
    assert _is_direct_consumable_sku("i need C13T11C340")
    assert _is_direct_consumable_sku("CX2.4x6")
    assert not _is_direct_consumable_sku("what is the price of epson t5100")
