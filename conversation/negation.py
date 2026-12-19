"""Shared negation helpers so every layer reads "no scanner" the same way.

These work on plain text, never on an LLM, so they keep working when the model
server is down.
"""
import re

_ART = r"(?:an?\s+|the\s+|any\s+|a\s+separate\s+|separate\s+)?(?:integrated\s+|built-?in\s+|inbuilt\s+|dedicated\s+|document\s+)?"
_SCAN = r"(?:scann?(?:er|ers|ing)|scan|copy(?:ing)?\s+(?:and|or|&)\s+scann?(?:ing|er))"

_SCANNER_NEGATION = re.compile(
    rf"\b(?:no|without|skip|exclud\w*|minus)\s+{_ART}{_SCAN}\b"
    rf"|\b(?:do(?:es)?\s*n[o']?t|don'?t|dont|not|never|nothing)\s+(?:really\s+|actually\s+)?(?:need|want|require|looking\s+for|have\s+to\s+have)\w*\s+{_ART}{_SCAN}\b"
    rf"|\b{_SCAN}\s+(?:is\s+|are\s+)?(?:not|isn'?t|aren'?t)\s+(?:required|needed|necessary|important)\b"
    rf"|\b(?:scann?(?:er|ing)|scan)\s+not\s+(?:required|needed)\b"
    r"|\bprint[\s-]*only\b|\bnon[\s-]*scann\w+\b|\bstandalone\s+printer\b",
    re.I,
)

_SCANNER_REQUIRED_NEGATION = _SCANNER_NEGATION


def scanner_negated(text: str) -> bool:
    """True when the customer explicitly rules scanning out."""
    return bool(_SCANNER_NEGATION.search((text or "").lower()))
