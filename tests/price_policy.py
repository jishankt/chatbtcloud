"""Shared assertions for the pricing policy.

Policy (decided by the business): if a product's price is published on the website
(verified/cached), the bot states it. If it is not published, the bot must NOT state a
number and refers the customer to a quotation / the website instead.
"""
import re
from typing import Optional

from catalog.price_resolver import price_resolver

_THOUSANDS_NUMBER = re.compile(r"\b\d{1,3}(?:,\d{3})+\b")


def published_price_str(prod_id: str) -> Optional[str]:
    info = price_resolver.get_price_info(prod_id)
    if info.get("price") and not info.get("is_request"):
        return info.get("price_str")
    return None


def assert_price_policy(reply: str, prod_id: str) -> None:
    published = published_price_str(prod_id)
    low = reply.lower()
    if published:
        assert published.lower() in low, f"{prod_id}: published price {published} missing in: {reply}"
    else:
        assert not _THOUSANDS_NUMBER.search(reply), f"{prod_id}: unpublished price leaked: {reply}"
        assert any(w in low for w in ("quotation", "price on request", "keplertechllc.com", "specialist")), (
            f"{prod_id}: no quotation/website pointer in: {reply}"
        )
