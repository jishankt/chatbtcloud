"""
Deterministic post-composer validator for Grounded LLM Response Composer outputs.
Validates formatting, numeric/price grounding, model-code grounding, AnswerPlan
coverage, follow-up question gating, and meta/forbidden phrase hygiene.
"""

from dataclasses import dataclass, field
import json
import re
from typing import Any, Dict, List, Optional, Set

from config import KEPLER_BUSINESS_HOURS
from domain.response_context import ResponseContext


@dataclass
class ValidationResult:
    """Result of deterministic post-composer validation."""

    ok: bool
    errors: List[str] = field(default_factory=list)


_MODEL_CODE_RE = re.compile(
    r"\b(?:SC-[A-Z]?\d{3,5}[A-Z0-9]*|WF-[A-Z]?\d{3,5}[A-Z0-9-]*|AM-[A-Z]\d{3,5}[A-Z0-9]*|"
    r"EM-[A-Z]\d{3,5}[A-Z0-9]*|DS-\d{4,5}[A-Z0-9]*|ES-\d{3,5}[A-Z0-9]*|"
    r"C[XYZ]-?0[12]W?|C13[A-Z0-9]+)\b",
    re.IGNORECASE,
)

_PRICE_RE = re.compile(
    r"(?:\b(?:AED|USD|EUR|GBP)\s*([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)\s*(?:AED|USD|dirhams?)\b)",
    re.IGNORECASE,
)

_NUMBER_UNIT_RE = re.compile(
    r"\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(?:kg|lbs?|g|seconds?|secs?|s|ms|minutes?|mins?|ml|l|prints?|pages?|sheets?|dpi|ppm|ipm|ips|mm|cm|m|inch(?:es)?|in|gsm|%|colou?rs?|inks?|nozzles?|channels?|cartridges?)\b",
    re.IGNORECASE,
)

_DECIMAL_RE = re.compile(r"\b(\d+(?:,\d{3})*\.\d+)\b")

_META_PREFIX_RE = re.compile(
    r"^\s*(?:```|assistant\s*:|bot\s*:|ai\s*:|(?:sure[!.,]?\s*)?here(?:'s|\s+is)\s+(?:a|the|your)\s+[^\n:]{0,50}(?:reply|response|message)\s*:)",
    re.IGNORECASE,
)

_FORBIDDEN_PHRASES = (
    "as an ai",
    "kindly be informed",
    "thank you for your query",
    "according to our database",
    "based on your requirements",
)

_ATTRIBUTE_KEYWORDS: Dict[str, tuple] = {
    "print_speed": ("speed", "sec", "second", "ppm", "ipm", "ips", "fast", "prints/hour", "approx"),
    "scanning_speed": ("speed", "sec", "ppm", "ipm", "ips", "scan"),
    "speed": ("speed", "sec", "second", "ppm", "ipm", "ips"),
    "weight": ("weight", "weigh", "kg", "lbs"),
    "dimensions_weight": ("weight", "weigh", "kg", "mm", "cm", "dimension"),
    "dimensions": ("dimension", "mm", "cm", "footprint", "size"),
    "price": ("aed", "price", "quote", "quotation", "request", "vat"),
    "cost_per_print": ("per print", "aed", "cost", "media", "kit", "pack"),
    "print_cost": ("per print", "aed", "cost", "media", "kit", "pack"),
    "resolution": ("dpi", "resolution", "sharpness"),
    "total_colours": ("colour", "color", "ink", "ultrachrome", "channel"),
    "ink": ("ink", "ml", "ultrachrome", "cartridge", "ribbon", "tank"),
    "consumables": ("ink", "ml", "cartridge", "ribbon", "media", "pack", "roll", "box"),
    "yield_capacity": ("yield", "prints", "roll", "pack", "pages", "capacity"),
    "daily_duty_cycle": ("duty", "pages/day", "pages per day", "volume", "monthly"),
    "adf_capacity": ("adf", "feeder", "sheets", "pages"),
    "warranty": ("warranty", "year", "month", "on-site"),
    "supported_media": ("media", "paper", "roll", "sheet", "canvas", "cotton", "a4", "a3", "a0"),
    "media_thickness": ("thickness", "mm", "gsm", "thick"),
    "format_support": ("format", "size", "a4", "a3", "a0", "4x6", "6x8", "8x10", "8x12", "inch"),
}

_UNKNOWN_ACK_HINTS = ("don't have", "do not have", "not documented", "not listed", "not available", "confirm", "double-check", "technical team")


def _normalize_number(raw_num: str) -> str:
    """Normalizes numeric formatting (commas and trailing decimal zeros) for comparison."""
    cleaned = raw_num.replace(",", "").strip()
    if "." in cleaned:
        cleaned = cleaned.rstrip("0").rstrip(".")
    return cleaned


def _extract_model_codes(text: str) -> Set[str]:
    """Extracts normalized model codes from arbitrary text."""
    return {re.sub(r"[\s\-]", "", m.upper()) for m in _MODEL_CODE_RE.findall(text or "")}


def _collect_allowed_source_text(context: ResponseContext) -> str:
    """Collects serialized verified evidence, answer plan, and deterministic draft."""
    parts: List[str] = [KEPLER_BUSINESS_HOURS]
    if context.deterministic_draft:
        parts.append(context.deterministic_draft)
    if context.verified_evidence:
        parts.append(json.dumps(context.verified_evidence.to_dict(), ensure_ascii=False, default=str))
    plan = context.answer_plan or (context.verified_evidence.answer_plan if context.verified_evidence else None)
    if plan:
        parts.append(json.dumps(plan.to_dict(), ensure_ascii=False, default=str))
    return "\n".join(parts)


def _extract_all_numbers(text: str) -> Set[str]:
    """Extracts all normalized numbers from source text (including unit-attached like 8.4s, 25ml)."""
    nums: Set[str] = set()
    for m in re.findall(r"(?<!\d)(\d+(?:,\d{3})*(?:\.\d+)?)(?=\D|$)", text or ""):
        nums.add(_normalize_number(m))
    return nums


def _numbers_in(obj: Any) -> Set[str]:
    """All normalized numbers appearing anywhere inside a JSON-serializable object."""
    return _extract_all_numbers(json.dumps(obj, ensure_ascii=False, default=str))


def _per_product_numbers(context: ResponseContext) -> Dict[str, Set[str]]:
    """Maps product id -> numbers that belong to that product's own verified evidence."""
    out: Dict[str, Set[str]] = {}
    ev = context.verified_evidence
    if ev is None:
        return out
    prods: List[Dict[str, Any]] = []
    if ev.active_product:
        prods.append(ev.active_product)
    prods.extend(p for p in (ev.candidate_products or []) if isinstance(p, dict))
    for p in prods:
        pid = str(p.get("id") or "").strip()
        if pid:
            out.setdefault(pid, set()).update(_numbers_in(p))
    for pid, facts in (ev.field_facts or {}).items():
        out.setdefault(str(pid), set()).update(_numbers_in(facts))
    plan = context.answer_plan or ev.answer_plan
    if plan and plan.items:
        for item in plan.items:
            pid = (item.target_product_id or "").strip()
            if pid:
                out.setdefault(pid, set()).update(
                    _numbers_in([item.evidence_value, item.factual_claim])
                )
    return out


def _cross_product_errors(text: str, context: ResponseContext) -> List[str]:
    """Flags a number that sits next to product A but only belongs to product B's evidence."""
    per_product = _per_product_numbers(context)
    if len(per_product) < 2:
        return []
    errors: List[str] = []
    segments = [s for s in re.split(r"[\n]+|(?<=[.!?])\s+", text) if s.strip()]
    for seg in segments:
        seg_compact = re.sub(r"[\s\-]", "", seg.lower())
        mentioned = [
            pid for pid in per_product
            if any(c.lower() in seg_compact for c in _extract_model_codes(pid))
        ]
        if len(mentioned) != 1:
            continue  # ambiguous or no product named in this segment
        pid = mentioned[0]
        seg_nums: Set[str] = set()
        for g1, g2 in _PRICE_RE.findall(seg):
            if g1 or g2:
                seg_nums.add(_normalize_number(g1 or g2))
        seg_nums.update(_normalize_number(n) for n in _NUMBER_UNIT_RE.findall(seg))
        seg_nums.update(_normalize_number(n) for n in _DECIMAL_RE.findall(seg))
        own = per_product[pid]
        others = set().union(*(v for k, v in per_product.items() if k != pid))
        for n in sorted(seg_nums):
            if n and n not in own and n in others:
                errors.append(f"cross_product_number:{n}@{pid}")
    return errors


def validate_composer_output(output: str, context: ResponseContext) -> ValidationResult:
    """
    Validates LLM-composed output deterministically against ResponseContext.
    Returns ValidationResult(ok=True/False, errors=[...]).
    """
    errors: List[str] = []
    if not output or not output.strip():
        return ValidationResult(ok=False, errors=["empty_output"])

    text = output.strip()
    text_lower = text.lower()

    # 1. No markdown asterisks
    if "*" in text:
        errors.append("forbidden_markdown_asterisks")

    # 2. Meta prefix & forbidden phrases
    if _META_PREFIX_RE.match(text):
        errors.append("forbidden_meta_prefix")

    for phrase in _FORBIDDEN_PHRASES:
        if phrase in text_lower:
            errors.append(f"forbidden_phrase:{phrase}")

    # 3. Follow-up question check when allowed_followup is empty
    if not (context.allowed_followup or "").strip():
        if "?" in text or "؟" in text:
            errors.append("unallowed_followup_question")

    source_text = _collect_allowed_source_text(context)
    allowed_numbers = _extract_all_numbers(source_text)

    # 4. Grounded prices, numbers + units, and decimals
    output_nums: Set[str] = set()
    for g1, g2 in _PRICE_RE.findall(text):
        raw = g1 or g2
        if raw:
            output_nums.add(_normalize_number(raw))
    for num in _NUMBER_UNIT_RE.findall(text):
        output_nums.add(_normalize_number(num))
    for dec in _DECIMAL_RE.findall(text):
        output_nums.add(_normalize_number(dec))

    ungrounded_nums = sorted(n for n in output_nums if n and n not in allowed_numbers)
    if ungrounded_nums:
        errors.append(f"ungrounded_numbers:{','.join(ungrounded_nums)}")

    errors.extend(_cross_product_errors(text, context))

    # 5. Grounded model codes (derived dynamically at runtime)
    allowed_codes = _extract_model_codes(source_text)
    output_codes = _extract_model_codes(text)
    unknown_codes = sorted(c for c in output_codes if c not in allowed_codes)
    if unknown_codes:
        errors.append(f"unknown_model_codes:{','.join(unknown_codes)}")

    # 6. AnswerPlan product coverage & requested attribute coverage
    plan = context.answer_plan or (context.verified_evidence.answer_plan if context.verified_evidence else None)
    text_compact = re.sub(r"[\s\-]", "", text_lower)
    if plan and plan.items and not plan.needs_clarification:
        seen_pids: Set[str] = set()
        for item in plan.items:
            pid = (item.target_product_id or "").strip()
            pname = (item.target_product_name or "").strip()
            if not pid and not pname:
                continue
            key = pid or pname
            if key in seen_pids:
                continue
            seen_pids.add(key)
            item_codes = _extract_model_codes(f"{pid} {pname}")
            matched = any(c.lower() in text_compact for c in item_codes) if item_codes else (pname.lower() in text_lower)
            if not matched:
                errors.append(f"missing_plan_product:{pname or pid}")

    for attr in (context.requested_attributes or []):
        attr_l = str(attr).strip().lower()
        if not attr_l or attr_l in ("none", "null", "n/a", "general"):
            continue
        keywords = _ATTRIBUTE_KEYWORDS.get(attr_l, (attr_l.replace("_", " "),))
        covered = any(kw in text_lower for kw in keywords) or any(ack in text_lower for ack in _UNKNOWN_ACK_HINTS)
        if not covered:
            errors.append(f"missing_requested_attribute:{attr_l}")

    return ValidationResult(ok=len(errors) == 0, errors=errors)
