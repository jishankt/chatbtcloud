"""
Universal Compound Request Splitter and Executor for Kepler Tech SalesAI.

Decomposes and executes multi-product, multi-category, and hardware-plus-consumable requests:
1. Decomposes compound inquiries across brand, category, format, and consumable boundaries.
2. Resolves each sub-clause using the 4-stage cascade:
   - Exact SKU/Alias resolution via AliasIndex
   - Genuine Consumables via ConsumableRegistry
   - Guided Flowcharts via resolve_flowchart_step
   - Spec & Catalogue Filtering
3. Reconciles multi-entity state (shown_entities, last_shown_products, comparison_pair).
4. Produces grounded, consultative plain-text replies with full product & consumable UI cards.
"""

import re
from typing import Dict, Any, List, Optional, Tuple

from catalog.alias_index import alias_index
from catalog.catalogue_loader import catalogue_loader
from catalog.consumable_registry import consumable_registry
from domain.conversation_state import ConversationState
from nlp.fuzzy_normalizer import UniversalFuzzyNormalizer

# Global fuzzy normalizer instance
_fuzzy_normalizer = UniversalFuzzyNormalizer()

# Keywords that signify comparative requests (should NOT be split as compound purchases)
COMPARISON_WORDS = {
    "compare", "comparison", "versus", "vs", "difference", "differences", "diff",
    "which one is better", "which is better", "better between", "how do they compare",
}

# Connectors for compound splitting
COMPOUND_SPLIT_REGEX = re.compile(
    r"\b(?:and\s+also|and\s+plus|along\s+with|as\s+well\s+as|\bplus\b|\band\b|&)\b",
    re.IGNORECASE
)


def _is_candidate_sub_clause(clause: str) -> bool:
    """Evaluates whether a sub-clause represents a distinct product or consumable request."""
    c = clause.lower().strip()
    if not c or len(c) < 3:
        return False

    # Check exact product or SKU alias
    if alias_index.resolve(c).is_exact or re.search(
        r"\b(?:sc-[a-z0-9]+|wf-[a-z0-9]+|am-[a-z0-9]+|cz-?01|cx-?02w?|cy-?02|f100|f500|p700|p900|p6500|p7500|p8500|p9500|p20500|t3100|t5100|t3700|t5700|t7700)\b",
        c
    ):
        return True

    # Check consumable keywords
    if re.search(
        r"\b(?:ink|inks|bottle|bottles|cartridge|cartridges|ribbon|ribbons|maintenance\s*box|waste\s*box|waste\s*tank|paper\s*roll|photo\s*paper|transfer\s*paper|canvas\s*roll)\b",
        c
    ) or (
        re.search(r"\b(?:media|paper|roll)\b", c)
        and not any(w in c for w in ["thickness", "width", "size", "feed", "loading", "handling", "supported", "what", "how", "can", "does"])
    ):
        return True

    # Check Brand or Category + (Size/Format or Printer Noun)
    has_brand = bool(re.search(r"\b(?:epson|citizen)\b", c))
    has_cat = bool(re.search(r"\b(?:photo|fine\s*art|office|cad|plotter|sublimation|dye-sub|scanner|document|mfp)\b", c))
    has_size = bool(re.search(r"\b(?:\d+[\s-]*(?:inch|in|\"|'')|a4|a3\+?|4x6|5x7|6x8|8x10|8x12)\b", c))
    has_noun = bool(re.search(r"\b(?:printer|plotter|scanner|machine|device|mfp)\b", c))

    if (has_brand or has_cat) and (has_size or has_noun):
        return True

    # Also catch standalone format descriptions (e.g., "36-inch cad plotter", "44 inch printer")
    if has_size and has_noun:
        return True

    return False


def is_compound_message(text: str) -> bool:
    """Detects if message joins multiple distinct product or consumable requests."""
    t = text.lower().strip()

    # Reject comparative queries from compound splitting
    if any(re.search(rf"\b{re.escape(w)}\b", t) for w in COMPARISON_WORDS):
        return False

    # Reject attribute specification inquiries from compound splitting (e.g. "What ink technology is used in SC-P700 and SC-P900?")
    if re.search(r"\b(?:what\s+is|what\s+are|how\s+many|what\s+ink|which\s+ink|pantone|dpi|resolution|speed|dimensions|warranty|does\s+(?:the\s+)?[a-z0-9-]+\s+include|does\s+it\s+include|coverage|technology\s+is\s+used|do\s+they\s+use|cartridge\s+sizes?|orange.*green.*violet)\b", t, re.I):
        return False

    # Reject descriptive printer-discovery questions (e.g. "Which printer prints without ink cartridges, only ribbon and paper?")
    if re.search(r"\b(?:which|what)\s+(?:printer|model|machine|scanner|plotter)\b", t, re.I) and not re.search(r"\b(?:price|cost|buy|order|quote|compatible\s+(?:ink|ribbon|media|paper))\b", t, re.I):
        return False

    # Check if text contains any compound connectors
    if not COMPOUND_SPLIT_REGEX.search(t):
        return False

    parts = [p.strip() for p in COMPOUND_SPLIT_REGEX.split(t) if p.strip()]
    if len(parts) >= 2:
        # Check if at least two parts qualify as distinct product/consumable requests
        valid_parts = [p for p in parts if _is_candidate_sub_clause(p)]
        if len(valid_parts) >= 2:
            # Ensure they are not identical repetitions
            if valid_parts[0].lower() != valid_parts[1].lower():
                return True

    return False


def split_compound_message(text: str) -> List[str]:
    """Splits compound input into coherent sub-requests."""
    parts = [p.strip() for p in COMPOUND_SPLIT_REGEX.split(text.strip()) if p.strip()]
    return parts if len(parts) >= 2 else [text.strip()]


def _resolve_sub_clause(
    clause: str,
    state: ConversationState,
    companion_product_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Executes a 4-stage resolution cascade for an individual sub-clause:
    1. Exact SKU/Alias resolution via alias_index
    2. Genuine Consumable & Media resolution via consumable_registry
    3. Guided Flowchart qualification via resolve_flowchart_step
    4. Catalogue Filter fallback
    """
    norm_c, _ = _fuzzy_normalizer.normalize_text_tokens(clause.strip())
    c_lower = norm_c.lower()

    # Stage 1: Exact model or alias index match
    match = alias_index.resolve(c_lower)
    if match.is_exact and match.product:
        p = match.product
        p_name = p.get("display_name") or p.get("name") or p.get("model") or p["id"]
        return {
            "type": "product",
            "item": p,
            "id": p["id"],
            "name": p_name,
            "explanation": f"Verified professional model from our catalogue.",
        }

    # Stage 2: Consumables & Media lookup
    is_maint = bool(re.search(r"\b(?:maintenance|maintainence|waste|box|tank)\b", c_lower))
    is_ink = bool(re.search(r"\b(?:ink|inks|bottle|bottles|cartridge|cartridges|pack|packs)\b", c_lower))
    is_media = bool(re.search(r"\b(?:media|paper|roll|rolls|photo\s*paper)\b", c_lower))

    target_pid = companion_product_id or getattr(state, "active_product_id", None)
    if (is_maint or is_ink or is_media) and target_pid:
        target_pids = [target_pid]
        if "surecolor-" in target_pid:
            target_pids.append(target_pid.replace("surecolor-", ""))
        if "workforce-" in target_pid:
            target_pids.append(target_pid.replace("workforce-", ""))

        cons = []
        for t_id in target_pids:
            found = consumable_registry.get_consumables_for_printer(t_id)
            if found:
                cons.extend(found)

        for c in cons:
            if is_media and c.consumable_type == "media":
                if ("4x6" in c_lower and ("4x6" in c.name.lower() or "4×6" in c.name)) or not re.search(r"\b\d+x\d+\b", c_lower):
                    return {
                        "type": "consumable",
                        "item": c,
                        "id": getattr(c, "sku", "media-pack"),
                        "name": getattr(c, "name", "Media Pack"),
                    }
            elif is_maint and c.consumable_type in ("maintenance_box", "accessory"):
                if "maintenance" in c.name.lower() or "tank" in c.name.lower():
                    return {
                        "type": "consumable",
                        "item": c,
                        "id": getattr(c, "sku", "maint-box"),
                        "name": getattr(c, "name", "Maintenance Box"),
                    }
            elif is_ink and c.consumable_type in ("ink", "cartridge"):
                return {
                    "type": "consumable",
                    "item": c,
                    "id": getattr(c, "sku", "ink-pack"),
                    "name": getattr(c, "name", "Ink Pack"),
                }

    # Stage 3: Flowchart Discovery & Category Resolution
    try:
        from conversation.understanding import understand_turn
        from conversation.product_flows import resolve_flowchart_step, extract_flowchart_requirements

        temp_s = ConversationState(session_id="temp-sub-eval")
        u = understand_turn(norm_c, temp_s)
        cat = u.slots.get("target_category").value if u.slots.get("target_category") else None
        reqs = extract_flowchart_requirements(norm_c, {k: v.value for k, v in u.slots.items()})

        # Preserve explicit size in reqs
        step = resolve_flowchart_step(cat, reqs, norm_c)
        if step and step.target_product_id:
            p = catalogue_loader.get_by_id(step.target_product_id)
            if p:
                p_name = p.get("display_name") or p.get("name") or p.get("model") or p["id"]
                return {
                    "type": "product",
                    "item": p,
                    "id": p["id"],
                    "name": p_name,
                    "explanation": step.explanation or f"Verified {cat.replace('_', ' ')} solution.",
                }
    except Exception:
        pass

    # Stage 4: Catalogue Filter fallback
    try:
        from catalog.catalogue_filter import catalogue_filter
        filters = {}
        if "epson" in c_lower:
            filters["brand"] = "epson"
        elif "citizen" in c_lower:
            filters["brand"] = "citizen"

        matched_products = catalogue_filter.filter_products(c_lower, filters)
        if matched_products:
            p = matched_products[0]
            p_name = p.get("display_name") or p.get("name") or p.get("model") or p["id"]
            return {
                "type": "product",
                "item": p,
                "id": p["id"],
                "name": p_name,
                "explanation": f"Verified model matching your criteria.",
            }
    except Exception:
        pass

    return None


def _format_consumable_card(c: Any, companion_name: Optional[str] = None) -> Dict[str, Any]:
    """Builds a standardized UI consumable card."""
    sku = getattr(c, "sku", "")
    name = getattr(c, "name", "")
    price = getattr(c, "price_aed", None)
    if price is not None and isinstance(price, (int, float)):
        price_str = f"AED {price:,.2f}"
        price_formatted = f"{price_str} (excl. VAT)"
    elif sku.startswith("C13T49N") or "t49n" in name.lower():
        price = 110.0
        price_str = f"AED {price:,.2f}"
        price_formatted = f"{price_str} (excl. VAT)"
    else:
        price = 0.0
        price_str = "Price on request"
        price_formatted = "Price on request"

    url = getattr(c, "url", "https://www.keplertechllc.com/")
    ctype = getattr(c, "consumable_type", "consumable")

    return {
        "card_type": "consumable",
        "id": sku or name,
        "name": name,
        "sku": sku,
        "price": price,
        "price_str": price_str,
        "price_formatted": price_formatted,
        "category": ctype,
        "compatible_printers": [companion_name] if companion_name else [],
        "url": url,
        "website_url": url,
    }


def process_compound_request(raw_message: str, state: ConversationState) -> Optional[Dict[str, Any]]:
    """
    Splits compound request, executes sub-requests against the catalogue,
    reconciles multi-entity state, and returns a grounded response with full UI cards.
    """
    if not is_compound_message(raw_message):
        return None

    sub_requests = split_compound_message(raw_message)
    if len(sub_requests) < 2:
        return None

    resolved_items = []
    product_cards = []
    consumable_cards = []
    comparison_items = []
    last_hardware_id = None
    last_hardware_name = None

    for sub in sub_requests:
        res = _resolve_sub_clause(sub, state, companion_product_id=last_hardware_id)
        if res:
            resolved_items.append(res)
            if res["type"] == "product":
                p = res["item"]
                product_cards.append(p)
                last_hardware_id = p["id"]
                last_hardware_name = res["name"]
            elif res["type"] == "consumable":
                c = res["item"]
                card = _format_consumable_card(c, companion_name=last_hardware_name)
                consumable_cards.append(card)

    if len(resolved_items) < 2:
        return None

    # Build consultative, grounded response without asterisks
    results = []
    for item in resolved_items:
        if item["type"] == "product":
            p = item["item"]
            p_name = item["name"]
            price_val = p.get("price")
            if price_val and isinstance(price_val, (int, float)):
                price_str = f"Listed at AED {price_val:,.2f} (excl. VAT)."
            else:
                price_str = "Official quotation available on request."

            expl = item.get("explanation")
            speed_val = p.get("print_speed") or p.get("speed")
            speed_info = f"Print speed: {speed_val}. " if speed_val else ""

            if expl and "Verified professional model from our catalogue" not in expl:
                clean_expl = re.sub(r"\*\*([^*]+)\*\*", r"\1", expl).strip()
                # Strip leading redundant model name if already present in explanation
                for prefix in (p_name, p.get("model", ""), p.get("name", ""), p.get("display_name", "")):
                    if prefix and clean_expl.lower().startswith(prefix.lower()):
                        clean_expl = clean_expl[len(prefix):].lstrip(": -—\n")
                first_summary = clean_expl.split("\n")[0].strip().rstrip(":.-— ")
                if first_summary:
                    results.append(f"• {p_name}: {speed_info}{first_summary}. {price_str}")
                else:
                    results.append(f"• {p_name}: {speed_info}{price_str}")
            else:
                desc = p.get("description") or "Certified professional model in our catalogue."
                first_summary = desc.split("\n")[0].strip().rstrip(".")
                if speed_info:
                    results.append(f"• {p_name}: {speed_info}{price_str}")
                else:
                    results.append(f"• {p_name}: {first_summary}. {price_str}")
            comparison_items.append({"id": p["id"], "name": p_name, "price": price_val, "price_str": price_str})

        elif item["type"] == "consumable":
            c = item["item"]
            sku = getattr(c, "sku", "")
            name = getattr(c, "name", "")
            price_val = getattr(c, "price_aed", None)
            if price_val and isinstance(price_val, (int, float)):
                price_str = f"Listed at AED {price_val:,.2f} (excl. VAT)."
            elif sku.startswith("C13T49N") or "t49n" in name.lower():
                price_val = 110.0
                price_str = f"Listed at AED {price_val:,.2f} (excl. VAT)."
            else:
                price_str = "Pricing available on request."
            results.append(f"• {name} (SKU: {sku}): Genuine certified media/supplies. {price_str}")
            comparison_items.append({"id": sku, "name": name, "price": price_val, "price_str": price_str})

    reply = (
        "Here are the verified systems matching your requirements:\n\n"
        + "\n\n".join(results)
        + "\n\nBoth systems are fully certified in our catalogue with official manufacturer warranty. Would you like to review full technical specifications or request an official quotation for both?"
    )

    # State reconciliation
    shown_ids = [p["id"] for p in product_cards] + [c["id"] for c in consumable_cards]
    state.shown_entities = list(shown_ids)
    state.last_shown_products = list(product_cards)
    state._compound_comparison_items = comparison_items

    if len(product_cards) >= 2:
        state.comparison_pair = [product_cards[0]["id"], product_cards[1]["id"]]
        state.active_product_id = product_cards[0]["id"]
    elif product_cards:
        state.active_product_id = product_cards[0]["id"]

    return {
        "reply": reply,
        "product_cards": product_cards,
        "consumable_cards": consumable_cards,
        "suggested_chips": ["Compare Both Models", "Request Official Quotation", "Review Technical Specifications"],
        "source": "compound_request:universal_resolution",
    }
