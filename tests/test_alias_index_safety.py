from catalog.alias_index import alias_index


def test_typo_model_code_is_never_auto_accepted():
    # one character off a real model must ask for confirmation, not silently resolve
    for q in ("t5500", "p901", "cx-03"):
        m = alias_index.resolve(q)
        assert not m.is_exact, f"{q} resolved exactly to {getattr(m.product, 'get', lambda k: None)('id')}"


def test_known_aliases_still_resolve_exactly():
    assert alias_index.resolve("p-900").product["id"] == "epson-sc-p900"
    assert alias_index.resolve("sct 3100").product["id"] == "epson-sc-t3100"
    assert alias_index.resolve("cx02 w").product["id"] == "citizen-cx-02w"


def test_alias_brand_comes_from_catalogue():
    # Citizen products must be aliased under the citizen brand, never epson
    assert "citizen cz01" in alias_index.exact_alias_to_product
    assert "epson cz01" not in alias_index.exact_alias_to_product
    assert "epson p900" in alias_index.exact_alias_to_product
