from rag.router import _scrub_pii


def test_phone_numbers_and_emails_are_scrubbed_from_rag_telemetry():
    out = _scrub_pii("call me on +971 50 123 4567 or mail john@acme.com about CX-02")
    assert "123 4567" not in out and "john@acme.com" not in out
    assert "CX-02" in out and "[phone]" in out and "[email]" in out


def test_model_numbers_are_not_mistaken_for_phone_numbers():
    assert _scrub_pii("price of SC-T5400M and C13T11C340") == "price of SC-T5400M and C13T11C340"
