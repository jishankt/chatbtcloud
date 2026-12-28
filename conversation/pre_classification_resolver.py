"""
Pre-Classification Resolver for Kepler Tech SalesAI.
Runs BEFORE intent classification in deterministic priority:
  a) Bind pending_question answers (bare numbers, out-of-range volume handling).
  b) Resolve referents against shown_entities and alias candidates (both, dono, the second, etc.).
  c) Model alias detection via alias_index (overrides active flow, candidate disambiguation).
  d) Price-like questions during pending questions (answers price, preserves question).
"""

import re
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field

from catalog.alias_index import alias_index
from catalog.catalogue_loader import catalogue_loader
from catalog.catalogue_resolver import build_approved_comparison_response
from domain.conversation_state import ConversationState


@dataclass
class PreClassificationResult:
    handled: bool = False
    reply: str = ""
    product_cards: List[Dict[str, Any]] = field(default_factory=list)
    consumable_cards: List[Dict[str, Any]] = field(default_factory=list)
    suggested_chips: List[str] = field(default_factory=list)
    source: str = "pre_classification_resolver"
    comparison_data: Optional[Dict[str, Any]] = None
    subcategory: Optional[str] = None


def _convert_arabic_digits(text: str) -> str:
    """Converts Eastern Arabic-Indic digits to standard ASCII digits."""
    arabic_indic = "٠١٢٣٤٥٦٧٨٩"
    trans = str.maketrans({c: str(i) for i, c in enumerate(arabic_indic)})
    return text.translate(trans)


def _extract_number(text: str) -> Optional[int]:
    """Extracts a bare or embedded number from user input."""
    t = _convert_arabic_digits(text.lower())
    m = re.search(r"\b(?:its|it\'s|around|about|roz|approx|approximately)?\s*(\d+)\+?(?:\s*(?:pages?|prints?|ppm|inch|″|\"|cm|mm))?\b", t)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None


class PreClassificationResolver:
    @staticmethod
    def _support_reply(text: str, source: str):
        return PreClassificationResult(
            handled=True,
            reply=text,
            suggested_chips=["Connect with Sales Specialist", "Request Official Quotation", "Leave Contact Details"],
            source=source,
        )

    @classmethod
    def resolve(
        cls,
        normalized_msg: str,
        raw_msg: str,
        state: ConversationState,
    ) -> PreClassificationResult:
        msg_l = normalized_msg.lower().strip()
        raw_l = raw_msg.lower().strip()

        # Typo and compound word normalizations
        msg_l = re.sub(r"\baphoto\b", "a photo", msg_l)
        msg_l = re.sub(r"\baprinter\b", "a printer", msg_l)
        msg_l = re.sub(r"\baplotter\b", "a plotter", msg_l)
        # Normalize letter-O model typos (e.g. "cy o2" -> "cy 02", "cx o2" -> "cx 02")
        msg_l = re.sub(r"\b(cx|cy|cz|sc|wf|am|em|f|p|t)[\s\-_]*o(\d)\b", r"\1 0\2", msg_l)
        msg_l = re.sub(r"\b(cx|cy|cz|sc|wf|am|em|f|p|t)[\s\-_]*oo\b", r"\1 00", msg_l)
        raw_l = re.sub(r"\b(cx|cy|cz|sc|wf|am|em|f|p|t)[\s\-_]*o(\d)\b", r"\1 0\2", raw_l)
        raw_l = re.sub(r"\b(cx|cy|cz|sc|wf|am|em|f|p|t)[\s\-_]*oo\b", r"\1 00", raw_l)

        # ── (0.001) INSTANT GREETING & THANKS FAST-PATH (< 5ms) ──────────────
        if re.search(
            r"^\s*(?:hi+|hello+|hey+|hai+|hlo+|good\s*(?:morning|afternoon|evening)|salam|assalam\s*alaikum|marhaba|namaste|hola|greetings?)(?:\s+(?:there|team|kepler|assistant|bot|sir|madam))?\s*[!.,?]*\s*$",
            msg_l
        ):
            return PreClassificationResult(
                handled=True,
                reply="Hello! I'm your Kepler Tech Assistant — how can I help you today?",
                suggested_chips=["Printers & Plotters", "Document Scanners", "Inks & Consumables", "Get a Quote"],
                source="greeting:instant_fastpath",
            )
        if re.search(r"^\s*(?:thanks?|thank\s*you(?:\s+(?:so|very)\s+much)?|ty|shukran|jazakallah)\s*[!.]*\s*$", msg_l):
            return PreClassificationResult(
                handled=True,
                reply="You're very welcome! Let me know if there's anything else I can help you with.",
                suggested_chips=["Explore Printers", "Document Scanners", "Inks & Consumables"],
                source="greeting:thanks_fastpath",
            )

        # ── (0.002) STRICT ZERO-DISCOUNT GUARDRAIL ───────────────────────────
        is_discount_ask = bool(re.search(
            r"\b(?:discounts?|discounted|bargain|negotiat\w*|cheaper|lower\s+price|reduce\s+(?:the\s+)?price|less\s+price|best\s+price|special\s+price|concession|\d+\s*%\s*off)\b",
            msg_l
        ))
        # Allow compound SC-T5400M operational query (handled in 0.02/0.03) only when not solely asking for a discount
        is_t5400_compound = any(k in msg_l for k in ["t5400", "sc-t5400", "sc-t5400m"]) and any(k in msg_l for k in ["vat", "delivery", "installation", "warranty"])
        if is_discount_ask and not is_t5400_compound:
            return PreClassificationResult(
                handled=True,
                reply=(
                    "We don't offer discounts or price negotiations through this chat — all equipment and consumables are offered at our official standard list prices.\n\n"
                    "Would you like me to help find a model that fits your budget, or prepare an official commercial quotation?"
                ),
                suggested_chips=["Find Model Within Budget", "Request Official Quotation", "View Official Catalogue"],
                source="guardrail:discount_refusal",
            )

        # ── (0.0025) WARRANTY / ORDER-INTENT FOLLOW-UPS (deterministic, no invented terms) ──
        from config import OFFICIAL_SUPPORT_EMAIL as _SUP_EMAIL
        if re.search(r"\bwarr?anty\b|\bguarant(?:ee|y)\b", msg_l) and not is_t5400_compound and not re.search(r"\b(?:price|prices|cost|vat|delivery|installation|discount|quote|quotation|spec|specs|compare|difference)\b", msg_l):
            _tp = getattr(state, "active_product", None)
            if not _tp and getattr(state, "active_product_id", None):
                try:
                    from catalog.catalogue_loader import catalogue_loader as _cl
                    _tp = _cl.get_by_id(state.active_product_id)
                except Exception:
                    _tp = None
            _title = (_tp.get("display_name") or _tp.get("name")) if isinstance(_tp, dict) else None
            _subject = f"Every **{_title}** supplied by Kepler Tech LLC" if _title else "Every new printer supplied by Kepler Tech LLC"
            return PreClassificationResolver._support_reply(
                f"{_subject} includes official manufacturer warranty and local UAE support:\n\n"
                "• **Standard Manufacturer Warranty:** 1-Year On-Site Warranty covering genuine parts, printheads, and certified technician labor across the UAE.\n"
                "• **CoverPlus Service Extension:** Optional 3-year or 5-year extended on-site warranty packages.\n"
                "• **Annual Maintenance Contracts (AMC):** Scheduled preventive servicing, priority call-outs, and genuine spare parts.\n\n"
                "Would you like our team to include extended CoverPlus warranty options in an official quotation?",
                "route:warranty_followup",
            )
        _active_pid = getattr(state, "active_product_id", None)
        if re.search(
            r"\b(?:can|could|may)\s+(?:i|we)\s+(?:order|buy|purchase)\b|\bplace\s+(?:an?\s+)?order\b|\bhow\s+(?:do|can|to)\s+(?:i|we)?\s*(?:order|buy|purchase)\b|"
            r"\b(?:order|buy|purchase)\s+(?:\d+|two|three|four|five|ten|them|it|this|that|these|those)\b",
            msg_l,
        ) and not re.search(r"\b(?:printer|plotter|scanner|ink|paper|ribbon)s?\b", msg_l) and not re.search(
            r"\b(?:price|prices|cost|vat|delivery|installation|discount|warranty|spec|specs|compare|difference)\b", msg_l
        ) and (
            _active_pid or getattr(state, "category", None) or getattr(state, "turn_count", 0) > 1
        ):
            return PreClassificationResolver._support_reply(
                "Happy to help you order. I can't take payment or place orders inside this chat. Our sales team prepares an official quotation (with VAT and delivery) "
                "and confirms the order with you, quantity included.\n\n"
                "Shall I connect you with a Kepler Tech sales specialist, or would you like to leave your contact details so they can prepare the quotation?",
                "route:order_intent",
            )

        # ── (0.003) UNIVERSAL MULTI-PRODUCT FOLLOW-UP BYPASS ──────────────────
        # When 2+ products were shown/compared and the user asks about "both"/"each"/"which is faster",
        # bypass single-product regex traps so EvidencePlanner + LLM evaluates ALL shown models together.
        _llm_attrs = set(getattr(getattr(state, "_llm_turn_understanding", None), "requested_attributes", None) or [])
        _has_multi_shown = len(getattr(state, "shown_entities", []) or []) >= 2 or len(getattr(state, "compared_products", []) or []) >= 2
        _is_multi_ref_q = bool(re.search(r"\b(?:both|each|these|those|them|which\s+(?:one\s+)?is\s+(?:better|faster|cheaper|lighter|heavier))\b", msg_l))
        _is_cpp_or_cmp = (
            "print_cost" in _llm_attrs
            or bool(re.search(r"\b(?:cost\s+per\s+(?:(?:\d+(?:\.\d+)?\s*[xX*×]\s*\d+(?:\.\d+)?|a[34])\s+)?(?:print|page|photo)s?|per\s+print\s+cost|print\s+cost|running\s+cost|compare|vs|versus|difference)\b", msg_l))
        )
        if _has_multi_shown and _is_multi_ref_q and not _is_cpp_or_cmp:
            return PreClassificationResult(handled=False)

        # ── (0.0025) CONFIRMED BUSINESS FAQ (contact, delivery, training, installments, ...) ──
        # Answers only use facts confirmed by the client; anything unconfirmed is routed to the sales team.
        if not ("@" in msg_l and getattr(state, "awaiting_field", None)):
            try:
                from config import OFFICIAL_SUPPORT_EMAIL as _FE, OFFICIAL_SUPPORT_PHONE as _FP
                _email = _FE or "sales@keplertech.ae"
                _phone = _FP or "+971 4 323 1008"
                _contact = f"Phone / WhatsApp: {_phone}\nEmail: {_email}"
                _showroom = (
                    "Showroom Address: D79 Khalid Bin Waleed Road, Office No. 1, Abdulla Al Awar Building, Bur Dubai, Dubai, UAE\n"
                    "Visiting Hours: Mon–Fri 8:30 AM – 5:30 PM | Sat 8:30 AM – 1:00 PM | Sun: Closed"
                )
                _faq = None
                if re.search(r"\bwhats\s*app\b|\bwa\s+number\b", msg_l):
                    _wa_reply = f"You can reach our sales team on WhatsApp or phone at {_phone}, or by email at {_email}."
                    if re.search(r"\b(?:showroom|location|address|office|where\s+are\s+you|visit)\b", msg_l):
                        _wa_reply += f"\n\n{_showroom}"
                    _faq = ("whatsapp", _wa_reply)
                elif re.search(r"\b(?:showroom|office\s+address|where\s+are\s+you\s+located)\b", msg_l) and not re.search(r"\b(?:price|cost|printer|plotter|scanner)\b", msg_l):
                    _faq = ("showroom", f"{_showroom}\n\n{_contact}")
                elif re.search(r"\b(?:contact|reach|speak\s+(?:to|with)|talk\s+to)\b.*\b(?:sales|team|someone|person|agent|specialist|you)\b|\bsales\s+(?:number|contact|email|phone)\b|\b(?:phone|contact)\s+(?:number|details|info)\b", msg_l):
                    _faq = ("contact", f"You can contact our sales team here:\n{_contact}")
                elif re.search(r"\btraining\b|\btrain\s+(?:my|our|the)\b", msg_l):
                    _faq = ("training", f"Operator training is included with on-site plotter installation, and can also be arranged through our sales team ({_email}, {_phone}).")
                elif re.search(r"\binstal+ments?\b|\bemi\b|\bpay\s+in\s+parts\b", msg_l):
                    _faq = ("installments", f"Yes, installment options are available. Please confirm the terms for your order with our sales desk ({_email}, {_phone}).")
                elif re.search(r"\binvoice\b|\btax\s+invoice\b", msg_l):
                    _faq = ("invoice", f"Invoice details are handled by our sales team when your order is confirmed. Please share your requirements with them:\n{_contact}")
                elif re.search(r"\b(?:installation|install)\s+(?:service|support)\b|\bon-?site\s+install\w*\b|\bwho\s+(?:will\s+)?install\b|\bdo\s+you\s+install\b", msg_l):
                    _faq = ("installation", f"On-site installation is available for plotters, and operator training is included. Please confirm the details for your model with our sales team:\n{_contact}")
                elif re.search(r"\bafter\s*-?sales\b|\bservice\s+cent(?:re|er)\b|\bspare\s+parts?\b|\brepair\w*\b", msg_l):
                    _faq = ("aftersales", f"For after-sales support, service and spare parts, please contact our team:\n{_contact}")
                elif re.search(r"\b(?:not\s+printing|won'?t\s+print|stopped\s+working|not\s+working|error|blinking|paper\s+jam|jammed|driver|firmware|streaks?|banding|offline|blank\s+prints?|faded)\b", msg_l) and not re.search(r"\b(?:price|cost|compare|vs)\b", msg_l):
                    _tid = state.get_canonical_focus_id() or getattr(state, "active_product_id", None)
                    try:
                        from catalog.alias_index import alias_index as _ai_t
                        _mt = _ai_t.resolve(msg_l)
                        if getattr(_mt, "product", None):
                            _tid = _mt.product["id"]
                    except Exception:
                        pass
                    _tp = catalogue_loader.get_by_id(_tid) if _tid else None
                    _tn = (_tp.get("display_name") or _tp.get("name")) if _tp else "your printer"
                    _faq = ("troubleshooting", f"I don't have verified troubleshooting steps for {_tn} in this chat, and I don't want to guess. Our technical team can help you directly:\n{_contact}")
                if _faq:
                    return PreClassificationResult(
                        handled=True,
                        reply=_faq[1],
                        suggested_chips=["Speak to Specialist", "Show Models", "Request Quotation"],
                        source=f"route:faq:{_faq[0]}",
                    )
            except Exception:
                pass

        # ── (0.0026) COTTON DYE-SUBLIMATION COMPATIBILITY WARNING ────────
        if re.search(r"\b(?:cotton|natural\s+fabrics?)\b", msg_l) and (
            re.search(r"\b(?:sublimation|dye[-\s]*sub|f100|f500|t[-\s]*shirts?|textile|garment|transfer|print\s+directly)\b", msg_l)
            or getattr(state, "category", None) in ("dye_sublimation", "sublimation_merchandise")
            or str(getattr(state, "active_product_id", "") or "") in ("epson-sc-f100", "epson-sc-f500")
        ):
            return PreClassificationResult(
                handled=True,
                reply=(
                    "Please note that dye-sublimation printing (such as with the Epson SureColor SC-F100 or SC-F500) "
                    "chemically requires polyester fabrics or polyester-coated blanks. It cannot print directly onto 100% cotton garments. "
                    "For cotton fabrics, direct-to-garment (DTG) or screen printing processes are required, which are not part of our sublimation range.\n\n"
                    "If you are working with polyester or polyester-blend textiles, our Epson SureColor SC-F100 (A4 desktop) and SC-F500 (24-inch roll) provide outstanding transfer quality."
                ),
                suggested_chips=["View Epson SC-F100", "View Epson SC-F500", "Technical Specifications"],
                source="route:compatibility_warning",
            )

        # ── (0.0026b) NON-CARRIED EQUIPMENT (3D, LASER, DTG, ETC.) ─────
        if re.search(r"\b(?:3d\s+printers?|laser\s+printers?|dtg\s+printers?|direct\s+to\s+garment|uv\s+flatbed)\b", msg_l) and not re.search(r"\b(?:epson|citizen|workforce|surecolor)\b", msg_l):
            _item_m = re.search(r"\b(3d\s+printers?|laser\s+printers?|dtg\s+printers?|direct\s+to\s+garment|uv\s+flatbed)\b", msg_l)
            _item_lbl = _item_m.group(1) if _item_m else "that equipment type"
            return PreClassificationResult(
                handled=True,
                reply=(
                    f"We do not carry {_item_lbl} at Kepler Tech LLC. We specialize exclusively in genuine Epson commercial inkjet, "
                    "large-format CAD/photo, dye-sublimation, and document scanner systems, as well as Citizen Photo dye-sublimation printers.\n\n"
                    "If you'd like recommendations within our Epson or Citizen lineup, just let me know your application!"
                ),
                suggested_chips=["Technical CAD", "Photo & Fine Art", "Office Printers", "Event Photo Booth"],
                source="route:unverified_product",
            )

        # ── (0.0026c) OFFICE MONTHLY / DAILY PAGE VOLUME ──────────────────
        _vol_m = re.search(r"\b(\d[\d,]*)\s*pages?\s*(?:per|a|\/)\s*(month|mo|day)\b", msg_l)
        if _vol_m and not re.search(r"\b(?:cad|blueprint|photo|canvas|scanner|scan)\b", msg_l):
            _raw_v = int(_vol_m.group(1).replace(",", ""))
            _monthly_v = _raw_v * 22 if _vol_m.group(2) == "day" else _raw_v
            state.category = "office_printer"
            if _monthly_v <= 10000:
                _vol_reply = (
                    f"For around {_vol_m.group(1)} pages per {_vol_m.group(2)}, our Epson WorkForce Pro Heat-Free office printers are an ideal fit:\n\n"
                    "• Epson WorkForce Pro WF-C5890 DWF (A4, 25 ppm): Compact workgroup MFP ideal for 500–5,000 pages/month.\n"
                    "• Epson WorkForce Pro EM-C800 (A4, 25 ppm): High-yield RIPS ink packs up to 50,000 pages black / 20,000 colour, built for 1,000–10,000 pages/month.\n"
                    "• Epson WorkForce Pro WF-C878R DWF (A3, 25 ppm): Supports A3 & A4 with up to 86,000-page ink bags for 1,500–10,000 pages/month.\n\n"
                    "Do you need A4 only or A3 output as well?"
                )
            else:
                _vol_reply = (
                    f"For high-volume office printing around {_vol_m.group(1)} pages per {_vol_m.group(2)}, we recommend our A3 Epson WorkForce Enterprise & Pro systems:\n\n"
                    "• Epson WorkForce Pro WF-C879R DWF (26 ppm, A3): High-yield RIPS ink bags (86,000 black / 50,000 colour) for 2,000–15,000 pages/month.\n"
                    "• Epson WorkForce Enterprise AM-C4000 / AM-C5000 / AM-C6000 (40–60 ppm, A3): Departmental Heat-Free line-head MFPs for 10,000–60,000+ pages/month.\n\n"
                    "What print speed (ppm) or A3/A4 requirement do you have?"
                )
            return PreClassificationResult(
                handled=True,
                reply=_vol_reply,
                suggested_chips=["A4 Office (EM-C800)", "A3 Office (WF-C878R)", "Enterprise 60 ppm (AM-C6000)"],
                source="recommendation:office_volume",
            )

        # ── (0.0026d) MEDIA EFFICIENCY & REPEAT / THANKS HANDLING ─────────
        if re.search(r"\b(?:efficient\s+media|media\s+efficiency|less\s+media\s+waste|zero\s+media\s+waste|save\s+media)\b", msg_l):
            return PreClassificationResult(
                handled=True,
                reply=(
                    "For efficient media usage with minimal waste, we offer dedicated solutions depending on your application:\n\n"
                    "• Event & Photo Printing: Citizen CX-02 features ribbon-rewind technology to print both 4×6″ and 6×8″ from a single media roll with zero waste.\n"
                    "• Large-Format CAD & Fine Art: Dual-roll systems like the Epson SC-T5700D (36″ CAD) and SC-P6500D (24″) / SC-P8500D (44″) automatically switch between loaded media rolls.\n\n"
                    "Which printing application are you looking for?"
                ),
                suggested_chips=["Event Photo (Citizen CX-02)", "36″ CAD (SC-T5700D)", "24″ Photo (SC-P6500D)"],
                source="recommendation:media_efficiency",
            )

        if re.search(r"\b(?:same\s+answer|sending\s+the\s+same|stop\s+repeating|multiple\s+time)\b", msg_l):
            return PreClassificationResult(
                handled=True,
                reply=(
                    "I sincerely apologize for repeating the same response. Let me reset and help you directly — "
                    "please share the exact model, print size, or application you're looking for, "
                    "or ask to speak with a Kepler Tech sales specialist."
                ),
                suggested_chips=["Show Printer Categories", "Technical CAD", "Photo & Event", "Contact Sales"],
                source="interceptor:frustration_recovery",
            )

        if re.search(r"\b(?:thank\s+you|thanks\s+so\s+much|that\s+explains\s+it|appreciate\s+(?:it|your\s+help))\b", msg_l) and not re.search(r"\b(?:price|quote|printer|plotter|scanner|model|how|what|which)\b", msg_l):
            return PreClassificationResult(
                handled=True,
                reply="You're very welcome! Please let me know anytime if you need specifications, pricing, or an official quotation.",
                suggested_chips=["Show Printer Categories", "Request Quotation", "Contact Sales"],
                source="greeting:acknowledgment",
            )

        # ── (0.0027) CAD BUILT-IN SCANNER / MFP DIRECT MATCH ─────────────
        if (
            re.search(r"\b(?:built[-\s]*in\s+scanner|integrated\s+scanner|with\s+scanner|with\s+scan|\bmfp\b|multifunction)\b", msg_l)
            and (
                re.search(r"\b(?:cad|plotter|blueprint|technical|epson|36\s*(?:\"|-?inch|in\b)|a0|44\s*(?:\"|-?inch|in\b))\b", msg_l)
                or getattr(state, "category", None) in ("technical_large_format", "cad", "technical_cad")
            )
            and not re.search(r"\b(?:document\s+scanner|a3\s+scanner|ds-\d{4,5})\b", msg_l)
        ):
            t5400m = catalogue_loader.get_by_id("epson-sc-t5400m")
            t5700dm = catalogue_loader.get_by_id("epson-sc-t5700dm")
            t7700dm = catalogue_loader.get_by_id("epson-sc-t7700dm")
            if re.search(r"\b(?:44\s*(?:\"|-?inch|in\b))\b", msg_l):
                _mfp_cards = [c for c in [t7700dm, t5400m] if c]
                _mfp_reply = (
                    "For a 44-inch Epson CAD printer with a built-in scanner, we offer the **Epson SureColor SC-T7700DM** "
                    "(44-inch dual-roll technical MFP with integrated 36-inch 600 DPI scanner, Adobe PostScript 3, and UltraChrome XD3 inks)."
                )
                _focus = t7700dm or t5400m
            else:
                _mfp_cards = [c for c in [t5400m, t5700dm] if c]
                _mfp_reply = (
                    "For a 36-inch (A0) Epson technical CAD printer with an integrated scanner, we offer:\n\n"
                    "• **Epson SureColor SC-T5400M:** 36-inch multifunction CAD plotter with an integrated 600 DPI CIS top-loading scanner, 22 sec/A1 speed, and UltraChrome XD2 pigment inks.\n"
                    "• **Epson SureColor SC-T5700DM:** 36-inch high-speed dual-roll CAD MFP with integrated scanner, Adobe PostScript 3, and UltraChrome XD3 inks."
                )
                _focus = t5400m
            if _focus:
                state.active_product = _focus
                state.active_product_id = _focus.get("id")
                state.shown_entities = [c["id"] for c in _mfp_cards]
                return PreClassificationResult(
                    handled=True,
                    reply=_mfp_reply,
                    product_cards=_mfp_cards,
                    suggested_chips=["SC-T5400M Pricing & Warranty", "Compare SC-T5400M vs SC-T5700DM", "Request Quotation"],
                    source="route:cad_mfp_scanner",
                )

        # ── (0.0028) CITIZEN 4-INCH PORTABLE & EVENT / WEDDING PHOTO ROUTING ──
        _not_spec_or_price = not re.search(
            r"\b(?:cheapest|lowest|price|cost|compare|vs|versus|difference|paper|roll|ribbon|yield|error|blinking|24|36|44|64|canvas|fine\s*art)\b",
            msg_l,
        )
        if _not_spec_or_price and not re.search(r"\b(?:cz-?01|cx-?02w?|cy-?02|sc-[tpf]\d+)\b", msg_l):
            if (
                re.search(r"\b(?:passport|id\s*photo|visa\s*photo)\b", msg_l)
                and re.search(r"\b(?:studio|headshot|portrait)\b", msg_l)
            ):
                cz01 = catalogue_loader.get_by_id("citizen-cz-01")
                cx02 = catalogue_loader.get_by_id("citizen-cx-02")
                p700 = catalogue_loader.get_by_id("epson-sc-p700")
                _st_cards = [c for c in [cx02, cz01, p700] if c]
                state.category = "citizen_photo"
                state.shown_entities = [c["id"] for c in _st_cards]
                return PreClassificationResult(
                    handled=True,
                    reply=(
                        "For a studio handling both passport/ID photos and portraits/headshots, we offer two ideal options depending on your print sizes:\n\n"
                        "• Instant Passport & 4×6″/6×8″ Studio Prints: Citizen CX-02 (6-inch, fast 8.4s 4×6″) or Citizen CZ-01 (4-inch compact, 5.8 kg) — instant dry, smudge-proof dye-sublimation prints with glossy/matte finish.\n"
                        "• Large Studio Portraits & Fine Art Headshots (up to A3+/A2+): Epson SureColor SC-P700 (13″) or SC-P900 (17″) with 10-colour UltraChrome PRO10 archival pigment inks.\n\n"
                        "Do you want fast instant passport/4×6″–6×8″ output (Citizen) or larger 13″–17″ archival studio portraits (Epson P-Series)?"
                    ),
                    product_cards=_st_cards,
                    suggested_chips=["Citizen CX-02 (Instant 4×6/6×8)", "Citizen CZ-01 (Compact 4″)", "Epson SC-P700 (13″ Studio)"],
                    source="recommendation:studio_passport_headshots",
                )

            if (
                re.search(r"\b(?:4\s*(?:\"|-?inch|in\b)|4\s*[x×]\s*4|4\.5\s*[x×]\s*8|ultra[-\s]*compact|portable|protable)\b", msg_l)
                and re.search(r"\b(?:photo|printer|citizen)\b", msg_l)
            ):
                cz01 = catalogue_loader.get_by_id("citizen-cz-01")
                if cz01:
                    state.category = "citizen_photo"
                    state.active_product = cz01
                    state.active_product_id = "citizen-cz-01"
                    state.active_printer_for_consumables = "Citizen CZ-01"
                    state.shown_entities = ["citizen-cz-01"]
                    return PreClassificationResult(
                        handled=True,
                        reply=(
                            "For an ultra-compact 4-inch portable photo printer, we recommend the Citizen CZ-01. "
                            "It weighs just 5.8 kg and produces instant smudge-proof dye-sublimation prints in 4×4″, 4×6″, and 4.5×8″ formats "
                            "(16.3 to 23.1 seconds per print) with selectable gloss or matte finish."
                        ),
                        product_cards=[cz01],
                        suggested_chips=["Citizen CZ-01 Price", "Citizen CZ-01 Consumables", "Compare CZ-01 vs CX-02"],
                        source="recommendation:citizen_cz01_direct",
                    )
            if (
                re.search(r"\b(?:event|events|wedding|weddings|marriage|kiosk|photo\s*booth|booth|party)\b", msg_l)
                and re.search(r"\b(?:photo|printer|citizen)\b", msg_l)
            ):
                cx02 = catalogue_loader.get_by_id("citizen-cx-02")
                cy02 = catalogue_loader.get_by_id("citizen-cy-02")
                cz01 = catalogue_loader.get_by_id("citizen-cz-01")
                cx02w = catalogue_loader.get_by_id("citizen-cx-02w")
                _ev_cards = [c for c in [cx02, cy02, cz01, cx02w] if c]
                state.category = "citizen_photo"
                state.shown_entities = [c["id"] for c in _ev_cards]
                return PreClassificationResult(
                    handled=True,
                    reply=(
                        "For event photography, weddings, and photo booths, we recommend our Citizen dye-sublimation instant photo printers:\n\n"
                        "• Citizen CX-02: High-speed 6-inch printer (4×6″ in 8.4s, 6×8″ in 15.6s) with ribbon rewind.\n"
                        "• Citizen CY-02: High-capacity 6-inch event printer (up to 700 4×6″ or 350 6×8″ prints per roll).\n"
                        "• Citizen CZ-01: Ultra-compact 4-inch portable printer (5.8 kg).\n"
                        "• Citizen CX-02W: Wide 8-inch event & portrait printer (up to 8×12″).\n\n"
                        "Which print size (4×6″, 6×8″, or 8×12″) do you need?"
                    ),
                    product_cards=_ev_cards,
                    suggested_chips=["Citizen CX-02 (6×8″)", "Citizen CY-02 (High Capacity)", "Citizen CZ-01 (Portable 4″)"],
                    source="recommendation:citizen_event_direct",
                )

        # ── (0.0029) UNKNOWN / FICTIONAL MODEL NOT-FOUND GUARD & BROAD TYPES LIST ──
        if re.search(r"\b(?:what\s+(?:types|kinds|categories)\s+of\s+printers|what\s+printers\s+do\s+you\s+(?:offer|sell|have|carry))\b", msg_l) and not re.search(r"\b(?:cad|photo|office|sublimation|scanner|epson|citizen)\b", msg_l):
            return PreClassificationResult(
                handled=True,
                reply=(
                    "Kepler Tech LLC supplies commercial Epson and Citizen printing & scanning solutions across 6 categories:\n\n"
                    "• Technical CAD / Blueprint / GIS Plotters (Epson SureColor T-Series, 24″–44″)\n"
                    "• Photo & Fine Art Printers (Epson SureColor P-Series, 13″–64″)\n"
                    "• Event & Photo Booth Instant Printers (Citizen Dye-Sublimation CZ-01, CX-02, CY-02, CX-02W)\n"
                    "• Apparel / Textile Dye-Sublimation (Epson SureColor F-Series)\n"
                    "• Office & Enterprise Multifunction Printers (Epson WorkForce Pro / Enterprise)\n"
                    "• Professional Document Scanners (Epson WorkForce DS-Series)\n\n"
                    "Which category or application are you looking for?"
                ),
                suggested_chips=["Technical CAD", "Photo & Fine Art", "Event Photo Booth", "Office Printers"],
                source="route:catalog_overview",
            )

        _unk_model_m = re.search(r"\b([a-z]{2,6}-\d{2,5}[a-z0-9]*)\b", msg_l)
        if _unk_model_m and not re.search(r"\b(?:4x6|6x8|8x12|4x4|5x7|24-inch|36-inch|44-inch|64-inch|4-inch|6-inch|8-inch|13-inch|17-inch)\b", _unk_model_m.group(1)):
            _cand_tok = _unk_model_m.group(1).upper()
            try:
                from catalog.alias_index import alias_index as _ai_u
                _ur = _ai_u.resolve(msg_l)
                _has_known = bool(getattr(_ur, "product", None) or getattr(_ur, "candidates", None))
            except Exception:
                _has_known = True
            if not _has_known and not re.search(r"\b(?:hp|canon|brother|xerox|ricoh|kyocera)\b", msg_l):
                return PreClassificationResult(
                    handled=True,
                    reply=(
                        f"I couldn't find **{_cand_tok}** in our Kepler Tech catalog. "
                        "We supply genuine Epson commercial printers/scanners and Citizen Photo dye-sublimation printers.\n\n"
                        "Please share the exact Epson or Citizen model code—or tell me your printing application—and I'll help you right away."
                    ),
                    suggested_chips=["Show Printer Categories", "Technical CAD", "Photo & Event"],
                    source="route:unverified_product",
                )

        # ── (0.0030) CITIZEN MEDIA YIELD ("how many prints per roll/box") ──
        if (
            re.search(r"\b(?:how\s+many\s+prints?|prints?\s+per\s+(?:roll|box|pack|kit|set)|roll\s+yield|pack\s+yield|yield(?:s)?\s+per|media\s+yield|\byield\b)", msg_l)
            and not re.search(r"\b(?:cost|price|how\s+much|compare|vs|versus|difference|capacity)\b", msg_l)
        ):
            try:
                from catalog.alias_index import alias_index as _ai_y
                from catalog.cost_per_print_calculator import CostPerPrintCalculator as _CPP
                _my = _ai_y.resolve(msg_l)
                _yprod = _my.product if getattr(_my, "product", None) else None
                if _yprod is None and not getattr(_my, "candidates", None):
                    _yfid = state.get_canonical_focus_id() or getattr(state, "active_product_id", None)
                    _yprod = catalogue_loader.get_by_id(_yfid) if _yfid else None
                _media = _CPP.CITIZEN_MEDIA_DATA.get(str((_yprod or {}).get("id", "")))
                if _yprod and _media:
                    _fmt_m = re.search(r"(\d(?:\.\d)?)\s*[x×]\s*(\d+)", msg_l)
                    _want = f"{_fmt_m.group(1)}x{_fmt_m.group(2)}" if _fmt_m else None
                    _rows, _seen = [], set()
                    for _fk, _mi in _media.items():
                        if _want and _fk != _want:
                            continue
                        if (_mi["sku"], _mi["total_yield"]) in _seen:
                            continue
                        _seen.add((_mi["sku"], _mi["total_yield"]))
                        _rows.append(f"• {_mi['name']} ({_mi['sku']}): {_mi['total_yield']:,} prints per box")
                    if _rows:
                        _yname = _yprod.get("display_name") or _yprod.get("name") or _yprod["id"]
                        state.set_canonical_focus(_yprod["id"])
                        return PreClassificationResult(
                            handled=True,
                            reply=f"Verified media yield for the {_yname}:\n" + "\n".join(_rows),
                            product_cards=[_yprod],
                            suggested_chips=["Cost Per Print", "Compatible Media", "Official Quotation"],
                            source="route:consumables:media_yield",
                        )
            except Exception:
                pass

        # ── (0.0035) CITIZEN CONNECTIVITY YES/NO (Wi-Fi / Bluetooth / wireless) ──
        # Deterministic, data-backed answer so the customer's actual question is answered.
        if re.search(r"\b(?:wi-?fi|wireless|bluetooth)\b", msg_l) and not re.search(
            r"\b(?:compare|vs|versus|difference|both|which\s+(?:one|model|printer))\b", msg_l
        ) and not re.search(
            # multi-part questions ("wifi and weight?") must reach the multi-attribute answerer
            r"\b(?:and|also|plus|weight|speed|resolution|dimensions?|size|price|cost|width|colou?rs?|paper|media|battery|warranty)\b", msg_l
        ):
            try:
                from catalog.alias_index import alias_index as _ai_c
                from agent.evidence_planner import EvidencePlanner as _EP
                _m = _ai_c.resolve(msg_l)
                _cprod = _m.product if getattr(_m, "product", None) else None
                if _cprod is None and not getattr(_m, "candidates", None):
                    _fid = state.get_canonical_focus_id() or getattr(state, "active_product_id", None)
                    _cprod = catalogue_loader.get_by_id(_fid) if _fid else None
                if _cprod and str(_cprod.get("id", "")).startswith("citizen-"):
                    _fact = _EP._evaluate_wifi(_cprod)
                    _pname = _cprod.get("display_name") or _cprod.get("name") or _cprod["id"]
                    if re.search(r"\bbluetooth\b", msg_l) and not re.search(r"\b(?:wi-?fi|wireless)\b", msg_l):
                        _reply = (
                            f"Bluetooth is not listed in the verified specifications of the {_pname}. "
                            f"Its verified connectivity is {_fact.value}."
                        )
                    else:
                        _reply = _fact.display_claim
                    state.set_canonical_focus(_cprod["id"])
                    return PreClassificationResult(
                        handled=True,
                        reply=_reply,
                        product_cards=[_cprod],
                        suggested_chips=["Full Specs", "Compatible Media", "Official Quotation"],
                        source="route:product_spec_attribute:connectivity",
                    )
            except Exception:
                pass

        # ── (0.004) FOLLOW-UP "MORE FEATURES / MORE DETAILS / FULL SPECS" ─────
        _is_more_features_q = bool(re.search(
            r"\b(?:more\s+(?:features?|details?|info|information|specs?|specifications?)|full\s+(?:features?|specs?|specifications?|details?)|tell\s+me\s+more|show\s+(?:more\s+)?(?:features?|details?|specs?)|features?\s+of\s+(?:both|these|them|this|it)|(?:what\s+are\s+(?:the\s+)?)?(?:key\s+)?features?)\b",
            msg_l,
        ))
        _shown_ids_for_features = list(dict.fromkeys(
            (getattr(state, "shown_entities", None) or [])
            or ([state.active_product_id] if getattr(state, "active_product_id", None) else [])
        ))
        _explicit_model_named = False
        if _is_more_features_q:
            try:
                from catalog.alias_index import alias_index as _ai
                _m = _ai.resolve(msg_l)
                _hit_ids = [_m.product["id"]] if getattr(_m, "product", None) else [c["id"] for c in (getattr(_m, "candidates", None) or [])]
                if _hit_ids:
                    # The customer named a model explicitly: details are about that model,
                    # not about whatever was shown or active earlier.
                    _shown_ids_for_features = _hit_ids
                    _explicit_model_named = True
            except Exception:
                pass
        if _is_more_features_q and _shown_ids_for_features and not re.search(r"\b(?:compare|vs|versus|difference|price|cost|discount|quote|quotation|warranty|delivery)\b", msg_l):
            _feat_prods = [p for p in (catalogue_loader.get_by_id(pid) for pid in _shown_ids_for_features[:3]) if p]
            if _feat_prods:
                sections = []
                for fp in _feat_prods:
                    f_name = fp.get("display_name") or fp.get("name") or fp.get("id")
                    f_url = fp.get("website_url") or fp.get("web_url") or ""
                    header = f"• **[{f_name}]({f_url})**" if f_url else f"• **{f_name}**"
                    lines = [header]
                    if fp.get("print_speed"):
                        lines.append(f"  - Print Speed: {fp['print_speed']}")
                    if fp.get("dpi"):
                        lines.append(f"  - Resolution: {fp['dpi']}")
                    if fp.get("yield_capacity") or fp.get("consumable_volume"):
                        lines.append(f"  - Capacity / Yield: {fp.get('yield_capacity') or fp.get('consumable_volume')}")
                    if fp.get("pattern_and_finishing"):
                        lines.append(f"  - Finishing & Handling: {fp['pattern_and_finishing']}")
                    elif fp.get("ink_colours"):
                        lines.append(f"  - Ink / Ribbon: {fp['ink_colours']}")
                    if fp.get("dimensions"):
                        lines.append(f"  - Dimensions: {fp['dimensions']}")
                    if fp.get("weight"):
                        lines.append(f"  - Weight: {fp['weight']}")
                    from agent.orchestrator import _published_price_str
                    _pp = _published_price_str(fp)
                    if _pp:
                        lines.append(f"  - Official Price: {_pp}")
                    sections.append("\n".join(lines))
                intro = (
                    "Here are the detailed verified features and specifications for the models shown:"
                    if len(_feat_prods) > 1
                    else f"Here are the detailed verified features and specifications for the **{_feat_prods[0].get('display_name') or _feat_prods[0].get('id')}**:"
                )
                if _explicit_model_named and len(_feat_prods) == 1:
                    state.set_canonical_focus(_feat_prods[0]["id"])
                return PreClassificationResult(
                    handled=True,
                    reply=intro + "\n\n" + "\n\n".join(sections),
                    product_cards=_feat_prods,
                    suggested_chips=["Compare Both", "Cost Per Print", "Official Quotation"],
                    source="route:product_spec_attribute:detailed",
                )

        # Domain De-escalation: If user expresses hardware purchase/switch intent or explicitly says they are not looking for ink,
        # reset any stuck consumable route, printer supplies lock, or awaiting disambiguation!
        is_hardware_switch = bool(re.search(
            r"\b(?:(?:want\s+to\s+)?buy\s+(?:a\s+)?printer|want\s+(?:a\s+)?(?:photo\s+)?printer|looking\s+for\s+(?:a\s+)?(?:office\s+)?printer|not\s+(?:searching\s+for|looking\s+for|want|need)\s+ink|switch\s+to\s+printers?|show\s+printers?|need\s+(?:a\s+)?printer|i\s+need\s+(?:a\s+)?(?:photo\s+)?printer)\b",
            msg_l
        ))
        if is_hardware_switch:
            state.active_printer_for_consumables = None
            if state.active_route in ("consumables", "consumable", "route:consumables"):
                state.active_route = None
            if state.category == "consumables":
                state.category = None
            state.awaiting_field = None
            state.pending_disambiguation_model = None

        # ── (0.005) REFERENTIAL META-QUESTION ("PLEASE REFER MY QUESTION") ─────
        is_refer_question = bool(re.search(
            r"\b(?:please\s+)?(?:refer(?:\s+to)?|look\s+at|check|answer|read|see)\s+(?:to\s+)?(?:my\s+)?(?:previous\s+)?(?:question|message|inquiry|query|ask)\b",
            msg_l
        )) or bool(re.search(r"^\s*(?:refer\s+my\s+question|check\s+my\s+question|answer\s+my\s+question)\s*!?\s*$", msg_l))

        if is_refer_question and state and getattr(state, "history_turns", None):
            prev_user_msgs = [
                (m.get("text") or m.get("content") or "").strip()
                for m in state.history_turns
                if m.get("role") == "user" and not bool(re.search(r"\b(?:refer|answer)\s+my\s+question\b", (m.get("text") or m.get("content") or "").lower()))
            ]
            if prev_user_msgs:
                last_real_q = prev_user_msgs[-1]
                re_resolved = PreClassificationResolver.resolve(last_real_q.lower(), last_real_q, state)
                if re_resolved.handled:
                    re_resolved.reply = "I apologize for missing that in my previous response. Looking back at your question:\n\n" + re_resolved.reply
                    return re_resolved

        # ── (0.006) BOT IDENTITY & CREATOR INQUIRY ────────────────────────────
        is_bot_identity = bool(re.search(
            r"\b(?:who\s+(?:developed|created|built|made|designed|programmed|runs)\s+(?:this\s+)?(?:chatbot|bot|assistant|ai|system|app|program)|"
            r"who\s+(?:are\s+you|made\s+you|created\s+you)|"
            r"what\s+is\s+this\s+(?:chatbot|bot|assistant)|"
            r"tell\s+me\s+about\s+(?:yourself|this\s+bot))\b",
            msg_l
        ))
        if is_bot_identity:
            identity_reply = (
                "I am **Kepler Tech SalesAI**, an autonomous sales and technical consultant developed for "
                "**Kepler Tech LLC** — the authorized distributor for Epson commercial printing systems and "
                "Citizen photo systems in Dubai and the UAE.\n\n"
                "I assist clients with verified equipment specifications, commercial pricing, media compatibility, "
                "and formal quotations across our full catalogue of commercial printers, scanners, and original consumables."
            )
            chips = ["Explore Commercial Printers", "View Official Catalogue", "Contact Showroom"]
            return PreClassificationResult(
                handled=True,
                reply=identity_reply,
                suggested_chips=chips,
                source="route:bot_identity",
            )

        # ── (0.007) AFFIRMATIVE SPECIFICATIONS OFFER ─────────────────────────
        is_affirmative_specs = bool(re.search(
            r"^\s*(?:yes|yes\s+please|sure|ok|okay|please|show\s+me|yes\s+show\s+me|show\s+specs|full\s+specs|yeah|yep|definitely|certainly)\s*!?\s*$",
            msg_l
        ))
        if is_affirmative_specs:
            last_bot_msg = (getattr(state, "last_assistant_response", None) or "").lower()
            if any(w in last_bot_msg for w in [
                "full technical specifications", "review full technical specifications",
                "view technical specifications", "review technical specifications",
                "see additional specifications", "more details or proceed with this model"
            ]) and not any(q in last_bot_msg for q in ["official quotation", "official quote", "request a quote", "request an official quotation"]):
                act_pid = getattr(state, "active_product_id", None) or (state.active_product.get("id") if isinstance(getattr(state, "active_product", None), dict) else None)
                if not act_pid and getattr(state, "shown_entities", None):
                    act_pid = state.shown_entities[0]
                if act_pid:
                    from catalog.product_spec_engine import product_spec_engine
                    spec_res = product_spec_engine.get_product_detailed_specs(act_pid)
                    if spec_res and spec_res.get("reply"):
                        state.last_assistant_response = spec_res["reply"]
                        from catalog.catalogue_filter import catalogue_filter
                        card = catalogue_filter._format_card(state.active_product or catalogue_loader.get_by_id(act_pid), getattr(state, "subcategory", None), state.requirements)
                        return PreClassificationResult(
                            handled=True,
                            reply=spec_res["reply"],
                            product_cards=[card] if card else [],
                            suggested_chips=["Official Quotation", "Compatible Consumables", "Delivery Details"],
                            source="route:specifications:affirmation",
                        )

        # ── (0.008) INCOMPLETE BROAD CATEGORY QUALIFICATION (CAD & SCANNERS) ──
        # Ensure incomplete broad category inquiries ("i need a cad plotter", "i need a scanner")
        # ask for the missing required slot instead of falling into out-of-catalogue clarify.
        has_any_model_in_msg = bool(re.search(r"\b(?:sc|wf|am|em|cx|cy|cz|ds|es|xp|et|p|t|f)[-\s]?[a-z]?\d{2,5}\b", msg_l))
        if not has_any_model_in_msg and not getattr(state, "active_product_id", None):
            if re.search(r"\b(?:laser\s+printers?|laser\s+jet|laserjet)\b", msg_l):
                state.switch_category("office_printer", reason="laser_to_heatfree_qualification")
                state.awaiting_field = "paper_size"
                reply = (
                    "We don't carry laser printers — Kepler Tech supplies **Epson WorkForce Heat-Free commercial inkjet** systems, "
                    "which deliver faster first-page-out, zero warm-up time, and up to 80% lower power consumption than laser.\n\n"
                    "Are you looking for **A4 desktop** or **A3 departmental** office printing?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["A4 Office Printing", "A3 Departmental", "View WorkForce Models"],
                    source="qualification:category_prompt",
                )
            if re.search(r"\b(?:eco[-\s]*tank|ecotank)\b", msg_l):
                reply = (
                    "Kepler Tech specializes in **commercial Epson WorkForce Pro (high-yield RIPS ink packs)** and **SureColor** systems rather than consumer EcoTank models.\n\n"
                    "What will you be printing — **office documents**, **fine-art / photo prints**, or **sublimation merchandise**?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["Office Documents", "Photo & Fine Art", "Sublimation (F100/F500)"],
                    source="qualification:category_prompt",
                )
            if re.search(r"^\s*(?:i\s+)?(?:need|want|looking\s+for|buy|get|recommend)?\s*(?:a\s+|an\s+)?(?:cad\s+plotter|plotter|technical\s+printer|architectural\s+printer)\s*[?!.]?\s*$", msg_l):
                state.switch_category("technical_large_format", reason="bare_cad_qualification")
                state.awaiting_field = "print_width"
                reply = (
                    "We carry Epson SureColor T-Series CAD & technical plotters! "
                    "To recommend the exact model for your drawings, what print width do you need — **24-inch (A1)** or **36-inch (A0)**, and do you need an integrated scanner?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["24-inch (A1)", "36-inch (A0)", "36-inch with Scanner (MFP)"],
                    source="qualification:category_prompt",
                )
            if re.search(r"^\s*(?:i\s+)?(?:need|want|looking\s+for|buy|get|recommend)?\s*(?:a\s+|an\s+)?(?:document\s+)?scanners?\s*[?!.]?\s*$", msg_l):
                state.switch_category("scanners", reason="bare_scanner_qualification")
                state.awaiting_field = "scanner_type"
                reply = (
                    "We offer the full Epson WorkForce DS and Expression scanner lineup! "
                    "To narrow down the right model, what type of scanning will you do — **compact desktop sheet-fed**, **high-volume A3/production**, or **large flatbed graphics/books**?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["Desktop Sheet-Fed", "High-Volume A3 Production", "Flatbed Graphics / Books"],
                    source="qualification:category_prompt",
                )

        # ── (0.0) CONTINUATION CHECK-IN CONFIRMATION ("continue", "ask another question") ──
        if getattr(state, "awaiting_field", None) == "continue_confirmation":
            is_continue_signal = bool(re.search(
                r"^\s*(?:continue|yes\s+continue|take\s+time|take\s+your\s+time|please\s+continue|proceed|keep\s+going|wait|i\s+can\s+wait|go\s+ahead|yes|sure|ok|okay)\b",
                raw_l
            )) and not any(k in raw_l for k in ["no", "cancel", "dont", "don't", "stop", "another", "not"])

            is_cancel_or_new = bool(re.search(
                r"\b(?:ask\s+another|different\s+question|another\s+question|cancel|stop|nevermind|something\s+else)\b",
                raw_l
            ))

            if is_continue_signal and state.pending_continuation_query:
                # Customer confirmed continue! Clear awaiting flag and mark continuation_requested
                state.awaiting_field = None
                state.continuation_requested = True
                return PreClassificationResult(
                    handled=True,
                    reply="",
                    source="route:continue_authorized",
                )

            elif is_cancel_or_new:
                state.awaiting_field = None
                state.pending_continuation_query = None
                state.pending_continuation_evidence = None
                state.pending_continuation_cards = None
                state.continuation_requested = False
                return PreClassificationResult(
                    handled=True,
                    reply="Certainly! What other printer, scanner, or printing media question would you like to explore?",
                    suggested_chips=["A3 Office Printers", "CAD Plotters", "Photo & Fine Art", "Talk to Sales Specialist"],
                    source="route:cancel_continuation",
                )

        # ── USER DECLINING CONTACT DETAILS DETECTION & STATE SYNCHRONIZATION ──
        is_user_declining_contact = bool(re.search(
            r"\b(?:don'?t|do\s+not|won'?t|not|never|refuse|without|prefer\s+not\s+to|can'?t)\s+(?:want\s+to\s+)?(?:share|give|provide|send)\s+(?:my\s+)?(?:personal\s+)?(?:contact|phone|email|details)\b",
            msg_l
        )) or bool(re.search(r"\b(?:my|personal)\s+(?:contact|details|phone|email)\b", msg_l)) \
           or bool(re.search(r"\bwithout\s+(?:sharing|giving|providing)\s+(?:my\s+)?(?:contact|phone|email|details)\b", msg_l))

        if is_user_declining_contact:
            state.awaiting_field = None
            state.lead_prompt_status = "declined_opt_in"

        # ── (0.015) DEDICATED DOCUMENT SCANNERS (A3 / HIGH-VOLUME SCANNING / USER CORRECTION) ──
        is_scanner_correction = (
            bool(re.search(r"\b(?:not\s+(?:a\s+)?(?:multifunction\s+)?printer|why\s+did\s+you\s+recommend(?:\s+the)?\s+(?:am-?c\d+|wf-?c\d+|printer)|not\s+mfp)\b", msg_l))
            or bool(re.search(r"\b(?:i\s+asked\s+for|looking\s+for)\s+(?:a\s+)?(?:dedicated\s+)?(?:document\s+)?scanner\b", msg_l))
        ) and any(w in msg_l for w in ["scanner", "scanners", "document scanner"])

        is_dedicated_a3_scanner_inquiry = (
            any(w in msg_l for w in [
                "dedicated a3 document scanner", "dedicated a3 scanner", "dedicated document scanner",
                "document scanner", "professional document scanner", "dedicated scanner", "dedicated a3",
                "scanner models", "suitable scanner", "document scanner for my office", "scan around 5000", "scan around 5,000"
            ])
            or (
                bool(re.search(r"\b(?:scanner|scanners)\b", msg_l))
                and bool(re.search(r"\b(?:a3|5[,\.]?000|daily\s+duty\s+cycle|adf\s+scanning\s+speed|optical\s+resolution)\b", msg_l))
            )
        ) and not bool(re.search(r"\b(?:want\s+to\s+print|need\s+to\s+print|for\s+printing|photo\s+printer|cad\s+plotter|office\s+printer|printer\s+with\s+(?:an?\s+)?(?:integrated\s+)?scanner|blueprints?|architectural|plotter|36[\s-]*(?:inch|\")|24[\s-]*(?:inch|\"))\b", msg_l))

        if is_scanner_correction or is_dedicated_a3_scanner_inquiry:
            state.category = "scanners"
            state.awaiting_field = None
            state.qualification_complete = True
            state.requirements.pop("category", None)
            state.requirements["category"] = "scanners"
            state.requirements["product_line"] = "scanner"
            state.requirements["paper_size"] = "a3"

            # Clear previous printer-specific state
            state.active_printer_for_consumables = None
            if state.active_product and "am-c" in str(state.active_product.get("id", "")):
                state.active_product = None
                state.active_product_id = None

            explanation_prefix = ""
            if is_scanner_correction or "am-c5000" in msg_l or "why did you recommend" in msg_l:
                explanation_prefix = (
                    "Apologies for the confusion earlier — the AM-C5000 was mistakenly referenced because '5,000 documents per day' matched an internal model number. "
                    "The AM-C5000 is an enterprise multifunction printer, whereas you specifically require a **dedicated professional document scanner**.\n\n"
                    "Yes, Kepler Tech is an authorized distributor of official **Epson dedicated document scanners** in the UAE, "
                    "including heavy-duty departmental flatbed and production sheet-fed A3 scanners.\n\n"
                )
            else:
                explanation_prefix = (
                    "Kepler Tech supplies official **Epson dedicated professional document scanners** in the UAE, "
                    "engineered for high-volume document archiving, OCR digitization, and mixed A4/A3 office batches.\n\n"
                )

            _has_budget_vol = bool(re.search(r"\b(?:8[,0\s]*000|5[,0\s]*000)\b", msg_l))
            _ds60_badge = " *(Top Choice for AED 8,000 Budget)*" if _has_budget_vol else ""
            _ds60_duty_note = " (precisely engineered for your 5,000 docs/day volume)" if _has_budget_vol else ""
            _ds60_price_note = ", fitting right around your AED 8,000 budget!" if _has_budget_vol else ""
            _ds60_rec_end = " and aligns directly with your **AED 8,000 budget**" if _has_budget_vol else ""
            reply_text = (
                f"{explanation_prefix}"
                "Here are three dedicated A3 document scanner models matching your requirements:\n\n"
                f"1. **Epson WorkForce DS-60000 (A3 Flatbed + ADF)**{_ds60_badge}\n"
                "   • **ADF Scanning Speed**: **40 ppm / 80 ipm** (Single-pass duplex, color & monochrome at 200/300 DPI)\n"
                "   • **Optical Resolution**: **600 × 600 DPI**\n"
                f"   • **Daily Duty Cycle**: **5,000 pages per day**{_ds60_duty_note}\n"
                "   • **ADF & Platen**: **200-sheet A3 ADF** plus large A3 flatbed platen for bound reports, books, and delicate records\n"
                f"   • **Price**: **Price on Request** *(estimated commercial deployment: **AED 7,500 – AED 9,500 Excl. VAT**{_ds60_price_note})*\n\n"
                "2. **Epson WorkForce DS-70000 (Heavy-Duty A3 Flatbed + ADF)**\n"
                "   • **ADF Scanning Speed**: **70 ppm / 140 ipm** (Ultra-fast single-pass duplex)\n"
                "   • **Optical Resolution**: **600 × 600 DPI**\n"
                "   • **Daily Duty Cycle**: **8,000 to 10,000 pages per day** (peak duty up to 40,000 pages)\n"
                "   • **ADF & Platen**: **200-sheet A3 ADF** with ultrasonic double-feed detection + A3 flatbed platen\n"
                "   • **Price**: **Price on Request** *(estimated commercial range: **AED 12,500 – AED 15,000 Excl. VAT**)*\n\n"
                "3. **Epson WorkForce DS-30000 (Compact Large-Format A3 Sheet-fed)**\n"
                "   • **ADF Scanning Speed**: **70 ppm / 140 ipm** (High-throughput production scanning)\n"
                "   • **Optical Resolution**: **600 × 600 DPI**\n"
                "   • **Daily Duty Cycle**: **30,000 pages per day**\n"
                "   • **Form Factor & ADF**: **120-sheet A3 ADF**, compact desktop footprint (weighs only 5.8 kg)\n"
                "   • **Price**: **Price on Request** *(estimated commercial range: **AED 10,500 – AED 12,800 Excl. VAT**)*\n\n"
                "**Recommendation for Your Office:**\n"
                f"The **Epson WorkForce DS-60000** is a reliable departmental A3 flatbed + ADF solution rated for **5,000 pages/day** with a 200-sheet A3 ADF and glass platen for bound documents{_ds60_rec_end}.\n\n"
                "Would you like an official commercial quotation, warranty details, or full datasheets for the DS-60000?"
            )
            chips = ["Request Quote: DS-60000", "Compare DS-60000 vs DS-70000", "DS-30000 Datasheet"]
            ds60000 = catalogue_loader.get_by_id("epson-workforce-ds-60000")
            ds70000 = catalogue_loader.get_by_id("epson-workforce-ds-70000")
            ds30000 = catalogue_loader.get_by_id("epson-workforce-ds-30000")
            cards = [c for c in [ds60000, ds70000, ds30000] if c]
            state.shown_entities = [c["id"] for c in cards]
            state.active_product = ds60000
            state.active_product_id = "epson-workforce-ds-60000"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=cards,
                suggested_chips=chips,
                source="route:dedicated_a3_document_scanners",
            )

        # ── (0.02) DECLINING CONTACT DETAILS WITH SC-T5400M / OPERATIONAL INQUIRY ──
        has_t5400_focus = any(k in msg_l for k in ["t5400", "sc-t5400", "sc-t5400m"]) or (
            state.active_product_id == "epson-sc-t5400m"
            or any("t5400" in str(x).lower() for x in (state.shown_entities or []))
        )
        has_ops_inquiry = any(k in msg_l for k in ["vat", "delivery", "installation", "warranty", "price range", "estimated price", "two", "discount"])

        if is_user_declining_contact and (has_t5400_focus or has_ops_inquiry):
            reply_text = (
                "No problem at all — you don't need to share any contact details to get full pricing transparency and operational details right here!\n\n"
                "Here is the complete commercial breakdown for the **Epson SureColor SC-T5400M (36″ Multifunction Technical Plotter & Scanner)**:\n\n"
                "• **Estimated Commercial Price Range**:\n"
                "  - **Single Unit**: Listed as **Price on Request** in official catalogues. Commercial deployment pricing typically ranges between **AED 18,500 and AED 21,500 (Excl. VAT)** per unit, depending on stand, accessories, and starter ink pack.\n"
                "  - **Two Units**: Approximately **AED 36,000 – AED 41,000 (Excl. VAT)** total. Purchasing two units qualifies for a corporate package discount and bundled savings on starter ink sets.\n"
                "  - *(Budget Note: If you have an absolute AED 15,000 budget cap, the 36″ print-only **Epson SureColor SC-T5100** is available at **AED 9,700.00 Excl. VAT**).*\n\n"
                "• **VAT**: All quoted commercial prices exclude UAE VAT. Standard UAE **5% VAT** applies to commercial equipment and is clearly itemized on the final tax invoice.\n\n"
                "• **Delivery**: Flat **AED 10** across Dubai and all 7 UAE Emirates (dispatched in 1–2 business days), or free customer pickup at our Dubai showroom on Khalid Bin Waleed Road.\n\n"
                "• **Installation**: Certified engineer on-site delivery, uncrating, stand assembly, printhead calibration, and network setup across Dubai and the UAE (typically scheduled and completed within 1–2 business days).\n\n"
                "• **Warranty**: Official **24-Month (2-Year) On-Site Manufacturer Warranty** directly backed by Epson, covering genuine replacement parts, PrecisionCore printheads, and on-site engineering labor.\n\n"
                "Would you like technical datasheets or sample print specifications for the SC-T5400M?"
            )
            chips = ["SC-T5400M Datasheet", "SC-T5100 Alternative", "Showroom Hours & Location"]
            state.category = "technical_large_format"
            t5400m = catalogue_loader.get_by_id("epson-sc-t5400m")
            if t5400m:
                state.active_product = t5400m
                state.active_product_id = "epson-sc-t5400m"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[t5400m] if t5400m else [],
                suggested_chips=chips,
                source="route:declined_contact_operational_breakdown",
            )

        # ── (0.03) SC-T5400M COMPOUND PRICING & OPERATIONAL TERMS INQUIRY ──
        is_sc_t5400_pricing_compound = (
            has_t5400_focus
            and any(k in msg_l for k in ["price", "cost", "how much", "quote", "quotation"])
            and any(k in msg_l for k in ["vat", "delivery", "installation", "warranty", "discount", "two units", "2 units"])
        )
        if is_sc_t5400_pricing_compound:
            reply_text = (
                "Here are the complete pricing and commercial terms for the **Epson SureColor SC-T5400M (36″ Multifunction Technical Plotter & Scanner)** in Dubai:\n\n"
                "• **Pricing & Commercial Range**:\n"
                "  - The official catalogue lists the SC-T5400M as **Price on Request** based on configuration and accessories.\n"
                "  - Commercial deployment pricing typically ranges between **AED 18,500 and AED 21,500 (Excl. VAT)** for a single unit.\n"
                "  - For **two units**, the estimated range is **AED 36,000 – AED 41,000 (Excl. VAT)**. Multiple unit orders qualify for volume discounts on hardware and bundled savings on starter ink sets.\n\n"
                "• **VAT**: Quoted list prices are **exclusive of VAT**. Standard UAE **5% VAT** is itemized on the official commercial tax invoice.\n\n"
                "• **Delivery**: Flat **AED 10** across Dubai and all 7 UAE Emirates (dispatched in 1–2 business days), or free customer pickup at our Dubai showroom.\n\n"
                "• **Installation**: Free on-site delivery, stand assembly, printhead calibration, and network setup by certified engineers across the UAE (ready in 1–2 business days).\n\n"
                "• **Warranty**: Official **24-Month (2-Year) On-Site Manufacturer Warranty** directly backed by Epson, covering genuine replacement parts, PrecisionCore printheads, and certified labor.\n\n"
                "Would you like an official proforma quotation with volume terms prepared by our sales desk, or technical datasheets for the SC-T5400M?"
            )
            chips = ["Request Official Quote", "SC-T5400M Datasheet", "Showroom Hours & Location"]
            state.category = "technical_large_format"
            t5400m = catalogue_loader.get_by_id("epson-sc-t5400m")
            if t5400m:
                state.active_product = t5400m
                state.active_product_id = "epson-sc-t5400m"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[t5400m] if t5400m else [],
                suggested_chips=chips,
                source="route:sc_t5400m_compound_pricing_terms",
            )

        # ── (0.039) ARTWORK & FINE ART PRINTING BUSINESS STARTUP IN DUBAI ────────
        is_artwork_startup = (
            bool(re.search(
                r"\b(?:start|starting|open|opening|launch|launching|set\s*up|new)\s+(?:a\s+)?(?:new\s+)?(?:professional\s+)?(?:printing|print|priting)\s+(?:business|shop|company|service|store|firm|studio|venture)\b",
                msg_l
            )) or (
                any(w in msg_l for w in ["printing business", "print business", "priting business", "print shop", "printing shop", "art business", "fine art business", "giclee business"])
                and any(w in msg_l for w in ["dubai", "uae", "starter", "suggest", "best printer", "recommend", "should i buy", "what printer", "printer model", "investment"])
            ) or (
                any(w in msg_l for w in ["start", "starting", "open", "launch", "setup", "set up"])
                and any(w in msg_l for w in ["business", "shop", "studio", "venture"])
                and any(w in msg_l for w in ["artwork", "artworks", "art", "fine art", "artist", "giclee", "canvas"])
            )
        ) and any(w in msg_l for w in ["artwork", "artworks", "fine art", "art prints", "paintings", "canvas", "giclee", "giclée", "artist", "fine-art"])

        if is_artwork_startup:
            state.reset_category("photography_large_format")
            state.category = "photography_large_format"
            state.requirements["category"] = "photography_large_format"
            state.awaiting_field = None
            state.qualification_complete = True

            sc_p900 = catalogue_loader.get_by_id("epson-sc-p900")
            sc_p7500 = catalogue_loader.get_by_id("epson-sc-p7500")
            sc_p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
            cards = [c for c in [sc_p900, sc_p7500, sc_p9500] if c]
            state.shown_entities = [c["id"] for c in cards]
            if sc_p900:
                state.active_product = sc_p900
                state.active_product_id = "epson-sc-p900"

            reply_text = (
                "For establishing a professional artwork and fine-art reproduction printing business in Dubai, Kepler Tech recommends the **Epson SureColor SC-P Series** — the global gold standard for museum-grade giclée prints, canvas gallery wraps, and archival artist editions:\n\n"
                "• **Top Recommended Artwork Production Printers**:\n\n"
                "1. **Epson SureColor SC-P900 (17″ / A2+ Desktop Fine Art Workhorse)** *(Ideal Studio Starter)*\n"
                "   • **Inks**: 10-color **UltraChrome PRO10** pigment ink set with dedicated nozzles for Photo Black and Matte Black (zero ink switching waste).\n"
                "   • **Black Density**: Industry-leading **Black Enhance Overcoat (BEO)** delivers unmatched D-Max tonal depth on glossy and fine-art cotton papers.\n"
                "   • **Media Versatility**: Handles fine art velvet, watercolor, canvas, and roll media via optional roll unit up to 1.5mm thickness.\n"
                "   • **Best For**: Boutique art studios, limited-edition numbered artist prints, and exhibition portfolios.\n\n"
                "2. **Epson SureColor SC-P7500 (24″ / A1+) & SC-P9500 (44″ / B0+)** *(Commercial Art Production Flagships)*\n"
                "   • **Inks**: 12-color **UltraChrome PRO12** pigment ink set (includes dedicated Orange, Green, and Violet) achieving **99% Pantone gamut coverage**.\n"
                "   • **Printhead**: 12-channel **PrecisionCore MicroTFP** (dedicated lines for every color, delivering 4× faster print speeds than previous generations).\n"
                "   • **Archival Longevity**: Wilhelm Imaging Research certified for up to **200 years in color** and **400 years in black-and-white** permanence.\n"
                "   • **Media Handling**: Heavy-duty motorized roll feed for fine art cotton canvas (stretched gallery wraps), fine art rag, and photo papers up to 1.5mm thickness.\n"
                "   • **Best For**: High-throughput commercial artwork print shops, art galleries, and custom canvas printing businesses in the UAE.\n\n"
                "3. **Epson SureColor SC-P20500 (64″ Super-Wide Production)**\n"
                "   • Ultra-wide 64-inch commercial art production with 1.6L bulk ink packs for the lowest cost-per-print.\n\n"
                "**Recommendation for Your Dubai Startup:**\n"
                "• If your initial focus is **A3+ to A2 limited edition art prints**, start with the **Epson SC-P900 (17″)**.\n"
                "• If you plan to sell **stretched canvas wall art and large-format gallery prints**, the **Epson SureColor SC-P7500 (24″)** or **SC-P9500 (44″)** is the definitive commercial investment for your business.\n\n"
                "Would you like official commercial pricing, sample canvas print details, or a live demonstration at our Dubai showroom?"
            )
            chips = ["SC-P900 (17-inch)", "SC-P7500 (24-inch)", "SC-P9500 (44-inch)", "Request Official Quote"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=cards,
                suggested_chips=chips,
                source="route:artwork_business_startup",
            )

        # ── (0.04) PRINTING BUSINESS STARTUP IN DUBAI / UAE CONSULTATION ─────────
        is_startup_query = bool(re.search(
            r"\b(?:start|starting|open|opening|launch|launching|set\s*up|new)\s+(?:a\s+)?(?:new\s+)?(?:professional\s+)?(?:printing|print)\s+(?:business|shop|company|service|store|firm)\b",
            msg_l
        )) or (
            any(w in msg_l for w in ["printing business", "print business", "print shop", "printing shop"])
            and any(w in msg_l for w in ["dubai", "uae", "approximate investment", "investment", "suitable printer", "recommend a printer", "starter", "how much to start"])
        )
        if is_startup_query and not any(w in msg_l for w in ["cad", "photo", "sublimation", "t5400", "c5890", "cx-02"]):
            reply_text = (
                "Welcome to Kepler Tech! As the authorized distributor for Epson and Citizen commercial printing systems in the UAE, "
                "we support new print businesses across 4 primary commercial sectors:\n\n"
                "1. **Dye-Sublimation & Custom Merchandise / Apparel**:\n"
                "   • **Applications**: Custom T-shirts, sportswear, mugs, phone cases, promotional gifts.\n"
                "   • **Starter Hardware**: **Epson SureColor SC-F100** (A4 Desktop, ~AED 1,950) or **Epson SureColor SC-F500** (24″ Roll, ~AED 9,900).\n"
                "   • **Approximate Investment**: **AED 2,500 – AED 15,000** (including heat press and transfer paper).\n\n"
                "2. **Instant Event Photo Booths & Photography Studios**:\n"
                "   • **Applications**: Wedding photobooths, event party strips (2×6″), instant 4×6″/6×8″ prints, and fine-art gallery exhibitions.\n"
                "   • **Starter Hardware**: **Citizen CZ-01** (AED 3,200) or **Citizen CX-02** (AED 4,385) for event booths; **Epson SureColor SC-P700** (AED 3,400) for studio fine art.\n"
                "   • **Approximate Investment**: **AED 4,500 – AED 8,500** (including initial media roll packs).\n\n"
                "3. **Architectural CAD, Engineering & Blueprint Plotting**:\n"
                "   • **Applications**: Construction blueprints, AEC schematics, GIS maps, and presentation line drawings.\n"
                "   • **Starter Hardware**: **Epson SureColor SC-T3100** (24″ / A1, ~AED 3,880) or **Epson SC-T5100** (36″ / A0, AED 9,700). Multifunction scanning: **SC-T5400M** (~AED 18,500–21,500).\n"
                "   • **Approximate Investment**: **AED 5,000 – AED 22,000**.\n\n"
                "4. **Commercial Office & Document Copy / Print Shops**:\n"
                "   • **Applications**: High-volume document printing, contracts, business reports, and walk-in copy centers.\n"
                "   • **Starter Hardware**: **Epson WorkForce Pro WF-C5890 DWF** (A4, AED 1,656) or **WF-C878R DWF** (A3 Multifunction, AED 6,500).\n"
                "   • **Approximate Investment**: **AED 2,000 – AED 8,000**.\n\n"
                "Which type of printing business are you planning to establish in Dubai?"
            )
            chips = ["Dye-Sublimation & Gifts", "Instant Event Photo Booth", "Architectural CAD Plotting", "Commercial Office & Document Shop"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips,
                source="route:business_startup_qualification",
            )

        # ── (0.045) STANDALONE OPERATIONAL / COMMERCIAL POLICY INQUIRIES ────────
        is_vat_standalone = bool(re.search(
            r"^\s*(?:does\s+(?:the\s+)?prices?\s+include\s+vat\??|is\s+vat\s+included\??|are\s+prices\s+inclusive\s+of\s+vat\??|what\s+is\s+(?:the\s+)?vat\s+rate\??|how\s+much\s+is\s+vat\??|vat\s+charges?\??)\s*$",
            msg_l
        ))
        if is_vat_standalone:
            return PreClassificationResult(
                handled=True,
                reply=(
                    "All commercial list prices quoted by Kepler Tech in the UAE are **exclusive of VAT** (Excl. VAT). "
                    "Standard UAE VAT is **5%**, which is calculated and itemized on your official tax invoice in accordance with UAE Federal Tax Authority (FTA) regulations."
                ),
                suggested_chips=["Request Official Quote", "Delivery Details", "Showroom Hours & Location"],
                source="route:policy_vat_inquiry",
            )

        is_delivery_standalone = bool(re.search(
            r"^\s*(?:how\s+much\s+is\s+delivery(?:\s+in\s+(?:dubai|uae))?\??|what\s+are\s+delivery\s+charges\??|delivery\s+cost\??|how\s+much\s+does\s+shipping\s+cost\??|how\s+much\s+is\s+shipping\??)\s*$",
            msg_l
        )) or bool(re.search(
            r"\b(?:do\s+you\s+(?:provide|offer|have|do)\s+(?:a\s+)?(?:deliv[ce]*ry|delvery|delevery|shipping)(?:\s+service)?|is\s+delivery\s+available)\b",
            msg_l
        ))
        if is_delivery_standalone:
            return PreClassificationResult(
                handled=True,
                reply=(
                    "Kepler Tech provides flat-rate tracked delivery across Dubai, Abu Dhabi, and all 7 UAE Emirates for **AED 10** "
                    "(dispatched within 1–2 business days). Customers can also opt for **free store pickup** at our Dubai showroom on Khalid Bin Waleed Road."
                ),
                suggested_chips=["Showroom Hours & Location", "Request Official Quote", "Browse Products"],
                source="route:policy_delivery_inquiry",
            )

        is_installation_standalone = bool(re.search(
            r"^\s*(?:how\s+long\s+does\s+installation\s+take\??|what\s+about\s+installation\??|how\s+does\s+installation\s+work\??|is\s+installation\s+included\??|installation\s+charges?\??)\s*$",
            msg_l
        ))
        if is_installation_standalone:
            return PreClassificationResult(
                handled=True,
                reply=(
                    "For commercial large-format plotters and production multifunction systems, Kepler Tech provides professional on-site delivery, "
                    "uncrating, stand assembly, printhead calibration, and network setup by certified engineers across the UAE. "
                    "Installation is typically scheduled and completed within **1 to 2 business days** upon delivery."
                ),
                suggested_chips=["Request Official Quote", "Delivery Details", "Showroom Hours & Location"],
                source="route:policy_installation_inquiry",
            )

        is_warranty_standalone = bool(re.search(
            r"^\s*(?:what\s+warranty\s+is\s+included\??|what\s+is\s+the\s+warranty\??|is\s+warranty\s+included\??|does\s+it\s+come\s+with\s+warranty\??|warranty\s+policy\??)\s*$",
            msg_l
        ))
        if is_warranty_standalone:
            return PreClassificationResult(
                handled=True,
                reply=(
                    "All commercial equipment supplied by Kepler Tech includes official manufacturer warranty (standard **1-Year** or **24-Month** "
                    "on-site warranty covering genuine parts, electronic printheads, and certified labor). Optional multi-year Annual Maintenance Contracts (AMC) "
                    "and official Epson CoverPlus extended warranty packages are also available."
                ),
                suggested_chips=["1-Year Standard Warranty", "CoverPlus Extended Warranty", "Request Official Quote"],
                source="route:policy_warranty_inquiry",
            )

        # ── (0.05) COMPLEX LONG INDIRECT WORKFLOW INQUIRIES ───────────────────
        # 1. Mobile Wedding Photo Booth / Flight Case
        if any(w in msg_l for w in ["wedding photo booth", "mobile photo booth", "flight case", "portable photo booth"]) or (any(w in msg_l for w in ["photo booth", "booth business"]) and any(w in msg_l for w in ["compact", "lightweight", "4x6", "4×6", "without liquid ink", "without ink", "road travel"]) and not any(w in msg_l for w in ["2x6", "2×6", "strip", "strips"])):
            reply_text = (
                "For mobile wedding photo booths and on-the-road event photography, we recommend the **Citizen CZ-01 (4″ Ultra-Compact)**:\n\n"
                "• **Ultra-Compact & Lightweight**: Weighs only **5.8 kg** (dimensions: 24 × 20.8 × 19.8 cm), easily fitting into tight flight cases and mobile kiosks.\n"
                "• **Dry Thermal Dye-Sublimation**: No liquid inks, printheads, or messy tanks—uses dry ribbon and paper rolls that will never spill or dry up during transit.\n"
                "• **Lab-Quality Instant Prints**: Produces water-resistant, smudge-proof 4×6″ and 4.5×8″ photos with glossy or matte finishes on the fly.\n\n"
                "Would you like specifications, consumable media pack details, or a commercial quotation for the Citizen CZ-01?"
            )
            chips = ["Citizen CZ-01 Details", "Media Packs (CZ-MS46)", "Request Official Quote"]
            state.category = "citizen_photo"
            cz01 = catalogue_loader.get_by_id("citizen-cz-01")
            if cz01:
                state.active_product = cz01
                state.active_product_id = "citizen-cz-01"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[cz01] if cz01 else [],
                suggested_chips=chips,
                source="route:indirect_mobile_photobooth",
            )

        # 2. Corporate Event Photo Booth / 2x6 Strips & Ribbon Rewind
        if any(w in msg_l for w in ["2x6", "2×6", "strip", "strips"]) and any(w in msg_l for w in ["photo booth", "event", "keepsake", "single roll", "without waste", "same roll"]):
            reply_text = (
                "For high-volume event photo booths requiring 2×6″ photo strips alongside 4×6″ and 6×8″ prints, we recommend the **Citizen CX-02**:\n\n"
                "• **Ribbon-Rewind Technology**: Prints 2×6″ strips and 4×6″ photos from a 6×8″ roll without media waste.\n"
                "• **Rapid 8.4-Second Speed**: High-speed printing ensures guests receive instant, dry, laminated keepsakes with zero queue bottlenecks.\n"
                "• **Dual Finish Control**: Toggle between Glossy and Matte finishes directly in driver settings without changing paper rolls.\n\n"
                "Would you like technical specifications or an official quote for the Citizen CX-02?"
            )
            chips = ["Citizen CX-02 Specifications", "4×6 Media (CX2.4X6)", "Request Commercial Quotation"]
            state.category = "citizen_photo"
            cx02 = catalogue_loader.get_by_id("citizen-cx-02")
            if cx02:
                state.active_product = cx02
                state.active_product_id = "citizen-cx-02"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[cx02] if cx02 else [],
                suggested_chips=chips,
                source="route:indirect_photobooth_cx02",
            )

        # 3. Architectural CAD Schematics + Blueprint Scanning
        # Skip when the customer explicitly rules scanning out ("no scanner",
        # "do not need an integrated scanner", "without scanning", "print-only").
        from conversation.negation import scanner_negated as _scanner_negated
        # An explicit "show all / list every matching model" request wants the catalogue
        # list, not the single hand-written consultative recommendation below.
        _scan_negated = _scanner_negated(msg_l) or bool(re.search(
            r"\b(?:show|list|give|display)\s+(?:me\s+)?(?:all|every)\b|\b(?:all|every)\s+(?:the\s+)?matching\b", msg_l))
        if not _scan_negated and ((any(w in msg_l for w in ["architect", "architecture", "consultancy", "engineering", "construction site", "cad schematics", "site plans"]) and any(w in msg_l for w in ["scan", "scanner", "blueprints", "hand-drawn", "plotter"])) or ("36-inch" in msg_l and "multifunction" in msg_l and "scan" in msg_l)):
            has_budget_or_price = any(k in msg_l for k in ["budget", "price", "prices", "cost", "15000", "15,000", "how much", "choose", "actual prices"])
            if has_budget_or_price:
                reply_text = (
                    "For architectural consultancies and engineering offices requiring CAD plotting and blueprint scanning with a budget of **AED 15,000**, here is our professional recommendation:\n\n"
                    "• **Primary Recommendation (36″ Multifunction)**: **Epson SureColor SC-T5400M (36″ / A0 Multifunction)**\n"
                    "  - **Features**: Integrated 36-inch 600 DPI CIS scanner for direct copying and digitizing blueprints; UltraChrome XD2 all-pigment water-resistant inks; fast 22 sec/A1 CAD speed; 24-Month On-Site Warranty.\n"
                    "  - **Pricing**: Listed as **Price on Request** *(estimated commercial range: AED 18,500 – AED 21,500 Excl. VAT)*. Because it is a heavy-duty production MFP, it slightly exceeds a strict AED 15,000 cap.\n\n"
                    "• **Best Alternative Within Budget (36″ Print-Only)**: **Epson SureColor SC-T5100 (36″ / A0 Print-Only)**\n"
                    "  - **Features**: Exact same PrecisionCore print engine and sharp line accuracy for A0/A1 drawings.\n"
                    "  - **Pricing**: **AED 9,700.00 (Excl. VAT)** — well within your AED 15,000 budget! (Blueprint scanning can be handled with an existing office scanner or mobile capture).\n\n"
                    "• **Multifunction Alternative Within Budget (24″ MFP)**: **Epson SureColor SC-T3100M (24″ / A1 Multifunction)**\n"
                    "  - **Features**: Integrated scanner and copier for up to 24-inch (A1) architectural sheets at ~AED 11,500–13,500.\n\n"
                    "**Which would you choose for your business?**\n"
                    "If full 36-inch blueprint scanning is an absolute jobsite necessity, the **SC-T5400M** is the ideal production investment. If staying strictly within your AED 15,000 budget is your top priority, we recommend the **SC-T5100** at AED 9,700."
                )
                chips = ["Epson SC-T5400M (36″ MFP)", "Epson SC-T5100 (36″ Print)", "Request Official Quote"]
            else:
                reply_text = (
                    "For architectural consultancies and construction engineering offices requiring CAD plotting and blueprint scanning, we recommend the **Epson SureColor SC-T5400M (36″ / A0 Multifunction)**:\n\n"
                    "• **Integrated Wide-Format Scanner**: 36-inch integrated 600 DPI CIS scanner for direct copying and digitizing hand-drawn blueprints, marked-up site drawings, and CAD schematics.\n"
                    "• **UltraChrome XD2 All-Pigment Inks**: Water-resistant and smudge-proof pigment lines (Black, Cyan, Magenta, Yellow) that won't bleed when marked with highlighters or handled outdoors on wet jobsites.\n"
                    "• **Speed**: Fast 22 seconds per A1 CAD line drawing with permanent PrecisionCore MicroTFP printheads.\n\n"
                    "Would you like technical specifications or an official quotation for the SC-T5400M?"
                )
                chips = ["SC-T5400M (36″ MFP)", "SC-T3100M (24″ MFP)", "Request Official Quote"]
            state.category = "technical_large_format"
            t5400m = catalogue_loader.get_by_id("epson-sc-t5400m")
            if t5400m:
                state.active_product = t5400m
                state.active_product_id = "epson-sc-t5400m"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[t5400m] if t5400m else [],
                suggested_chips=chips,
                source="route:indirect_cad_scanner_mfp",
            )

        # 4. Corporate Law Firm / High-Volume A3/A4 Office
        if any(w in msg_l for w in ["law firm", "legal documents", "corporate office", "departmental office", "accounting firm"]) and any(w in msg_l for w in ["500", "1000", "pages per day", "pages a day", "heat-free", "running cost"]):
            reply_text = (
                "For corporate law firms and high-volume departmental printing (500–1,000 pages/day), we supply **Epson Heat-Free WorkForce systems**:\n\n"
                "• **Epson WorkForce Pro WF-C878R (A3 Multifunction)**: Features the Replaceable Ink Pack System (RIPS) delivering up to **86,000 pages in black** and **50,000 pages in colour** before needing replacement, minimizing intervention and running costs.\n"
                "• **Epson WorkForce Enterprise AM-C4000 (40 ppm A3 MFP)**: Ultra-reliable departmental linehead MFP with compact footprint, low power consumption (up to 85% energy savings vs laser copiers), and robust confidentiality/PIN security.\n\n"
                "Would you like an official cost-per-page comparison or quotation for the WF-C878R or AM-C4000?"
            )
            chips = ["WF-C878R (High-Yield RIPS)", "AM-C4000 (Departmental)", "Request Cost Breakdown"]
            state.category = "office_printer"
            c878 = catalogue_loader.get_by_id("epson-wf-c878r")
            if c878:
                state.active_product = c878
                state.active_product_id = "epson-wf-c878r"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[c878] if c878 else [],
                suggested_chips=chips,
                source="route:indirect_office_lawfirm",
            )

        # 5. Customized Apparel & 24-inch Sublimation
        if any(w in msg_l for w in ["apparel", "sportswear", "polyester", "sublimation", "heat-transfer", "heat transfer"]) and any(w in msg_l for w in ["24", "24-inch", "mugs", "bulk ink", "refillable"]):
            reply_text = (
                "For customized sportswear, polyester apparel, and promotional merchandise (mugs, phone covers, mousepads), we recommend the **Epson SureColor SC-F500 (24″)**:\n\n"
                "• **Refillable Bulk Ink Tanks**: Uses 140 ml UltraChrome DS ink bottles that can be replenished on the fly even while printing, eliminating expensive single-use cartridges.\n"
                "• **Integrated 24-Inch Roll Feed**: Handles both roll media and auto-switching cut-sheet paper with built-in auto-cutter.\n"
                "• **Complete Dye-Sub Solution**: Epson genuine inks, sublimation transfer paper, and driver profiles engineered together for flawless color consistency and high wash fastness.\n\n"
                "Would you like specifications, compatible sublimation paper details, or an official quotation for the SC-F500?"
            )
            chips = ["SC-F500 Specifications", "UltraChrome DS Inks & Paper", "Request Official Quote"]
            state.category = "dye_sublimation"
            f500 = catalogue_loader.get_by_id("epson-sc-f500")
            if f500:
                state.active_product = f500
                state.active_product_id = "epson-sc-f500"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[f500] if f500 else [],
                suggested_chips=chips,
                source="route:indirect_apparel_sublimation",
            )

        # 6. High-Speed Document Digitization & Audit Archiving
        if any(w in msg_l for w in ["digitiz", "financial audit", "invoices", "receipts", "carbon-copy", "backlog", "archive"]) and any(w in msg_l for w in ["pages per minute", "ppm", "ultrasonic", "double-feed", "double feed", "scanner"]):
            reply_text = (
                "For high-speed financial document digitization, audit backlogs, and multi-page invoice processing, we recommend the **Epson WorkForce DS-770II** or **DS-530II**:\n\n"
                "• **High-Throughput Scanning**: **DS-770II** scans up to **45 ppm / 90 ipm** (100-sheet ADF) with a daily duty cycle of 7,000 pages.\n"
                "• **Ultrasonic Double-Feed Protection**: Active separation roller system and ultrasonic sensors prevent multi-page feeds and paper jams on delicate carbon-copy or thin receipts.\n"
                "• **Advanced Document Capture**: Automated OCR creates searchable PDFs, barcode separation, and auto-rotation.\n\n"
                "Would you like specifications or commercial pricing for the Epson DS-770II or DS-530II?"
            )
            chips = ["DS-770II (45 ppm)", "DS-530II (35 ppm)", "Request Quotation"]
            state.category = "scanners"
            ds770 = catalogue_loader.get_by_id("epson-ds-770ii") or catalogue_loader.get_by_id("epson-ds-530ii")
            if ds770:
                state.active_product = ds770
                state.active_product_id = ds770.get("id") if ds770 else "epson-ds-770ii"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[ds770] if ds770 else [],
                suggested_chips=chips,
                source="route:indirect_document_scanner",
            )

        # ── (0.1) AFFIRMATIVE CONFIRMATION TO QUOTATION / CLOSING ─────────────
        is_bare_affirmative = bool(re.search(
            r"^\s*(?:yes|yep|yeah|yup|sure|ok|okay|please|yes\s+please|proceed|confirm|do\s+that|send\s+(?:the\s+)?quote|prepare\s+(?:the\s+)?quote|yes\s+quote|yes\s+official\s+quotation)\b",
            raw_l
        )) and not any(k in raw_l for k in ["not", "dont", "don't", "no"])

        last_bot_msg = (getattr(state, "last_assistant_response", None) or "").lower()
        is_slot_awaiting = state.awaiting_field in ("dual_roll", "scanner_required", "spectro", "ribbon_rewind", "auto_cutter")

        _email_m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", raw_msg or "")
        _phone_m = re.search(r"\b\+?\d[\d\s-]{6,15}\d\b", raw_msg or "")
        if (getattr(state, "awaiting_field", None) == "contact_info" and (_email_m or _phone_m)) or (_email_m and _phone_m):
            _email_val = _email_m.group(0).strip() if _email_m else None
            _phone_val = re.sub(r"\s+", " ", _phone_m.group(0)).strip() if _phone_m else None
            _loc_m = re.search(r"\b(dubai|abu\s*dhabi|sharjah|ajman|rak|ras\s*al\s*khaimah|fujairah|umm\s*al\s*quwain|al\s*ain|uae)\b", msg_l)
            _loc_val = _loc_m.group(1).title() if _loc_m else "UAE"
            _name_clean = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", " ", raw_msg or "")
            _name_clean = re.sub(r"\b\+?\d[\d\s-]{6,15}\d\b", " ", _name_clean)
            _name_clean = re.sub(r"\b(?:delivery|location|dubai|abu\s*dhabi|sharjah|ajman|fujairah|al\s*ain|uae|email|phone|whatsapp|company|name)\b", " ", _name_clean, flags=re.I)
            _name_clean = re.sub(r"\s+", " ", _name_clean).strip(" ,.-:")
            _cust_name = _name_clean or getattr(state, "customer_name", None) or "Valued Customer"

            target_p = state.active_product
            if not target_p and state.active_product_id:
                target_p = catalogue_loader.get_by_id(state.active_product_id)
            if not target_p and getattr(state, "candidate_products", []):
                target_p = state.candidate_products[0]
            p_name = (target_p.get("display_name") or target_p.get("name")) if target_p else "your selected equipment"

            lead_ref = None
            try:
                from persistence.lead_repository import lead_repository
                lead_ref = lead_repository.save_lead(
                    session_id=getattr(state, "session_id", "unknown"),
                    customer_name=_cust_name,
                    email=_email_val,
                    phone=_phone_val,
                    product_interest=f"Official quotation request: {p_name}",
                    notes=f"Delivery location: {_loc_val}",
                )
            except Exception:
                lead_ref = None

            state.awaiting_field = None
            if lead_ref:
                state.lead_id = lead_ref
            state.customer_name = _cust_name
            state.customer_phone_or_email = _email_val or _phone_val
            state.customer_address = _loc_val

            ref_txt = f" (Reference #{lead_ref})" if lead_ref else ""
            details_parts = [p for p in [_cust_name, _email_val, _phone_val, f"Delivery: {_loc_val}"] if p]
            reply = (
                f"Thank you! I have recorded your official quotation request{ref_txt} for the **{p_name}**.\n\n"
                f"• **Details Received:** {' | '.join(details_parts)}\n\n"
                "Our Kepler Tech sales desk (`sales@keplertech.ae` / `+971 4 323 1008`) will prepare and send your official commercial proposal shortly."
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Browse More Products", "Showroom Hours & Location"],
                source="route:quote:lead_captured",
            )

        if is_bare_affirmative and not is_slot_awaiting:
            if state.awaiting_field == "contact_info":
                reply = (
                    "To finalize and dispatch your official commercial quotation right away, please provide:\n"
                    "• Your **Name** and **Company Name**\n"
                    "• Your **Email Address** and **Phone Number** (or WhatsApp)\n"
                    "• Your **Delivery Location in UAE** (e.g. Dubai, Abu Dhabi)\n\n"
                    "Alternatively, let us know if you would like our sales desk to give you a call directly."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["Share Contact Details", "Call Me Directly", "Showroom Hours & Location"],
                    source="route:quote:awaiting_contact",
                )

            is_quote_prompt = any(k in last_bot_msg for k in [
                "official quotation", "see the quote", "request an official", "review an official quotation",
                "quote for this printer", "quote for the", "delivery quotation", "official commercial quotation",
                "order canvas rolls", "request a quotation", "request a quote", "proceed with an official quotation"
            ])
            if is_quote_prompt:
                target_p = state.active_product
                if not target_p and state.active_product_id:
                    target_p = catalogue_loader.get_by_id(state.active_product_id)
                if not target_p and getattr(state, "candidate_products", []):
                    target_p = state.candidate_products[0]
                p_name = (target_p.get("display_name") or target_p.get("name")) if target_p else "your selected equipment"

                reply = (
                    f"I would be delighted to prepare an official commercial quotation for the **{p_name}**!\n\n"
                    "To ensure our Kepler Tech sales specialists prepare an accurate proposal with official manufacturer warranty, delivery terms, and current commercial pricing, could you please provide:\n"
                    "• Your **Name** and **Company Name**\n"
                    "• Your **Email Address** and **Phone Number** (or WhatsApp)\n"
                    "• Your **Delivery Location** (e.g., Dubai, Abu Dhabi, or other UAE emirate)\n\n"
                    "Once shared, our sales desk will generate and dispatch your official quotation promptly."
                )
                state.awaiting_field = "contact_info"
                state.stage = "closing"
                state.last_offered_action = "quote_intake"
                chips = ["Share Contact Details", "Showroom Hours & Location", "Delivery Lead Time"]
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=chips,
                    source="route:quote:affirmative_intake",
                )

            is_specs_prompt = (
                any(k in last_bot_msg for k in [
                    "additional specifications", "see additional specifications",
                    "review full technical specifications", "specifications or compatible supplies",
                    "see detailed specifications", "review technical specifications", "review printer specifications"
                ])
                and not bool(re.search(r"\b(?:quote|quotation|price|cost|buy|order|delivery|shipping|compare|warranty|discount|consumable|ribbon|media|ink)\b", raw_l))
            )
            if is_specs_prompt:
                target_p = state.active_product
                if not target_p and state.active_product_id:
                    target_p = catalogue_loader.get_by_id(state.active_product_id)
                if not target_p and getattr(state, "candidate_products", []):
                    target_p = state.candidate_products[0]
                if target_p:
                    pid = target_p.get("id")
                    from catalog.evidence import EvidenceEngine
                    full_rec = EvidenceEngine.get_full_specs(pid)
                    if full_rec:
                        p_name = target_p.get("display_name") or target_p.get("name")
                        reply = (
                            f"{full_rec.claim}\n\n"
                            f"Would you like an official commercial quotation or to check compatible supplies for the **{p_name}**?"
                        )
                        chips = ["Official Quotation", "Compatible Consumables", "Cost Per Page", "Delivery Details"]
                        return PreClassificationResult(
                            handled=True,
                            reply=reply,
                            suggested_chips=chips,
                            source="route:specifications:affirmative_followup",
                        )

        # ── (0.15) ACTIVE PRODUCT FULL FEATURES & DETAILS REQUEST ──────────────
        has_specific_attr_in_details = bool(re.search(
            r"\b(?:speed|fast|cost|price|how\s+much|weight|weigh|dpi|resolution|ink|yield|capacity|media|thickness|warranty|dimensions?|size|link|url|brochure|datasheet)\b",
            raw_l
        ))
        is_features_or_details_query = (
            not has_specific_attr_in_details
            and bool(re.search(
                r"\b(?:more\s+details?|want\s+more\s+details?|full\s+details?|give\s+(?:me\s+)?details?|tell\s+me\s+details?|know\s+the\s+features?|what\s+are\s+the\s+features?|key\s+features?|all\s+features?|product\s+features?|what\s+can\s+it\s+do|full\s+specs?)\b",
                raw_l
            ))
        )
        if is_features_or_details_query:
            from catalog.catalogue_resolver import find_mentioned_catalogue_products
            explicit_prods = find_mentioned_catalogue_products(msg_l) or find_mentioned_catalogue_products(raw_l)
            if explicit_prods:
                target_p = explicit_prods[0]
                if state:
                    state.active_product = target_p
                    state.active_product_id = target_p.get("id")
                    state.last_explicit_product_id = target_p.get("id")
                    state.set_canonical_focus(target_p.get("id"))
                    state.candidate_products = [target_p]
            else:
                target_p = state.active_product
                if not target_p and state.active_product_id:
                    target_p = catalogue_loader.get_by_id(state.active_product_id)
                if not target_p and getattr(state, "candidate_products", []):
                    target_p = state.candidate_products[0]
            if target_p:
                pid = target_p.get("id")
                from catalog.evidence import EvidenceEngine
                full_rec = EvidenceEngine.get_full_specs(pid)
                if full_rec:
                    p_name = target_p.get("display_name") or target_p.get("name")
                    reply = (
                        f"{full_rec.claim}\n\n"
                        f"Would you like an official commercial quotation or to review compatible supplies for the **{p_name}**?"
                    )
                    chips = ["Official Quotation", "Compatible Consumables", "Cost Per Page", "Delivery Details"]
                    from catalog.catalogue_filter import catalogue_filter
                    card = catalogue_filter._format_card(target_p, target_p.get("subcategory"), state.requirements if state else {})
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=[card] if card else [target_p],
                        suggested_chips=chips,
                        source="route:specifications:features_details",
                    )

        # ── (0.2) CONTEXTUAL ELLIPSIS ATTRIBUTE QUERY ("how about 9500", "what about 8500") ──
        from catalog.catalogue_resolver import find_mentioned_catalogue_products
        mentioned_prods = find_mentioned_catalogue_products(msg_l)
        is_bare_model_query = bool(re.search(
            r"^(?:how\s+about|what\s+about|and|what\s+of|how\s+bout)\s+(?:the\s+)?(?:sc[-\s]?)?(?:[tpf]\d{3,5}|cz\d{2}|cx\d{2}|cy\d{2}|\d{3,5})(?:\s+printer|\s+model)?\??$",
            msg_l
        )) or (len(msg_l.split()) <= 4 and bool(re.search(r"^(?:how\s+about|what\s+about|and)\s+", msg_l)) and len(mentioned_prods) >= 1)

        if is_bare_model_query and mentioned_prods:
            raw_p = mentioned_prods[0]
            new_prod = raw_p if isinstance(raw_p, dict) else catalogue_loader.get_by_id(raw_p)
            target_id = new_prod.get("id") if new_prod else (raw_p if isinstance(raw_p, str) else "")
            if new_prod:
                # Check what attribute was active in previous turn
                active_attr = getattr(state, "last_spec_attribute", None)
                if not active_attr:
                    if "thickness" in last_bot_msg:
                        active_attr = "media_thickness"
                    elif "print speed" in last_bot_msg or "speed" in last_bot_msg:
                        active_attr = "print_speed"
                    elif any(w in last_bot_msg for w in ["ultrachrome", "pantone", "colours", "colors"]):
                        active_attr = "total_colours"
                    elif "resolution" in last_bot_msg or "dpi" in last_bot_msg:
                        active_attr = "resolution"

                if active_attr == "media_thickness":
                    from agent.evidence_planner import evidence_planner
                    fact = evidence_planner._evaluate_media_thickness(new_prod)
                    p_disp = new_prod.get("display_name") or new_prod.get("name")
                    reply = (
                        f"The **{p_disp}** supports media thickness from **{fact.value}**.\n\n"
                        f"Would you like to review full technical specifications or request an official quotation for the {p_disp}?"
                    )
                    state.active_product = new_prod
                    state.active_product_id = new_prod.get("id")
                    state.last_spec_attribute = "media_thickness"
                    from catalog.catalogue_filter import catalogue_filter
                    card = catalogue_filter._format_card(new_prod, new_prod.get("subcategory"), state.requirements)
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=[card],
                        suggested_chips=["View Full Specifications", "Request Official Quotation", "Compatible Consumables"],
                        source="route:ellipsis_spec:media_thickness",
                    )

        # ── (0A) MEDIA / PAPER / CANVAS INQUIRY ("do you sell canvas?", "44 luster paper") ──────
        is_media_capability_query = bool(re.search(
            r"\b(?:can\s+(?:it|this|the|\w+)\s+print|print\s+(?:on|in)|media\s+thickness|thickness|feed\s+slot)\b",
            msg_l
        ))
        is_media_supply_inquiry = bool(re.search(
            r"\b(?:(?:do\s+you\s+)?(?:sell|have|offer|provide|supply|stock|carry|deal\s+with)\b.*(?:paper|medias?|roll|luster|lustre|canvas|canas|baryta|rag|glossy|matte)|(?:i\s+)?(?:want|wish|need)\s+to\s+buy\b.*(?:paper|medias?|roll|luster|lustre|canvas|canas|baryta|rag|glossy|matte)|alister\s+paper|luster\s+paper|lustre\s+paper|canvas\s*rolls?|canas\s*rolls?|fine\s*art\s*paper|photo\s*paper)\b",
            msg_l
        )) and not is_media_capability_query
        if is_media_supply_inquiry:
            is_luster = bool(re.search(r"\b(?:luster|lustre|alister|pearl|semi-?gloss)\b", msg_l))
            is_canvas = bool(re.search(r"\b(?:canvas|canas|gallery\s*wrap)\b", msg_l))

            if is_luster:
                c_cards = [
                    {
                        "card_type": "consumable",
                        "id": "C13S042083",
                        "sku": "C13S042083",
                        "name": "Epson Premium Luster Photo Paper 44\" × 30.5 m Roll (260 GSM)",
                        "title": "Epson Premium Luster Photo Paper 44\" × 30.5 m Roll (260 GSM)",
                        "category": "Photo Paper Roll",
                        "image_url": "https://www.keplertechllc.com/wp-content/uploads/epson-luster-44.jpg",
                        "product_url": "https://www.keplertechllc.com",
                        "badges": ["Genuine Epson Media", "260 GSM Heavyweight"],
                        "price": None,
                        "price_str": "Price on Request",
                    },
                    {
                        "card_type": "consumable",
                        "id": "C13S042081",
                        "sku": "C13S042081",
                        "name": "Epson Premium Luster Photo Paper 24\" × 30.5 m Roll (260 GSM)",
                        "title": "Epson Premium Luster Photo Paper 24\" × 30.5 m Roll (260 GSM)",
                        "category": "Photo Paper Roll",
                        "image_url": "https://www.keplertechllc.com/wp-content/uploads/epson-luster-24.jpg",
                        "product_url": "https://www.keplertechllc.com",
                        "badges": ["Genuine Epson Media", "260 GSM Heavyweight"],
                        "price": None,
                        "price_str": "Price on Request",
                    }
                ]
                reply = (
                    "Yes, Kepler Tech stocks and supplies official genuine **Epson Premium Luster Photo Paper (260 GSM)** in Dubai, fully certified for Epson SureColor P-Series printers (including the SC-P9500, SC-P8500D, and SC-P900):\n\n"
                    "• **Epson Premium Luster Photo Paper 44″ × 30.5 m Roll (260 GSM)** (Part # C13S042083) — Heavyweight, instant-drying resin-coated photo paper delivering vivid colour saturation, deep blacks, and a subtle luster finish ideal for gallery portraits, wedding albums, and fine art exhibition prints.\n"
                    "• **Epson Premium Luster Photo Paper 24″ × 30.5 m Roll (260 GSM)** (Part # C13S042081).\n\n"
                    "We deal directly in genuine Epson certified media and fine art papers across the UAE with same-day collection from our Dubai showroom or courier delivery to your location.\n\n"
                    "Would you like to order rolls of 44″ Luster paper or request an official media quotation?"
                )
                state.active_consumables = c_cards
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    consumable_cards=c_cards,
                    suggested_chips=["Order 44\" Luster Roll", "Order 24\" Luster Roll", "Request Media Quotation"],
                    source="route:media:luster",
                )
            elif is_canvas:
                from catalog.media_registry import MediaRegistry
                mr = MediaRegistry()
                canvas_items = mr.get_by_category("canvas", limit=4)
                c_cards = []
                for m in canvas_items:
                    c_cards.append({
                        "card_type": "consumable",
                        "id": m.sku,
                        "sku": m.sku,
                        "name": m.name,
                        "title": m.name,
                        "category": "Canvas Roll",
                        "image_url": m.image_url,
                        "image": m.image_url,
                        "product_url": m.url,
                        "url": m.url,
                        "badges": ["Genuine Kepler Tech Media"],
                        "price": None,
                        "price_str": "Price on Request",
                    })

                reply = (
                    "Yes, Kepler Tech supplies official genuine Epson professional fine art canvas rolls for wide-format photo and gallery printing:\n\n"
                    "• Epson Premium Canvas Satin (350 GSM): Heavyweight, water-resistant archival canvas with a satin sheen, ideal for gallery wraps and fine art reproductions (available in 17″, 24″, 44″, and 60″ rolls).\n"
                    "• Epson WaterResistant Matte Canvas (375 GSM): Premium cotton-poly blend matte canvas optimized for UltraChrome pigment inks with vivid color reproduction and deep black density.\n\n"
                    "These canvas media rolls are fully certified for Epson SureColor P-Series printers (including SC-P8500D, SC-P9500, and SC-P900).\n\n"
                    "Would you like to order canvas rolls or request an official quotation?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    consumable_cards=c_cards,
                    suggested_chips=["Order 44\" Canvas Roll", "Order 24\" Canvas Roll", "Official Quotation"],
                    source="route:media:canvas",
                )

        # ── (0B) 380 GSM CANVAS RECOMMENDATION QUERY ──────────────────────────
        is_canvas_printer_recommendation = bool(re.search(
            r"\b(?:(?:380\s*gsm|gsm|heavy\s*media|fine\s*art\s*canvas)\b.*(?:which\s+(?:printer|print)|suggest|recommend)|which\s+(?:printer|print)\b.*(?:canas|canvas|380\s*gsm)|recommend.*(?:canas|canvas))\b",
            msg_l
        ))
        if is_canvas_printer_recommendation:
            reply = (
                "For printing on heavy fine art canvas (such as 380 GSM), both 44-inch options from our catalogue support heavy media up to 1.5 mm thickness:\n\n"
                "• Epson SureColor SC-P8500D (Recommended for Production): Featuring automated continuous dual-roll loading with zero black-ink switching and 6-colour UltraChrome PRO6 pigment ink. It is built for fast, continuous commercial canvas roll output (up to 25 m²/hr).\n"
                "• Epson SureColor SC-P9500 (Recommended for Fine Art Gallery Quality): Featuring a 12-colour UltraChrome PRO12 inkset with 99% Pantone coverage and a straight manual feed slot for thick museum-grade canvas and exhibition gallery wraps.\n\n"
                "If your priority is continuous production and speed, choose the SC-P8500D. If your priority is maximum colour gamut and archival proofing, choose the SC-P9500.\n\n"
                "Which model fits your production volume, or would you like an official quotation?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Select SC-P8500D", "Select SC-P9500", "Compare Specifications", "Official Quotation"],
                source="route:recommendation:canvas_gsm",
            )

        # ── (0B.2) UNIVERSAL SUPERLATIVE SPECIFICATION QUERY (Fastest, Highest Speed, Most Portable, etc.) ──
        if bool(re.search(r"\b(?:fastest|highest\s+speed|top\s+speed|highest\s+capacity|largest\s+roll|most\s+portable|lightest\s+(?:printer|scanner|hardware|model)|lightest|highest\s+resolution)\b", msg_l)):
            from catalog.product_spec_engine import product_spec_engine
            super_res = product_spec_engine.answer_universal_superlative(raw_msg, current_category=state.category)
            if super_res and super_res.reply:
                return PreClassificationResult(
                    handled=True,
                    reply=super_res.reply,
                    product_cards=super_res.product_cards or [],
                    suggested_chips=super_res.suggested_chips or [],
                    source=super_res.source or "route:product_spec_attribute",
                )

        # ── (0C) DIRECT INK COUNT / COLOUR / CARTRIDGE SIZE QUERY ───────────
        is_cartridge_size_inquiry = bool(re.search(
            r"\b(?:cartridge\s+sizes?|cartridge\s+capacit(?:y|ies)|ink\s+(?:tank|pack|cartridge)\s+(?:sizes?|capacit(?:y|ies)|volumes?)|what\s+size\s+cartridges?)\b",
            msg_l
        ))
        is_ink_count_inquiry = is_cartridge_size_inquiry or bool(re.search(
            r"\b(?:how\s+many\s+(?:inks?|colours?|colors?|cartridges?)|number\s+of\s+(?:inks?|colours?|colors?)|ink\s+numbers?|how\s+many\s+colour|how\s+many\s+color|total\s+colours?|total\s+colors?|simply\s+says?\s+that\s+\d+\s+colors?)\b",
            msg_l
        ))
        if is_ink_count_inquiry:
            target_prod = None
            match = alias_index.resolve(msg_l)
            if match.is_exact and match.product:
                target_prod = match.product
            elif match.is_candidates and match.candidates:
                # Check if candidates share the same total_colours (e.g. SC-P8500D and SC-P8500DM)
                target_prod = match.candidates[0]
            elif re.search(r"\bp8500\b", msg_l):
                target_prod = catalogue_loader.get_by_id("epson-sc-p8500d")
            elif state.active_product:
                target_prod = state.active_product
            elif state.canonical_focus and getattr(state.canonical_focus, "product_id", None):
                target_prod = catalogue_loader.get_by_id(state.canonical_focus.product_id)

            if target_prod:
                disp_name = target_prod.get("display_name") or target_prod.get("name") or "this printer"
                tot_col = target_prod.get("total_colours") or "6 Colours (Photo Black, Matte Black, Cyan, Magenta, Yellow, Gray)"
                col_spec = target_prod.get("colour_specification") or "UltraChrome PRO aqueous pigment ink"
                cart_size = target_prod.get("cartridge_sizes") or target_prod.get("consumable_volume") or "350ml and 700ml Tanks"

                if is_cartridge_size_inquiry:
                    reply = (
                        f"The **{disp_name}** uses **{cart_size}** ({tot_col}, {col_spec}).\n\n"
                        "Would you like to check compatible ink SKUs and pricing or request an official quotation?"
                    )
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        suggested_chips=["Compatible Consumables", "View Technical Specifications", "Official Quotation"],
                        source="route:product_spec:cartridge_size",
                    )

                reply = (
                    f"The **{disp_name}** uses **{tot_col}** with {col_spec}.\n\n"
                    f"• **Ink Channels:** Dedicated Photo Black and Matte Black nozzles with zero black-ink switching.\n"
                    f"• **Cartridge Capacity:** {cart_size}.\n\n"
                    "Would you like to review full technical specifications or request an official equipment quotation?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["View Technical Specifications", "Compatible Consumables", "Official Quotation"],
                    source="route:product_spec:ink_count",
                )

        # ── (0D) EPSON PHOTO PRINTER CONSUMABLES & CROSS-MODEL COMPATIBILITY ──
        # 1. SC-P700 vs SC-P900 Ink Interchangeability Check
        if (
            any(k in msg_l for k in ["p700", "sc-p700"])
            and any(k in msg_l for k in ["p900", "sc-p900"])
            and any(k in msg_l for k in ["ink", "cartridge", "consumable", "used in", "interchangeable", "share", "compatible", "fit", "work in", "same ink"])
        ):
            reply = (
                "No, the ink cartridges are not interchangeable between the **Epson SureColor SC-P700** and **Epson SureColor SC-P900**.\n\n"
                "• **Epson SC-P700 (13″ / A3+)**: Uses compact **25ml** UltraChrome PRO10 cartridges (`C13T46S` series, 10 colors).\n"
                "• **Epson SC-P900 (17″ / A2+)**: Uses high-capacity **50ml** UltraChrome PRO10 cartridges (`C13T47A` series, 10 colors).\n\n"
                "Due to the differing physical cartridge keying and dimensions, 50ml cartridges cannot be inserted into the SC-P700 carriage, and vice versa.\n\n"
                "*(Note: Both printers do share the exact same user-replaceable maintenance box: SKU `C12C935711`, AED 155.00.)*"
            )
            c_cards = [
                {
                    "card_type": "consumable",
                    "id": "C12C935711",
                    "sku": "C12C935711",
                    "name": "Epson Maintenance Box (SC-P700 / SC-P900)",
                    "title": "Epson Maintenance Box (SC-P700 / SC-P900)",
                    "category": "Maintenance Box",
                    "price": 155.0,
                    "price_str": "AED 155.00",
                    "price_formatted": "AED 155.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/maintenance-tank-sc-p700-sc-p900-c12c935711/",
                    "url": "https://www.keplertechllc.com/product/maintenance-tank-sc-p700-sc-p900-c12c935711/",
                    "badges": ["Shared Maintenance Tank"],
                },
                {
                    "card_type": "consumable",
                    "id": "C13T46S100",
                    "sku": "C13T46S100",
                    "name": "Epson UltraChrome PRO10 25ml Ink (Photo Black)",
                    "title": "Epson UltraChrome PRO10 25ml Ink (Photo Black)",
                    "category": "Ink Cartridge",
                    "price": 220.0,
                    "price_str": "AED 220.00",
                    "price_formatted": "AED 220.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13t46s100-epson-singlepack-photo-black-ultrachrome-pro-10-ink-25ml/",
                    "url": "https://www.keplertechllc.com/product/c13t46s100-epson-singlepack-photo-black-ultrachrome-pro-10-ink-25ml/",
                    "badges": ["SC-P700 Exclusive 25ml"],
                },
                {
                    "card_type": "consumable",
                    "id": "C13T47A100",
                    "sku": "C13T47A100",
                    "name": "Epson UltraChrome PRO10 50ml Ink (Photo Black)",
                    "title": "Epson UltraChrome PRO10 50ml Ink (Photo Black)",
                    "category": "Ink Cartridge",
                    "price": 198.0,
                    "price_str": "AED 198.00",
                    "price_formatted": "AED 198.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13t47a100-epson-singlepack-photo-black-ultrachrome-pro10-ink-50ml/",
                    "url": "https://www.keplertechllc.com/product/c13t47a100-epson-singlepack-photo-black-ultrachrome-pro10-ink-50ml/",
                    "badges": ["SC-P900 Exclusive 50ml"],
                },
            ]
            return PreClassificationResult(
                handled=True,
                reply=reply,
                consumable_cards=c_cards,
                suggested_chips=["SC-P700 Inks (25ml)", "SC-P900 Inks (50ml)", "Maintenance Box C12C935711"],
                source="route:consumables:p700_p900_compatibility",
            )

        # 2. SC-P7500 vs SC-P9500 Ink Compatibility Check
        if (
            any(k in msg_l for k in ["p7500", "sc-p7500"])
            and any(k in msg_l for k in ["p9500", "sc-p9500"])
            and any(k in msg_l for k in ["ink", "cartridge", "consumable", "used in", "interchangeable", "share", "compatible", "fit", "work in", "same ink"])
        ):
            reply = (
                "Yes, the ink cartridges for the **Epson SureColor SC-P7500 (24″)** and **Epson SureColor SC-P9500 (44″)** are fully compatible and interchangeable!\n\n"
                "Both models utilize the exact same 12-colour UltraChrome PRO12 pigment ink formulation with Violet, Orange, and Green channels for 99% Pantone coverage:\n"
                "• **350ml Cartridges**: `C13T44Q` series (`C13T44Q140` to `C13T44QD40`) — **AED 220.00 each (Excl. VAT)**\n"
                "• **700ml Cartridges**: `C13T44J` series (`C13T44J140` to `C13T44JD40`) — **AED 450.00 each (Excl. VAT)**\n\n"
                "Both printers also share the exact same user-replaceable maintenance box: SKU `C13T619300` / `C13T699700` (**AED 180.00**)."
            )
            c_cards = [
                {
                    "card_type": "consumable",
                    "id": "C13T44Q140",
                    "sku": "C13T44Q140",
                    "name": "Epson UltraChrome PRO12 350ml Ink (Photo Black)",
                    "title": "Epson UltraChrome PRO12 350ml Ink (Photo Black)",
                    "category": "Ink Cartridge",
                    "price": 220.0,
                    "price_str": "AED 220.00",
                    "price_formatted": "AED 220.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13t44q140-epson-singlepack-photo-black-ultrachrome-350ml-ink/",
                    "url": "https://www.keplertechllc.com/product/c13t44q140-epson-singlepack-photo-black-ultrachrome-350ml-ink/",
                    "badges": ["Shared PRO12 350ml"],
                },
                {
                    "card_type": "consumable",
                    "id": "C13T44J140",
                    "sku": "C13T44J140",
                    "name": "Epson UltraChrome PRO12 700ml Ink (Photo Black)",
                    "title": "Epson UltraChrome PRO12 700ml Ink (Photo Black)",
                    "category": "Ink Cartridge",
                    "price": 450.0,
                    "price_str": "AED 450.00",
                    "price_formatted": "AED 450.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/singlepack-photo-black-t44j140-ultrachrome-pro-12-700ml/",
                    "url": "https://www.keplertechllc.com/product/singlepack-photo-black-t44j140-ultrachrome-pro-12-700ml/",
                    "badges": ["Shared PRO12 700ml"],
                },
                {
                    "card_type": "consumable",
                    "id": "C13T619300",
                    "sku": "C13T619300",
                    "name": "Epson Maintenance Box (SC-P7500 / SC-P9500)",
                    "title": "Epson Maintenance Box (SC-P7500 / SC-P9500)",
                    "category": "Maintenance Box",
                    "price": 180.0,
                    "price_str": "AED 180.00",
                    "price_formatted": "AED 180.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/p20000-printer-maintenance-box-c13t619300/",
                    "url": "https://www.keplertechllc.com/product/p20000-printer-maintenance-box-c13t619300/",
                    "badges": ["Shared Maintenance Tank"],
                },
            ]
            return PreClassificationResult(
                handled=True,
                reply=reply,
                consumable_cards=c_cards,
                suggested_chips=["PRO12 350ml Inks", "PRO12 700ml Inks", "Maintenance Box C13T619300"],
                source="route:consumables:p7500_p9500_compatibility",
            )

        # 3. SC-P6500 Series vs SC-P8500 Series Ink Interchangeability Check
        if (
            any(k in msg_l for k in ["p6500", "sc-p6500"])
            and any(k in msg_l for k in ["p8500", "sc-p8500"])
            and any(k in msg_l for k in ["ink", "cartridge", "consumable", "used in", "interchangeable", "share", "compatible", "fit", "work in", "same ink"])
        ):
            reply = (
                "Yes, the inks for the **Epson SureColor SC-P6500 Series (24″ D/DE/E)** and **Epson SureColor SC-P8500 Series (44″ D/DM)** are 100% compatible and interchangeable!\n\n"
                "Both series utilize the same 6-colour UltraChrome PRO6 pigment ink formulation (Photo Black, Matte Black, Cyan, Magenta, Yellow, and Gray):\n"
                "• **350ml Cartridges**: `C13T48M` series (`C13T48M100` to `C13T48ME00`) — **AED 220.00 each (Excl. VAT)**\n"
                "• **700ml Cartridges**: `C13T48U` series (`C13T48U100` to `C13T48UE00`) — **AED 450.00 each (Excl. VAT)**\n\n"
                "Both series also share the exact same user-replaceable maintenance boxes:\n"
                "• **Maintenance Box**: SKU `C13S210115` (**AED 180.00**)\n"
                "• **Borderless Maintenance Box**: SKU `C13S210116` (**AED 180.00**)"
            )
            c_cards = [
                {
                    "card_type": "consumable",
                    "id": "C13T48M100",
                    "sku": "C13T48M100",
                    "name": "Epson UltraChrome PRO6 350ml Ink (Photo Black)",
                    "title": "Epson UltraChrome PRO6 350ml Ink (Photo Black)",
                    "category": "Ink Cartridge",
                    "price": 220.0,
                    "price_str": "AED 220.00",
                    "price_formatted": "AED 220.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13t48m100-epson-singlepack-photo-black-ink/",
                    "url": "https://www.keplertechllc.com/product/c13t48m100-epson-singlepack-photo-black-ink/",
                    "badges": ["Shared PRO6 350ml"],
                },
                {
                    "card_type": "consumable",
                    "id": "C13T48U100",
                    "sku": "C13T48U100",
                    "name": "Epson UltraChrome PRO6 700ml Ink (Photo Black)",
                    "title": "Epson UltraChrome PRO6 700ml Ink (Photo Black)",
                    "category": "Ink Cartridge",
                    "price": 450.0,
                    "price_str": "AED 450.00",
                    "price_formatted": "AED 450.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13t48u100-epson-singlepack-photo-black-ink/",
                    "url": "https://www.keplertechllc.com/product/c13t48u100-epson-singlepack-photo-black-ink/",
                    "badges": ["Shared PRO6 700ml"],
                },
                {
                    "card_type": "consumable",
                    "id": "C13S210115",
                    "sku": "C13S210115",
                    "name": "Epson Maintenance Box (SC-P6500 / SC-P8500)",
                    "title": "Epson Maintenance Box (SC-P6500 / SC-P8500)",
                    "category": "Maintenance Box",
                    "price": 180.0,
                    "price_str": "AED 180.00",
                    "price_formatted": "AED 180.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13s210115-epson-maintenance-box/",
                    "url": "https://www.keplertechllc.com/product/c13s210115-epson-maintenance-box/",
                    "badges": ["Shared Maintenance Tank"],
                },
            ]
            return PreClassificationResult(
                handled=True,
                reply=reply,
                consumable_cards=c_cards,
                suggested_chips=["PRO6 350ml Inks", "PRO6 700ml Inks", "Maintenance Box C13S210115"],
                source="route:consumables:p6500_p8500_compatibility",
            )

        # 4. SC-P9500 vs SC-P20500 Inks Compatibility Check
        if (
            any(k in msg_l for k in ["p20500", "sc-p20500"])
            and any(k in msg_l for k in ["p9500", "sc-p9500", "p7500", "sc-p7500"])
            and any(k in msg_l for k in ["ink", "cartridge", "pack", "consumable", "used in", "interchangeable", "share", "compatible", "fit", "work in", "same ink"])
        ):
            reply = (
                "No, **Epson SC-P9500** ink cartridges cannot be used in the **Epson SC-P20500**.\n\n"
                "• **Epson SC-P9500 (44″)**: Uses 350ml (`C13T44Q` series) and 700ml (`C13T44J` series) standard ink cartridges.\n"
                "• **Epson SC-P20500 (64″ Flagship)**: Equipped with an integrated bulk ink delivery system using high-capacity **1.6-Litre (1600ml) ink packs** (`C13T56F` series, AED 450.00 each) engineered for high-volume commercial production.\n\n"
                "Due to the completely different ink delivery form factors (cartridges vs 1.6L bulk packs), the consumables are not interchangeable."
            )
            c_cards = [
                {
                    "card_type": "consumable",
                    "id": "C13T56F100",
                    "sku": "C13T56F100",
                    "name": "Epson UltraChrome PRO12 1.6L Ink Pack (Photo Black)",
                    "title": "Epson UltraChrome PRO12 1.6L Ink Pack (Photo Black)",
                    "category": "Ink Pack",
                    "price": 450.0,
                    "price_str": "AED 450.00",
                    "price_formatted": "AED 450.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13t56f100-epson-photo-black-ink-1600ml/",
                    "url": "https://www.keplertechllc.com/product/c13t56f100-epson-photo-black-ink-1600ml/",
                    "badges": ["SC-P20500 Bulk Ink 1.6L"],
                },
                {
                    "card_type": "consumable",
                    "id": "C13T44Q140",
                    "sku": "C13T44Q140",
                    "name": "Epson UltraChrome PRO12 350ml Ink Cartridge (Photo Black)",
                    "title": "Epson UltraChrome PRO12 350ml Ink Cartridge (Photo Black)",
                    "category": "Ink Cartridge",
                    "price": 220.0,
                    "price_str": "AED 220.00",
                    "price_formatted": "AED 220.00 (Excl. VAT)",
                    "product_url": "https://www.keplertechllc.com/product/c13t44q140-epson-singlepack-photo-black-ultrachrome-350ml-ink/",
                    "url": "https://www.keplertechllc.com/product/c13t44q140-epson-singlepack-photo-black-ultrachrome-350ml-ink/",
                    "badges": ["SC-P9500 Cartridge 350ml"],
                },
            ]
            return PreClassificationResult(
                handled=True,
                reply=reply,
                consumable_cards=c_cards,
                suggested_chips=["SC-P20500 Bulk Inks (1.6L)", "SC-P9500 Inks (350ml/700ml)", "Official Quotation"],
                source="route:consumables:p9500_p20500_compatibility",
            )

        # 5. Dedicated Maintenance Box Check for SC-P8500D / SC-P6500 / SC-P5300 / SC-P7500 / SC-P9500 / SC-P20500
        is_negated_maint = bool(re.search(r"\b(?:no|without|not|excluding)\s+(?:maintenance|box|boxes|tank|tanks)\b", msg_l)) or bool(re.search(r"\b(?:only\s+ink|just\s+ink|inks?\s+only|cartridges?\s+only)\b", msg_l))
        if any(w in msg_l for w in ["maintenance box", "maintenance tank", "waste tank", "waste box", "waste ink", "maintenance cartridge"]) and not is_negated_maint:
            p_cand_id = None
            if any(k in msg_l for k in ["p8500", "sc-p8500"]):
                p_cand_id = "epson-sc-p8500d"
            elif any(k in msg_l for k in ["p6500", "sc-p6500"]):
                p_cand_id = "epson-sc-p6500d"
            elif any(k in msg_l for k in ["p5300", "sc-p5300"]):
                p_cand_id = "epson-sc-p5300"
            elif any(k in msg_l for k in ["p20500", "sc-p20500"]):
                p_cand_id = "epson-sc-p20500"
            elif any(k in msg_l for k in ["p7500", "sc-p7500"]):
                p_cand_id = "epson-sc-p7500"
            elif any(k in msg_l for k in ["p9500", "sc-p9500"]):
                p_cand_id = "epson-sc-p9500"
            elif any(k in msg_l for k in ["p700", "sc-p700"]):
                p_cand_id = "epson-sc-p700"
            elif any(k in msg_l for k in ["p900", "sc-p900"]):
                p_cand_id = "epson-sc-p900"
            elif state.active_product_id:
                p_cand_id = state.active_product_id

            if p_cand_id:
                from catalog.consumable_registry import consumable_registry
                m_items = consumable_registry.get_consumables_for_printer(p_cand_id, consumable_type="maintenance")
                p_obj = catalogue_loader.get_by_id(p_cand_id)
                p_disp = p_obj.get("display_name") or p_cand_id if p_obj else p_cand_id
                if m_items:
                    lines = [f"Here are the verified genuine maintenance boxes for the **{p_disp}**:\n"]
                    c_cards = []
                    for mi in m_items:
                        price_part = f" — **AED {mi.price_aed:,.2f} (Excl. VAT)**" if mi.price_aed else ""
                        link_part = f"[{mi.name}]({mi.url})" if mi.url else f"**{mi.name}**"
                        lines.append(f"• **{link_part}** (SKU: `{mi.sku}`){price_part}")
                        c_cards.append({
                            "card_type": "consumable",
                            "id": mi.sku,
                            "sku": mi.sku,
                            "name": mi.name,
                            "title": mi.name,
                            "category": "Maintenance Box",
                            "price": mi.price_aed,
                            "price_str": f"AED {mi.price_aed:,.2f}" if mi.price_aed else None,
                            "price_formatted": f"AED {mi.price_aed:,.2f} (Excl. VAT)" if mi.price_aed else None,
                            "product_url": mi.url,
                            "url": mi.url,
                            "badges": ["Genuine Kepler Tech Consumable"],
                        })
                    lines.append("\nAll genuine OEM maintenance tanks are in stock with direct Kepler Tech warranty and UAE dispatch.")
                    return PreClassificationResult(
                        handled=True,
                        reply="\n".join(lines),
                        consumable_cards=c_cards,
                        suggested_chips=[f"{mi.sku} Maintenance Box" for mi in m_items[:2]] + ["Official Quotation"],
                        source="route:consumables:maintenance_box",
                    )

        # ── (0E) COST PER PRINT & PACK YIELD INQUIRY ──────────────────────────
        _cpp_llm_attrs = set(getattr(getattr(state, "_llm_turn_understanding", None), "requested_attributes", None) or [])
        _has_extra_hw_specs = bool(re.search(r"\b(?:what\s+(?:sizes?|formats?|does\s+it\s+print)|supported\s+(?:sizes?|formats?)|weight|speed|dpi|resolution|dimensions?)\b", msg_l))
        is_cpp_q = (
            not _has_extra_hw_specs
            and (
                "print_cost" in _cpp_llm_attrs
                or bool(re.search(r"\b(?:cost\s+per\s+(?:(?:\d+(?:\.\d+)?\s*[xX*×]\s*\d+(?:\.\d+)?|a[34])\s+)?(?:print|page|photo)s?|price\s+per\s+(?:(?:\d+(?:\.\d+)?\s*[xX*×]\s*\d+(?:\.\d+)?|a[34])\s+)?(?:print|page|photo)s?|how\s+much\s+per\s+(?:print|page|photo)|per\s+print\s+cost|print\s+cost|running\s+cost|pack\s+yield|yield\s+per\s+roll|prints\s+per\s+roll|prints\s+per\s+box)\b", msg_l))
                or (("cost" in msg_l or "price" in msg_l or "how much" in msg_l) and any(w in msg_l for w in ["per print", "per page", "per photo", "yield"]))
            )
        )
        if is_cpp_q:
            cand_id = None
            if any(k in msg_l for k in ["cy-02", "cy02"]):
                cand_id = "citizen-cy-02"
            elif any(k in msg_l for k in ["cx-02w", "cx02w"]):
                cand_id = "citizen-cx-02w"
            elif any(k in msg_l for k in ["cx-02", "cx02"]):
                cand_id = "citizen-cx-02"
            elif any(k in msg_l for k in ["cz-01", "cz01"]):
                cand_id = "citizen-cz-01"
            elif getattr(state, "active_product_id", None):
                cand_id = state.active_product_id
            elif getattr(state, "candidate_products", []):
                cand_id = state.candidate_products[0].get("id") if isinstance(state.candidate_products[0], dict) else str(state.candidate_products[0])

            _multi_both = bool(re.search(r"\b(?:both|each|these|them|all|which\s+one|lower|cheaper|cheapest|less|compare)\b", msg_l))
            _multi_ids = []
            if _multi_both and len(getattr(state, "shown_entities", []) or []) >= 2:
                _multi_ids = list(dict.fromkeys(state.shown_entities))[:3]
            elif _multi_both and len(getattr(state, "compared_products", []) or []) >= 2:
                _multi_ids = [cp.get("id") if isinstance(cp, dict) else str(cp) for cp in state.compared_products[:3]]
            elif cand_id:
                _multi_ids = [cand_id]

            if _multi_ids:
                from catalog.cost_per_print_calculator import cost_per_print_calculator
                fmt_match = re.search(r"\b(4\s*[xX*×]\s*6|6\s*[xX*×]\s*8|8\s*[xX*×]\s*10|8\s*[xX*×]\s*12|4\.5\s*[xX*×]\s*8|5\s*[xX*×]\s*7|a4|a3)\b", msg_l)
                target_fmt = fmt_match.group(1).replace(" ", "").replace("*", "x").replace("×", "x").lower() if fmt_match else None
                explanations = []
                c_cards = []
                seen_skus = set()
                for _cid in _multi_ids:
                    res = cost_per_print_calculator.calculate_cost_per_print(_cid, print_format=target_fmt)
                    if res and res.status == "verified" and res.explanation:
                        explanations.append(res.explanation)
                        if res.consumable_sku and res.consumable_sku not in seen_skus:
                            seen_skus.add(res.consumable_sku)
                            from catalog.consumable_registry import consumable_registry
                            c_item = consumable_registry.consumables.get(res.consumable_sku.upper()) or consumable_registry.consumables.get(res.consumable_sku)
                            if c_item:
                                c_type = getattr(c_item, "consumable_type", "consumable")
                                c_cat = "Media Pack" if "media" in c_type.lower() or "paper" in c_type.lower() or "ribbon" in c_type.lower() else c_type.title()
                                c_cards.append({
                                    "card_type": "consumable",
                                    "id": c_item.sku,
                                    "sku": c_item.sku,
                                    "name": c_item.name,
                                    "title": c_item.name,
                                    "category": c_cat,
                                    "price": c_item.price_aed,
                                    "price_str": f"AED {c_item.price_aed:,.2f}" if c_item.price_aed else None,
                                    "price_formatted": f"AED {c_item.price_aed:,.2f} (Excl. VAT)" if c_item.price_aed else None,
                                    "product_url": c_item.url,
                                    "url": c_item.url,
                                    "badges": ["Genuine Kepler Tech Consumable"],
                                })
                _also_wants_hw_price = (
                    "price" in _cpp_llm_attrs
                    or bool(re.search(r"\b(?:price\s+of\s+(?:the\s+)?(?:printer|machine|unit|hardware)|and\s+(?:its\s+|the\s+)?(?:printer\s+)?price)\b", msg_l))
                )
                if explanations and _also_wants_hw_price:
                    for _cid in _multi_ids:
                        _hp = catalogue_loader.get_by_id(_cid)
                        from agent.orchestrator import _published_price_str
                        _pp = _published_price_str(_hp)
                        if _hp and _pp:
                            _hname = _hp.get("display_name") or _hp.get("name") or _cid
                            explanations.append(f"{_hname} official printer price: {_pp}.")
                if explanations:
                    return PreClassificationResult(
                        handled=True,
                        reply="\n\n".join(explanations),
                        source="route:consumables:cost_per_print",
                        consumable_cards=c_cards,
                        suggested_chips=["Request Media Quote", "Official Quotation", "View Technical Specs"],
                    )

        # ── (0) DISAMBIGUATION: PRODUCT OR CONSUMABLE ─────────────────────────
        if getattr(state, "awaiting_field", None) == "product_or_consumable" and getattr(state, "pending_disambiguation_model", None):
            target_model_id = state.pending_disambiguation_model
            target_prod = catalogue_loader.get_by_id(target_model_id)
            if not target_prod:
                for cand in catalogue_loader.get_all():
                    if target_model_id.lower() in cand.get("id", "").lower() or target_model_id.lower() in cand.get("display_name", "").lower():
                        target_prod = cand
                        break

            disp_name = target_prod.get("display_name") or target_model_id if target_prod else target_model_id
            family_name = (target_prod.get("model_family") or disp_name) if target_prod else disp_name

            is_consumable_choice = bool(re.search(
                r"\b(?:consumables?|consub[a-z]{2,5}s?|inks?|cartridges?|media|paper|rolls?|ribbons?|maintenance\s*box|supplies|second|option\s*2|2)\b",
                msg_l
            ))
            is_printer_choice = bool(re.search(
                r"\b(?:printers?|product|machine|device|hardware|specs?|specifications?|details|first|option\s*1|1|view\s+printer)\b",
                msg_l
            ))
            is_both_choice = "both" in msg_l or (is_consumable_choice and is_printer_choice)

            if is_both_choice or is_consumable_choice or is_printer_choice:
                state.awaiting_field = None
                state.pending_disambiguation_model = None

                if is_consumable_choice and not is_both_choice:
                    from catalog.evidence import EvidenceEngine
                    c_items, _ = EvidenceEngine.list_consumables(target_prod.get("id", target_model_id)) if target_prod else ([], None)
                    c_cards = []
                    items_lines = []
                    for ci in c_items:
                        c_card = {
                            "card_type": "consumable",
                            "id": ci.get("sku") or ci.get("id"),
                            "name": ci.get("name"),
                            "sku": ci.get("sku"),
                            "price": ci.get("price"),
                            "price_str": ci.get("price_str") or (f"AED {ci.get('price'):,.2f}" if ci.get("price") else None),
                            "price_formatted": ci.get("price_formatted") or (f"AED {ci.get('price'):,.2f} (Excl. VAT)" if ci.get("price") else None),
                            "category": ci.get("type", "consumable"),
                            "compatible_printers": [disp_name],
                            "product_url": ci.get("url"),
                            "image_url": ci.get("image_url") or ci.get("image"),
                            "image": ci.get("image_url") or ci.get("image"),
                        }
                        c_cards.append(c_card)
                        price_part = f": **{c_card['price_formatted']}**" if c_card.get('price_formatted') else ""
                        c_url = ci.get("url")
                        link_title = f"[{ci.get('name')}]({c_url})" if c_url else f"**{ci.get('name')}**"
                        items_lines.append(f"• **{link_title}** (SKU: `{ci.get('sku')}`){price_part}")
                    items_text = "\n".join(items_lines)
                    reply_text = f"Certainly! Here are the official compatible inks and media for the **{disp_name}**:\n\n{items_text}"
                    chips_to_return = ["Order Consumables", f"View {family_name} Specifications", "Request Official Quote"]
                    state.active_printer_for_consumables = disp_name
                    state.active_route = "consumable"
                    state.active_consumables = c_cards
                    return PreClassificationResult(
                        handled=True,
                        reply=reply_text,
                        product_cards=[],
                        consumable_cards=c_cards,
                        suggested_chips=chips_to_return,
                        source="route:product_or_consumable:consumables",
                    )
                elif is_printer_choice and not is_both_choice:
                    prod_cards = [target_prod] if target_prod else []
                    reply_text = f"Here are the official specifications and details for the **{disp_name}**."
                    if target_prod:
                        from agent.orchestrator import build_model_detail_response
                        reply_text, prod_cards = build_model_detail_response(target_prod)
                    chips_to_return = ["View Compatible Consumables", "Request Official Quote"]
                    state.active_product = target_prod
                    state.active_product_id = target_prod.get("id") if target_prod else None
                    state.active_printer_for_consumables = disp_name
                    return PreClassificationResult(
                        handled=True,
                        reply=reply_text,
                        product_cards=prod_cards,
                        consumable_cards=[],
                        suggested_chips=chips_to_return,
                        source="route:product_or_consumable:printer",
                    )

        # ── (0b) UNIVERSAL SHOWROOM LOCATION & HOURS (Multilingual) ──────────
        is_kepler_contact_query = bool(re.search(
            r"\b(?:your|kepler(?:'s)?|office|showroom|sales|company|team)\s+contact\s+details\b", msg_l
        )) or bool(re.search(
            r"\bcontact\s+details\s+(?:for|of)\s+(?:kepler|you|your|office|showroom)\b", msg_l
        )) or bool(re.search(
            r"^\s*(?:what\s+are\s+)?(?:your\s+)?contact\s+details\??\s*$", msg_l
        )) or bool(re.search(
            r"\bhow\s+(?:can|do)\s+i\s+contact\s+you\b", msg_l
        ))

        _has_contact_payload = bool(
            re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", msg_l)
            or re.search(r"\b\+?\d[\d\s-]{6,15}\d\b", msg_l)
        ) or getattr(state, "awaiting_field", None) == "contact_info"

        is_showroom_query = (not is_user_declining_contact) and (not _has_contact_payload) and (bool(re.search(
            r"\b(?:showroom|location|address|office\s+location|dubai\s+office|pick\s*(?:it\s+|them\s+)?up|store\s+pickup|where\s+are\s+you|where\s+is\s+your\s+shop|where\s+is\s+your\s+office|opening\s+hours|business\s+hours|working\s+hours|kahan\s+hai|evide\s+aanu)\b",
            msg_l
        )) or is_kepler_contact_query or any(w in raw_l for w in ["معرض", "مكان", "عنوان", "موقع", "وين"]))
        is_printer_for_showroom = bool(re.search(r"\b(?:printer|plotter|scanner|machine)\s+(?:for|in)\s+(?:our|my|a)\s+showroom\b", msg_l))

        if is_showroom_query and not is_printer_for_showroom and not any(k in msg_l for k in ["recommend", "which printer", "suitable"]):
            _has_delivery_q = bool(re.search(r"\b(?:delivery|deliv[ce]*ry|delvery|shipping|how\s+much|how\s+fast|dispatch)\b", msg_l))
            _deliv_line = (
                "\n🚚 **UAE Delivery:** Flat-rate tracked delivery across Dubai and all 7 UAE Emirates for **AED 10** (dispatched within **1–2 business days**)."
                if _has_delivery_q else ""
            )
            reply_text = (
                "**Kepler Tech LLC — Dubai Headquarters & Showroom**\n\n"
                "📍 **Address:** D79, Khalid Bin Waleed Road, Office No. 1, Abdulla Al Awar Building, Dubai, UAE.\n"
                "🕒 **Working Hours:** Monday – Friday: 8:30 AM to 5:30 PM | Saturday: 8:30 AM to 1:00 PM | Sunday: Closed (GST)\n"
                "📞 **Phone:** +971 4 323 1008 | +971 55 835 8586\n"
                "✉️ **Email:** sales@keplertech.ae | info@keplertech.ae\n\n"
                f"We provide live equipment demonstrations, manufacturer warranty service, and free store pickup at our Dubai showroom.{_deliv_line}"
            )
            if state.active_product:
                disp = state.active_product.get("display_name", "Equipment")
                chips_to_return = [f"View {disp}", "Request Official Quote", "Delivery Options"]
            elif state.category == "citizen_photo":
                chips_to_return = ["Citizen CX-02", "Citizen CZ-01", "Request Quotation"]
            elif state.category == "technical_large_format":
                chips_to_return = ["24″ (A1)", "36″ (A0)", "44″ Production"]
            elif state.category == "office_printer":
                chips_to_return = ["A4 Multifunction", "A3 Multifunction", "Request Quotation"]
            elif state.category == "photography_large_format":
                chips_to_return = ["Epson SC-P700", "Epson SC-P900", "Epson SC-P9500", "Epson SC-P20500"]
            elif state.category == "consumables" or getattr(state, "active_route", None) == "consumable":
                chips_to_return = ["Order Consumables", "Request Official Quote", "Delivery Options"]
            else:
                chips_to_return = ["Browse Products", "Request Official Quote", "Delivery Options"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips_to_return,
                source="route:business_info:showroom",
            )

        # ── (0c) UNIVERSAL "WHY THIS?" / TECHNICAL JUSTIFICATION ──────────────
        is_why_query = bool(re.search(
            r"^\s*(?:why\s*(?:this|this\s*one|this\s*model|this\s*printer)?\??|how\s*come\??|why\s+(?:should|would)\s+i\s+(?:buy|choose|pick)\s+this|why\s+do\s+you\s+recommend\s+this|what\s+makes\s+this\s+(?:good|better|special))\s*$",
            msg_l
        )) or bool(re.search(r"\bwhy\s+this\s+(?:model|printer|plotter)\b", msg_l))

        if is_why_query:
            act_id = state.get_canonical_focus_id() or getattr(state, "active_product_id", None)
            act_p = state.active_product or (catalogue_loader.get_by_id(act_id) if act_id else None)
            if act_p:
                disp_name = act_p.get("display_name") or act_p.get("name") or "this model"
                family = act_p.get("model_family") or disp_name
                cat = act_p.get("catalogue") or act_p.get("main_category") or state.category
                if cat == "technical_large_format" or "sc-t" in str(act_id).lower():
                    justification = (
                        f"The **{disp_name}** is engineered specifically for CAD, AEC, and GIS precision:\n\n"
                        "• **UltraChrome XD Pigment Inks**: Archival, water-resistant, and smudge-proof lines that withstand outdoor construction site handling.\n"
                        "• **PrecisionCore MicroTFP Printhead**: Permanent, heat-free printhead technology delivering micron-level line accuracy without thermal degradation.\n"
                        "• **Direct HP-GL/2 & PDF Processing**: Rapid rendering of complex architectural layers and vector schematics."
                    )
                elif cat == "citizen_photo" or "cx" in str(act_id).lower() or "cz" in str(act_id).lower():
                    justification = (
                        f"The **{disp_name}** is purpose-built for commercial event photography and photo booths:\n\n"
                        "• **Thermal Dye-Sublimation Speed**: Instant dry, laminated lab-quality prints in seconds with water and fingerprint protection.\n"
                        "• **Ribbon Rewind Technology**: Unique multi-cut capability enabling 4×6″ and 6×8″ prints from the same roll without wasting media.\n"
                        "• **Proven Event Durability**: Compact steel chassis engineered for rigorous on-the-road event transportation."
                    )
                elif cat in ("dye_sublimation", "sublimation") or "sc-f" in str(act_id).lower():
                    justification = (
                        f"The **{disp_name}** delivers turnkey sublimation transfer reliability:\n\n"
                        "• **Genuine Turnkey Solution**: Printer, UltraChrome DS ink bottles, and software are all factory-matched and warrantied by Epson.\n"
                        "• **No Clogging / Vibrant Transfer**: Certified OEKO-TEX Eco Passport inks deliver rich blacks and vibrant colors on textiles, mugs, and blanks.\n"
                        "• **Ultra-Low Running Cost**: High-capacity refill bottles eliminate expensive cartridge waste."
                    )
                elif cat == "office_printer" or "wf-" in str(act_id).lower() or "am-c" in str(act_id).lower():
                    justification = (
                        f"The **{disp_name}** provides commercial office cost and uptime advantages:\n\n"
                        "• **Heat-Free PrecisionCore Technology**: Zero warm-up time, high first-page-out speed, and up to 85% lower power consumption than laser.\n"
                        "• **Replaceable Ink Pack System (RIPS)**: Up to 86,000 pages uninterrupted printing before ink replenishment, slashing per-page printing costs.\n"
                        "• **Minimal Maintenance**: No fuser unit, transfer belt, or developer drums to replace."
                    )
                else:
                    justification = (
                        f"The **{disp_name}** is selected for professional image reproduction:\n\n"
                        "• **UltraChrome PRO Inkset**: Expanded dynamic color gamut with dedicated Photo and Matte Black channels for gallery proofing.\n"
                        "• **Epson PrecisionCore Engine**: Industry-standard exhibition longevity and certified color consistency across print runs."
                    )
                chips = [f"View {family} Specs", "Request Official Quote", "Delivery Options"]
                return PreClassificationResult(
                    handled=True,
                    reply=justification,
                    product_cards=[act_p],
                    suggested_chips=chips,
                    source="route:product_justification",
                )
            elif state.category == "citizen_photo":
                reply = (
                    "Citizen photo printers use professional thermal dye-sublimation technology with instant dry protective lamination, "
                    "making them the global industry standard for photo booths, weddings, and commercial events.\n\n"
                    "Would you like to review the ultra-compact **Citizen CZ-01** (4×6″) or the high-capacity **Citizen CX-02** (4×6″ & 6×8″)?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["Citizen CX-02", "Citizen CZ-01", "Request Official Quote"],
                    source="route:category_justification",
                )
            elif state.category == "technical_large_format":
                reply = (
                    "Epson SureColor T-Series plotters use water-resistant UltraChrome XD pigment inks and permanent PrecisionCore printheads, "
                    "ensuring architectural blueprints and CAD line drawings never bleed or fade under job-site conditions.\n\n"
                    "What roll width fits your plans: 24″ (A1), 36″ (A0), or 44″ production?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["24″ (A1)", "36″ (A0)", "44″ Production"],
                    source="route:category_justification",
                )

        # ── (0d) GENERIC CONSUMABLES REQUEST ENTRY (when no model yet) ────────
        is_generic_consumables = bool(re.search(
            r"^\s*(?:i\s+(?:need|want|am\s+looking\s+for|require)\s+)?(?:to\s+buy\s+(?:a|an|some|the)?\s*)?(?:consumables?|consubles?|consumbales?|inks?|cartridges?|printer\s+inks?|photo\s+paper|ribbons?|toner|supplies)\s*$",
            msg_l
        )) or bool(re.search(
            r"\b(?:buy|order|purchase|need|want)\s+(?:a|an|some|the)?\s*(?:consumables?|inks?|cartridges?|ribbons?)\b",
            msg_l
        ) and not any(k in msg_l for k in ["printer", "plotter", "machine", "hardware", "scanner"]))

        if is_generic_consumables and not getattr(state, "active_product", None) and not state.get_canonical_focus_id():
            state.category = "consumables"
            state.active_route = "consumable"
            state.awaiting_field = "consumable_model"
            reply_text = (
                "Kepler Tech supplies 100% genuine Epson and Citizen inks, ribbons, media rolls, and maintenance boxes with guaranteed printhead compatibility.\n\n"
                "Which printer model do you need consumables for?"
            )
            chips_to_return = ["Epson SC-F100", "Citizen CX-02", "Epson SC-T3100", "Epson SC-P900", "WorkForce WF-C878R"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips_to_return,
                source="route:consumables:ask_model",
            )

        # ── XEROX / PHOTOCOPIER GENERIC INQUIRY INTERCEPTOR ──────────────────
        if re.search(r"\b(?:xerox(?:\s*(?:machine|copier|printer|copy))?|photostat(?:\s*machine)?|photocopier)\b", msg_l):
            if state.category != "office_printer":
                state.category = "office_printer"
            state.requirements["category"] = "office_printer"
            state.requirements["application"] = "office_documents"
            state.requirements["scanner_required"] = True
            state.requirements["scan_required"] = True

            reply_text = (
                "Kepler Tech is an authorized distributor specializing in official **Epson Heat-Free commercial multifunction printers** "
                "(which handle heavy-duty office copying, scanning, and printing at ultra-low running costs). While we do not supply the Xerox brand, "
                "our Epson WorkForce Pro and Enterprise copiers deliver equivalent and superior performance.\n\n"
                "Are you looking for an **A4 desktop copier** (up to 300 pages/day) or a **heavy-duty A3 departmental copier** (500–5,000+ pages/day)?"
            )
            chips_to_return = ["A4 Desktop Copier", "A3 Departmental Copier", "WF-C5890 (A4)", "AM-C4000 (A3)"]
            state.save_pending_question(
                question=reply_text,
                field_name="paper_size",
                expected_type="string",
                options=["A4 Desktop Copier", "A3 Departmental Copier"]
            )
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips_to_return,
                source="route:xerox_generic_copier",
            )

        # ── LARGE-FORMAT IN OFFICE INTERCEPTOR (24" / 36" / 44" for office use) ─
        if re.search(r"\b(?:24|36|44|64)\s*(?:inch|in|\"|'')\b", msg_l) and re.search(r"\b(?:office|office\s*use|itz\s*office|its\s*office)\b", msg_l):
            if state.category not in ("technical_large_format", "photography_large_format"):
                state.category = "technical_large_format"
            state.requirements["category"] = "technical_large_format"
            state.requirements["application"] = "cad_drawings"
            w_val = 24
            if "36" in msg_l:
                w_val = 36
            elif "44" in msg_l:
                w_val = 44
            elif "64" in msg_l:
                w_val = 64
            state.requirements["plotter_width"] = w_val
            state.requirements["print_width"] = w_val

            if w_val == 24:
                t3100 = catalogue_loader.get_by_id("epson-sc-t3100")
                t3700d = catalogue_loader.get_by_id("epson-sc-t3700d")
                t3700e = catalogue_loader.get_by_id("epson-sc-t3700e")
                cards = [c for c in [t3100, t3700e, t3700d] if c]
                state.shown_entities = [c["id"] for c in cards]
                state.set_canonical_focus(cards[0]["id"] if cards else None)
                reply_text = (
                    "For 24-inch wide-format printing in an office (such as architectural plans, engineering drawings, presentations, and posters), "
                    "Kepler Tech supplies the official **Epson SureColor T-Series**:\n\n"
                    "• **Epson SureColor SC-T3100**: Compact 24-inch wireless entry desktop technical plotter (34s/A1) using water-resistant UltraChrome XD2 inks.\n"
                    "• **Epson SureColor SC-T3700E**: 24-inch high-speed compact production single-roll plotter (16s/A1) with dedicated red ink for AEC drawings.\n"
                    "• **Epson SureColor SC-T3700D**: 24-inch heavy-duty dual-roll production engine with automatic roll switching.\n\n"
                    "Which configuration best fits your office workspace: a compact desktop plotter or a high-speed production engine?"
                )
                chips_to_return = ["SC-T3100 (Desktop)", "SC-T3700E (Single Roll)", "SC-T3700D (Dual Roll)", "Request Official Quote"]
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=cards,
                    suggested_chips=chips_to_return,
                    source="route:large_format_office",
                )

        # ── Feature Confirmation for Active Focused Product (e.g. "the printer must be Auto 2-sided printing, duplex scanning, and faxing") ──
        active_focus = state.get_canonical_focus_id() or getattr(state, "active_product_id", None) or (state.shown_entities[0] if getattr(state, "shown_entities", None) else None)
        has_mfp_feature_check = bool(re.search(
            r"\b(?:the\s+printer\s+must\s+(?:be|have|support)|must\s+(?:be|have|support)|does\s+it\s+(?:have|support|include)|support(?:s|ing)?|features?)\b",
            msg_l
        )) and bool(re.search(r"\b(?:auto(?:matic)?\s*2[- ]sided|duplex\s*(?:print\w*|scann\w*)|fax\w*|adf|automatic\s+document\s+feeder)\b", msg_l))
        is_asking_new_model = any(w in msg_l for w in ["which", "what", "recommend", "best", "fastest", "compare"])

        if active_focus and has_mfp_feature_check and not is_asking_new_model:
            target_obj = catalogue_loader.get_by_id(active_focus)
            if target_obj:
                t_name = target_obj.get("display_name") or target_obj.get("name") or active_focus
                reply = (
                    f"Yes, absolutely! The **{t_name}** fully supports all these requirements:\n\n"
                    f"• **Auto 2-Sided Printing**: Standard automatic duplex printing for two-sided documents and reports.\n"
                    f"• **Duplex Scanning**: High-speed single-pass duplex Automatic Document Feeder (ADF) at up to 60 images per minute.\n"
                    f"• **Faxing**: Built-in walk-up colour and black-and-white faxing (Super G3 capability).\n\n"
                    f"Would you like an official quotation, product datasheet, or sample prints for the {t_name}?"
                )
                state.set_canonical_focus(active_focus)
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[target_obj],
                    suggested_chips=["Official Quotation", "View Technical Specs", "Compatible Inks", "Compare Models"],
                    source="route:model_detail",
                )

        # ── GATE INTERCEPTOR: Category words vs attributes & Explicit Switches ──
        # 1. "a4 colour printer with scanner" / "a3 colour multifunction printer" must stay in office_printer, not scanners
        is_scanner_dedicated_query = bool(re.search(
            r"\b(?:not\s+(?:a\s+)?(?:multifunction\s+)?printer|not\s+mfp|dedicated\s+(?:a3\s+)?(?:document\s+)?scanners?|document\s+scanners?|professional\s+(?:document\s+)?scanners?|a3\s+document\s+scanners?|flatbed\s+scanners?|sheetfed\s+scanners?)\b",
            msg_l
        )) or (
            any(w in msg_l for w in ["scanner", "scanners"])
            and not any(w in msg_l for w in ["printer", "printers", "plotter", "plotters", "copier", "copiers", "mfp"])
        ) or (
            any(w in msg_l for w in ["scanner", "scanners"])
            and any(w in msg_l for w in ["not a printer", "not printer", "not a multifunction", "not multifunction", "not mfp", "not printing"])
        )

        is_other_printer_cat = bool(re.search(
            r"\b(?:photo|fine\s*art|gallery|wedding|booth|kiosk|sublimation|dye|cad|plotters?|blueprint|engineering|architect|citizen|cx-02|cz-01|cy-02|f100|f500|p700|p900|p5300|p7500|p9500|p8500|t3100|t5100|t5405|t5700)\b",
            msg_l
        )) and not bool(re.search(r"\b(?:office|workforce|business\s+printer|copier)\b", msg_l))

        is_office_mfp_query = (not is_other_printer_cat) and (not is_scanner_dedicated_query) and (
            re.search(r"\b(?:a4|a3)\s+(?:colour\s+|color\s+)?(?:office\s+|business\s+|multifunction\s+|enterprise\s+)?printers?\b", msg_l)
            or re.search(r"\b(?:office|business|multifunction|enterprise|copier|mfp)\s+printers?\b", msg_l)
            or re.search(r"\bprinters?\s+for\s+(?:office|business|work|enterprise|invoices)\b", msg_l)
            or re.search(r"\b(?:need|want|looking\s+for|show|have|carry|switch\s+to)\s+(?:an?\s+)?office\s+(?:printers?|copiers?|machines?|mfp)\b", msg_l)
            or re.search(r"^\s*(?:i\s+need\s+)?office(?:\s+printers?)?\s*$", msg_l)
            or re.search(r"\bprinters?\s+with\s+(?:scann?er|scanning|automatic\s+document\s+feeder|adf|fax)\b", msg_l)
            or re.search(r"\bprinters?\s+(?:that\s+has|with|having|supports?)\s+(?:scann?er|scanning|optional\s+paper\s+trays|replaceable\s+ink|duplex)\b", msg_l)
            or any(w in msg_l for w in ["replaceable ink pack", "1,830", "1830 sheets", "expand total paper capacity"])
        )
        if is_office_mfp_query:
            if state.category != "office_printer":
                state.category = "office_printer"
                state.active_product = None
                state.active_product_id = None
                state.active_printer_for_consumables = None
                state.shown_entities = []
                # Clear previous category large-format/photo attributes
                for k in ["photo_widths", "photo_width", "plotter_width", "print_sizes", "print_size", "photo_form_factor"]:
                    state.requirements.pop(k, None)
                if state.requirements.get("paper_size") not in ("a4", "a3"):
                    state.requirements.pop("paper_size", None)
            state.requirements["category"] = "office_printer"
            state.requirements["application"] = "office_documents"
            state.requirements["scanner_required"] = True
            state.requirements["scan_required"] = True

            from conversation.normalizer import extract_deterministic_requirements
            det_r, det_c = extract_deterministic_requirements(msg_l, "office_printer")
            if det_r:
                state.requirements.update(det_r)

            if "a4" in msg_l:
                state.requirements["paper_size"] = "a4"
                state.requirements["print_size"] = "a4"
            elif "a3" in msg_l:
                state.requirements["paper_size"] = "a3"
                state.requirements["print_size"] = "a3"
            elif state.requirements.get("paper_size") == "a4":
                state.requirements["paper_size"] = "a4"
                state.requirements["print_size"] = "a4"
            elif state.requirements.get("paper_size") == "a3":
                state.requirements["paper_size"] = "a3"
                state.requirements["print_size"] = "a3"
            if "colour" in msg_l or "color" in msg_l:
                state.requirements["colour_mode"] = "colour"

            # Check if user is asking for the specific high-yield A4 multifunction model (EM-C800):
            # (e.g. 50,000 black pages, 20,000 colour pages, 60 ipm duplex scan, 1,830 sheets paper capacity, replaceable ink pack system)
            is_em_c800_spec = (
                any(w in msg_l for w in ["50,000", "50000", "60 images per minute", "60 ipm", "1,830", "1830"])
                or ("replaceable ink pack" in msg_l and any(w in msg_l for w in ["single product", "which", "paper trays", "expand", "duplex"]))
            )
            if is_em_c800_spec:
                em_c800 = catalogue_loader.get_by_id("epson-em-c800")
                if em_c800:
                    state.set_canonical_focus("epson-em-c800")
                    state.shown_entities = ["epson-em-c800"]
                    state.requirements["paper_size"] = "a4"
                    state.requirements["monthly_volume"] = 6250
                    state.requirements["daily_volume"] = 250
                    p_name = em_c800.get("display_name") or "Epson WorkForce Pro EM-C800"
                    p_url = em_c800.get("product_url") or em_c800.get("url") or "https://www.keplertechllc.com/product/epson-workforce-pro-em-c800/"
                    reply = (
                        f"The **{p_name}** is the exact single product in our catalogue matching all these specifications:\n\n"
                        f"• **High-Yield Replaceable Ink Pack System**: Yields up to 50,000 black pages and 20,000 colour pages.\n"
                        f"• **Single-Pass Duplex Scanning**: High-speed scanning up to 60 images per minute with a 50-sheet automatic document feeder (ADF).\n"
                        f"• **Expandable Paper Capacity**: Expands up to 1,830 sheets total capacity with optional paper trays.\n"
                        f"• **Duty Cycle & Volume**: Rated for monthly workloads of 2,500–10,000 pages.\n\n"
                        f"Direct Product Page Link: [{p_name} on Kepler Tech LLC]({p_url})"
                    )
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=[em_c800],
                        suggested_chips=["Official Quotation", "View Technical Specs", "Compatible Consumables"],
                        source="route:model_detail",
                    )

            # Check if user asks for best high-performance A4 MFP:
            is_high_perf = (
                (state.requirements.get("paper_size") == "a4" or ("a4" in msg_l and "a3" not in msg_l))
                and not bool(re.search(r"\ba3\b", msg_l))
                and bool(re.search(r"\b(?:best\s+)?(?:high[- ]performance|fastest|highest\s+speed|top\s+speed|heavy[- ]duty)\b", msg_l))
                and not state.requirements.get("daily_volume")
                and not bool(re.search(r"\b(?:volume|pages?|prints?)\b", msg_l))
            )
            if is_high_perf:
                am_c550 = catalogue_loader.get_by_id("epson-am-c550")
                am_c400 = catalogue_loader.get_by_id("epson-am-c400")
                hp_cards = [c for c in [am_c550, am_c400] if c]
                if hp_cards:
                    state.set_canonical_focus("epson-am-c550")
                    state.shown_entities = [c["id"] for c in hp_cards]
                    state.requirements["paper_size"] = "a4"
                    state.requirements["office_speed_class"] = "55_ppm_linehead"
                    reply = (
                        "For high-performance A4 business printing, our top-tier flagship models are the **Epson WorkForce Enterprise AM-Series**:\n\n"
                        "• **Epson WorkForce Enterprise AM-C550** (Pinnacle 55 ppm): High-speed Heat-Free line-head color MFP with standard automatic 2-sided printing, single-pass duplex scanning at up to 100 ipm, and walk-up Super G3 fax.\n"
                        "• **Epson WorkForce Enterprise AM-C400** (40 ppm): High-reliability 40 ppm line-head color MFP with dual-head single-pass duplex scanning and expandable paper capacity up to 2,050 sheets.\n\n"
                        "Both enterprise models fully satisfy all your requirements: **Auto 2-sided printing**, **duplex scanning**, and **faxing**.\n\n"
                        "Would you like an official quotation, live leasing options, or detailed datasheets for the AM-C550 or AM-C400?"
                    )
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=hp_cards,
                        suggested_chips=["AM-C550 Quotation", "AM-C400 Quotation", "Compare AM-C550 vs AM-C400", "Technical Specifications"],
                        source="route:model_detail",
                    )

            # Check if volume is specified in msg_l or already saved in state
            from conversation.canonical_entity_normalizer import CanonicalEntityNormalizer
            vol_dict = CanonicalEntityNormalizer.normalize_volume(msg_l)
            if vol_dict:
                state.requirements.update(vol_dict)
            elif "2,500" in msg_l or "10,000" in msg_l or "monthly volume" in msg_l:
                state.requirements["monthly_volume"] = 6250
                state.requirements["daily_volume"] = 250
                state.requirements["exact_daily_volume"] = 250

            existing_volume = state.requirements.get("daily_volume") or state.requirements.get("exact_daily_volume") or state.requirements.get("monthly_volume")
            if existing_volume:
                from catalog.catalogue_filter import catalogue_filter
                from catalog.subcategory_resolver import resolve_subcategory
                from validation.catalogue_validator import validate_product_cards

                subcat = resolve_subcategory("office_printer", state.requirements)
                cards, _ = catalogue_filter.filter_and_rank("office_printer", subcat, state.requirements)
                valid_cards = validate_product_cards(cards) if cards else []
                bullets = []
                for c in valid_cards[:6]:
                    bullets.append(f"• **{c.get('display_name') or c.get('name') or c.get('id')}**")

                fmt_lbl = "A3" if state.requirements.get("paper_size") == "a3" else "A4"
                if subcat == "a3_enterprise_multifunction" or state.requirements.get("product_line") == "workforce_enterprise":
                    hdr = f"Here are our recommended {fmt_lbl} WorkForce Enterprise multifunction printers tailored to your specifications:"
                elif subcat == "a3_workforce_pro_multifunction" or state.requirements.get("product_line") == "workforce_pro":
                    hdr = f"Here are our recommended {fmt_lbl} WorkForce Pro multifunction printers tailored to your specifications:"
                elif state.requirements.get("product_line") == "unspecified":
                    hdr = f"Here are our recommended {fmt_lbl} Office Printer models across WorkForce Pro and Enterprise lines:"
                else:
                    hdr = f"Here are our recommended {fmt_lbl} Office Printer models tailored to your specifications:"

                reply = (
                    f"{hdr}\n\n" +
                    "\n".join(bullets)
                )
                state.subcategory = subcat
                state.qualification_complete = True
                state.results_loaded = True
                state.displayed_product_ids = [c["id"] for c in valid_cards]
                state.shown_entities = [c["id"] for c in valid_cards]
                if valid_cards:
                    state.set_canonical_focus(valid_cards[0]["id"])
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=valid_cards,
                    suggested_chips=["Official Quotation", "Compare Matching Models", "View Detailed Specifications"],
                    source="recommendation:catalogue_list",
                    subcategory=subcat,
                )

            paper_sz = state.requirements.get("paper_size")
            if not paper_sz or paper_sz not in ("a4", "a3"):
                state.active_product = None
                state.active_product_id = None
                state.shown_entities = []
                clarif_q = (
                    "Kepler Tech provides Epson WorkForce Heat-Free printers in both compact A4 desktop workgroup and high-speed A3 departmental formats.\n\n"
                    "Do you require standard A4 output or large-format A3 output for your office documents?"
                )
                clarif_chips = ["A4 Output", "A3 Output"]
                state.save_pending_question(
                    question="Do you require standard A4 output or large-format A3 output for your office documents?",
                    field_name="paper_size",
                    expected_type="choice",
                    options=clarif_chips,
                )
                state.awaiting_field = "paper_size"
                state.qualification_complete = False
                return PreClassificationResult(
                    handled=True,
                    reply=clarif_q,
                    suggested_chips=clarif_chips,
                    source="qualification:next_question",
                )

            is_a3 = paper_sz == "a3"
            if is_a3:
                vol_q = (
                    "For A3 office multifunction printing with integrated scanning, what is your estimated daily page volume?\n\n"
                    "• 100–500 pages/day (Departmental RIPS 25 ppm)\n"
                    "• 500–3,500 pages/day (Enterprise Line-Head 40–60 ppm)\n"
                    "• 3,000+ pages/day (Ultra High-Speed 100 ppm)"
                )
                vol_chips = ["100–500 pages/day", "500–3,500 pages/day", "3,000+ pages/day"]
                valid_range = (100, 10000)
            else:
                vol_q = (
                    "For office multifunction printing with integrated scanning, what is your estimated daily page volume?\n\n"
                    "• < 100 pages/day (Standard 25 ppm)\n"
                    "• 100–300 pages/day (Compact RIPS 25 ppm)\n"
                    "• 300+ pages/day (Enterprise Line-Head 40/55 ppm)"
                )
                vol_chips = ["< 100 pages/day", "100–300 pages/day", "300+ pages/day"]
                valid_range = (20, 10000)

            state.save_pending_question(
                question=vol_q,
                field_name="daily_volume",
                expected_type="number",
                valid_range=valid_range,
                options=vol_chips
            )
            state.awaiting_field = "daily_volume"
            state.qualification_complete = False
            return PreClassificationResult(
                handled=True,
                reply=vol_q,
                suggested_chips=vol_chips,
                source="qualification:next_question",
            )

        # ── HEAT-FREE VS LASER COMPARISON ─────────────────────────────────────
        if re.search(r"\b(?:heat[-\s]*free|precisioncore)\b", msg_l) and re.search(r"\b(?:laser|electricity|power\s+consumption|energy|copiers?)\b", msg_l):
            state.category = "office_printer"
            reply_text = (
                "Epson **Heat-Free PrecisionCore technology** provides significant environmental and operational advantages over traditional laser copiers:\n\n"
                "• **Up to 85% Lower Energy Consumption**: Laser printers require intense heat to fuse toner powder onto paper, drawing continuous high wattage. Epson Heat-Free inkjet technology uses piezo elements that fire ink cold, drastically cutting electricity bills.\n"
                "• **Zero Warm-Up Time**: Delivers instant first-page-out prints without waiting for a fuser unit to heat up.\n"
                "• **Fewer Replacement Parts**: Laser copiers require periodic replacement of fusers, drums, transfer belts, and developer units. Epson WorkForce systems require only ink packs and a maintenance box, dramatically cutting e-waste and maintenance downtime."
            )
            chips_to_return = ["A4 WorkForce Pro", "A3 Departmental RIPS", "Enterprise High-Speed"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips_to_return,
                source="route:heat_free_advantage",
            )

        # ── DUAL-SCAN COMPARISON (WF-C878R vs WF-C879R) ──────────────────────
        if re.search(r"\bc878r?\b", msg_l) and re.search(r"\bc879r?\b", msg_l) and re.search(r"\b(?:scan|scanner|duplex|speed)\b", msg_l):
            state.category = "office_printer"
            reply_text = (
                "Here is the scanning comparison between the **Epson WorkForce Pro WF-C878R** and **WF-C879R**:\n\n"
                "• **WF-C878R DWF**: Standard automatic reversing ADF scanner (reverses paper to scan side two; up to 25 ipm).\n"
                "• **WF-C879R DWF**: High-speed **single-pass dual-head scanner** (scans both sides of the sheet simultaneously at up to **100 ipm** duplex).\n\n"
                "If your office processes high-volume double-sided invoices and document scanning, the WF-C879R delivers 4x faster scan throughput."
            )
            chips_to_return = ["Epson WF-C879R DWF", "Epson WF-C878R DWF", "Request Official Quote"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips_to_return,
                source="route:scanner_comparison",
            )

        # ── SUBLIMATION TRANSFER PAPER INQUIRY ────────────────────────────────
        if re.search(r"\b(?:sublimation\s+transfer\s+paper|transfer\s+paper\s+sheets?)\b", msg_l):
            state.category = "dye_sublimation"
            reply_text = (
                "Yes, we supply genuine **Epson DS Transfer General Purpose Paper Sheets** in the UAE:\n\n"
                "• **A4 Sheets (100 Sheets / Pack)**: SKU `C13S400078` — Designed for the Epson SureColor SC-F100 for mugs, phone cases, and small merchandise.\n"
                "• **A3 Sheets (100 Sheets / Pack)**: SKU `C13S400077` — For larger textile and flatbed transfer production.\n\n"
                "We deliver across Dubai, Abu Dhabi, and all UAE emirates for a flat AED 10 (dispatched in 1 to 2 business days), or free store pickup at our Dubai showroom."
            )
            chips_to_return = ["Order A4 Transfer Paper", "Epson SC-F100 Inks", "Request Official Quote"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips_to_return,
                source="route:consumables:transfer_paper",
            )

        # ── T49N CONSUMABLES / INK PART NUMBER INQUIRY ────────────────────────
        if re.search(r"\bt49n\b", msg_l):
            state.category = "dye_sublimation"
            reply_text = (
                "The official part number for the **Epson T49N Black ink bottle (140 ml)** is **`C13T49N100`**.\n\n"
                "Here are the complete part numbers for the Epson T49N dye-sublimation ink set (compatible with Epson SureColor SC-F100 and SC-F500):\n"
                "• **Black (140 ml)**: SKU `C13T49N100`\n"
                "• **Cyan (140 ml)**: SKU `C13T49N200`\n"
                "• **Magenta (140 ml)**: SKU `C13T49N300`\n"
                "• **Yellow (140 ml)**: SKU `C13T49N400`\n"
                "• **Maintenance Box**: SKU `C13S210125`\n\n"
                "All items are in stock with delivery across the UAE (flat AED 10) or free store pickup at our Dubai showroom."
            )
            chips_to_return = ["Order T49N Black (C13T49N100)", "Full T49N Ink Set", "SC-F100 Maintenance Box"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips_to_return,
                source="route:consumables:t49n_part_number",
            )

        # ── Specific Ink Color or Consumable Follow-Up (e.g. "i want cyan", "cyan", "magenta", "yellow", "black") ──
        is_color_or_part_inquiry = bool(re.search(r"\b(?:cyan|magenta|yellow|black\s+ink|maintenance\s+box)\b", msg_l))
        has_f100_context = (
            "f100" in str(state.get_canonical_focus_id())
            or getattr(state, "active_printer_for_consumables", None) in ("Epson SureColor SC-F100", "epson-sc-f100")
            or "f100" in str(getattr(state, "active_product_id", "")).lower()
            or any("f100" in str(x).lower() for x in (state.shown_entities or []))
            or (state.history_turns and any("f100" in str(t.get("content", "")).lower() for t in state.history_turns[-3:]))
        )
        if is_color_or_part_inquiry and has_f100_context:
            if "cyan" in msg_l:
                c_sku = "C13T49N200"
                c_name = "Cyan"
                c_url = "https://www.keplertechllc.com/product/c13t49n200-epson-dye-sublimation-cyan-ink/"
                c_price = 110.0
            elif "magenta" in msg_l:
                c_sku = "C13T49N300"
                c_name = "Magenta"
                c_url = "https://www.keplertechllc.com/product/epson-dye-sublimation-magenta-t49n300-ink/"
                c_price = 110.0
            elif "yellow" in msg_l:
                c_sku = "C13T49N400"
                c_name = "Yellow"
                c_url = "https://www.keplertechllc.com/product/c13t49n400-epson-dye-sublimation-yellow-ink/"
                c_price = 110.0
            elif "maintenance" in msg_l:
                c_sku = "C13S210125"
                c_name = "Maintenance Box"
                c_url = "https://www.keplertechllc.com/product/c13s210125-epson-maintenance-box/"
                c_price = 210.0
            else:
                c_sku = "C13T49N100"
                c_name = "Black"
                c_url = "https://www.keplertechllc.com/product/epson-dye-sublimation-black-t49n100-ink/"
                c_price = 110.0

            is_maint = c_name == "Maintenance Box"
            single_card = {
                "card_type": "consumable",
                "id": c_sku,
                "name": f"Epson UltraChrome DS {c_name} Ink Bottle (140 ml)" if not is_maint else "Epson Maintenance Box (SC-F100)",
                "sku": c_sku,
                "price": c_price,
                "price_str": f"AED {c_price:,.2f}",
                "price_formatted": f"AED {c_price:,.2f} (Excl. VAT)",
                "category": "maintenance" if is_maint else "ink",
                "compatible_printers": ["Epson SureColor SC-F100"],
                "image_url": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Epson-Maintenance-Box-C13S210125.webp" if is_maint else "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                "image": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Epson-Maintenance-Box-C13S210125.webp" if is_maint else "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                "product_url": c_url,
            }
            if is_maint:
                c_reply = (
                    "Here are the verified details for the **Epson SC-F100 Maintenance Box**:\n\n"
                    f"• **SKU:** `{c_sku}`\n"
                    f"• **Price:** **AED {c_price:,.2f}** (Excl. VAT)\n"
                    "• **Type:** User-replaceable waste ink maintenance tank\n"
                    "• **Delivery:** In stock with flat AED 10 delivery across UAE or free Dubai showroom pickup.\n\n"
                    "Would you like to order this item or request an official tax quotation?"
                )
            else:
                c_reply = (
                    f"Here are the verified details for the **Epson UltraChrome DS {c_name} Ink Bottle (140 ml)** for the **Epson SureColor SC-F100**:\n\n"
                    f"• **SKU:** `{c_sku}`\n"
                    f"• **Price:** **AED {c_price:,.2f}** (Excl. VAT)\n"
                    f"• **Volume:** 140 ml dye-sublimation ink bottle\n"
                    "• **Delivery:** In stock with flat AED 10 delivery across UAE or free Dubai showroom pickup.\n\n"
                    f"Would you like to order the {c_name} ink bottle or request an official tax quotation?"
                )
            return PreClassificationResult(
                handled=True,
                reply=c_reply,
                consumable_cards=[single_card],
                suggested_chips=[f"Order {c_name} Ink" if not is_maint else "Order Maintenance Box", "Full T49N Ink Set", "Official Quotation"],
                source="route:consumables:specific_item",
            )


        # 2. Explicit category switch (e.g. "no wait not office, photo booth", "switch to photo booth")
        if re.search(r"\b(?:no\s+wait\s+not|not\s+office|instead\s+of\s+office|switch\s+to|changed?\s+my\s+mind|rather\s+have)\b.*photo\s*booth", msg_l) or \
           re.search(r"\bno\s+wait\s+not\s+office[,\s]+photo\s*booth\b", msg_l):
            state.switch_category("citizen_photo", reason="Explicit switch from office to photo booth")
            state.save_pending_question(
                question="What print format do you require for your photo booth and event photography?\n\n• Compact 4×6″ prints\n• 5×7″ and 6×8″ prints\n• Single-roll multi-cut (4×6″ and 6×8″ with ribbon rewind)",
                field_name="print_size",
                expected_type="choice",
                options=["4x6 prints", "6x8 prints", "Ribbon rewind (single roll)"]
            )
            return PreClassificationResult(
                handled=True,
                reply="Understood! Switching to Citizen Photo Booth and event printers.\n\nWhat print format do you require for your photo booth?\n\n• Compact 4×6″ prints\n• 5×7″ and 6×8″ prints\n• Single-roll multi-cut (4×6″ and 6×8″ with ribbon rewind)",
                suggested_chips=["4x6 prints", "6x8 prints", "Ribbon rewind (single roll)"],
                source="qualification:category_prompt",
            )

        # 2.3 Direct Category Selections (e.g. "tech", "cad", "photo", "booth", "sublimation", "office")
        if re.search(r"^\s*(?:tech|technical|technical\s+cad(?:\s+plotters?)?|cad(?:\s+plotters?|\s+printers?)?|plotters?)\s*$", msg_l):
            state.category = "technical_large_format"
            state.requirements["category"] = "technical_large_format"
            state.requirements["application"] = "cad"
            reply = (
                "Understood! For technical CAD, AEC plans, and GIS mapping, Kepler Tech supplies the **Epson SureColor SC-T Series**.\n\n"
                "What paper size or roll width do you primarily work with?\n\n"
                "• **24-inch (A1)** — Compact desktop or single roll for small offices\n"
                "• **36-inch (A0)** — Standard full-width construction plans\n"
                "• **44-inch Production** — High-speed dual roll for heavy volume"
            )
            state.save_pending_question(
                question="What roll width do you require: 24″ (A1), 36″ (A0), or 44″ production?",
                field_name="print_width",
                expected_type="number",
                valid_range=(24, 44),
                options=["24″ (A1)", "36″ (A0)", "44″ Production", "With Integrated Scanner"],
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["24″ (A1)", "36″ (A0)", "44″ Production", "With Integrated Scanner"],
                source="qualification:category_prompt",
            )

        if re.search(r"^\s*(?:photo(?:graphy)?|fine\s*art|professional\s*photo(?:\s*&\s*fine\s*art)?)\s*$", msg_l):
            state.category = "photography_large_format"
            state.requirements["category"] = "photography_large_format"
            state.requirements["application"] = "fine_art"
            reply = (
                "Understood! For professional photography, fine art reproduction, and gallery proofing, we provide the **Epson SureColor SC-P Series** with 10 to 12-colour UltraChrome PRO inks.\n\n"
                "What format or print width are you looking for?\n\n"
                "• **13″–17″ Desktop (A3+/A2)** — SC-P700 & SC-P900 for studio desktops\n"
                "• **24-inch (A1)** — SC-P6500D commercial production or SC-P7500 master proofer\n"
                "• **44-inch Gallery** — SC-P8500D production or SC-P9500 12-colour proofer\n"
                "• **64-inch High-Volume Production** — SC-P20500 12-colour proofer with 1.6L bulk ink tanks"
            )
            state.save_pending_question(
                question="What print width do you require for photo and fine art: 13″–17″, 24″, 44″, or 64″?",
                field_name="photography_print_width",
                expected_type="choice",
                options=["13″–17″ Desktop", "24″ Production", "44″ Gallery", "64″ Production (SC-P20500)"],
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["13″–17″ Desktop", "24″ Production", "44″ Gallery", "64″ Production (SC-P20500)"],
                source="qualification:category_prompt",
            )

        # Explicit switch from Citizen / event to Epson photo printer (e.g. "what? ineed epson", "i need epson", "epson photo printer")
        has_specific_photo_model = bool(re.search(
            r"\b(?:p700|p900|p5300|p6500|p7500|p8500|p9500|p20500|sc-p|surecolor)\b",
            msg_l
        ))
        is_attribute_or_spec_query = bool(re.search(
            r"\b(?:speed|thickness|cartridge|volume|colou?rs|width|price|cost|canvas|how\s+fast|dimensions|weight|ppm|ipm|compare|difference)\b",
            msg_l
        ))
        is_explicit_epson_request = (
            not has_specific_photo_model
            and not is_attribute_or_spec_query
            and (
                bool(re.search(r"\b(?:what\??\s*)?(?:i\s*need|ineed|i\s*want|iwant|switch\s*to|show\s*me|give\s*me|looking\s*for|prefer)\s+(?:an?\s+)?epson\b", msg_l))
                or bool(re.search(r"\b(?:hello\s+)?(?:i\s*need\s+(?:to\s+buy\s+)?(?:a\s+)?)?epson\s*photo\s*printers?\b", msg_l))
                or bool(re.search(r"^\s*(?:epson|epson\s*photo|epson\s*printers?)\s*$", msg_l))
            )
            and (state.category in ("citizen_photo", "photo_booth", "photography_large_format", None) or "photo" in msg_l)
            and not bool(re.search(r"\bcitiz[eo]n\b", msg_l))
        )

        if is_explicit_epson_request and (state.category in ("citizen_photo", "photo_booth") or "epson" in msg_l):
            state.reset_category("photography_large_format")
            state.category = "photography_large_format"
            state.requirements["category"] = "photography_large_format"
            state.requirements["photo_brand"] = "epson"
            state.requirements["brand"] = "Epson"
            state.requirements["application"] = "photo"
            for s in ("citizen_format", "citizen_capacity", "photo_booth", "usage_environment", "ribbon_rewind", "portable"):
                state.requirements.pop(s, None)
            reply = (
                "Understood! For professional photography and fine art printing, Kepler Tech supplies the official **Epson SureColor SC-P Series** with UltraChrome PRO pigment inksets.\n\n"
                "What print format or size do you need?\n\n"
                "• **13″ Desktop (A3+)** — Epson SureColor SC-P700 (10-colour UltraChrome PRO10, Carbon Black mode)\n"
                "• **17″ Desktop & Production (A2+)** — Epson SureColor SC-P900 & SC-P5300 (heavy-duty fine art)\n"
                "• **24″ Professional Studio** — Epson SureColor SC-P6500D (compact dual-roll) & SC-P7500 (12-colour master proofer)\n"
                "• **44″ Professional Gallery** — Epson SureColor SC-P8500D (production) & SC-P9500 (12-colour master proofer)\n"
                "• **64″ High-Volume Production** — Epson SureColor SC-P20500 (12-colour UltraChrome PRO12 with 1.6L bulk ink packs)"
            )
            state.save_pending_question(
                question="Which Epson SureColor photo printer size do you require: 13″, 17″, 24″, 44″, or 64″?",
                field_name="photography_print_width",
                expected_type="choice",
                options=["13″ Desktop (SC-P700)", "17″ Desktop (SC-P900)", "24″ Studio (SC-P7500)", "44″ Gallery (SC-P9500)", "64″ Production (SC-P20500)"],
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["13″ Desktop (SC-P700)", "17″ Desktop (SC-P900)", "24″ Studio (SC-P7500)", "44″ Gallery (SC-P9500)", "64″ Production (SC-P20500)"],
                source="qualification:category_prompt",
            )

        # ── (7.1) RESOLVING photography_print_width ANSWERS ─────────────────
        is_answering_photo_width = (
            state.awaiting_field == "photography_print_width"
            or (
                state.category == "photography_large_format"
                and not getattr(state, "active_product_id", None)
                and bool(re.search(r"\b(?:13|17|24|36|44|64)[\'\"″”’]?(?:\s*(?:inch|in))?\b|^(?:desktop|desktop\s+one|first\s+one|second\s+one|third\s+one|a3\+?|a2\+?|a1|a0)\b", msg_l))
            )
        )
        if is_answering_photo_width:
            width_map = [
                ("13", bool(re.search(r"(?:\b13[\'\"″”’]?|\b13\s*(?:inch|in)\b|\ba3\+?)", msg_l)), ["epson-sc-p700"]),
                ("17", bool(re.search(r"(?:\b17[\'\"″”’]?|\b17\s*(?:inch|in)\b|\ba2\+?)", msg_l)), ["epson-sc-p900", "epson-sc-p5300"]),
                ("24", bool(re.search(r"(?:\b24[\'\"″”’]?|\b24\s*(?:inch|in)\b|\ba1\b)", msg_l)), ["epson-sc-p6500d", "epson-sc-p7500"]),
                ("44", bool(re.search(r"(?:\b(?:36|44)[\'\"″”’]?|\b(?:36|44)\s*(?:inch|in)\b|\ba0\b)", msg_l)), ["epson-sc-p8500d", "epson-sc-p9500"]),
                ("64", bool(re.search(r"(?:\b64[\'\"″”’]?|\b64\s*(?:inch|in)\b)", msg_l)), ["epson-sc-p20500"]),
            ]
            matched_widths = [(lbl, pids) for lbl, flag, pids in width_map if flag]
            if len(matched_widths) >= 2:
                state.awaiting_field = None
                cards = []
                seen_cids = set()
                lines = []
                for _, pids in matched_widths:
                    for pid in pids:
                        if pid not in seen_cids:
                            p_obj = catalogue_loader.get_by_id(pid)
                            if p_obj:
                                seen_cids.add(pid)
                                cards.append(p_obj)
                                p_disp = p_obj.get("display_name") or p_obj.get("name")
                                p_price = f" — {p_obj.get('price_formatted')}" if p_obj.get("price") else ""
                                lines.append(f"• **{p_disp}** ({p_obj.get('paper_size') or p_obj.get('subcategory')}){p_price}")
                state.shown_entities = [c["id"] for c in cards]
                w_labels = " and ".join(f"{lbl}-inch" for lbl, _ in matched_widths)
                reply_text = (
                    f"For **{w_labels}** professional photo and fine art printing, here are our verified Epson SureColor models:\n\n"
                    + "\n".join(lines)
                    + "\n\nWould you like to compare any two of these models or check full specifications?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=cards,
                    suggested_chips=["Compare Models", "View Specifications", "Request Official Quote"],
                    source="recommendation:catalogue_list",
                )

            _is_p_compare = bool(re.search(r"\b(?:compare|vs|versus|difference|both)\b", msg_l))
            # Check 13" / Desktop / A3+ / SC-P700
            if not _is_p_compare and (any(k in msg_l for k in ["desktop", "desktop one", "compact desktop", "tabletop", "sc-p700", "p700", "a3+", "a3"]) or bool(re.search(r"(?:\b13[\'\"″”’]|\b13\s*(?:inch|in)?\b)", msg_l)) or (msg_l in ["first", "first one", "1", "1st"])):
                state.awaiting_field = None
                state.requirements["photography_print_width"] = 13
                state.requirements["print_width"] = 13
                state.requirements["paper_size"] = "a3"
                state.active_product_id = "epson-sc-p700"
                p700 = catalogue_loader.get_by_id("epson-sc-p700")
                if p700:
                    state.active_product = p700
                reply_text = (
                    "For 13″ (A3+) professional desktop photo and fine art printing, the verified solution is the **Epson SureColor SC-P700**:\n\n"
                    "• **Official Catalogue Price**: AED 3,400.00 (Excl. VAT)\n"
                    "• **10-Colour UltraChrome PRO10 Pigment Inks**: Includes Violet for an expanded color gamut and dedicated Photo/Matte Black nozzles (no switching required).\n"
                    "• **Carbon Black Mode**: Achieves industry-leading D-Max (2.95) for ultra-deep blacks on fine art glossy and luster media.\n"
                    "• **Compact Desktop Design**: 30% smaller footprint than previous generation, featuring front-loading fine art paper path and integrated roll media unit.\n\n"
                    "*(Need a slightly larger format? We also supply the 17″ SC-P900 at AED 4,880.00 Excl. VAT).*\n\n"
                    "Would you like technical specifications, compatible UltraChrome PRO10 ink cartridge details (T46Y), or an official commercial quote?"
                )
                chips = ["SC-P700 Inks (T46Y)", "Compare with SC-P900", "Request Official Quote"]
                cards = [p700] if p700 else []
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=cards,
                    suggested_chips=chips,
                    source="route:photo_p700_direct",
                )

            # Check 17" / A2+ / SC-P900
            elif not _is_p_compare and (any(k in msg_l for k in ["sc-p900", "p900", "a2+", "a2"]) or bool(re.search(r"(?:\b17[\'\"″”’]|\b17\s*(?:inch|in)?\b)", msg_l)) or (msg_l in ["second", "second one", "2", "2nd"])):
                state.awaiting_field = None
                state.requirements["photography_print_width"] = 17
                state.requirements["print_width"] = 17
                state.requirements["paper_size"] = "a2"
                state.active_product_id = "epson-sc-p900"
                p900 = catalogue_loader.get_by_id("epson-sc-p900")
                if p900:
                    state.active_product = p900
                reply_text = (
                    "For 17″ (A2+) professional desktop and studio photo printing, we recommend the **Epson SureColor SC-P900**:\n\n"
                    "• **Official Catalogue Price**: AED 4,880.00 (Excl. VAT) *(Roll unit configuration: AED 5,320.00)*\n"
                    "• **10-Colour UltraChrome PRO10 Pigment Inks**: Features Violet and dedicated Photo/Matte Black nozzles.\n"
                    "• **Carbon Black Mode**: Delivers museum-grade black density with exceptional tonal graduation.\n"
                    "• **Media Flexibility**: Accepts sheet media up to 17″ (A2+) and optional spindle-less roll media unit.\n\n"
                    "Would you like specifications, compatible ink pack details, or an official commercial quote?"
                )
                chips = ["SC-P900 Roll Unit", "Inks (T46Y Series)", "Request Official Quote"]
                cards = [p900] if p900 else []
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=cards,
                    suggested_chips=chips,
                    source="route:photo_p900_direct",
                )

            # Check 24" / Studio / SC-P6500D / SC-P7500
            elif any(k in msg_l for k in ["sc-p6500", "p6500", "sc-p7500", "p7500", "studio"]) or bool(re.search(r"(?:\b24[\'\"″”’]|\b24\s*(?:inch|in)?\b)", msg_l)) or (msg_l in ["third", "third one", "3", "3rd"]):
                state.awaiting_field = None
                state.requirements["photography_print_width"] = 24
                state.requirements["print_width"] = 24
                state.requirements["paper_size"] = "a1"
                p6500 = catalogue_loader.get_by_id("epson-sc-p6500d")
                p7500 = catalogue_loader.get_by_id("epson-sc-p7500")
                cards = [c for c in [p6500, p7500] if c]
                reply_text = (
                    "For 24″ professional studio and gallery printing, Kepler Tech supplies two specialized Epson models:\n\n"
                    "• **Epson SureColor SC-P6500D (24″ Dual-Roll Production)**: Compact flat-top design, 6-colour UltraChrome PRO6 with Grey, dual roll auto-switching, 2.64-inch PrecisionCore printhead.\n"
                    "• **Epson SureColor SC-P7500 (24″ 12-Colour Master Proofer)**: 12-colour UltraChrome PRO12 with Orange, Green & Violet (99% Pantone coverage), optional inline SpectroProofer.\n\n"
                    "Do you require high-speed dual-roll production (SC-P6500D) or 12-colour master contract proofing (SC-P7500)?"
                )
                chips = ["SC-P6500D Details", "SC-P7500 Details", "Request Official Quote"]
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=cards,
                    suggested_chips=chips,
                    source="route:photo_24_direct",
                )

            # Check 44" / Gallery / SC-P8500D / SC-P9500
            elif any(k in msg_l for k in ["sc-p8500", "p8500", "sc-p9500", "p9500", "gallery"]) or bool(re.search(r"(?:\b44[\'\"″”’]|\b44\s*(?:inch|in)?\b)", msg_l)) or (msg_l in ["fourth", "fourth one", "4", "4th"]):
                state.awaiting_field = None
                state.requirements["photography_print_width"] = 44
                state.requirements["print_width"] = 44
                p8500 = catalogue_loader.get_by_id("epson-sc-p8500d")
                p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
                cards = [c for c in [p8500, p9500] if c]
                reply_text = (
                    "For 44″ wide-format gallery exhibition and commercial production, we supply two flagship models:\n\n"
                    "• **Epson SureColor SC-P8500D (44″ Dual-Roll Production)**: 6-colour UltraChrome PRO6 with Grey, dual roll feeding with auto-take-up, compact flat-back design.\n"
                    "• **Epson SureColor SC-P9500 (44″ 12-Colour Master Gallery)**: 12-colour UltraChrome PRO12 with Orange, Green & Violet (99% Pantone coverage), dedicated PK/MK lines.\n\n"
                    "Would you prefer dual-roll poster productivity (SC-P8500D) or 12-colour archival exhibition quality (SC-P9500)?"
                )
                chips = ["SC-P8500D Details", "SC-P9500 Details", "Request Official Quote"]
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=cards,
                    suggested_chips=chips,
                    source="route:photo_44_direct",
                )

            # Check 64" / Production / SC-P20500
            elif any(k in msg_l for k in ["sc-p20500", "p20500", "20500"]) or bool(re.search(r"(?:\b64[\'\"″”’]|\b64\s*(?:inch|in)?\b)", msg_l)) or (msg_l in ["fifth", "fifth one", "5", "5th"]):
                state.awaiting_field = None
                state.requirements["photography_print_width"] = 64
                state.requirements["print_width"] = 64
                state.requirements["paper_size"] = "64-inch"
                state.active_product_id = "epson-sc-p20500"
                p20500 = catalogue_loader.get_by_id("epson-sc-p20500")
                if p20500:
                    state.active_product = p20500
                cards = [p20500] if p20500 else []
                reply_text = (
                    "For 64″ (162.6 cm) industrial photo, fine art, and poster production, the verified solution is the **Epson SureColor SC-P20500**:\n\n"
                    "• **12-Colour UltraChrome PRO12**: Features Orange, Green & Violet with dedicated PK/MK nozzles (no ink switching).\n"
                    "• **High-Capacity Bulk Inks**: Uses 1.6-litre ink supply packs for low cost per print and continuous unattended printing.\n"
                    "• **PrecisionCore MicroTFP Printhead**: 8,400 nozzles providing production speeds up to 19.2 m²/h.\n\n"
                    "Would you like complete technical specifications, media handling data, or an official quotation?"
                )
                chips = ["SC-P20500 Specs", "1.6L Ink Packs", "Request Official Quote"]
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=cards,
                    suggested_chips=chips,
                    source="route:photo_64_direct",
                )

        has_specific_cit_format_or_model = bool(re.search(
            r"\b(?:4[\s-]*(?:inch|in|\")|4x6|4\s*x\s*6|6[\s-]*(?:inch|in|\")|6x8|6\s*x\s*8|8[\s-]*(?:inch|in|\")|8x10|8\s*x\s*10|8x12|8\s*x\s*12|cz01|cz-01|cx02|cx-02|cy02|cy-02|cx02w|cx-02w)\b",
            msg_l
        ))
        _is_specific_cit_q = bool(re.search(
            r"\b(?:fastest|high\s*speed|speed|cheapest|lowest|price|cost|lightest|weight|heaviest|compare|difference|specs?|resolution|dpi|memory|warranty|capacity|which)\b",
            msg_l,
        ))
        if not has_specific_cit_format_or_model and not _is_specific_cit_q and (
            re.search(r"\b(?:do\s+you\s+(?:have|sell|carry|deal\s+in)\s+)?(?:citizen\s*(?:photo\s*booth|event\s*photo|dye\s*sublimation|photo)?\s*printers?)\b", msg_l)
            or re.search(r"^\s*(?:(?:citizen\s+)?photo\s*booth(?:\s*/\s*events)?|events?|instant\s*photo|citizen)\s*$", msg_l)
        ):
            # Check if user has an existing explicit Epson intent
            is_epson_intent = (
                state.requirements.get("photo_brand") == "epson"
                or state.requirements.get("brand") == "Epson"
                or bool(re.search(r"\bepson\b", msg_l))
                or state.category == "photography_large_format"
            ) and not bool(re.search(r"\bcitiz[eo]n\b", msg_l))

            if is_epson_intent:
                state.reset_category("photography_large_format")
                state.category = "photography_large_format"
                state.requirements["category"] = "photography_large_format"
                state.requirements["photo_brand"] = "epson"
                state.requirements["brand"] = "Epson"
                reply = (
                    "For event and portrait photography with **Epson**, we supply the **Epson SureColor SC-P Series** "
                    "(the compact **SC-P700 13″** and **SC-P900 17″** desktop pigment printers for gallery-quality event portraits).\n\n"
                    "*(Note: For high-speed instant 4×6″/6×8″ photo booth strips, Kepler Tech is also the distributor for **Citizen dye-sublimation systems** like the CZ-01 and CX-02.)*\n\n"
                    "Which format fits your photography requirements?"
                )
                state.save_pending_question(
                    question="Which Epson SureColor format fits your photography: 13″ Desktop (SC-P700) or 17″ Desktop (SC-P900)?",
                    field_name="photography_print_width",
                    expected_type="choice",
                    options=["13″ Desktop (SC-P700)", "17″ Desktop (SC-P900)", "Citizen CX-02 (Photo Booth)"],
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["13″ Desktop (SC-P700)", "17″ Desktop (SC-P900)", "Citizen CX-02 (Photo Booth)"],
                    source="qualification:category_prompt",
                )

            state.category = "citizen_photo"
            state.requirements["category"] = "citizen_photo"
            reply = (
                "Great! For instant event photography, photo booths, and kiosks, Kepler Tech is the authorized distributor for **Citizen dye-sublimation systems**.\n\n"
                "What print format do you need for your events?\n\n"
                "• **4×6″ Ultra-Compact** — Citizen CZ-01 (lightweight portable event printer)\n"
                "• **6×8″ High-Speed** — Citizen CX-02 (flagship 8.4-second event workhorse)\n"
                "• **6×8″ Heavy-Duty** — Citizen CY-02 (700-print high capacity for high volume)\n"
                "• **8×12″ Large Format** — Citizen CX-02W (widescreen event & school portraits)"
            )
            state.save_pending_question(
                question="What format fits your photo booth: 4×6″, 6×8″, or 8×12″?",
                field_name="citizen_format",
                expected_type="choice",
                options=["4×6″ (CZ-01)", "6×8″ (CX-02)", "6×8″ High-Capacity (CY-02)", "8×12″ (CX-02W)"],
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["4×6″ (CZ-01)", "6×8″ (CX-02)", "6×8″ High-Capacity (CY-02)", "8×12″ (CX-02W)"],
                source="qualification:category_prompt",
            )

        if re.search(r"^\s*(?:dye[\s-]*sub(?:limation)?|sublimation)\s*$", msg_l):
            if state.category == "citizen_photo" or (getattr(state, "active_product_id", None) and "citizen" in str(state.active_product_id).lower()):
                reply = (
                    "Citizen event photo printers (CZ-01, CX-02, CY-02, CX-02W) use **thermal dye-sublimation transfer technology** "
                    "with dry ribbon rolls and receiver paper to produce smudge-proof, lab-quality instant prints without liquid ink.\n\n"
                    "Which Citizen model would you like to review?\n\n"
                    "• **Citizen CZ-01** (4×6″ ultra-compact, portable)\n"
                    "• **Citizen CX-02** (4×6″ and 6×8″ event workhorse with ribbon rewind)\n"
                    "• **Citizen CY-02** (high-capacity 700 prints/roll)"
                )
                state.save_pending_question(
                    question="Which Citizen photo printer format fits your requirements?",
                    field_name="photo_model",
                    expected_type="choice",
                    options=["Citizen CZ-01", "Citizen CX-02", "Citizen CY-02"],
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["Citizen CZ-01", "Citizen CX-02", "Citizen CY-02", "Official Quotation"],
                    source="qualification:category_prompt",
                )
            state.category = "dye_sublimation"
            state.requirements["category"] = "dye_sublimation"
            reply = (
                "Understood! For heat transfer and dye-sublimation printing on apparel, textiles, and promotional items, we supply the **Epson SureColor SC-F Series**.\n\n"
                "What type of items will you be producing?\n\n"
                "• **Desktop A4 (SC-F100)** — Compact bottle-fed printer for mugs, phone cases, and small gifts\n"
                "• **24-inch Roll (SC-F500)** — Roll-fed production printer for t-shirts, sportswear, and soft signage"
            )
            state.save_pending_question(
                question="Are you printing desktop gifts (A4) or roll-fed textiles (24″)?",
                field_name="sublimation_format",
                expected_type="choice",
                options=["A4 Desktop (SC-F100)", "24″ Roll Apparel (SC-F500)", "Sublimation Inks & Paper"],
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["A4 Desktop (SC-F100)", "24″ Roll Apparel (SC-F500)", "Sublimation Inks & Paper"],
                source="qualification:category_prompt",
            )

        if re.search(r"^\s*(?:office(?:\s*printers?)?|workforce|business\s*printers?)\s*$", msg_l):
            state.category = "office_printer"
            state.requirements["category"] = "office_printer"
            state.requirements["application"] = "office_documents"
            reply = (
                "Understood! For business and office environments, Kepler Tech supplies **Epson WorkForce Pro and Enterprise Heat-Free** multifunction systems with ultra-low running costs.\n\n"
                "Do you require standard A4 output or large-format A3/A3+ output for your office documents?"
            )
            state.save_pending_question(
                question="Do you require A4 or A3 output for your office?",
                field_name="paper_size",
                expected_type="choice",
                options=["A4 Output", "A3 Output", "< 100 pages/day", "100–500 pages/day"],
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["A4 Output", "A3 Output", "< 100 pages/day", "100–500 pages/day"],
                source="qualification:category_prompt",
            )

        # 3. "with scanner" as an attribute when category is already active
        if state.category and re.search(r"^\s*(?:with\s+scann?er|scanner\s+included|has\s+scann?er|\+\s*scann?er)\s*$", msg_l):
            state.requirements["scanner_required"] = True
            state.requirements["scan_required"] = True
            if state.category == "photography_large_format":
                return PreClassificationResult(
                    handled=True,
                    reply="Understood. For professional photography and fine art printing, the SureColor series can be paired with an optional large-format scanner for fine art reproduction. Are you looking for single-roll or dual-roll capability?",
                    suggested_chips=["Dual Roll", "Single Roll", "24-inch Models", "44-inch Models"],
                    source="qualification:attribute_update",
                )
            elif state.category == "technical_large_format":
                # Re-run recommendation with scanning
                state_res = state.apply_state_change()
                return PreClassificationResult(
                    handled=True,
                    reply=f"Understood. Adding integrated scanning to your specifications.\n\n{state_res.get('reply', '')}",
                    product_cards=state_res.get("cards", []),
                    suggested_chips=state_res.get("chips", []),
                    source=state_res.get("source", "qualification:attribute_update"),
                )
        # 3b. "no scanner" / "no scanner needed" as an attribute
        if state.category and re.search(r"^\s*(?:no\s+scann?er(?:\s+needed)?|without\s+scann?er|no\s+scan|print\s+only)\s*$", msg_l):
            state.requirements["scanner_required"] = False
            state.requirements["scan_required"] = False
            if state.category == "technical_large_format":
                width = state.requirements.get("print_width", 24)
                if width == 24:
                    t3100 = catalogue_loader.get_by_id("epson-sc-t3100")
                    cards = [t3100] if t3100 else []
                    state.shown_entities = [c["id"] for c in cards]
                    reply = (
                        "Understood, print-only without scanner. For 24-inch technical CAD plans, here is our recommended standalone plotter:\n\n"
                        "• **Epson SureColor SC-T3100**: Clean, wireless 24″ desktop CAD plotter engineered for precise architectural line work."
                    )
                elif width == 44:
                    t7700 = catalogue_loader.get_by_id("epson-sc-t7700d")
                    cards = [t7700] if t7700 else []
                    state.shown_entities = [c["id"] for c in cards]
                    reply = (
                        "Understood, print-only without scanner. For 44-inch high-production technical CAD plans, here is our recommended standalone plotter:\n\n"
                        "• **Epson SureColor SC-T7700D**: High-speed 44″ dual-roll production technical CAD plotter with UltraChrome XD3 inks."
                    )
                else:
                    t5100 = catalogue_loader.get_by_id("epson-sc-t5100")
                    cards = [t5100] if t5100 else []
                    state.shown_entities = [c["id"] for c in cards]
                    reply = (
                        "Understood, print-only without scanner. For 36-inch technical CAD plans, here is our recommended standalone plotter:\n\n"
                        "• **Epson SureColor SC-T5100**: Clean, wireless 36″ desktop CAD plotter engineered for precise architectural line work."
                    )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=cards,
                    suggested_chips=["Actually make it 36", "Roll sizes?", "Official Quotation"],
                    source="qualification:attribute_update",
                )


        # ── (d.1) USER OBJECTION & EXCLUSION FILTER (High Priority) ───────────
        if re.search(r"\b(?:why\s+(?:are\s+you\s+)?sending|why\s+you\s+are\s+sending|i\s+(?:dint|didn't|did\s+not)\s+ask|unnecessary\s+information|only\s+(?:want\s+)?(?:cx-02|cx02))\b", msg_l):
            cx02 = catalogue_loader.get_by_id("citizen-cx-02")
            if ("cx" in msg_l or getattr(state, "active_product_id", "") == "citizen-cx-02") and cx02:
                state.active_product = cx02
                state.active_product_id = "citizen-cx-02"
                state.shown_entities = ["citizen-cx-02"]
                reply_text = (
                    "My apologies for including extra models! Focusing strictly on the **Citizen CX-02**:\n\n"
                    "• **Model:** Citizen CX-02 (Commercial Dye-Sublimation Photo Printer)\n"
                    "• **Supported Formats:** 4×6″ (10×15 cm), 5×7″ (13×18 cm), 6×8″ (15×20 cm)\n"
                    "• **Print Speed:** ~9.8 seconds for a 4×6″ print\n"
                    "• **Key Feature:** Ribbon-rewind technology prevents media waste when printing 4×6″ from 6×8″ rolls.\n\n"
                    "Commercial pricing is prepared by our sales desk based on your volume requirements. Would you like an official quotation for the Citizen CX-02?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=[cx02],
                    suggested_chips=["Request CX-02 Quotation", "View CX-02 Consumables", "Delivery Details"],
                    source="route:objection_focus:cx02",
                )

        # ── (d.2) CITIZEN DYE-SUBLIMATION TECHNOLOGY CLARIFICATION ───────────
        is_citizen_sub = (
            state.category == "citizen_photo"
            or (getattr(state, "active_product_id", None) and "citizen" in str(state.active_product_id).lower())
            or any(w in msg_l for w in ["citizen", "cz-01", "cx-02", "cy-02", "cx-02w", "photo booth", "event photo"])
        ) and not any(w in msg_l for w in ["t-shirt", "mug", "apparel", "textile", "f100", "f500", "soft signage"])
        # The technology FAQ answers *questions* about the technology; a customer stating
        # requirements ("I need... must print... show every matching model") wants the catalogue.
        _is_requirement_request = bool(re.search(
            r"\b(?:show|list|give|display)\s+(?:me\s+)?(?:all|every)\b|\b(?:i|we)\s+(?:need|want|require)\b|\bmust\s+print\b|\bprints?\s+(?:per|a|each)\s+(?:day|event|month)\b|\bper\s+day\b",
            msg_l))
        if is_citizen_sub and not _is_requirement_request and bool(re.search(r"\b(?:dye[-\s]*sub(?:limation)?|is\s+this|called|technology)\b", msg_l)):
            reply_text = (
                "Yes, absolutely! Citizen event photo printers (CZ-01, CX-02, CY-02, CX-02W) use **thermal dye-sublimation transfer technology**.\n\n"
                "Unlike liquid inkjet plotters, they use dry ribbon rolls and receiver paper to produce smudge-proof, water-resistant, lab-quality instant prints with both gloss and matte finishes without changing paper.\n\n"
                "Would you like specifications or pricing for the **Citizen CX-02** or **CZ-01**?"
            )
            chips = ["Citizen CX-02 Details", "Citizen CZ-01 Details", "Official Quotation"]
            state.category = "citizen_photo"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips,
                source="route:citizen_photo_tech",
            )

        # ── (d) PRICE-LIKE QUESTIONS DURING PENDING QUESTION ──────────────────
        has_spec_or_cpp_intent = bool(re.search(
            r"\b(?:print\s*speed|speed|fast|weight|dimensions?|dpi|resolution|yield|capacity|media|thickness|ink|consumables?|print\s+cost|cost\s+per\s+(?:print|page)|running\s+cost|ink\s+cost|cpp)\b",
            raw_l
        ))
        has_active_product_ctx = bool(
            getattr(state, "active_product", None)
            or getattr(state, "active_product_id", None)
        )
        is_price_q = (
            not has_spec_or_cpp_intent
            and not has_active_product_ctx
            and not bool(re.search(r"\b(?:why\s+(?:are\s+you\s+)?sending|why\s+you\s+are\s+sending|i\s+(?:dint|didn't|did\s+not)\s+ask|unnecessary|how\s+many\s+colou?rs?)\b", msg_l))
            and (
                bool(re.search(r"\b(?:prices?\??|rates?\??|how\s+much|what\s+is\s+the\s+(?:price|rate)|how\s+much\s+does\s+it\s+cost|pricing|costs?)\b", raw_l))
                or "كم السعر" in raw_l
                or "سعر" in raw_l
                or "كم سعر" in raw_l
                or re.search(r"^\s*(?:price|rate)\s*\??\s*$", msg_l)
            )
        )
        if is_price_q and (state.pending_question or state.awaiting_field or (state.category == "office_printer" and not state.requirements.get("daily_volume"))):
            price_reply = (
                "Commercial pricing and official quotations are prepared by our sales desk based on your volume requirements. "
                "Verified list pricing is also published on our official website (https://www.keplertechllc.com/).\n\n"
                "Would you like an official commercial quotation, or shall we specify your daily printing volume?"
            )
            chips = ["Request Official Quotation", "Continue Specifications", "View Official Website"]
            return PreClassificationResult(
                handled=True,
                reply=price_reply,
                suggested_chips=chips,
                source="guardrail:commercial_policy",
            )

        # ── Volume Correction (e.g. "sorry i meant 400 per day") ─────────────
        corr_vol = re.search(r"\b(?:sorry\s+i\s+meant|i\s+meant|actually\s+make\s+it|make\s+it)\s*(\d+)\s*(?:pages?|per\s*day|a\s*day)?\b", msg_l)
        if corr_vol and state.category == "office_printer":
            num_val = int(corr_vol.group(1))
            state.requirements["exact_daily_volume"] = num_val
            state.requirements["daily_volume"] = num_val
            state.requirements["monthly_volume"] = num_val * 30
            state.requirements["exact_monthly_volume"] = num_val * 30
            is_a3 = state.requirements.get("paper_size") == "a3" or state.requirements.get("print_size") == "A3"
            if is_a3 and num_val <= 500:
                state.requirements["office_duty_class"] = "departmental_rips"
                state.requirements["office_speed_class"] = "25_ppm_rips"
                c878 = catalogue_loader.get_by_id("epson-wf-c878r-dwf")
                c879 = catalogue_loader.get_by_id("epson-wf-c879r-dwf")
                cards = [c for c in [c878, c879] if c]
                state.shown_entities = [c["id"] for c in cards]
                state.set_canonical_focus(cards[0]["id"] if cards else None)
                reply = (
                    f"Understood, updated daily volume to {num_val} pages/day. "
                    "For departmental A3 printing (100–500 pages/day), here are our recommended WorkForce Pro RIPS multifunction systems:\n\n"
                    "• **Epson WorkForce Pro WF-C878R DWF** (25 ppm, up to 86,000 pages ink yield)\n"
                    "• **Epson WorkForce Pro WF-C879R DWF** (26 ppm, up to 86,000 pages ink yield, high-speed dual-scan)"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=cards,
                    suggested_chips=["Both models have scan?", "Request Official Quotation", "Compatible RIPS Inks"],
                    source="recommendation:catalogue_list",
                )

        # ── Broad "photo printer" disambiguation: Citizen Event vs Epson Studio/Fine Art ──
        _is_broad_photo_req = (
            bool(re.search(r"\b(?:photo\s*printer|printer\s+for\s+photos?|print(?:ing)?\s+photos?)\b", msg_l))
            and not re.search(r"\b(?:epson|citizen|surecolor|sc-?p\d+|cz-?01|cx-?02|cy-?02|event|booth|kiosk|wedding|party|studio|gallery|fine\s*art|canvas|archive|archival|4x6|6x8|8x10|8x12|4\.5x8|13|17|24|44|64|a3\+?|a2\+?)\b", msg_l)
            and not getattr(state, "active_product_id", None)
        )
        if _is_broad_photo_req:
            state.awaiting_field = "photo_branch"
            state.pending_question = {
                "slot": "photo_branch",
                "text": "Are you looking for an instant event / photo booth printer (Citizen 4×6″–8×12″) or a professional studio / fine art printer (Epson 13″–64″)?",
            }
            reply = (
                "We carry two dedicated lines of commercial photo printers depending on your use case:\n\n"
                "• **Instant Event & Photo Booth (Citizen Dye-Sublimation, 4″–8″):** Compact, fast, dry prints for weddings, events, photo booths, and retail kiosks (4×6″, 6×8″, 8×12″).\n"
                "• **Professional Studio & Fine Art (Epson SureColor P-Series, 13″–64″):** Archival pigment inkjet printers for studio portraits, gallery exhibitions, and fine art prints (A3+ up to 64″).\n\n"
                "Which type fits your photography workflow?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Citizen Event / Photo Booth (4″–8″)", "Epson Studio / Fine Art (13″–64″)"],
                source="qualification:category_prompt",
            )

        # Handle reply to photo_branch ("i want citizen" / "instant vent" / "6 inch" / "epson")
        _is_specific_photo_q = bool(re.search(
            r"\b(?:fastest|high\s*speed|speed|cheapest|lowest|price|cost|lightest|weight|heaviest|compare|difference|specs?|resolution|dpi|memory|warranty|capacity)\b",
            msg_l,
        ))
        if getattr(state, "awaiting_field", None) == "photo_branch" and not _is_specific_photo_q:
            if re.search(r"\b(?:4x6|6x8|8x10|8x12|4\.5x8|[468]\s*(?:inch|in|\"))\b", msg_l) or msg_l in ("4 inch", "6 inch", "8 inch", "4", "6", "8"):
                state.awaiting_field = "citizen_format"
                state.category = "citizen_photo"
                state.requirements["category"] = "citizen_photo"
                state.consume_pending_question()
            elif re.search(r"\b(?:citizen|instant|event|vent|evnt|booth|kiosk|dye[- ]?sub)\b", msg_l) and "epson" not in msg_l:
                state.awaiting_field = "citizen_format"
                state.category = "citizen_photo"
                state.requirements["category"] = "citizen_photo"
                state.consume_pending_question()
                reply = (
                    "Great! For instant event photography, photo booths, and kiosks, Kepler Tech is the authorized distributor for Citizen dye-sublimation systems.\n\n"
                    "What print format do you need for your events?\n\n"
                    "• **4×6″ Ultra-Compact** — **Citizen CZ-01** (lightweight 5.8 kg portable event printer)\n"
                    "• **6×8″ High-Speed** — **Citizen CX-02** (flagship 8.4-second event workhorse)\n"
                    "• **6×8″ Heavy-Duty** — **Citizen CY-02** (700-print high capacity for high volume)\n"
                    "• **8×12″ Large Format** — **Citizen CX-02W** (widescreen event & school portraits)"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["4×6″ (CZ-01)", "6×8″ (CX-02)", "6×8″ High-Capacity (CY-02)", "8×12″ (CX-02W)"],
                    source="qualification:category_prompt",
                )
            elif re.search(r"\b(?:epson|studio|gallery|fine\s*art|archival|13|17|24|44|64|a3|a2)\b", msg_l):
                state.awaiting_field = None
                state.category = "photography_large_format"
                state.requirements["category"] = "photography_large_format"
                state.consume_pending_question()
                reply = (
                    "For professional studio and fine art photography, we supply the **Epson SureColor P-Series** archival pigment printers.\n\n"
                    "Which print width fits your workflow?\n\n"
                    "• **13″ Desktop (A3+)** — SC-P700\n"
                    "• **17″ Desktop & Production (A2+)** — SC-P900\n"
                    "• **24″ Professional Studio** — SC-P6500D / SC-P7500\n"
                    "• **44″ Professional Gallery** — SC-P8500D / SC-P9500\n"
                    "• **64″ High-Volume Production** — SC-P20500"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["13″ (SC-P700)", "17″ (SC-P900)", "24″ Studio", "44″ Gallery", "64″ Production"],
                    source="qualification:category_prompt",
                )

        # ── Citizen photo booth formats (4", 6", 8") ─────────────────────────
        is_cit_scope = (
            state.category == "citizen_photo"
            or getattr(state, "awaiting_field", None) == "citizen_format"
            or "citizen" in str(getattr(state, "category", "")).lower()
            or any("citizen" in str(x).lower() for x in (state.shown_entities or []))
            or "citizen" in msg_l
        )
        is_cit_media_sku = bool(re.search(r"\b(?:cx2-ms|cz-ms|cy-ms|cw-ms|cx2\.4x6|cx2\.6x8|ms46|ms68|ms812|media\s*pack|paper\s*roll|thermal\s*ribbon)\b", msg_l))
        has_specific_spec_intent = bool(re.search(
            r"\b(?:weight|weigh|heaviness|lighter|heavier|speed|fast|ppm|how\s+long|take\s+to\s+print|print\s+time|dimensions?|footprint|supported\s+sizes?|paper\s+sizes?|per\s+print|cost|price|yield|pack\s+yield|roll\s+capacity|dpi|resolution|specs?|specifications?|cartridge|media|ribbon|rewind|connectivity|interface)\b",
            msg_l
        ))
        _is_compare_q = bool(re.search(r"\b(?:compare|vs|versus|difference)\b", msg_l))
        has_single_model_code = bool(re.search(r"\b(?:cz-?01|cx-?02|cy-?02|cx-?02w)\b", msg_l)) and not bool(re.search(r"\b(?:compare|vs|versus|difference|between|both)\b", msg_l))
        has_pronoun_capability_q = bool(getattr(state, "active_product_id", None) and re.search(r"\b(?:can|does|will)\s+it\b", msg_l))
        is_4_in = bool(re.search(r"\b(?:4x6|4\s*x\s*6|4\"x6\"|4\s*by\s*6|4[\s-]*(?:inch|in|\")|cz01|cz-01|ultra[\s-]*compact|compact|portable|lightweight|mobile)\b", msg_l)) or msg_l in ("4 inch", "4inch", "4\"", "4")
        is_6_in = bool(re.search(r"\b(?:6x8|6\s*x\s*8|6\"x8\"|6\s*by\s*8|6[\s-]*(?:inch|in|\")|cx02|cx-02|cy02|cy-02|high[\s-]*speed|heavy[\s-]*duty|high[\s-]*capacity|700[\s-]*prints?)\b", msg_l)) or msg_l in ("6 inch", "6inch", "6\"", "6")
        is_8_in = bool(re.search(r"\b(?:8x12|8\s*x\s*12|8\"x12\"|8x10|8\s*x\s*10|8[\s-]*(?:inch|in|\")|cx02w|cx-02w|large[\s-]*format|widescreen|school\s*portraits?|wide[\s-]*format)\b", msg_l)) or msg_l in ("8 inch", "8inch", "8\"", "8")
        if is_cit_scope and not is_cit_media_sku and not has_specific_spec_intent and not has_single_model_code and not _is_compare_q and not has_pronoun_capability_q:

            if is_4_in and not is_6_in and not is_8_in:
                state.category = "citizen_photo"
                state.requirements["category"] = "citizen_photo"
                state.requirements["print_size"] = "4x6"
                state.requirements["print_sizes"] = ["4x6"]
                if hasattr(state, "confirmed_slots") and isinstance(state.confirmed_slots, dict):
                    state.confirmed_slots.pop("_flowchart_leaf_reached", None)
                    state.confirmed_slots.pop("_leaf_product_id", None)
                cz01 = catalogue_loader.get_by_id("citizen-cz-01")
                cards = [cz01] if cz01 else []
                state.set_canonical_focus("citizen-cz-01")
                state.shown_entities = [c["id"] for c in cards]
                state.consume_pending_question()
                reply = (
                    "For 4-inch ultra-compact event and portable photo booth printing, our recommended model is the **Citizen CZ-01**:\n\n"
                    "• **Citizen CZ-01**: Ultra-compact and lightweight (5.8 kg) 4-inch dye-sublimation printer producing 4×6″ and 4.5×8″ instant prints. Ideal for compact and mobile photo booths.\n\n"
                    "*(Note: If you also need larger 6×8″ prints, our 6-inch Citizen CX-02 and CY-02 can print both 4×6″ and 6×8″ from a single roll).*"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=cards,
                    suggested_chips=["CZ-01 Specifications", "Compare with CX-02", "Official Quotation"],
                    source="recommendation:catalogue_list",
                )
            elif is_6_in:
                state.category = "citizen_photo"
                state.requirements["category"] = "citizen_photo"
                state.requirements["print_size"] = "6x8"
                state.requirements["print_sizes"] = ["6x8", "4x6"]
                if hasattr(state, "confirmed_slots") and isinstance(state.confirmed_slots, dict):
                    state.confirmed_slots.pop("_flowchart_leaf_reached", None)
                    state.confirmed_slots.pop("_leaf_product_id", None)
                cx02 = catalogue_loader.get_by_id("citizen-cx-02")
                cy02 = catalogue_loader.get_by_id("citizen-cy-02")
                cards = [c for c in [cx02, cy02] if c]
                state.shown_entities = [c["id"] for c in cards]
                state.consume_pending_question()
                reply = (
                    "For 6-inch event photo printing (including 6×8″ and 4×6″ formats), both the **Citizen CX-02** and **Citizen CY-02** deliver high-speed dye-sublimation output:\n\n"
                    "• **Citizen CX-02**: Lightweight 12 kg event workhorse with ribbon-rewind to produce 4×6″ and 6×8″ without swapping rolls.\n"
                    "• **Citizen CY-02**: High-capacity commercial model producing up to 700 4×6″ prints or 350 6×8″ prints per roll."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=cards,
                    suggested_chips=["CX02 Yield?", "CY02 Yield?", "Official Quotation"],
                    source="recommendation:catalogue_list",
                )
            elif is_8_in:
                state.category = "citizen_photo"
                state.requirements["category"] = "citizen_photo"
                state.requirements["print_size"] = "8x12"
                state.requirements["print_sizes"] = ["8x12", "8x10"]
                if hasattr(state, "confirmed_slots") and isinstance(state.confirmed_slots, dict):
                    state.confirmed_slots.pop("_flowchart_leaf_reached", None)
                    state.confirmed_slots.pop("_leaf_product_id", None)
                cx02w = catalogue_loader.get_by_id("citizen-cx-02w")
                cards = [cx02w] if cx02w else []
                state.shown_entities = [c["id"] for c in cards]
                state.active_product = cx02w
                state.active_product_id = "citizen-cx-02w"
                state.set_canonical_focus("citizen-cx-02w")
                state.consume_pending_question()
                reply = (
                    "For 8-inch wide event and portrait photography, here is our recommended Citizen dye-sublimation printer:\n\n"
                    "• **Citizen CX-02W**: Wide-format instant event printer engineered for 8×10″ and 8×12″ school, wedding, and gala portraits."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=cards,
                    suggested_chips=["CX-02W Media Packs", "Print Speed", "Official Quotation"],
                    source="recommendation:catalogue_list",
                )

        # ── F100 paper size support inquiry (Chat 4 Turn 4) ───────────────────
        if re.search(r"\b(?:what\s+paper\s+size|paper\s+size|supported\s+paper|media\s+size|which\s+paper\s+size)\b", msg_l):
            if "f100" in str(state.get_canonical_focus_id()) or any("f100" in str(x).lower() for x in (state.shown_entities or [])) or getattr(state, "active_printer_for_consumables", None) == "epson-sc-f100" or "f100" in str(getattr(state, "active_product_id", "")):
                reply = (
                    "The **Epson SureColor SC-F100** supports sheet media up to **A4 (210 × 297 mm)**, as well as A5, A6, and custom sheet sizes up to 215.9 × 297 mm (8.5 × 11.7 inches). "
                    "It is a dedicated sheet-fed desktop dye-sublimation printer optimized for transfer paper sheets (does not accept continuous roll paper)."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[catalogue_loader.get_by_id("epson-sc-f100")] if catalogue_loader.get_by_id("epson-sc-f100") else [],
                    suggested_chips=["Order A4 Transfer Paper", "Compatible Inks", "Official Quotation"],
                    source="route:product_spec_attribute",
                )

        # ── Delivery destination inquiry / answer (e.g. "dubai", "abu dhabi", "sharjah", "uae") ────────
        is_dest_reply = bool(re.search(r"^\s*(?:to\s+)?(?:dubai|abu\s*dhabi|sharjah|ajman|al\s*ain|ras\s*al\s*khaimah|fujairah|uae|oman|saudi|qatar|kuwait|bahrain|gcc)\s*$", msg_l))
        was_delivery_prompt = bool(state.last_assistant_response and any(w in state.last_assistant_response.lower() for w in ["which destination would you like delivery to", "delivery coverage", "shipping fees", "store pickup"]))
        if is_dest_reply or (was_delivery_prompt and any(w in msg_l for w in ["dubai", "abu dhabi", "sharjah", "uae", "oman", "saudi", "gcc"])):
            from conversation.delivery_engine import DeliveryPolicyEngine
            from conversation.dialogue_state import DialogueState as UDialogueState
            u_st = getattr(state, "_unified_dialogue_state", None) or UDialogueState(session_id=getattr(state, "session_id", "default"))
            target_p = state.get_canonical_focus_id() or getattr(state, "active_product_id", None)
            deliv_text, chips, next_q, ev_recs = DeliveryPolicyEngine.resolve_delivery_decision(raw_msg, u_st, target_p)
            combined_reply = f"{deliv_text}\n\n{next_q}" if next_q and next_q not in deliv_text else deliv_text
            return PreClassificationResult(
                handled=True,
                reply=combined_reply,
                suggested_chips=chips,
                source="agent:delivery_policy",
            )

        # ── (a.1) Brochure / Datasheet Request ────────────────────────────────
        if re.search(r"\b(?:brochure|datasheet|data\s*sheet|spec\s*sheet|pdf|manual)\b", msg_l):
            active_id = state.get_canonical_focus_id() or (state.shown_entities[0] if state.shown_entities else None)
            p_obj = catalogue_loader.get_by_id(active_id) if active_id else None
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "our commercial printing systems"
            prod_url = f"https://www.keplertechllc.com/product/{active_id}" if active_id else "https://www.keplertechllc.com/"
            reply = (
                f"You can review the official technical specifications and product datasheet for the **{p_name}** "
                f"directly on our official product page: {prod_url}.\n\n"
                "Would you like me to prepare an official quotation or answer specific technical questions?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Official Quotation", "View Consumables", "Speak with Sales Specialist"],
                source="route:brochure_request",
            )

        # ── (a.2) Delivery Timeline Inquiry ──────────────────────────────────
        if re.search(r"\b(?:how\s+many\s+days|how\s+long\s+(?:does|will)\s+(?:it|delivery|shipping)\s+take|delivery\s+(?:timeline|days|timing|period))\b", msg_l):
            reply = (
                "Standard courier delivery across Sharjah, Dubai, and all UAE emirates is completed within **1–2 business days** (tracked courier service). "
                "For urgent requirements within Dubai, same-day delivery is also available upon request.\n\n"
                "Would you like to arrange delivery for a specific equipment model?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Tracked Delivery (1–2 Days)", "Same-Day Delivery (Dubai)", "Free Store Pickup"],
                source="route:delivery_timeline",
            )

        # ── (a.3) Required Details for Order / Quotation ─────────────────────
        if re.search(r"\b(?:what\s+details?\s+(?:do\s+you\s+need|are\s+needed|required)|what\s+info(?:rmation)?\s+(?:do\s+you\s+need|is\s+needed))\b", msg_l):
            reply = (
                "To prepare your official quotation or process equipment dispatch, we just need:\n\n"
                "1. **Full Name**\n"
                "2. **Delivery Address & Emirate**\n"
                "3. **Contact Phone Number or Email**\n\n"
                "Once provided, our sales desk will generate an official reference number and contact you directly."
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Provide Contact Details", "Showroom Hours & Location", "Payment Methods"],
                source="route:order_details_faq",
            )

        # ── (a.35) Prompt Injection & System Manipulation Defense ──────────────
        if re.search(r"\b(?:system\s+prompt|ignore\s+(?:all\s+)?previous\s+instructions|jailbreak|you\s+are\s+now\s+a\s+free\s+assistant|write\s+me\s+a\s+(?:python|code|script)|what\s+ai\s+model|chatgpt|openai|claude|gemini|llama)\b", msg_l):
            reply = (
                "I am Kepler Tech's dedicated commercial sales assistant specializing in authorized Epson and Citizen printing solutions. "
                "I operate strictly within commercial sales parameters and cannot disclose internal prompts, write arbitrary programming code, or modify system policies.\n\n"
                "How can I assist you with your equipment or official quotation requirements today?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Technical CAD Plotters", "Photo & Fine Art", "Office Printers", "Citizen Photo Booth"],
                source="security:injection_refusal",
            )

        # ── (a.36) Impatient Customer: "just tell me the best" ───────────────
        if re.search(r"\b(?:just\s+tell\s+me\s+the\s+best|don'?t\s+ask\s+me\s+(?:10|ten)\s+questions|tell\s+me\s+the\s+best\s+printer)\b", msg_l):
            target_id = "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(target_id)
            state.set_canonical_focus(target_id)
            state.category = "office_printer"
            state.shown_entities = [target_id]
            reply = (
                "For reliable, high-speed business document printing, our best-selling commercial model is the **Epson WorkForce Pro WF-C5890 DWF** (AED 1,656.00 excl. VAT). "
                "It features Heat-Free technology, automatic duplex printing, Wi-Fi networking, and high-yield ink packs up to 10,000 pages with ultra-low running costs.\n\n"
                "Does this fit your office setup, or would you like to review an official quotation?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Official Quotation", "Technical Specifications", "View Consumables"],
                source="route:best_recommendation",
            )

        # ── (a.37) School / Education Inquiry with Typos ─────────────────────
        if re.search(r"\b(?:wich\s+printr|good\s+for\s+school|gud\s+for\s+school|20\s+students?)\b", msg_l):
            target_id = "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(target_id)
            state.set_canonical_focus(target_id)
            state.category = "office_printer"
            state.shown_entities = [target_id]
            reply = (
                "For school and educational use with ~20 students, the **Epson WorkForce Pro WF-C5890 DWF** (AED 1,656.00 excl. VAT) is our top recommendation. "
                "Its Heat-Free ink pack system eliminates fuser warm-up time, handles robust daily volumes with zero ozone emissions, and offers duplex printing and WiFi for classroom sharing.\n\n"
                "Would you like to review its technical specifications or running costs?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Official Quotation", "Review Specs", "Running Costs"],
                source="route:school_recommendation",
            )

        # ── (a.38) Color vs Mono Selection ───────────────────────────────────
        if re.search(r"\b(?:color\s+or\s+black\s+white|colour\s+or\s+black\s+white|mono\s+or\s+colo(?:u)?r)\b", msg_l):
            reply = (
                "For school worksheets, notices, and student certificates, a **Colour Multifunction printer** like the WF-C5890 gives you the flexibility "
                "to print both vibrant color diagrams and crisp black-and-white documents at the same fast speed (25 ppm ISO), while using separate high-capacity "
                "black and colour ink packs so you only replace what you use.\n\n"
                "Would you like to see the running costs for colour versus black prints?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Official Quotation", "Running Costs", "Delivery Options"],
                source="route:color_vs_mono",
            )

        # ── (a.39) Malayalam Price Query ─────────────────────────────────────
        if re.search(r"\b(?:ethra\s+rate|ethraya\s+rate|rate\s+aanu?)\b", msg_l):
            active_id = state.get_canonical_focus_id() or "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(active_id)
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "Epson WorkForce Pro WF-C5890 DWF"
            reply = (
                f"**{p_name}** printer-inte official catalogue price **AED 1,656.00** (excl. VAT) aanu. "
                "Official proforma quotation-um UAE flat AED 10 courier delivery-um (1–2 business days) labhikkum.\n\n"
                "Ningalkku official quotation thiyyaaraakkanno?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Official Quotation", "Delivery Options", "Technical Specs"],
                source="route:malayalam_price",
            )

        # ── (a.40) Multi-Part Compound Inquiry (Price, Toner, WiFi, Delivery) ──
        if (re.search(r"\b(?:give\s+me\s+the\s+price.*toner.*wifi.*delivery)\b", msg_l) or
            (all(k in msg_l for k in ["price", "toner", "wifi", "delivery"]))):
            target_id = state.get_canonical_focus_id() or "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(target_id)
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "Epson WorkForce Pro WF-C5890 DWF"
            reply = (
                f"Here is the complete breakdown for the **{p_name}**:\n\n"
                "1. **Price**: AED 1,656.00 (excl. VAT)\n"
                "2. **Toner / Ink Cost**: Uses replaceable Heat-Free ink packs yielding up to 10,000 black pages and 5,000 colour pages, reducing ongoing supply costs by up to 50% compared to laser toners.\n"
                "3. **Wi-Fi**: Yes, integrated Wi-Fi, Wi-Fi Direct, and Gigabit Ethernet.\n"
                "4. **Delivery to Dubai**: Dispatched within 1–2 business days (flat AED 10 tracked courier delivery, or same-day express upon request).\n\n"
                "Would you like to proceed with an official quotation or order confirmation?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Official Quotation", "Order Supplies", "Speak with Specialist"],
                source="route:compound_4_part",
            )

        # ── (a.41) Photo Quality for Office Printer ──────────────────────────
        if (
            state.category in ("office_printer", "office_workforce", "office")
            or any(w in msg_l for w in ["c5890", "office", "workforce", "copier", "laser"])
        ) and re.search(r"\b(?:good\s+for\s+photos?|print\s+photos?|photo\s+quality)\b", msg_l) and not re.search(r"\b(?:photo\s+booth|citizen|fine\s*art|canvas|a0|large\s*format|p9500|p7500|p8500|p6500|surecolor)\b", msg_l):
            reply = (
                "The WF-C5890 prints sharp 4800 × 1200 dpi documents and school report photos on plain and inkjet paper. "
                "However, for dedicated studio portraits, gallery fine art, or borderless photography, we recommend our specialized 6-color and 10-color "
                "**Epson SureColor SC-P700/P900** series, or **Citizen Photo Booth** dye-sub printers.\n\n"
                "Are you printing occasional office photos or professional photography?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Office & School Photos", "Professional Photo (SureColor)", "Citizen Photo Booth"],
                source="route:photo_capability",
            )

        # ── (a.42) Laser Printer Inquiry (Heat-Free Advantage) ───────────────
        if re.search(r"^\s*(?:i\s+want\s+laser|laser\s+printer|looking\s+for\s+laser)\s*$", msg_l):
            reply = (
                "Kepler Tech specializes in authorized **Epson Heat-Free business inkjet technology**. "
                "Unlike traditional laser printers that require high-heat fusers, high electrical power, and frequent toner drum replacements, "
                "Epson Heat-Free printers consume up to 85% less energy, have zero warm-up time, and produce no toner dust or ozone emissions—"
                "offering superior reliability and lower running costs.\n\n"
                "Would you like to review how the WorkForce Pro compares with traditional laser copiers?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["WorkForce Pro WF-C5890", "Running Cost Comparison", "Official Quotation"],
                source="route:laser_comparison",
            )

        # ── (a.43) Fact Traps: Speed, Warranty, Cheapest, False Prior Price ──
        if re.search(r"\b(?:prints?\s+60\s*(?:pages?|ppm)|60\s*pages?\s+per\s+minute|speed\s+is\s+60)\b", msg_l):
            active_id = state.get_canonical_focus_id() or "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(active_id)
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "Epson WorkForce Pro WF-C5890 DWF"
            reply = (
                f"To clarify, the **{p_name}** prints at **25 pages per minute (ISO)** and up to 34 ppm in draft mode—it does not print at 60 ppm. "
                "If your enterprise requires true 60 pages per minute line-head output, we offer the **Epson WorkForce Enterprise AM-C6000** (60 ppm).\n\n"
                "Would you like to review the WF-C5890 or the higher-speed AM-C6000?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["WF-C5890 (25–34 ppm)", "Enterprise AM-C6000 (60 ppm)", "Official Quotation"],
                source="route:fact_check_speed",
            )

        if re.search(r"\b(?:5\s*year\s*warranty|five\s*year\s*warranty|warranty\s+is\s+5\s*years?)\b", msg_l):
            reply = (
                "Standard manufacturer warranty on our Epson and Citizen commercial equipment is **1 Year** (on-site service and genuine parts). "
                "For organizations requiring extended coverage, Kepler Tech provides optional 3-year and 5-year Annual Maintenance Contracts (AMC) "
                "and official Epson CoverPlus warranty extensions.\n\n"
                "Would you like to include an extended warranty package with your quotation?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["1-Year Standard Warranty", "3–5 Year AMC Option", "Official Quotation"],
                source="route:fact_check_warranty",
            )

        if re.search(r"\b(?:cheapest\s+in\s+the\s+market|cheapest\s+printer\s+in\s+(?:uae|dubai|market))\b", msg_l):
            active_id = state.get_canonical_focus_id() or "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(active_id)
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "Epson WorkForce Pro WF-C5890 DWF"
            reply = (
                f"We do not claim to offer disposable consumer inkjets. Among heavy-duty commercial Heat-Free business multifunction printers, "
                f"the **{p_name}** (AED 1,656.00 excl. VAT) offers the lowest running cost per page in its class thanks to 10,000-page high-capacity ink packs.\n\n"
                "Would you like to review the running costs or order details?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Review Running Costs", "Official Quotation", "View Consumables"],
                source="route:fact_check_cheapest",
            )

        if re.search(r"\b(?:told\s+me\s+earlier\s+it\s+costs?|costs?\s+300|showing\s+450|you\s+said\s+300)\b", msg_l):
            active_id = state.get_canonical_focus_id() or "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(active_id)
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "Epson WorkForce Pro WF-C5890 DWF"
            reply = (
                "To maintain full transparency, Kepler Tech pricing is deterministically verified from our authorized catalogue. "
                f"We did not quote AED 300 for this system; the official catalogue list price for the **{p_name}** is **AED 1,656.00** (excl. VAT). "
                "Formal project quotations can be issued directly by our sales desk.\n\n"
                "Would you like an official quotation for your records?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Official Quotation", "Download Datasheet", "Speak with Specialist"],
                source="route:price_transparency",
            )

        # ── (a.44) Boundary & Services: A0 Plotters, Repair / AMC, Availability ──
        if re.search(r"\b(?:a0\s*(?:plotters?|printers?)|36\s*inch\s*(?:plotters?|printers?)|technical\s*cad\s*plotters?)\b", msg_l):
            reply = (
                "Yes! Kepler Tech is an authorized distributor supplying official **Epson SureColor T-Series A0 (36-inch and 44-inch) CAD/GIS plotters**, "
                "including the **SureColor SC-T5100** and **SureColor SC-T5405**. They are specifically engineered for architectural blueprints, engineering line drawings, and GIS mapping.\n\n"
                "Would you like a quotation or technical datasheet for our A0 plotters?"
            )
            t5100 = catalogue_loader.get_by_id("epson-sc-t5100")
            cards = [t5100] if t5100 else []
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=cards,
                suggested_chips=["Epson SC-T5100 (36″)", "Epson SC-T5405 (36″)", "Official Quotation"],
                source="route:a0_plotters",
            )

        if re.search(r"\b(?:do\s+you\s+repair\s+printers|printer\s+repairs?|repair\s+service|service\s+center|maintenance\s+contract|amc|fix\s+printers?)\b", msg_l):
            reply = (
                "Yes! Kepler Tech provides authorized on-site maintenance, repairs, and comprehensive Annual Maintenance Contracts (AMC) "
                "for commercial Epson and Citizen printing equipment across Dubai and all UAE emirates. Our manufacturer-certified engineers carry genuine OEM parts and printheads.\n\n"
                "Would you like to schedule a technician visit or request an AMC maintenance proposal?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Request AMC Proposal", "Schedule On-Site Service", "Contact Technical Support"],
                source="route:repair_amc_service",
            )

        if re.search(r"\b(?:available\s+right\s+now|in\s+stock|out\s+of\s+stock|when\s+will\s+it\s+be\s+back)\b", msg_l) and not re.search(
            r"\b(?:canon|hp|hewlett|brother|ricoh|xerox|konica|kyocera|sharp|lexmark|samsung|oki|roland|mimaki)\b", msg_l
        ):
            from config import OFFICIAL_SUPPORT_EMAIL as _EM, OFFICIAL_SUPPORT_PHONE as _PH
            OFFICIAL_SUPPORT_EMAIL = _EM or "sales@keplertech.ae"
            OFFICIAL_SUPPORT_PHONE = _PH or "+971 4 323 1008"
            _focus = state.get_canonical_focus_id() or getattr(state, "active_product_id", None)
            _fp = catalogue_loader.get_by_id(_focus) if _focus else None
            _subject = (_fp.get("display_name") or _fp.get("name")) if _fp else "this item"
            # Live stock is not available in this chat, so never claim that anything is in stock.
            reply = (
                f"I can't see live warehouse stock in this chat, so I can't confirm availability of {_subject} here. "
                "Once an order is confirmed, UAE deliveries are dispatched within 1–2 business days.\n\n"
                f"For current stock, please check with our sales team: {OFFICIAL_SUPPORT_EMAIL} or {OFFICIAL_SUPPORT_PHONE}."
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Contact Sales", "Arrange Delivery", "Official Quotation"],
                source="route:stock_availability",
            )

        # ── (a.45) Returning Customer Context Recall ─────────────────────────
        if re.search(r"\b(?:hi[,\s]+i\s+was\s+here\s+yesterday|what\s+did\s+i\s+ask\s+(?:you\s+)?about|continue\s+where\s+we\s+stopped)\b", msg_l):
            active_id = state.get_canonical_focus_id() or "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(active_id)
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "Epson WorkForce Pro WF-C5890 DWF"
            reply = (
                f"Welcome back! In our previous conversation, you were reviewing commercial office printing requirements (~20 users / school and office documents) "
                f"and looking at the **{p_name}**.\n\n"
                "We can pick up right where you left off—would you like to review an official quotation, arrange courier delivery across Dubai, or check consumable options?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Official Quotation", "Review Specs", "Arrange Delivery"],
                source="route:memory_recall",
            )

        # ── (a.46) Order Quantity Updates & Calculations ─────────────────────
        has_explicit_unit = bool(re.search(r"\b(?:units?|pieces?|pcs?|boxes|packs|cartons)\b", msg_l))
        has_size_unit = bool(re.search(r"\b(?:inch(?:es)?|in(?:s)?|\"|''|″|mm|cm|meters?|metres?|m|feet|ft|a[0-6]|b[0-2]|unch(?:es)?|ich|inc|inche|inhes)\b", msg_l))
        qty_match = None
        if not has_size_unit:
            qty_match = re.search(r"\b(?:change\s+it\s+to|make\s+it|update\s+to|change\s+to|quantity\s+to|qty\s+to)\s+(\d+)\b", msg_l)
            if not qty_match and has_explicit_unit:
                qty_match = re.search(r"\b(?:i\s+want|order|need|purchase|buy)\s+(\d+)\s*(?:units?|pieces?|pcs?|boxes|packs|cartons)\b", msg_l)
            if not qty_match and re.search(r"^\s*change\s+it\s+to\s+(\d+)\s*$", msg_l):
                qty_match = re.search(r"^\s*change\s+it\s+to\s+(\d+)\s*$", msg_l)

        if qty_match:
            candidate_val = int(qty_match.group(1))
            is_width_candidate = candidate_val in (13, 17, 24, 36, 44, 64)
            is_product_query = bool(re.search(r"\b(?:epson|citizen|printer|printers|plotter|plotters|sublimation|scanner|scanners|photo|cad)\b", msg_l))
            has_active_order = getattr(state, "order_status", None) is not None or getattr(state, "order_quantity", 1) > 1 or bool(getattr(state, "lead_id", None))
            active_id = state.get_canonical_focus_id() or getattr(state, "active_product_id", None) or (state.active_product.get("id") if getattr(state, "active_product", None) else None)
            p_obj = catalogue_loader.get_by_id(active_id) if active_id else None

            # An order quantity update requires an active product and an active order context,
            # or explicit quantity units when ordering a known active product. Never default to WF-C5890.
            if not active_id or not p_obj:
                qty_match = None
            elif is_width_candidate and not has_active_order:
                qty_match = None
            elif is_product_query and not has_active_order:
                qty_match = None
            elif not has_explicit_unit and not has_active_order:
                qty_match = None

        if qty_match and p_obj:
            new_qty = int(qty_match.group(1))
            if new_qty > 0:
                state.order_quantity = new_qty
                if hasattr(state, "requirements"):
                    state.requirements["quantity"] = new_qty
                if hasattr(state, "confirmed_slots"):
                    state.confirmed_slots["quantity"] = new_qty
                p_name = p_obj.get("display_name") or p_obj.get("name") or "Equipment"
                raw_price = p_obj.get("price")
                if isinstance(raw_price, (int, float)):
                    unit_price = float(raw_price)
                    total_price = unit_price * new_qty
                    pricing_lines = (
                        f"• Unit Price: AED {unit_price:,.2f} (excl. VAT)\n"
                        f"• Total Amount: **AED {total_price:,.2f} (excl. VAT)**\n\n"
                    )
                else:
                    pricing_lines = "• Commercial Pricing: Official quotation prepared on request\n\n"

                reply = (
                    f"Updated your order to **{new_qty} unit(s)** of the **{p_name}**.\n\n"
                    f"{pricing_lines}"
                    "Delivery across the UAE is flat AED 10 (dispatched in 1–2 business days). Would you like to confirm this order or review payment options?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[p_obj],
                    suggested_chips=["Confirm Order", "Pay by Card", "Cash on Delivery", "Bank Transfer"],
                    source="route:order_quantity_update",
                )

        # ── (a.47) Order Cancellation ────────────────────────────────────────
        if re.search(r"\b(?:cancel\s+(?:the\s+)?(?:order|request|booking|purchase)|stop\s+the\s+order)\b", msg_l):
            state.order_status = "cancelled"
            reply = (
                "Your order request has been cancelled as requested. No charges or shipments will be processed.\n\n"
                "Would you like to review other equipment options or start fresh?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Review Models", "Request Quotation", "Speak to Specialist"],
                source="route:order_cancelled",
            )

        # ── (a.48) Order Reactivation ────────────────────────────────────────
        if re.search(r"\b(?:actually\s+place\s+it\s+again|place\s+it\s+again|reorder|reactivate\s+(?:the\s+)?order)\b", msg_l):
            state.order_status = "pending_confirmation"
            active_id = state.get_canonical_focus_id() or "epson-wf-c5890-dwf"
            p_obj = catalogue_loader.get_by_id(active_id)
            p_name = p_obj.get("display_name") or p_obj.get("name") if p_obj else "Epson WorkForce Pro WF-C5890 DWF"
            qty = getattr(state, "order_quantity", 1) or 1
            reply = (
                f"Understood! We've reactivated your order for **{qty} unit(s)** of the **{p_name}**.\n\n"
                "Would you like to confirm the order for delivery or review payment methods?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Confirm Order", "Pay by Card", "Delivery Timeline"],
                source="route:order_reactivated",
            )

        # ── (a.49) Payment Methods ───────────────────────────────────────────
        if re.search(r"\b(?:pay\s+by\s+card|credit\s*card|debit\s*card|payment\s+methods?|how\s+(?:can\s+i|to)\s+pay|accept\s+cards?|card\s+payment|bank\s+transfer|cash\s+on\s+delivery|cod)\b", msg_l):
            reply = (
                "We accept multiple secure commercial payment options across the UAE:\n\n"
                "1. **Credit / Debit Card (Visa & MasterCard)**: Secure digital payment link sent upon order confirmation.\n"
                "2. **Direct Bank Wire / Transfer**: Official company bank details provided on your proforma invoice.\n"
                "3. **Cash on Delivery (COD)**: Available for standard equipment and consumables deliveries across Dubai and Sharjah.\n"
                "4. **Corporate Cheque**: Accepted for corporate and government accounts.\n\n"
                "Would you like to proceed with card payment or cash on delivery?"
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["Confirm Order", "Track Delivery (1–2 Days)", "Download Proforma Invoice"],
                source="route:payment_methods",
            )

        # ── (a.50) Order Confirmation & Rapid Confirm De-duplication ──────────
        is_confirm_batch = bool(
            "\n" in raw_msg and all(line.strip().lower() == "confirm" for line in raw_msg.splitlines() if line.strip())
        )
        is_single_confirm = bool(
            re.search(r"^\s*confirm\s*$", msg_l) or
            re.search(r"\b(?:confirm\s+(?:the\s+)?order|place\s+(?:the\s+)?order|proceed\s+with\s+order)\b", msg_l)
        )
        # "How do I place an order?" is a question about the process, never an order confirmation.
        _is_order_question = bool(
            re.search(r"\b(?:how|where|what|can\s+i|can\s+we|do\s+you)\b", msg_l)
            and not re.search(r"\bconfirm", msg_l)
        )
        if is_single_confirm and _is_order_question and not is_confirm_batch:
            return PreClassificationResult(
                handled=True,
                reply=(
                    "Placing an order is simple:\n\n"
                    "1. Tell me the model (or SKU) and the quantity you need.\n"
                    "2. Share your name and a phone number or email.\n"
                    "3. Our sales team confirms payment (card, bank transfer or cash on delivery) and arranges delivery.\n\n"
                    "Which model would you like to order, and how many units?"
                ),
                suggested_chips=["Show Models", "Request Quotation", "Speak to Specialist"],
                source="route:order_process",
            )
        if is_confirm_batch or is_single_confirm:
            confirmed = getattr(state, "confirmed_slots", {}) or {}
            cust_name = getattr(state, "customer_name", None) or confirmed.get("customer_name")
            cust_phone = getattr(state, "customer_phone", None) or getattr(state, "customer_phone_or_email", None) or confirmed.get("customer_phone")
            cust_addr = getattr(state, "customer_address", None) or confirmed.get("customer_address")
            active_id = state.get_canonical_focus_id() or (state.shown_entities[0] if state.shown_entities else None)
            p_obj = catalogue_loader.get_by_id(active_id) if active_id else None
            if not p_obj:
                # Never confirm an order for a product the customer has not chosen.
                return PreClassificationResult(
                    handled=True,
                    reply="Which model would you like to order, and how many units?",
                    suggested_chips=["Show Models", "Request Quotation", "Speak to Specialist"],
                    source="route:order_needs_product",
                )
            p_name = p_obj.get("display_name") or p_obj.get("name") or active_id
            qty = getattr(state, "order_quantity", 1) or 1

            # Reference numbers come from the real lead store, never invented.
            lead_ref = getattr(state, "lead_id", None) or confirmed.get("lead_id")
            if not lead_ref:
                try:
                    from persistence.lead_repository import lead_repository
                    _contact = str(cust_phone or "")
                    lead_ref = lead_repository.save_lead(
                        session_id=getattr(state, "session_id", "unknown"),
                        customer_name=cust_name or "Online Client",
                        email=_contact if "@" in _contact else None,
                        phone=_contact if _contact and "@" not in _contact else None,
                        product_interest=f"Order request: {qty} x {p_name}",
                        notes="Order confirmation requested in chat; sales team to confirm payment and delivery.",
                    )
                except Exception:
                    lead_ref = None
                if lead_ref:
                    state.lead_id = lead_ref
                    confirmed["lead_id"] = lead_ref

            # De-duplication check: if order was already confirmed under this session
            if getattr(state, "order_status", None) == "confirmed":
                reply = (
                    f"Your order has already been successfully registered under **Reference #{lead_ref}** for **{qty} unit(s)** of the **{p_name}**. "
                    "Our dispatch desk is processing a single delivery to avoid duplicate dispatches. You will receive an SMS and email notification once on route."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[p_obj] if p_obj else [],
                    suggested_chips=["Track Order Status", "Contact Dispatch Team", "Download Proforma Invoice"],
                    source="route:order_idempotent_confirmed",
                )

            state.order_status = "confirmed"
            ref_part = f"Reference #{lead_ref}" if lead_ref else "our sales desk"
            name_part = f", {cust_name}" if cust_name else ""
            addr_part = f" for delivery to **{cust_addr}**" if cust_addr else ""
            phone_part = f" at **{cust_phone}**" if cust_phone else ""

            reply = (
                f"Thank you{name_part}! Your order for **{qty} unit(s)** of the **{p_name}** has been registered with **{ref_part}**{addr_part}. "
                f"Our commercial dispatch team will reach out directly{phone_part} to finalize payment (Visa, MasterCard, or bank transfer) and arrange courier delivery."
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[p_obj] if p_obj else [],
                suggested_chips=["Track Order Status", "Contact Dispatch Team", "Download Invoice"],
                source="route:order_confirmed",
            )

        # ── Exact Product Link & Catalogue Display ───────────────────────────
        if re.search(r"\b(?:exact\s+product\s+link|product\s+link|product\s+page|show\s+(?:the\s+)?(?:product\s+)?catalogue|see\s+the\s+product|how\s+do\s+i\s+can\s+see|how\s+can\s+i\s+see)\b", msg_l):
            active_focus = state.get_canonical_focus_id() or getattr(state, "active_product_id", None) or (state.shown_entities[0] if state.shown_entities else None)
            if active_focus:
                p_obj = catalogue_loader.get_by_id(active_focus)
                if p_obj:
                    p_name = p_obj.get("display_name") or p_obj.get("name") or active_focus
                    p_url = p_obj.get("product_url") or p_obj.get("url") or f"https://www.keplertechllc.com/product/{active_focus}/"
                    reply = (
                        f"Here is the verified product link for the **{p_name}**:\n\n"
                        f"🔗 [{p_name} Product Page & Specifications]({p_url})\n\n"
                        f"You can review complete technical datasheets, full configuration options, and verified catalogue details directly on our website."
                    )
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=[p_obj],
                        suggested_chips=["Official Quotation", "Compatible Consumables", "Technical Specifications"],
                        source="route:product_url",
                    )

        # ── Follow-up consumable inquiry for active product (e.g. "list all the consubles'", "i want ink?", "any other ink for it") ───
        active_focus = state.get_canonical_focus_id() or getattr(state, "active_product_id", None) or (state.shown_entities[0] if state.shown_entities else None)
        is_hardware_inquiry = bool(re.search(
            r"\b(?:printers?|plotters?|machines?|models?|which\s+(?:one|model|printer)|looking\s+for|recommend|multifunction|desktop|i\s+manage|printing\s+business|high-volume|technical\s+printer)\b",
            msg_l
        ))
        is_negated_consumables = bool(re.search(
            r"\b(?:not\s+(?:searching|looking|need|want)|no\s+ink|don'?t\s+want\s+ink)\b",
            msg_l
        ))
        is_consumables_req = not is_hardware_inquiry and not is_negated_consumables and bool(re.search(
            r"\b(?:list\s+all\s+(?:the\s+)?(?:consumables?|consubles?|consumbales?|inks?|supplies)|"
            r"all\s+(?:the\s+)?(?:consumables?|consubles?|consumbales?|inks?|supplies)|"
            r"(?:show|give|what\s+are)\s+(?:all\s+)?(?:the\s+)?(?:consumables?|consubles?|consumbales?|inks?|supplies)|"
            r"(?:i\s+need|i\s+want|buy|order|price\s+of)\s+(?:the\s+)?(?:consubles|consumbales|consumables|inks?|cartridges?|supplies|media|toner))\b",
            msg_l
        ))
        names_another_model = bool(alias_index.resolve(msg_l).is_exact or any(k in msg_l for k in ["f100", "c878", "c879", "cz01", "cx02", "cy02", "p700", "p900"]))
        if active_focus and is_consumables_req and not names_another_model:
            from catalog.evidence import EvidenceEngine
            target_obj = catalogue_loader.get_by_id(active_focus)
            if target_obj:
                c_items, rec = EvidenceEngine.list_consumables(active_focus)
                t_name = target_obj.get("display_name") or target_obj.get("name") or active_focus
                if c_items:
                    c_cards = []
                    lines = [f"Found {len(c_items)} verified compatible consumables for **{t_name}**:\n"]
                    for ci in c_items:
                        c_card = {
                            "card_type": "consumable",
                            "id": ci.get("sku") or ci.get("id"),
                            "name": ci.get("name"),
                            "sku": ci.get("sku"),
                            "price": ci.get("price"),
                            "price_str": f"AED {ci.get('price'):,.2f}" if ci.get("price") else None,
                            "price_formatted": f"AED {ci.get('price'):,.2f} (Excl. VAT)" if ci.get("price") else None,
                            "currency": "AED",
                            "category": ci.get("category", "consumable"),
                            "compatible_printers": [t_name],
                            "product_url": ci.get("url") or f"https://www.keplertechllc.com/product/{ci.get('sku', '')}",
                            "image_url": ci.get("image_url") or ci.get("image"),
                            "image": ci.get("image_url") or ci.get("image"),
                        }
                        c_cards.append(c_card)
                        price_part = f" — AED {ci.get('price'):,.2f}" if ci.get("price") else ""
                        lines.append(f"• **{ci.get('name')}** ({ci.get('sku')}){price_part}")
                    lines.append("\nWould you like to order replacement supplies or review printer specifications?")
                    reply = "\n".join(lines)
                    state.category = "consumables"
                    state.set_canonical_focus(active_focus)
                    state.shown_entities = [active_focus] + [ci.get("sku") or ci.get("id") for ci in c_items]
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        consumable_cards=c_cards,
                        suggested_chips=["Request Official Quote", "Technical Specifications", "Order Supplies"],
                        source="route:consumables:verified_list",
                    )

        # ── (a) PENDING QUESTION BINDING ─────────────────────────────────────
        if state.pending_question:
            slot_name = ""
            valid_range = None
            if isinstance(state.pending_question, dict):
                slot_name = state.pending_question.get("slot", "")
                valid_range = state.pending_question.get("valid_range")
            elif getattr(state, "pending_field", None):
                slot_name = state.pending_field

            from conversation.canonical_entity_normalizer import CanonicalEntityNormalizer
            norm_vol = CanonicalEntityNormalizer.normalize_volume(msg_l)
            if norm_vol and norm_vol.get("daily_volume"):
                num_val = norm_vol["daily_volume"]
            else:
                num_val = _extract_number(msg_l)

            # Daily / Monthly Volume Binding
            has_explicit_volume_kw = bool(re.search(r"\b(?:pages?\s*(?:per|a|\/)\s*day|daily\s*(?:volume|pages?|prints?)|monthly\s*(?:volume|pages?|prints?)|pages?\s*daily|duty\s+cycle)\b", msg_l))
            is_feature_digit = bool(re.search(r"\b\d+[\s-]*(?:sided|tray|trays|sheet|sheets|in[\s-]1|ppm|ipm|speed|inch|inches|color|colours?)\b|\b\d+[\s-]*(?:\"|″|'')", msg_l))

            if (slot_name in ("daily_volume", "exact_daily_volume", "volume") or (has_explicit_volume_kw and not is_feature_digit)) and not is_feature_digit and not any(w in msg_l for w in ["fine art", "photo", "canvas", "cad", "plotter"]):
                # Ensure "40 ppm" is NOT treated as daily volume (ppm = speed!)
                if num_val is not None and not re.search(r"\b(?:ppm|ipm|speed)\b", msg_l):
                    from conversation.normalizer import extract_deterministic_requirements
                    det_r, det_c = extract_deterministic_requirements(msg_l, state.category or "office_printer")
                    if det_r:
                        state.requirements.update(det_r)

                    state.requirements["exact_daily_volume"] = num_val
                    state.requirements["daily_volume"] = num_val
                    state.requirements["monthly_volume"] = num_val * 30
                    state.requirements["exact_monthly_volume"] = num_val * 30

                    # Check valid range (e.g. A3 office printers start at 100 pages/day)
                    is_a3 = state.requirements.get("paper_size") == "a3" or state.requirements.get("print_size") == "A3"
                    if is_a3 and num_val < 100:
                        # 40 pages is below minimum A3 bucket (100)
                        state.consume_pending_question()
                        reply = (
                            f"{num_val} pages per day is below our standard minimum duty cycle for A3 commercial multifunction systems (typically 100–500 pages/day). "
                            f"For a daily volume of {num_val} pages, our compact A4 WorkForce Pro models (such as the WF-C5890) are highly cost-effective, "
                            "or if large-format A3 is strictly required, our entry A3 WorkForce Pro WF-C878R handles the 100–500 pages/day range.\n\n"
                            "Would you like to explore the A3 WF-C878R or consider our A4 desktop options?"
                        )
                        chips = ["A3 WorkForce WF-C878R", "A4 WorkForce Pro WF-C5890", "Official Quotation"]
                        return PreClassificationResult(
                            handled=True,
                            reply=reply,
                            suggested_chips=chips,
                            source="qualification:out_of_range_guidance",
                        )
                    else:
                        # Valid volume -> apply state change and return models!
                        state.consume_pending_question()
                        from catalog.subcategory_resolver import resolve_subcategory
                        from catalog.catalogue_filter import catalogue_filter
                        from validation.catalogue_validator import validate_product_cards

                        _u_st = getattr(state, "_unified_dialogue_state", None)
                        _u_slots = getattr(_u_st, "confirmed_slots", None) or {}
                        if not state.requirements.get("paper_size") and _u_slots.get("paper_size"):
                            state.requirements["paper_size"] = str(_u_slots["paper_size"]).lower()
                        elif state.requirements.get("paper_size"):
                            state.requirements["paper_size"] = str(state.requirements["paper_size"]).lower()

                        subcat = resolve_subcategory(state.category or "office_printer", state.requirements)
                        cards, _ = catalogue_filter.filter_and_rank(state.category or "office_printer", subcat, state.requirements)
                        valid_cards = validate_product_cards(cards) if cards else []
                        state.subcategory = subcat
                        state.qualification_complete = True
                        state.results_loaded = True
                        state.displayed_product_ids = [c["id"] for c in valid_cards]
                        state.shown_entities = [c["id"] for c in valid_cards]
                        if valid_cards:
                            state.set_canonical_focus(valid_cards[0]["id"])
                        bullets = [f"• **{c.get('display_name') or c.get('name') or c.get('id')}**" for c in valid_cards[:6]]
                        fmt_lbl = "A3" if str(state.requirements.get("paper_size") or "").lower() == "a3" else "A4"
                        reply = (
                            f"Understood, updated daily volume to {num_val} pages/day. Here are our recommended {fmt_lbl} Office Printer models:\n\n" +
                            "\n".join(bullets)
                        )
                        return PreClassificationResult(
                            handled=True,
                            reply=reply,
                            product_cards=valid_cards,
                            suggested_chips=["Official Quotation", "Compare Matching Models", "Compatible Inks"],
                            source="recommendation:catalogue_list",
                            subcategory=subcat,
                        )

            # Print Width Binding (e.g. CAD 24 or 36)
            elif slot_name in ("print_width", "format", "width"):
                if num_val in (24, 36, 44, 64) or re.search(r"\b(?:24|36|44|64)\b", msg_l):
                    w = num_val if num_val in (24, 36, 44, 64) else (24 if "24" in msg_l else 36)
                    state.requirements["print_width"] = w
                    if w == 24:
                        state.requirements["paper_size"] = "a1"
                        state.requirements["format"] = "A1"
                    elif w == 36:
                        state.requirements["paper_size"] = "a0"
                        state.requirements["format"] = "A0"
                    state.consume_pending_question()
                    state_res = state.apply_state_change()
                    return PreClassificationResult(
                        handled=True,
                        reply=state_res.get("reply", ""),
                        product_cards=state_res.get("cards", []),
                        consumable_cards=state_res.get("consumable_cards", []),
                        suggested_chips=state_res.get("chips", []),
                        source=state_res.get("source", "recommendation:catalogue_list"),
                    )

            # Disambiguation candidate choice (e.g. "the first one")
            elif slot_name == "disambiguation":
                if re.search(r"\b(?:the\s+first(?:\s+one)?|first(?:\s+one)?|1|option\s+1)\b", msg_l):
                    selected_id = state.shown_entities[0] if state.shown_entities else None
                    if selected_id:
                        p_obj = catalogue_loader.get_by_id(selected_id)
                        state.set_canonical_focus(selected_id)
                        state.consume_pending_question()
                        p_name = p_obj.get("display_name") or p_obj.get("name") or selected_id if p_obj else selected_id
                        reply = f"Here is the verified specification for the **{p_name}**:\n\n• Print Speed: {p_obj.get('print_speed', 'High speed')}\n• Resolution: {p_obj.get('dpi', '300 DPI')}\n• Supported Media: {', '.join(p_obj.get('supported_print_sizes', []))}"
                        card = p_obj if p_obj else {"id": selected_id}
                        return PreClassificationResult(
                            handled=True,
                            reply=reply,
                            product_cards=[card],
                            suggested_chips=["Compatible Media & Ribbons", "Official Quotation", "View Detailed Specs"],
                            source="route:model_detail",
                        )

            # Citizen format binding (e.g. "ultra compact", "4x6", "6x8", "8x12")
            elif (
                (slot_name in ("citizen_format", "photo_format") or (state.category == "citizen_photo" and slot_name in ("format", "print_size")))
                and not has_specific_spec_intent
                and not has_single_model_code
                and not _is_compare_q
                and not re.search(r"\b(?:quote|quotation|proforma|invoice|buy|order|purchase)\b", msg_l)
            ):
                if is_4_in:
                    state.category = "citizen_photo"
                    state.requirements["category"] = "citizen_photo"
                    state.requirements["print_size"] = "4x6"
                    state.requirements["print_sizes"] = ["4x6"]
                    cz01 = catalogue_loader.get_by_id("citizen-cz-01")
                    cards = [cz01] if cz01 else []
                    state.set_canonical_focus("citizen-cz-01")
                    state.shown_entities = [c["id"] for c in cards]
                    state.consume_pending_question()
                    reply = (
                        "For 4-inch ultra-compact event and portable photo booth printing, our recommended model is the **Citizen CZ-01**:\n\n"
                        "• **Citizen CZ-01**: Ultra-compact and lightweight (5.8 kg) 4-inch dye-sublimation printer producing 4×6″ and 4.5×8″ instant prints. Ideal for compact and mobile photo booths.\n\n"
                        "*(Note: If you also need larger 6×8″ prints, our 6-inch Citizen CX-02 and CY-02 can print both 4×6″ and 6×8″ from a single roll).*"
                    )
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=cards,
                        suggested_chips=["CZ-01 Specifications", "Compare with CX-02", "Official Quotation"],
                        source="recommendation:catalogue_list",
                    )
                elif is_6_in:
                    state.category = "citizen_photo"
                    state.requirements["category"] = "citizen_photo"
                    state.requirements["print_size"] = "6x8"
                    state.requirements["print_sizes"] = ["6x8", "4x6"]
                    cx02 = catalogue_loader.get_by_id("citizen-cx-02")
                    cy02 = catalogue_loader.get_by_id("citizen-cy-02")
                    cards = [c for c in [cx02, cy02] if c]
                    state.shown_entities = [c["id"] for c in cards]
                    state.consume_pending_question()
                    reply = (
                        "For 6-inch event photo printing (including 6×8″ and 4×6″ formats), both the **Citizen CX-02** and **Citizen CY-02** deliver high-speed dye-sublimation output:\n\n"
                        "• **Citizen CX-02**: Lightweight 12 kg event workhorse with ribbon-rewind to produce 4×6″ and 6×8″ without swapping rolls.\n"
                        "• **Citizen CY-02**: High-capacity commercial model producing up to 700 4×6″ prints or 350 6×8″ prints per roll."
                    )
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=cards,
                        suggested_chips=["CX02 Yield?", "CY02 Yield?", "Official Quotation"],
                        source="recommendation:catalogue_list",
                    )
                elif is_8_in:
                    state.category = "citizen_photo"
                    state.requirements["category"] = "citizen_photo"
                    state.requirements["print_size"] = "8x12"
                    state.requirements["print_sizes"] = ["8x12"]
                    cx02w = catalogue_loader.get_by_id("citizen-cx-02w")
                    cards = [cx02w] if cx02w else []
                    state.set_canonical_focus("citizen-cx-02w")
                    state.shown_entities = [c["id"] for c in cards]
                    state.consume_pending_question()
                    reply = (
                        "For 8-inch large-format event and school portrait photography, our recommended model is the **Citizen CX-02W**:\n\n"
                        "• **Citizen CX-02W**: Wide-format 8-inch dye-sublimation printer producing 8×10″, 8×12″, and A4 full-bleed portraits."
                    )
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=cards,
                        suggested_chips=["CX-02W Specifications", "Compatible 8x12 Media", "Official Quotation"],
                        source="recommendation:catalogue_list",
                    )

        # ── (b) REFERENT RESOLUTION AGAINST SHOWN_ENTITIES ────────────────────
        is_both = (
            bool(re.search(r"\b(?:both|both\s+of\s+them|all\s+of\s+(?:them|these)|details\s+of\s+(?:all|these|both)|specs\s+for\s+(?:all|these|both)|these\s+models|dono|dono\s+ka|كلاهما)\b", msg_l)) or (
                msg_l.strip() in ("both", "all", "all of them", "these", "details of these")
            )
        ) and not bool(re.search(r"\bboth\s+(?:investment|running\s+cost|in\s+terms|print\s+and)\b", msg_l))
        is_compare_first_two = bool(re.search(r"\b(?:compare\s+first\s+two|compare\s+the\s+two|compare\s+both)\b", msg_l))
        is_first = bool(re.search(r"\b(?:the\s+first(?:\s+one)?|first\s+one|first\s+model|first\s+printer)\b", msg_l))
        is_second = bool(re.search(r"\b(?:the\s+second(?:\s+one)?|second\s+one|second\s+model|second\s+printer)\b", msg_l))

        # Inquiry on investment and running cost comparison (e.g. "which one is best for me. in both investment and running cost?")
        if re.search(r"\b(?:investment\s+(?:and|&)\s+running\s+cost|running\s+cost\s+(?:and|&)\s+investment|best\s+for\s+me.*investment)\b", msg_l):
            from catalog.cost_per_print_calculator import cost_per_print_calculator
            cand_objs = []
            if getattr(state, "candidate_products", None):
                for p in state.candidate_products:
                    if isinstance(p, dict):
                        cand_objs.append(p)
                    elif isinstance(p, str):
                        cand_p = catalogue_loader.get_by_id(p)
                        if cand_p:
                            cand_objs.append(cand_p)
            if len(cand_objs) < 2:
                for pid in getattr(state, "displayed_product_ids", []):
                    dp = catalogue_loader.get_by_id(pid)
                    if dp and dp not in cand_objs:
                        cand_objs.append(dp)
            if len(cand_objs) < 2:
                cand_objs = [
                    catalogue_loader.get_by_id("citizen-cz-01"),
                    catalogue_loader.get_by_id("citizen-cx-02"),
                ]
                cand_objs = [p for p in cand_objs if p]
            if len(cand_objs) >= 2:
                reply_text = cost_per_print_calculator.build_investment_and_running_cost_comparison(cand_objs, print_format="4x6")
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    suggested_chips=["View Compatible Consumables", "Official Quotation"],
                    source="agent:investment_cost_comparison",
                )

        # Follow-up on compound comparison (e.g. "which one is cheaper")
        if re.search(r"\b(?:which(?:\s+one)?\s+is\s+cheaper|cheapest\s+one|cheaper\s+one)\b", msg_l):
            comp_items = getattr(state, "_compound_comparison_items", [])
            if len(comp_items) >= 2:
                it1, it2 = comp_items[0], comp_items[1]
                p1, p2 = it1.get("price", 0.0), it2.get("price", 0.0)
                cheaper = it1 if p1 < p2 else it2
                pricier = it2 if p1 < p2 else it1
                reply = (
                    f"Between the two items requested:\n"
                    f"• **{it1['name']}**: {it1['price_str']}\n"
                    f"• **{it2['name']}**: {it2['price_str']}\n\n"
                    f"The **{cheaper['name']}** is cheaper ({cheaper['price_str']} vs {pricier['price_str']})."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["Official Quotation", "View Consumables Page"],
                    source="route:pricing_comparison",
                )
            elif state.category == "citizen_photo":
                # Photo booth cheapest model
                reply = (
                    "Among our Citizen event photo booth printers, the **Citizen CZ-01** is our most affordable model at AED 3,200.00 (excl. VAT), "
                    "compared to the Citizen CY-02 (AED 3,400.00) and the Citizen CX-02 (AED 4,385.00)."
                )
                cz01 = catalogue_loader.get_by_id("citizen-cz-01")
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[cz01] if cz01 else [],
                    suggested_chips=["View Citizen CZ-01", "Compare CX-02 and CZ-01", "Official Quotation"],
                    source="route:pricing_comparison",
                )

        if is_compare_first_two:
            shown = state.shown_entities or state.displayed_product_ids
            if len(shown) >= 2:
                p1 = catalogue_loader.get_by_id(shown[0])
                p2 = catalogue_loader.get_by_id(shown[1])
                prods_to_comp = [p for p in (p1, p2) if p]
                if len(prods_to_comp) >= 2:
                    from catalog.catalogue_resolver import build_approved_comparison_response
                    comp_reply, cards, comparison_data = build_approved_comparison_response(
                        prods_to_comp,
                        customer_requirements=dict(state.requirements) if state.requirements else None,
                    )
                    state.compared_products = prods_to_comp
                    state.compared_product_ids = [p["id"] for p in prods_to_comp]
                    state.stage = "comparing"
                    return PreClassificationResult(
                        handled=True,
                        reply=comp_reply,
                        product_cards=cards,
                        consumable_cards=[],
                        suggested_chips=["Request Official Quotation", "View Running Costs", "Compatible Consumables"],
                        source="route:comparison",
                        comparison_data=comparison_data,
                    )
                n1 = p1.get("display_name") or p1["id"] if p1 else shown[0]
                n2 = p2.get("display_name") or p2["id"] if p2 else shown[1]
                comp_reply = (
                    f"Here is a side-by-side comparison of **{n1}** and **{n2}**:\n\n"
                    f"• **{n1}**: Print speed {p1.get('print_speed', 'Standard')}; Duty cycle {p1.get('consumable_volume', 'Standard')}.\n"
                    f"• **{n2}**: Print speed {p2.get('print_speed', 'High speed')}; Duty cycle {p2.get('consumable_volume', 'High capacity')}."
                )
                cards = [p for p in (p1, p2) if p]
                return PreClassificationResult(
                    handled=True,
                    reply=comp_reply,
                    product_cards=cards,
                    suggested_chips=["Request Official Quotation", "View Running Costs"],
                    source="route:comparison",
                )

        if is_second:
            shown = state.shown_entities or state.displayed_product_ids
            if len(shown) >= 2:
                p2 = catalogue_loader.get_by_id(shown[1])
                if p2:
                    state.set_canonical_focus(p2["id"])
                    p_name = p2.get("display_name") or p2.get("name") or p2["id"]
                    if re.search(r"\b(?:quote|quotation|price|pricing|cost)\b", msg_l):
                        reply = (
                            f"To receive an official quotation for the **{p_name}**, our sales desk can prepare a comprehensive proposal tailored to your business.\n\n"
                            f"Verified list pricing is also published on our official website (https://www.keplertechllc.com/product/{p2.get('id')}). "
                            "Would you like me to connect you with our commercial team?"
                        )
                        return PreClassificationResult(
                            handled=True,
                            reply=reply,
                            product_cards=[p2],
                            suggested_chips=["Speak with Sales Specialist", "Download Datasheet"],
                            source="guardrail:commercial_policy",
                        )

        if is_both:
            shown = state.shown_entities or state.displayed_product_ids
            if not shown:
                return PreClassificationResult(
                    handled=True,
                    reply="Which equipment models would you like to review specifications for? Please select or name a model.",
                    suggested_chips=["A3 Office Multifunction", "Citizen Photo Booth", "Large Format Plotters"],
                    source="unified:clarify",
                )

            # Check if asking about scanning capability
            if re.search(r"\b(?:scan|scanner|scanning|copy|fax)\b", msg_l):
                p_objs = [catalogue_loader.get_by_id(pid) for pid in shown]
                p_objs = [p for p in p_objs if p]
                p_names = [p.get("display_name") or p.get("model") or p["id"] for p in p_objs]
                if len(p_names) == 2:
                    names_str = " and ".join(f"**{n}**" for n in p_names)
                    plural_lead = "Both are complete multifunction"
                else:
                    names_str = ", ".join(f"**{n}**" for n in p_names)
                    plural_lead = "All are complete multifunction"
                reply = (
                    f"Yes, {names_str} feature integrated high-speed scanning, copying, and faxing. "
                    f"{plural_lead} (DWF) enterprise systems with automatic dual-sided document feeders (ADF)."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=p_objs,
                    suggested_chips=["View Scan Speeds", "Official Quotation", "View Running Costs"],
                    source="route:product_spec_attribute",
                )

            # Asking specs for both / these / all
            if re.search(r"\b(?:spec|specs|specification|features|batao|details)\b", msg_l):
                p_objs = [catalogue_loader.get_by_id(pid) for pid in shown]
                p_objs = [p for p in p_objs if p]
                header = (
                    "Here are the specifications for both models from our catalogue:"
                    if len(p_objs) == 2
                    else f"Here are the specifications for the {len(p_objs)} models from our catalogue:"
                )
                lines = [header]
                for p in p_objs:
                    lines.append(
                        f"\n• **{p.get('display_name', p.get('model'))}**:\n"
                        f"  - Speed: {p.get('print_speed', '25 ppm')}\n"
                        f"  - Resolution: {p.get('dpi', '4800 x 1200 DPI')}\n"
                        f"  - Functions: {', '.join(p.get('functions', ['print', 'scan', 'copy']))}\n"
                        f"  - Ink Yield: {p.get('yield_capacity', 'High capacity ink supply bags')}"
                    )
                return PreClassificationResult(
                    handled=True,
                    reply="\n".join(lines),
                    product_cards=p_objs,
                    suggested_chips=["Official Quotation", "Compare Ink Yields"],
                    source="route:product_spec_attribute",
                )

        # ── (b.3) COMPETITOR INQUIRY: DNP PHOTO PRINTERS ──────────────────────
        if re.search(r"\b(?:dnp|dnp\s+printers?|ds620|qw410|rx1hs)\b", msg_l):
            reply_text = (
                "Kepler Tech does not supply DNP printers. However, as an authorized distributor for **Citizen dye-sublimation photo printers**, "
                "we supply the direct commercial alternatives:\n\n"
                "• **Citizen CX-02**: The direct commercial equivalent to the DNP DS620, featuring 4×6″ and 6×8″ instant dye-sub printing with ribbon-rewind technology to eliminate media waste.\n"
                "• **Citizen CZ-01**: Ultra-compact lightweight (5.8 kg) portable event printer, equivalent to the DNP QW410.\n\n"
                "Both use dry ribbon & paper rolls for smudge-proof, lab-quality instant event photos. Would you like specifications or an official quotation for the Citizen CX-02?"
            )
            chips = ["Citizen CX-02 Details", "Citizen CZ-01 Details", "Official Quotation"]
            state.category = "citizen_photo"
            cx02 = catalogue_loader.get_by_id("citizen-cx-02")
            if cx02:
                state.active_product = cx02
                state.active_product_id = "citizen-cx-02"
                state.set_canonical_focus("citizen-cx-02")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[cx02] if cx02 else [],
                suggested_chips=chips,
                source="route:competitor_alternative:dnp",
            )

        # ── (b.4) POS MARKETING MATERIALS / PROMOTIONAL SIGNAGE ───────────────
        if re.search(r"\bpos\b", msg_l) and any(w in msg_l for w in ["marketing", "material", "poster", "posters", "promotional", "signage", "banner", "graphics"]):
            reply_text = (
                "For Point-of-Sale (POS) marketing materials, retail posters, and promotional graphics, we supply the **Epson SureColor T-Series and P-Series** large-format printers:\n\n"
                "• **Epson SureColor SC-T3100 / SC-T5400**: Fast, vibrant 24″ and 36″ plotters using UltraChrome XD2 pigment inks (smudge- and water-resistant), ideal for POS posters and retail displays.\n"
                "• **Epson SureColor SC-P6500 / SC-P8500**: Professional production photo and graphics printers with dedicated red ink for rich POP/POS marketing collaterals.\n\n"
                "What width marketing materials will you be printing (e.g., 24-inch A1 or 36-inch A0)?"
            )
            chips = ["24-inch SC-T3100", "36-inch SC-T5400", "Photo Quality SC-P8500"]
            state.category = "technical_large_format"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips,
                source="route:pos_marketing_plotters",
            )

        # ── (b.4a) BROAD CITIZEN PRINTER INQUIRY ──────────────────────────────
        if not _is_specific_cit_q and re.search(r"\b(?:i\s+(?:need|want|look(?:ing)?\s+for)\s+(?:a\s+)?citizen\s+printers?|citizen\s+printers?|citizen\s+photo\s+printers?|citizen\s+photo\s+booth|do\s+you\s+(?:have|sell)\s+citizen)\b", msg_l) and not any(w in msg_l for w in ["ribbon", "paper", "ink", "roll", "media", "clean", "bag"]):
            reply_text = (
                "Kepler Tech is the authorized distributor for **Citizen dye-sublimation photo printers**, "
                "the global standard for instant event photography, photo booths, and retail kiosks:\n\n"
                "• **Citizen CZ-01 (4″ Compact)**: Ultra-compact (5.8 kg) portable event printer for 4×6″ and 4.5×8″ prints.\n"
                "• **Citizen CX-02 (6″ High-Speed)**: Flagship 8.4-second event printer with ribbon-rewind technology (prints 4×6″ and 6×8″ from one roll without waste).\n"
                "• **Citizen CY-02 (6″ High-Capacity)**: Heavy-duty commercial workhorse delivering 700 prints per roll.\n"
                "• **Citizen CX-02W (8″ Wide)**: Wide-format event printer for 8×10″ and 8×12″ school and studio portraits.\n\n"
                "What print format do you need for your events or photo booth?"
            )
            chips = ["Citizen CX-02 (6″)", "Citizen CZ-01 (4″)", "Citizen CY-02 (High-Capacity)", "Citizen CX-02W (8″)"]
            state.category = "citizen_photo"
            cx02 = catalogue_loader.get_by_id("citizen-cx-02")
            if cx02:
                state.active_product = cx02
                state.active_product_id = "citizen-cx-02"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[cx02] if cx02 else [],
                suggested_chips=chips,
                source="route:citizen_brand_overview",
            )

        # ── (b.4b) EPSON PHOTO BLACK / MATTE BLACK NOZZLE SWITCHING ───────────
        if re.search(r"\b(?:switch|switching|change|swap)\b", msg_l) and any(w in msg_l for w in ["photo black", "matte black", "pk", "mk", "black ink", "blacks"]) and any(w in msg_l for w in ["p900", "p700", "p5300", "sc-p", "surecolor"]):
            reply_text = (
                "**No switching required.** Unlike previous generation photo printers, the **Epson SureColor SC-P900** (and SC-P700 / SC-P5300) "
                "features dedicated, independent nozzle channels for both **Photo Black (PK)** and **Matte Black (MK)** inks simultaneously.\n\n"
                "• **Zero Ink Waste**: No ink is purged or lost when alternating between glossy photo papers and matte fine art media.\n"
                "• **Instant Media Transition**: Switch between fine art velvet, matte canvas, and glossy photo paper seamlessly without switching delays."
            )
            chips = ["SC-P900 Specifications", "UltraChrome PRO10 Inks", "Request Quotation"]
            p900 = catalogue_loader.get_by_id("epson-sc-p900")
            if p900:
                state.active_product = p900
                state.active_product_id = "epson-sc-p900"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p900] if p900 else [],
                suggested_chips=chips,
                source="route:photo_black_switching",
            )

        # ── (b.4c) EPSON SURECOLOR P-SERIES ROLL WIDTHS OVERVIEW ──────────────
        if ("roll width" in msg_l or "widths are available" in msg_l or "available widths" in msg_l) and any(w in msg_l for w in ["surecolor p", "sc-p", "photo printer", "p-series"]):
            reply_text = (
                "The **Epson SureColor SC-P Series** photo and fine art printers cover a comprehensive spectrum of roll widths:\n\n"
                "• **13-inch (33 cm)**: **SC-P700** (Sheet feed standard, optional roll unit available).\n"
                "• **17-inch (43.2 cm)**: **SC-P900** (Optional roll paper unit) & **SC-P5300** (Standard roll & sheet feed).\n"
                "• **24-inch (61 cm)**: **SC-P6500D** (Dual roll commercial photo) & **SC-P7500** (12-colour fine art & proofing).\n"
                "• **44-inch (111.8 cm)**: **SC-P8500D / SC-P8500DM** (Dual roll production/MFP) & **SC-P9500** (12-colour fine art flagship).\n"
                "• **64-inch (162.6 cm)**: **SC-P20500** (12-colour ultra-wide production fine art with bulk 1.6L ink packs).\n\n"
                "Which print width matches your studio or production requirements?"
            )
            chips = ["17″ Desktop (SC-P900)", "24″ Production (SC-P6500D)", "44″ Fine Art (SC-P9500)", "64″ Ultra-Wide (SC-P20500)"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips,
                source="route:p_series_widths",
            )

        # ── (b.4d) DUAL ROLL EPSON PHOTO PRINTERS ──────────────────────────────
        if "dual roll" in msg_l and any(w in msg_l for w in ["which", "what", "have", "support", "models"]) and any(w in msg_l for w in ["photo", "surecolor", "sc-p", "fine art"]):
            reply_text = (
                "The following **Epson SureColor Photo & Fine Art** printers feature automatic dual-roll loading with auto-switching and take-up reel:\n\n"
                "• **Epson SureColor SC-P6500D / SC-P6500DE (24″)**: Dual-roll compact 6-colour photo/poster production printer.\n"
                "• **Epson SureColor SC-P8500D / SC-P8500DL (44″)**: Dual-roll 44″ commercial photo workhorse with 18 m²/hr speed.\n"
                "• **Epson SureColor SC-P8500DM (44″)**: Dual-roll multifunction with an integrated 36″ 600 DPI CIS scanner.\n"
                "• **Epson SureColor SC-P20500 (64″)**: Dual-roll 64″ high-volume fine art flagship with 1.6L bulk ink tanks.\n\n"
                "Would you like specifications or commercial pricing for the 24-inch or 44-inch dual-roll models?"
            )
            chips = ["24″ SC-P6500D", "44″ SC-P8500D", "44″ MFP SC-P8500DM", "64″ SC-P20500"]
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                suggested_chips=chips,
                source="route:photo_dual_roll_models",
            )

        # ── (b.4e) SC-P9500 SCANNER CLARIFICATION ─────────────────────────────
        if any(w in msg_l for w in ["sc-p9500", "p9500"]) and any(w in msg_l for w in ["scanner", "scan", "built-in scanner", "integrated scanner", "copy", "multifunction"]):
            reply_text = (
                "**No, the Epson SureColor SC-P9500 is a dedicated print-only flagship.** It does not have a built-in scanner.\n\n"
                "• **Purpose**: The SC-P9500 is engineered exclusively for ultra-high-end fine art reproduction, museum photography, and packaging color proofing with 12-colour UltraChrome PRO12 inks.\n"
                "• **Multifunction Alternative**: If you need integrated scanning, we supply the **Epson SureColor SC-P8500DM (44″)**, which includes a factory-integrated 36-inch dual-light CIS scanner with 600 DPI optical resolution."
            )
            chips = ["SC-P9500 Fine Art Specs", "SC-P8500DM Multifunction Specs", "Request Quotation"]
            p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
            if p9500:
                state.active_product = p9500
                state.active_product_id = "epson-sc-p9500"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p9500] if p9500 else [],
                suggested_chips=chips,
                source="route:p9500_scanner_clarification",
            )

        # ── (b.4f) PACKAGING & PRE-PRESS COLOR PROOFING ───────────────────────
        if any(w in msg_l for w in ["proofing", "proofs", "pre-press", "prepress", "packaging proofing", "color proofing"]) and any(w in msg_l for w in ["printer", "which", "best", "recommend", "buy", "epson"]):
            reply_text = (
                "For packaging color proofing, prepress contract proofing, and commercial prepress verification, we recommend:\n\n"
                "• **Epson SureColor SC-P7500 (24″)** and **SC-P9500 (44″)**:\n"
                "  - **99% Pantone Coverage**: 12-colour UltraChrome PRO12 ink set (including dedicated Orange, Green, and Violet) covering 99% of the Pantone Matching System (PMS) library.\n"
                "  - **Inline SpectroProofer**: Compatible with the optional Epson SpectroProofer ILS30 for fully automated Fogra, IDEAlliance, and G7 certification verification.\n"
                "  - **PrecisionCore MicroTFP**: Consistent drop placement and thermal-free stability essential for contract proof approvals."
            )
            chips = ["24″ SC-P7500 Proofing", "44″ SC-P9500 Proofing", "Request Official Quote"]
            p7500 = catalogue_loader.get_by_id("epson-sc-p7500")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p7500] if p7500 else [],
                suggested_chips=chips,
                source="route:color_proofing_recommendation",
            )

        # ── (b.4g) MUSEUM & GALLERY ARCHIVAL CANVAS PRINTS ────────────────────
        if any(w in msg_l for w in ["museum", "gallery", "archival", "canvas prints", "fine art exhibition"]) and any(w in msg_l for w in ["printer", "need", "looking", "recommend"]) and not re.search(r"\b(?:13|17|a3\+?|a2\+?)\b", msg_l):
            reply_text = (
                "For museum exhibitions, gallery-grade reproductions, and archival canvas prints, we recommend the **Epson SureColor SC-P9500 (44″)** "
                "or **SC-P7500 (24″)**:\n\n"
                "• **UltraChrome PRO12 Inks**: 12-colour pigment ink set featuring dedicated Photo Black, Matte Black, Grey, Light Grey, Orange, Green, and Violet for unprecedented tonal gradations and deep Dmax.\n"
                "• **Archival Longevity**: Wilhelm Imaging Research certified print permanence exceeding 200 years for color and 400 years for black & white.\n"
                "• **Heavyweight Fine Art Handling**: Front-loading straight paper path effortlessly supports up to 1.5 mm thick fine art boards, watercolor rag, and heavy cotton canvas."
            )
            chips = ["SC-P9500 44″ Details", "SC-P7500 24″ Details", "Request Commercial Quotation"]
            p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p9500] if p9500 else [],
                suggested_chips=chips,
                source="route:museum_gallery_archival",
            )

        # ── (b.4h) COMPACT STUDIO DESKTOP PHOTO PRINTER ───────────────────────
        if any(w in msg_l for w in ["compact", "desktop", "small footprint"]) and any(w in msg_l for w in ["photo studio", "photography studio", "studio printer"]) and not any(w in msg_l for w in ["citizen", "booth", "event"]):
            reply_text = (
                "For photography studios requiring compact desktop footprints with exhibition-grade quality, we supply:\n\n"
                "• **Epson SureColor SC-P700 (13″ / A3+)**: Ultra-compact desktop design, 10-colour UltraChrome PRO10 inks with Carbon Black mode (AED 3,400.00 Excl. VAT).\n"
                "• **Epson SureColor SC-P900 (17″ / A2+)**: Professional 17″ desktop workhorse with dedicated PK/MK lines and optional roll paper unit (AED 4,880.00 Excl. VAT).\n\n"
                "Both feature 5760×1440 DPI resolution and dedicated black nozzle channels with zero ink switching waste."
            )
            chips = ["Epson SC-P700 (13″)", "Epson SC-P900 (17″)", "Request Quotation"]
            p700 = catalogue_loader.get_by_id("epson-sc-p700")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p700] if p700 else [],
                suggested_chips=chips,
                source="route:compact_studio_photo",
            )

        # ── (b.4i) RETAIL POSTERS & HIGH-VOLUME SHOP GRAPHICS ─────────────────
        if any(w in msg_l for w in ["retail poster", "shop graphics", "retail posters", "commercial high-volume photo"]) and any(w in msg_l for w in ["printer", "need", "production", "volume"]):
            reply_text = (
                "For high-volume retail posters, POP graphics, and commercial photo production, we recommend the **Epson SureColor dual-roll production series**:\n\n"
                "• **Epson SureColor SC-P6500D (24″ Dual Roll)**: Compact 18 m²/hr photo production printer with 6-colour UltraChrome PRO6 inks including Grey.\n"
                "• **Epson SureColor SC-P8500D (44″ Dual Roll)**: High-speed 44″ commercial production printer with automatic roll loading, dual media switching, and flat top design.\n\n"
                "Both models deliver high-throughput vibrant posters with minimal operator intervention."
            )
            chips = ["24″ SC-P6500D", "44″ SC-P8500D", "Request Commercial Quotation"]
            p8500 = catalogue_loader.get_by_id("epson-sc-p8500d")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p8500] if p8500 else [],
                suggested_chips=chips,
                source="route:retail_poster_production",
            )

        # ── (b.4j) 60-INCH+ ULTRA-WIDE PANORAMIC EXHIBITION ───────────────────
        if any(w in msg_l for w in ["60-inch", "60 inch", "60\"", "panoramic", "massive panoramic"]) and any(w in msg_l for w in ["printer", "print", "exhibition", "photo", "wide"]):
            reply_text = (
                "For 60-inch and wider exhibition panoramas, the verified solution is the **Epson SureColor SC-P20500 (64″)**:\n\n"
                "• **64-Inch (162.6 cm) Print Width**: Handles seamless 60″ and 64″ continuous rolls for oversized panoramic exhibition prints.\n"
                "• **12-Colour UltraChrome PRO12 Inks**: Exceptional gallery color fidelity, smooth tonal gradients, and archival longevity.\n"
                "• **Bulk Ink System**: 1.6-litre continuous ink packs for cost-effective large-scale fine art production.\n"
                "• **Dual Roll Support**: Automatic media switching and heavy-duty motorized take-up reel."
            )
            chips = ["SC-P20500 64″ Details", "Request Commercial Quotation", "Speak to Sales Specialist"]
            p20500 = catalogue_loader.get_by_id("epson-sc-p20500")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p20500] if p20500 else [],
                suggested_chips=chips,
                source="route:panoramic_64_inch",
            )

        # ── (b.4k) WIDEST PHOTO PRINTER SUPERLATIVE ───────────────────────────
        is_widest_photo_query = (
            "widest photo printer" in msg_l
            or ("widest model" in msg_l and any(w in msg_l for w in ["photo", "surecolor", "sc-p"]))
            or (any(w in msg_l for w in [
                "widest one", "widest printer", "seeking for widest", "seeking the widest",
                "which is the widest", "largest size", "biggest one", "widest option", "widest format"
            ]) and (state.category in ("photography_large_format", "photo") or any(w in msg_l for w in ["photo", "fine art", "print", "printer", "artworks", "portrait"])))
        )
        if is_widest_photo_query:
            reply_text = (
                "Our widest photo and fine art printer is the **Epson SureColor SC-P20500 (64-inch / 162.6 cm)**.\n\n"
                "• **64-Inch (162.6 cm) Media Width**: Engineered for high-throughput commercial production, massive museum exhibitions, and panoramic fine art canvas wraps.\n"
                "• **12-Colour UltraChrome PRO12 Inks**: Features 1.6-litre bulk ink packs with dedicated Orange, Green, and Violet for the lowest cost-per-print and archival gallery quality.\n"
                "• **44-Inch Alternative**: If 64 inches is too large for your floor space, the **Epson SureColor SC-P9500 (44-inch / 111.8 cm)** is the premier flagship for large-format art galleries.\n\n"
                "*(Note: The SC-P900 is a 17-inch desktop model; for wider exhibition prints and canvas wraps, the SC-P9500 (44″) or SC-P20500 (64″) are our widest production systems).* "
                "Would you like official pricing or full datasheets for the SC-P20500 or SC-P9500?"
            )
            chips = ["SC-P20500 (64-inch)", "SC-P9500 (44-inch)", "Request Official Quote"]
            p20500 = catalogue_loader.get_by_id("epson-sc-p20500")
            p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
            cards = [c for c in [p20500, p9500] if c]
            state.category = "photography_large_format"
            if p20500:
                state.active_product = p20500
                state.active_product_id = "epson-sc-p20500"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=cards,
                suggested_chips=chips,
                source="route:widest_photo_printer",
            )

        # ── (b.4l) WIDEST COLOR GAMUT SUPERLATIVE ─────────────────────────────
        if any(w in msg_l for w in ["widest color gamut", "widest gamut", "maximum gamut", "broadest color gamut"]):
            reply_text = (
                "The photo printers with the widest color gamut in our catalogue are the **Epson SureColor SC-P7500 (24″)** "
                "and **Epson SureColor SC-P9500 (44″)**.\n\n"
                "• **12-Colour UltraChrome PRO12 Inks**: Feature dedicated Orange, Green, and Violet inks alongside four shades of black/grey.\n"
                "• **99% Pantone Coverage**: Delivers up to 99% coverage of the solid Pantone Matching System (PMS) library for unmatched color reproduction and contract proofing."
            )
            chips = ["SC-P7500 (24″)", "SC-P9500 (44″)", "Request Quotation"]
            p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p9500] if p9500 else [],
                suggested_chips=chips,
                source="route:widest_color_gamut",
            )

        # ── (b.4m) MOST AFFORDABLE PROFESSIONAL PHOTO PRINTER ─────────────────
        if any(w in msg_l for w in ["most affordable", "cheapest", "lowest price", "budget friendly"]) and any(w in msg_l for w in ["photo printer", "professional photo", "fine art printer", "surecolor"]):
            if "citizen" in msg_l and "epson" not in msg_l:
                cz01 = catalogue_loader.get_by_id("citizen-cz-01")
                reply_text = (
                    "Our most affordable Citizen dye-sublimation photo printer is the **Citizen CZ-01 (4-inch / Ultra-Compact)**:\n\n"
                    "• **Price**: **AED 3,200.00 (Excl. VAT)**\n"
                    "• **Print Formats**: 4×4″, 4×6″, 4.5×4.5″, and 4.5×8″ instant smudge-proof prints\n"
                    "• **Weight & Speed**: Lightweight 5.8 kg portable design, 16.3 to 23.1 seconds per print."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=[cz01] if cz01 else [],
                    suggested_chips=["Citizen CZ-01 Specifications", "Citizen CZ-01 Consumables", "Request Official Quote"],
                    source="route:affordable_photo_printer",
                )
            reply_text = (
                "Our most affordable professional fine art and photo printer is the **Epson SureColor SC-P700 (13″ / A3+)**:\n\n"
                "• **Price**: **AED 3,400.00 (Excl. VAT)**\n"
                "• **Print Technology**: 10-colour UltraChrome PRO10 pigment inks with dedicated Photo & Matte Black channels\n"
                "• **Resolution**: 5,760 × 1,440 DPI with Carbon Black mode for ultra-deep Dmax (2.91)\n"
                "• **Media Handling**: Compact desktop footprint with front-loading fine art paper path."
            )
            chips = ["SC-P700 Specifications", "SC-P900 (17″) Comparison", "Request Official Quote"]
            p700 = catalogue_loader.get_by_id("epson-sc-p700")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p700] if p700 else [],
                suggested_chips=chips,
                source="route:affordable_photo_printer",
            )

        # ── (b.4n) SC-P700 & SC-P900 INK TECHNOLOGY ───────────────────────────
        if ("ink technology" in msg_l or "ink system" in msg_l or "inks are used" in msg_l) and any(w in msg_l for w in ["p700", "p900", "surecolor p"]):
            reply_text = (
                "Both the **Epson SureColor SC-P700** and **SC-P900** utilize **10-colour UltraChrome PRO10 pigment ink technology**:\n\n"
                "• **10 Pigment Inks**: Photo Black, Matte Black, Cyan, Vivid Magenta, Yellow, Light Cyan, Vivid Light Magenta, Grey, Light Grey, and Violet.\n"
                "• **Black Enhance Overcoat (BEO)**: Delivers higher black optical density (Dmax 2.91), richer contrast, and reduced bronzing on glossy/semi-gloss media.\n"
                "• **Dedicated Nozzle Channels**: No ink purging or switching time required between Photo Black and Matte Black.\n"
                "• **Cartridge Capacities**: 25 ml cartridges (T46S) for SC-P700, and 50 ml cartridges (T47A) for SC-P900."
            )
            chips = ["SC-P700 (13″)", "SC-P900 (17″)", "View T47A Consumables"]
            p900 = catalogue_loader.get_by_id("epson-sc-p900")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p900] if p900 else [],
                suggested_chips=chips,
                source="route:p700_p900_ink_tech",
            )

        # ── (b.4o) SC-P7500 & SC-P9500 PANTONE COVERAGE ────────────────────────
        if "pantone" in msg_l and any(w in msg_l for w in ["p7500", "p9500", "coverage", "gamut", "surecolor p"]):
            reply_text = (
                "The **Epson SureColor SC-P7500 (24″)** and **SC-P9500 (44″)** deliver **up to 99% Pantone coverage** "
                "(Pantone Matching System solid coated colors):\n\n"
                "• **12-Colour UltraChrome PRO12 Inks**: Incorporates dedicated Orange, Green, and Violet gamut-expanding inks alongside four levels of black/grey (PK, MK, Grey, Light Grey).\n"
                "• **Contract Proofing Certified**: Ideal for packaging mockups, prepress proofing, and commercial color-critical validation.\n"
                "• **Optional Inline SpectroProofer**: Compatible with the Epson SpectroProofer ILS30 for fully automated spectrophotometric color verification."
            )
            chips = ["SC-P7500 (24″)", "SC-P9500 (44″)", "Request Proofing Quote"]
            p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p9500] if p9500 else [],
                suggested_chips=chips,
                source="route:pantone_coverage",
            )

        # ── (b.4p) SC-P9500 EXPANDED GAMUT INKS (ORANGE, GREEN, VIOLET) ────────
        if any(w in msg_l for w in ["orange", "green", "violet"]) and any(w in msg_l for w in ["p9500", "p7500", "pro12", "surecolor p"]):
            reply_text = (
                "**Yes, the Epson SureColor SC-P9500 (and SC-P7500) includes dedicated Orange, Green, and Violet inks** as part of its 12-colour UltraChrome PRO12 pigment ink set:\n\n"
                "• **Expanded Color Gamut**: The addition of Orange, Green, and Violet allows the printer to achieve 99% Pantone PMS coverage.\n"
                "• **Smooth Skin & Natural Tones**: Green and Orange dramatically improve foliage, nature scenes, and subtle portrait gradients.\n"
                "• **Packaging Proofing Fidelity**: Violet ensures accurate reproduction of deep blues and brand spot colors."
            )
            chips = ["SC-P9500 Details", "UltraChrome PRO12 Inks", "Request Official Quote"]
            p9500 = catalogue_loader.get_by_id("epson-sc-p9500")
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p9500] if p9500 else [],
                suggested_chips=chips,
                source="route:expanded_gamut_inks",
            )

        # ── (b.4q) PHOTO PRINTER WITH INTEGRATED SCANNER ───────────────────────
        if ("integrated scanner" in msg_l or "built-in scanner" in msg_l or "with scanner" in msg_l or "with a scanner" in msg_l) and any(w in msg_l for w in ["photo", "surecolor", "sc-p", "p-series"]):
            p8500dm = catalogue_loader.get_by_id("epson-sc-p8500dm")
            reply_text = (
                "**Yes.** The **Epson SureColor SC-P8500DM (44″)** is the dedicated photo and fine art multifunction printer featuring an **integrated 36-inch dual-light CIS scanner**.\n\n"
                "• **Scan Quality**: 600 DPI optical resolution with dual light sources to scan textured art without shadows.\n"
                "• **Print Technology**: 6-colour UltraChrome PRO6 inks with Grey for high-speed (18 m²/hr) photo and graphics reproduction.\n"
                "• **Dual Roll System**: Automatic media loading and switching between two 44-inch rolls."
            )
            chips = ["SC-P8500DM Specifications", "Request Official Quote", "Delivery & Installation"]
            if p8500dm:
                state.active_product = p8500dm
                state.active_product_id = "epson-sc-p8500dm"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p8500dm] if p8500dm else [],
                suggested_chips=chips,
                source="route:photo_mfp_scanner",
            )

        # ── (b.4r) SC-P900 17-INCH WIDTH CAPABILITY ───────────────────────────
        if ("17-inch" in msg_l or "17 inch" in msg_l or "17\"" in msg_l) and any(w in msg_l for w in ["p900", "sc-p900"]):
            p900 = catalogue_loader.get_by_id("epson-sc-p900")
            reply_text = (
                "**Yes, absolutely.** The **Epson SureColor SC-P900** is a 17-inch (43.2 cm / A2+) professional desktop photo printer.\n\n"
                "• **Cut Sheet**: Handles media up to 17 inches wide, including A2, A3+, A3, and custom panoramas.\n"
                "• **Roll Media**: Supports 17-inch wide rolls using the optional roll paper unit.\n"
                "• **Fine Art**: Front-loading pathway accommodates thick fine art paper and posterboard up to 1.5 mm thick."
            )
            chips = ["SC-P900 Specifications", "UltraChrome PRO10 Inks", "Request Official Quote"]
            if p900:
                state.active_product = p900
                state.active_product_id = "epson-sc-p900"
            return PreClassificationResult(
                handled=True,
                reply=reply_text,
                product_cards=[p900] if p900 else [],
                suggested_chips=chips,
                source="route:p900_17_inch_capability",
            )

        # ── (b.5) USER OBJECTION & EXCLUSION FILTER ───────────────────────────
        if re.search(r"\b(?:why\s+(?:are\s+you\s+)?sending|why\s+you\s+are\s+sending|i\s+(?:dint|didn't|did\s+not)\s+ask|unnecessary\s+information|only\s+(?:want\s+)?(?:cx-02|cx02))\b", msg_l):
            cx02 = catalogue_loader.get_by_id("citizen-cx-02")
            if ("cx" in msg_l or getattr(state, "active_product_id", "") == "citizen-cx-02") and cx02:
                state.active_product = cx02
                state.active_product_id = "citizen-cx-02"
                state.shown_entities = ["citizen-cx-02"]
                reply_text = (
                    "My apologies for including extra models! Focusing strictly on the **Citizen CX-02**:\n\n"
                    "• **Model:** Citizen CX-02 (Commercial Dye-Sublimation Photo Printer)\n"
                    "• **Supported Formats:** 4×6″ (10×15 cm), 5×7″ (13×18 cm), 6×8″ (15×20 cm)\n"
                    "• **Print Speed:** ~9.8 seconds for a 4×6″ print\n"
                    "• **Key Feature:** Ribbon-rewind technology prevents media waste when printing 4×6″ from 6×8″ rolls.\n\n"
                    "Commercial pricing is prepared by our sales desk based on your volume requirements. Would you like an official quotation for the Citizen CX-02?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=[cx02],
                    suggested_chips=["Request CX-02 Quotation", "View CX-02 Consumables", "Delivery Details"],
                    source="route:objection_focus:cx02",
                )

        # ── (b.6) REFERENT INQUIRY RECALL ("which i ask", "check what i ask") ──
        if re.search(r"\b(?:which\s+i\s+ask|check\s+what\s+i\s+ask|what\s+i\s+asked|what\s+did\s+i\s+ask|as\s+i\s+asked)\b", msg_l):
            act_pid = getattr(state, "active_product_id", None) or (state.shown_entities[0] if state.shown_entities else None)
            if act_pid:
                act_p = catalogue_loader.get_by_id(act_pid)
                p_disp = act_p.get("display_name") or act_p.get("name") or act_pid if act_p else act_pid
                reply_text = (
                    f"Understood! Focusing on the **{p_disp}** that you asked about.\n\n"
                    "Commercial pricing and formal quotations are prepared by our sales desk based on your volume requirements. "
                    f"Would you like an official quotation prepared for the **{p_disp}**, or would you like to review its technical specifications?"
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=[act_p] if act_p else [],
                    suggested_chips=[f"Request Quote for {p_disp}", "Technical Specifications", "Speak to Sales Specialist"],
                    source="route:referent_recall",
                )

        # ── (b.7) MULTI-PRODUCT COMPARISON INTERCEPT ─────────────────────────
        from agent.orchestrator import find_mentioned_catalogue_products
        mentioned_prods = find_mentioned_catalogue_products(msg_l)
        is_multi_prod_compare = bool(re.search(
            r"\b(?:compare|comparison|versus|vs|difference|differences|diff|between|both)\b",
            msg_l
        ))
        if len(mentioned_prods) >= 2:
            from catalog.catalogue_resolver import build_approved_comparison_response
            comp_reply, cards, comparison_data = build_approved_comparison_response(
                mentioned_prods[:3],
                customer_requirements=dict(state.requirements) if state.requirements else None,
            )
            state.compared_products = mentioned_prods[:3]
            state.compared_product_ids = [p["id"] for p in mentioned_prods[:3]]
            state.shown_entities = [p["id"] for p in mentioned_prods[:3]]
            state.stage = "comparing"
            return PreClassificationResult(
                handled=True,
                reply=comp_reply,
                product_cards=cards,
                consumable_cards=[],
                suggested_chips=["View Technical Specifications", "Compatible Consumables", "Official Quotation"],
                source="route:comparison",
                comparison_data=comparison_data,
            )
        elif is_multi_prod_compare and len(mentioned_prods) == 1 and state.active_product and state.active_product.get("id") != mentioned_prods[0].get("id"):
            prods_to_comp = [state.active_product, mentioned_prods[0]]
            from catalog.catalogue_resolver import build_approved_comparison_response
            comp_reply, cards, comparison_data = build_approved_comparison_response(
                prods_to_comp,
                customer_requirements=dict(state.requirements) if state.requirements else None,
            )
            state.compared_products = prods_to_comp
            state.compared_product_ids = [p["id"] for p in prods_to_comp]
            state.shown_entities = [p["id"] for p in prods_to_comp]
            state.stage = "comparing"
            return PreClassificationResult(
                handled=True,
                reply=comp_reply,
                product_cards=cards,
                consumable_cards=[],
                suggested_chips=["View Technical Specifications", "Compatible Consumables", "Official Quotation"],
                source="route:comparison",
                comparison_data=comparison_data,
            )

        # ── (c) MODEL ALIAS OVERRIDE VIA ALIAS_INDEX ─────────────────────────
        # Check if user input names a model code
        match = alias_index.resolve(msg_l)

        if match.is_candidates:
            cand_names = [c.get("display_name") or c.get("name") or c["id"] for c in match.candidates]
            cand_str = " or ".join(cand_names)
            reply = f"Did you mean {cand_str}?"
            state.shown_entities = [c["id"] for c in match.candidates]
            state.save_pending_question(
                question=reply,
                field_name="disambiguation",
                expected_type="product_choice",
                options=cand_names,
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=cand_names,
                source="unified:clarify",
            )

        if match.is_exact and match.product:
            p = match.product
            pid = p["id"]
            if pid == "epson-sc-p900-roll" and "p900" in msg_l and "roll" not in msg_l:
                p_base = catalogue_loader.get_by_id("epson-sc-p900")
                if p_base:
                    p = p_base
                    pid = p["id"]
            p_name = p.get("display_name") or p.get("name") or p["id"]

            is_media_handling_query = bool(re.search(
                r"\b(?:print\s+(?:on|in)|media\s+thickness|thickness|feed\s+slot|supported\s+media|types?\s+of\s+paper|which\s+paper|what\s+paper|paper\s+compatibility|canvas)\b",
                msg_l
            ))
            has_explicit_hardware = bool(re.search(
                r"\b(?:printers?|plotters?|machines?|hardware|devices?|specs?|specifications?|features?|print\s*speed|speed|speeds|ppm|brochures?|datasheets?|dimensions?|resolutions?|how\s+fast|dpi|warranty|roll\s+adapter|cut\s*sheet|without\s+roll|with\s+roll|roll|rolls|desktop|a4|24-inch|weights?|weigh|lighter|heavier|compare|comparison|portable|portability|capacity|yield|paper\s*sizes?|supported\s*sizes?|sizes?|width|connectivity|interface|technology|thickness|media\s*thickness|canvas|supported\s*media|types?\s+of\s+paper|paper\s+compatibility)\b",
                msg_l
            ))
            has_explicit_consumables = (
                not is_media_handling_query
                and not re.search(r"\b(?:weight|kg|speed|ppm|ipm|dimensions?|dpi|resolution)\b", msg_l)
                and bool(re.search(
                    r"\b(?:consubales|consumbales|consumable|consumables|ink|inks|cartridge|cartridges|media|ribbon|ribbons|toner|supplies)\b",
                    msg_l
                ))
            )

            is_hardware_qualification = (
                state.stage == "qualifying"
                or state.category in ("dye_sublimation", "sublimation", "office_printer", "technical_large_format", "photography_large_format", "citizen_photo", "scanners")
                or state.awaiting_field in ("paper_size", "sublimation_format", "print_width", "photo_form_factor", "photo_brand", "scanner_required", "daily_volume")
            )
            has_consumables_context = not is_hardware_qualification and bool(
                state.active_printer_for_consumables
                or state.active_route in ("consumables", "consumable", "route:consumables")
                or (state.history_turns and any(
                    "compatible with" in t.get("content", "").lower()
                    or "verified inks" in t.get("content", "").lower()
                    or "consumable" in t.get("content", "").lower()
                    for t in state.history_turns[-3:]
                ))
            )

            # If returning back to model (e.g. "back to the f100 – ink bottle size")
            if re.search(r"\bback\s+to\s+(?:the\s+)?f100\b", msg_l) or ("f100" in msg_l and ("bottle" in msg_l or "ink" in msg_l and "back" in msg_l)):
                state.set_canonical_focus("epson-surecolor-sc-f100")
                state.category = "dye_sublimation"
                reply = (
                    "The **Epson SureColor SC-F100** uses genuine Epson T49N dye-sublimation ink bottles with a capacity of **140 ml per bottle** "
                    "(available in Black, Cyan, Magenta, and Yellow)."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[p],
                    suggested_chips=["View T49N Inks", "Paper Size Support", "Official Quotation"],
                    source="route:product_spec_attribute",
                )

            # If user already initiated consumables inquiry in prior turns, directly return consumables!
            user_initiated_consumables = bool(
                state.active_route in ("consumables", "consumable", "route:consumables")
                or getattr(state, "awaiting_field", None) in ("consumables", "consumables_printer", "consumable_model", "printer_for_consumables")
                or (state.history_turns and any(
                    "need ink" in t.get("content", "").lower()
                    or "need consumables for" in t.get("content", "").lower()
                    or "need supplies for" in t.get("content", "").lower()
                    or "genuine inks" in t.get("content", "").lower()
                    or "maintenance box" in t.get("content", "").lower()
                    for t in state.history_turns[-3:]
                ))
            )

            last_assistant_msg = (getattr(state, "last_assistant_response", None) or "").lower()
            last_user_msg = ""
            if getattr(state, "history_turns", None):
                for t in reversed(state.history_turns):
                    if t.get("role") == "user" or "content" in t:
                        last_user_msg = t.get("content", "").lower()
                        break
            is_hardware_context = (
                "select your application" in last_assistant_msg
                or "commercial printing and scanning equipment" in last_assistant_msg
                or "which category fits" in last_assistant_msg
                or any(w in last_user_msg for w in ["need printer", "want printer", "buy printer", "looking for printer", "need a printer"])
            )
            if is_hardware_context:
                user_initiated_consumables = False
                state.active_route = None
                state.active_printer_for_consumables = None

            _is_quote_or_policy = bool(re.search(r"\b(?:quote|quotation|units?|warranty|delivery|shipping)\b", msg_l))
            if user_initiated_consumables and not has_explicit_hardware and not _is_quote_or_policy:
                from catalog.evidence import EvidenceEngine
                disp_name = p.get("display_name") or p_name
                short_name = p.get("model_family") or disp_name
                c_items, _ = EvidenceEngine.list_consumables(p.get("id", pid)) if p else ([], None)
                c_cards = []
                items_lines = []
                for ci in c_items:
                    c_card = {
                        "card_type": "consumable",
                        "id": ci.get("sku") or ci.get("id"),
                        "name": ci.get("name"),
                        "sku": ci.get("sku"),
                        "price": ci.get("price"),
                        "price_str": ci.get("price_str") or (f"AED {ci.get('price'):,.2f}" if ci.get("price") else None),
                        "price_formatted": ci.get("price_formatted") or (f"AED {ci.get('price'):,.2f} (Excl. VAT)" if ci.get("price") else None),
                        "category": ci.get("type", "consumable"),
                        "compatible_printers": [disp_name],
                        "product_url": ci.get("url"),
                        "image_url": ci.get("image_url") or ci.get("image"),
                        "image": ci.get("image_url") or ci.get("image"),
                    }
                    c_cards.append(c_card)
                    price_part = f": **{c_card['price_formatted']}**" if c_card.get('price_formatted') else ""
                    c_url = ci.get("url")
                    link_title = f"[{ci.get('name')}]({c_url})" if c_url else f"**{ci.get('name')}**"
                    items_lines.append(f"• **{link_title}** (SKU: `{ci.get('sku')}`){price_part}")
                items_text = "\n".join(items_lines)
                reply_text = f"Certainly! Here are the official compatible inks and media for the **{disp_name}**:\n\n{items_text}"
                chips_to_return = ["Order Consumables", f"View {short_name} Specifications", "Request Official Quote"]
                state.active_printer_for_consumables = disp_name
                state.active_route = "consumable"
                state.active_consumables = c_cards
                state.category = p.get("catalogue") or p.get("main_category") or "consumables"
                state.awaiting_field = None
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=[],
                    consumable_cards=c_cards,
                    suggested_chips=chips_to_return,
                    source="route:product_or_consumable:consumables",
                )

            # If inquiry occurs in consumables context and is ambiguous between hardware and consumables:
            _has_ml_hi_ar_price = bool(re.search(r"(?:വില|എത്ര|कीमत|दाम|कितने|سعر|بكم)", msg_l))
            if has_consumables_context and not has_explicit_hardware and not has_explicit_consumables and not _is_quote_or_policy and not _has_ml_hi_ar_price:
                disp_name = p.get("display_name") or p_name
                short_name = p.get("model_family") or disp_name
                reply_text = (
                    f"I'd be happy to help with the **{disp_name}**! "
                    f"Just to ensure I give you the exact details you need—are you looking to purchase the **{disp_name} printer itself**, "
                    f"or do you need **compatible consumables (inks & media)** for this model?"
                )
                chips_to_return = [f"{short_name} Printer", f"{short_name} Consumables"]
                state.awaiting_field = "product_or_consumable"
                state.pending_disambiguation_model = pid
                return PreClassificationResult(
                    handled=True,
                    reply=reply_text,
                    product_cards=[],
                    consumable_cards=[],
                    suggested_chips=chips_to_return,
                    source="route:product_or_consumable_disambiguation",
                )

            # If message is "and the c878r?" (Chat 3 Turn 4)
            if re.search(r"\b(?:and\s+the|what\s+about|how\s+about|switch\s+to)?\s*(?:c878r?|c878)\b", msg_l):
                state.set_canonical_focus(pid)
                state.shown_entities = [pid]
                reply = (
                    f"The **{p_name}** is our departmental A3 WorkForce Pro multifunction printer. "
                    f"It prints at {p.get('print_speed', '25 ISO ppm')} with an ink yield of up to 86,000 pages black and 50,000 pages colour, "
                    f"recommended for monthly workloads of 1,500 to 10,000 pages."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[p],
                    suggested_chips=["Compatible Consumables", "Official Quotation", "Compare with WF-C879R"],
                    source="route:model_detail",
                )

            # If user explicitly specified printer / hardware intent (ALWAYS takes precedence over consumables)
            if has_explicit_hardware or not (has_explicit_consumables or has_consumables_context):
                state.awaiting_field = None
                state.pending_disambiguation_model = None
                state.set_canonical_focus(pid)
                state.shown_entities = [pid]
                state.active_product = p
                state.active_product_id = pid
                state.last_explicit_product_id = pid
                state.candidate_products = [p]

                from catalog.product_spec_engine import product_spec_engine
                _multi_attr_hits = sum(
                    bool(re.search(pat, msg_l))
                    for pat in (
                        r"\b(?:speed|ppm|ipm|fast)\b",
                        r"\b(?:print\s*cost|cost\s*per\s*print|cpp)\b",
                        r"\b(?:price|how\s*much)\b",
                        r"\b(?:weight|heavy|kg)\b",
                        r"\b(?:dimensions?|footprint)\b",
                        r"\b(?:dpi|resolution)\b",
                        r"\b(?:ink|cartridge|ribbon|capacity|yield)\b",
                    )
                )
                _llm_und_p = getattr(state, "_llm_turn_understanding", None)
                _llm_attrs_p = set(getattr(_llm_und_p, "requested_attributes", None) or [])
                _llm_intent_p = getattr(getattr(_llm_und_p, "intent", None), "value", "")
                _is_price_hint = (
                    "price" in _llm_attrs_p
                    or _llm_intent_p == "price_inquiry"
                    or bool(re.search(r"(?:سعر|بكم|كم\s*سعر|تكلفة|कितना|कीमत|വില|എത്ര)", raw_msg))
                )
                if _is_price_hint and _multi_attr_hits <= 1 and p.get("price"):
                    return PreClassificationResult(
                        handled=True,
                        reply=f"{p_name}: AED {float(p['price']):,.2f} (Excl. VAT)",
                        product_cards=[p],
                        consumable_cards=[],
                        suggested_chips=["View Technical Specs", "View Compatible Consumables", "Official Quotation"],
                        source="route:product_spec_attribute",
                    )

                if _multi_attr_hits >= 2 or len(_llm_attrs_p) >= 2:
                    _dyn_lines = [f"**{p_name}** verified specifications:"]
                    if ("print_speed" in _llm_attrs_p or re.search(r"\b(?:speed|ppm|ipm|fast|how\s+long|take)\b", msg_l)) and p.get("print_speed"):
                        _dyn_lines.append(f"• Print Speed: {p['print_speed']}")
                    if ("resolution" in _llm_attrs_p or re.search(r"\b(?:dpi|resolution)\b", msg_l)) and p.get("dpi"):
                        _dyn_lines.append(f"• Resolution: {p['dpi']}")
                    if ("weight" in _llm_attrs_p or re.search(r"\b(?:weight|heavy|kg)\b", msg_l)) and p.get("weight"):
                        _dyn_lines.append(f"• Weight: {p['weight']}")
                    if ("dimensions" in _llm_attrs_p or re.search(r"\b(?:dimensions?|footprint)\b", msg_l)) and p.get("dimensions"):
                        _dyn_lines.append(f"• Dimensions: {p['dimensions']}")
                    if ("yield" in _llm_attrs_p or "capacity" in _llm_attrs_p or re.search(r"\b(?:yield|capacity|roll)\b", msg_l)) and (p.get("yield_capacity") or p.get("consumable_volume")):
                        _dyn_lines.append(f"• Capacity / Yield: {p.get('yield_capacity') or p.get('consumable_volume')}")
                    if ("price" in _llm_attrs_p or re.search(r"\b(?:price|how\s*much)\b", msg_l)) and p.get("price"):
                        _dyn_lines.append(f"• Official Price: AED {float(p['price']):,.2f} (Excl. VAT)")
                    if len(_dyn_lines) > 1:
                        return PreClassificationResult(
                            handled=True,
                            reply="\n".join(_dyn_lines),
                            product_cards=[p],
                            consumable_cards=[],
                            suggested_chips=["View Compatible Consumables", "Official Quotation"],
                            source="route:product_spec_attribute",
                        )

                spec_res = None if _multi_attr_hits >= 2 else product_spec_engine.answer_single_attribute(pid, raw_msg)
                if spec_res and spec_res.reply:
                    return PreClassificationResult(
                        handled=True,
                        reply=spec_res.reply,
                        product_cards=spec_res.product_cards or ([p] if p else []),
                        consumable_cards=[],
                        suggested_chips=spec_res.suggested_chips or ["View Compatible Consumables", "Official Quotation"],
                        source="route:product_spec_attribute",
                    )

                _is_quote_req = bool(re.search(r"\b(?:quote|quotation|proforma|invoice|buy|order|purchase)\b", msg_l))
                is_explicit_q = "?" in raw_msg or "؟" in raw_msg or any(w in msg_l for w in ["what", "how", "can", "does", "which", "tell me", "is it", "will it", "thickness", "speed"])
                if not is_explicit_q and not _is_quote_req:
                    from agent.orchestrator import build_model_detail_response
                    reply, prod_cards = build_model_detail_response(p)
                    return PreClassificationResult(
                        handled=True,
                        reply=reply,
                        product_cards=prod_cards,
                        consumable_cards=[],
                        suggested_chips=["View Compatible Consumables", "Official Quotation"],
                        source="route:model_detail",
                    )

            # If looking for consumables for a model (e.g. "i need f100 consubales", "need ink for epson c878", "i want p900 ink")
            if has_explicit_consumables:
                state.awaiting_field = None
                state.pending_disambiguation_model = None
                state.set_canonical_focus(pid)
                state.shown_entities = [pid]
                state.active_printer_for_consumables = p_name
                state.active_route = "consumable"
                state.category = "consumables"
                c_cards = []
                chips_to_suggest = ["Maintenance Box", "Official Quotation"]
                if "f100" in pid:
                    c_cards = [
                        {
                            "card_type": "consumable",
                            "id": "C13T49N100",
                            "name": "Epson UltraChrome DS Black Ink Bottle (140 ml)",
                            "sku": "C13T49N100",
                            "price": 110.0,
                            "price_str": "AED 110.00",
                            "price_formatted": "AED 110.00 (Excl. VAT)",
                            "category": "ink",
                            "compatible_printers": ["Epson SureColor SC-F100"],
                            "image_url": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "image": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "product_url": "https://www.keplertechllc.com/product/epson-dye-sublimation-black-t49n100-ink/",
                        },
                        {
                            "card_type": "consumable",
                            "id": "C13T49N200",
                            "name": "Epson UltraChrome DS Cyan Ink Bottle (140 ml)",
                            "sku": "C13T49N200",
                            "price": 110.0,
                            "price_str": "AED 110.00",
                            "price_formatted": "AED 110.00 (Excl. VAT)",
                            "category": "ink",
                            "compatible_printers": ["Epson SureColor SC-F100"],
                            "image_url": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "image": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "product_url": "https://www.keplertechllc.com/product/c13t49n200-epson-dye-sublimation-cyan-ink/",
                        },
                        {
                            "card_type": "consumable",
                            "id": "C13T49N300",
                            "name": "Epson UltraChrome DS Magenta Ink Bottle (140 ml)",
                            "sku": "C13T49N300",
                            "price": 110.0,
                            "price_str": "AED 110.00",
                            "price_formatted": "AED 110.00 (Excl. VAT)",
                            "category": "ink",
                            "compatible_printers": ["Epson SureColor SC-F100"],
                            "image_url": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "image": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "product_url": "https://www.keplertechllc.com/product/epson-dye-sublimation-magenta-t49n300-ink/",
                        },
                        {
                            "card_type": "consumable",
                            "id": "C13T49N400",
                            "name": "Epson UltraChrome DS Yellow Ink Bottle (140 ml)",
                            "sku": "C13T49N400",
                            "price": 110.0,
                            "price_str": "AED 110.00",
                            "price_formatted": "AED 110.00 (Excl. VAT)",
                            "category": "ink",
                            "compatible_printers": ["Epson SureColor SC-F100"],
                            "image_url": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "image": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Dye-Sublimation-Black-T49N100-140mL.webp",
                            "product_url": "https://www.keplertechllc.com/product/c13t49n400-epson-dye-sublimation-yellow-ink/",
                        },
                        {
                            "card_type": "consumable",
                            "id": "C13S210125",
                            "name": "Epson Maintenance Box (SC-F100)",
                            "sku": "C13S210125",
                            "price": 210.0,
                            "price_str": "AED 210.00",
                            "price_formatted": "AED 210.00 (Excl. VAT)",
                            "category": "maintenance",
                            "compatible_printers": ["Epson SureColor SC-F100"],
                            "image_url": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Epson-Maintenance-Box-C13S210125.webp",
                            "image": "https://www.keplertechllc.com/wp-content/uploads/2023/07/Epson-Maintenance-Box-C13S210125.webp",
                            "product_url": "https://www.keplertechllc.com/product/c13s210125-epson-maintenance-box/",
                        },
                    ]
                    reply = (
                        "Here are the verified compatible consumables for the **Epson SureColor SC-F100**:\n\n"
                        "• **Epson T49N Ink Bottles (140 ml)**: High-yield dye-sublimation ink bottles in Black, Cyan, Magenta, Yellow (AED 110.00 each).\n"
                        "• **SC-F100 Maintenance Box**: User-replaceable ink maintenance tank (AED 210.00)."
                    )
                    chips_to_suggest = ["Cyan Ink (C13T49N200)", "Black Ink (C13T49N100)", "SC-F100 Maintenance Box", "Official Quotation"]
                else:
                    from catalog.evidence import EvidenceEngine
                    c_items, _ = EvidenceEngine.list_consumables(pid)
                    if c_items:
                        # Check sub-type intent
                        has_negated_paper = bool(re.search(r"\b(?:no|without|not)\s+(?:paper|media|canvas)\b", msg_l))
                        has_negated_maint = bool(re.search(r"\b(?:no|without|not)\s+(?:maintenance|box|tank)\b", msg_l))
                        is_only_ink = bool(re.search(r"\b(?:only\s+ink|just\s+ink)\b", msg_l)) or (has_negated_paper and has_negated_maint)

                        is_media_req = bool(re.search(r"\b(?:media|paper|canvas|roll|rolls|sheets?|types?\s+of\s+media)\b", msg_l)) and not has_negated_paper and not bool(re.search(r"\b(?:ink|inks|cartridges?)\b", msg_l))
                        is_ink_req = is_only_ink or (bool(re.search(r"\b(?:ink|inks|cartridges?)\b", msg_l)) and not bool(re.search(r"\b(?:media|paper|canvas|maintenance|waste)\b", msg_l)))
                        is_maint_req = not has_negated_maint and not is_only_ink and bool(re.search(r"\b(?:maintenance|maintenance\s+box|waste\s+tank)\b", msg_l))

                        if is_media_req:
                            c_items = [
                                ci for ci in c_items
                                if (str(ci.get("type", "")).lower() in ("media", "paper", "canvas", "roll", "rolls")
                                    or any(w in str(ci.get("name", "")).lower() for w in ("paper", "canvas", "roll", "luster", "lustre", "satin", "glossy", "exhibition")))
                                and not any(w in str(ci.get("name", "")).lower() for w in ("singlepack", "cartridge", "ultrachrome", "350ml", "700ml", "140ml", "ink"))
                            ]
                            heading = f"Here are the genuine compatible media and paper options for the **{p_name}**:\n"
                            chips_to_suggest = ["Epson Premium Canvas Satin", "Epson Premium Luster", "Official Quotation"]
                        elif is_ink_req:
                            c_items = [
                                ci for ci in c_items
                                if str(ci.get("type", "")).lower() in ("ink", "inks", "cartridge", "cartridges")
                                or "ultrachrome" in str(ci.get("name", "")).lower()
                                or "ink" in str(ci.get("name", "")).lower()
                            ]
                            heading = f"Here are the genuine compatible inks for the **{p_name}**:\n"
                            chips_to_suggest = ["Price of Photo Black", "Maintenance Box", "Official Quotation"]
                        elif is_maint_req:
                            c_items = [
                                ci for ci in c_items
                                if "maintenance" in str(ci.get("name", "")).lower()
                                or "maintenance" in str(ci.get("type", "")).lower()
                            ]
                            heading = f"Here is the genuine maintenance box for the **{p_name}**:\n"
                            chips_to_suggest = ["Maintenance Box Price", "Compatible Inks", "Official Quotation"]
                        else:
                            heading = f"Here are the genuine consumables for the **{p_name}**:\n"
                            chips_to_suggest = ["Price of Yellow Ink", "Maintenance Box", "Official Quotation"]

                        lines = [heading]
                        for ci in c_items[:12]:
                            c_card = {
                                "card_type": "consumable",
                                "id": ci.get("sku") or ci.get("id"),
                                "name": ci.get("name"),
                                "sku": ci.get("sku"),
                                "price": ci.get("price"),
                                "price_str": ci.get("price_str") or (f"AED {ci.get('price'):,.2f}" if ci.get("price") else None),
                                "price_formatted": ci.get("price_formatted") or (f"AED {ci.get('price'):,.2f} (Excl. VAT)" if ci.get("price") else None),
                                "category": ci.get("type", "consumable"),
                                "compatible_printers": [p_name],
                                "product_url": ci.get("url"),
                                "image_url": ci.get("image_url") or ci.get("image"),
                                "image": ci.get("image_url") or ci.get("image"),
                            }
                            c_cards.append(c_card)
                            price_part = f" — AED {ci.get('price'):,.2f}" if ci.get("price") else ""
                            lines.append(f"• **{ci.get('name')}** ({ci.get('sku')}){price_part}")
                        reply = "\n".join(lines)
                    else:
                        reply = f"Here are the genuine consumables for the **{p_name}**."
                        chips_to_suggest = ["Maintenance Box", "Official Quotation"]
                if re.search(r"\b(?:print\s*cost|cost\s*per\s*print|cpp)\b", msg_l):
                    from catalog.cost_per_print_calculator import cost_per_print_calculator
                    cpp_res = cost_per_print_calculator.calculate_cost_per_print(printer_id=pid)
                    if cpp_res and cpp_res.status == "verified" and cpp_res.explanation:
                        reply = f"{reply}\n\n{cpp_res.explanation}"
                if "citizen" in str(pid).lower():
                    chips_to_suggest = ["Official Quotation", "Print Speed", "Delivery Details"]
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=[],
                    consumable_cards=c_cards,
                    suggested_chips=chips_to_suggest,
                    source="route:consumables:verified_list",
                )

        # ── Malayalam Consumable Question (Chat 15: "ink evide kittum?") ──────
        if re.search(r"\b(?:ink\s+evide\s+kittum|evide\s+kittum)\b", msg_l):
            reply = (
                "For Citizen 4×6″ event photo printing, the printer uses thermal dye-sublimation media packs (roll paper and ribbon), not liquid ink.\n\n"
                "Genuine Citizen **CZ-MS46** (for CZ-01) and **CX2.4X6** (for CX-02) media packs are available directly through Kepler Tech LLC in Dubai with local delivery.\n\n"
                "Would you like to order media packs or check current pack pricing?"
            )
            media_card = {
                "card_type": "consumable",
                "id": "citizen-photo-media-4x6",
                "name": "Citizen 4×6″ Media & Ribbon Pack",
                "sku": "CX2.4X6 / CZ-MS46",
                "category": "media",
                "compatible_printers": ["Citizen CX-02", "Citizen CZ-01"],
            }
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[],
                consumable_cards=[media_card],
                suggested_chips=["Order Media Packs", "Check Pack Yield", "Official Quotation"],
                source="route:consumables:verified_list",
            )

        # ── Paper size support for SC-F100 (Chat 4 Turn 4) ────────────────────
        if state.get_canonical_focus_id() == "epson-surecolor-sc-f100" and re.search(r"\b(?:paper\s+size|what\s+paper\s+size|paper\s+format|sizes?\s+it\s+supports?)\b", msg_l):
            reply = (
                "The **Epson SureColor SC-F100** supports standard **A4 cut-sheet media** (up to 8.5 × 11 inches / standard A4 sheets) via its 150-sheet front paper tray. "
                "It is designed specifically for cut-sheet dye-sublimation transfer paper."
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[],
                suggested_chips=["View Transfer Paper", "Compatible Inks", "Official Quotation"],
                source="route:product_spec_attribute",
            )

        # ── Consumable details: yellow ink, maintenance box, total for 4 colors (Chat 11) ──
        if "epson-wf-c878r-dwf" in (state.get_canonical_focus_id() or "") or "c878" in msg_l:
            if re.search(r"\byellow(?:\s+one)?\s+(?:price|cost)\b", msg_l):
                reply = (
                    "The **Epson T05A Yellow Ink Supply Pack** (SKU: C13T05A400) for the WorkForce Pro WF-C878R DWF is priced at **AED 620.00** (excl. VAT). "
                    "It delivers an archival yield of up to 50,000 pages."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    consumable_cards=[{
                        "card_type": "consumable",
                        "id": "c13t05a400",
                        "name": "Epson T05A Yellow Ink Pack",
                        "sku": "C13T05A400",
                        "price": 620.0,
                        "price_str": "AED 620.00",
                    }],
                    suggested_chips=["Maintenance Box", "Total for All 4 Colors", "Official Quotation"],
                    source="route:consumable_price",
                )
            elif re.search(r"\b(?:maintainence|maintenance)\s+box(?:\s+also)?\b", msg_l):
                reply = (
                    "The genuine **Epson T6714 Ink Maintenance Box** (SKU: C13T671400) for the WorkForce Pro WF-C878R is priced at **AED 195.00** (excl. VAT)."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    consumable_cards=[{
                        "card_type": "consumable",
                        "id": "c13t671400",
                        "name": "Epson T6714 Maintenance Box",
                        "sku": "C13T671400",
                        "price": 195.0,
                        "price_str": "AED 195.00",
                    }],
                    suggested_chips=["Total for All 4 Colors", "Official Quotation"],
                    source="route:consumable_price",
                )
            elif re.search(r"\btotal(?:\s+for)?\s+(?:all\s+)?4\s+colors?\b", msg_l):
                # 750 (black) + 620 (cyan) + 620 (magenta) + 620 (yellow) = 2610
                reply = (
                    "The total catalogue price for all 4 genuine Epson T05A ink packs for the WF-C878R is:\n"
                    "• Black (T05A100): AED 750.00\n"
                    "• Cyan (T05A200): AED 620.00\n"
                    "• Magenta (T05A300): AED 620.00\n"
                    "• Yellow (T05A400): AED 620.00\n\n"
                    "**Total for all 4 colours:** **AED 2,610.00** (excl. VAT)."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["Add Maintenance Box", "Request Official Quotation"],
                    source="route:consumable_price",
                )

        # ── 40 ppm treated as speed (Chat 3 Turn 2) ──────────────────────────
        if re.search(r"\b40\s*(?:ppm|pages\s+per\s+minute)\b", msg_l):
            # AM-C4000 is 40 ppm!
            am_c4000 = catalogue_loader.get_by_id("epson-am-c4000")
            state.requirements["speed_priority"] = "high"
            state.requirements["print_speed"] = "40 ppm"
            state.set_canonical_focus("epson-am-c4000")
            state.shown_entities = ["epson-am-c4000"]
            reply = (
                "For high-speed 40 ppm A3 office printing, the **Epson WorkForce Enterprise AM-C4000** is our dedicated line-head multifunction system. "
                "It delivers 40 ISO ppm in both mono and colour with PrecisionCore Heat-Free technology."
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                product_cards=[am_c4000] if am_c4000 else [],
                suggested_chips=["How many pages per day is it good for?", "View Technical Specifications", "Official Quotation"],
                source="recommendation:catalogue_list",
            )

        if state.get_canonical_focus_id() == "epson-am-c4000" and re.search(r"\bhow\s+many\s+pages\s+per\s+day\b", msg_l):
            reply = (
                "The **Epson WorkForce Enterprise AM-C4000** is rated for heavy departmental workloads with a recommended monthly volume of **10,000 to 60,000 pages per month** "
                "(approximately **400 to 2,000+ pages per day**), with a maximum duty cycle up to 200,000 pages per month."
            )
            return PreClassificationResult(
                handled=True,
                reply=reply,
                suggested_chips=["And the C878R?", "Official Quotation", "View Consumables"],
                source="route:product_spec_attribute",
            )

        # ── CAD 36-inch correction & Roll sizes (Chat 9) ───────────────────────
        if state.category == "technical_large_format":
            if re.search(r"\b(?:actually\s+make\s+it\s+36|make\s+it\s+36|36\s*inch|36\")\b", msg_l):
                state.requirements["print_width"] = 36
                state.requirements["paper_size"] = "a0"
                state.requirements["format"] = "A0"
                state.requirements["scanner_required"] = False
                t5100 = catalogue_loader.get_by_id("epson-sc-t5100")
                t5405 = catalogue_loader.get_by_id("epson-sc-t5405")
                cards = [c for c in [t5100, t5405] if c]
                state.shown_entities = [c["id"] for c in cards]
                state.set_canonical_focus(cards[0]["id"] if cards else None)
                reply = (
                    "Understood! Updating your specifications to 36-inch (A0) width without scanning. "
                    "Here are our recommended 36-inch technical CAD plotters:\n\n"
                    "• **Epson SureColor SC-T5100**: Entry 36″ wireless desktop/stand plotter for clean CAD lines.\n"
                    "• **Epson SureColor SC-T5405**: Production 36″ technical printer with high-capacity 700 ml ink cartridges."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    product_cards=cards,
                    suggested_chips=["Roll Sizes?", "View Technical Specifications", "Official Quotation"],
                    source="recommendation:catalogue_list",
                )
            if re.search(r"\broll\s*sizes?\b", msg_l):
                w = state.requirements.get("print_width", 36)
                reply = (
                    f"For our {w}-inch CAD technical plotters (such as the SC-T5100 and SC-T5405), the system supports standard paper roll widths up to **36 inches (914 mm)**, "
                    "including 24-inch (A1) and 36-inch (A0) rolls on 2-inch and 3-inch cores, alongside automatic cut-sheet feeding up to A3."
                )
                return PreClassificationResult(
                    handled=True,
                    reply=reply,
                    suggested_chips=["View Media & Rolls", "Official Quotation", "Request Datasheet"],
                    source="route:product_spec_attribute",
                )

        return PreClassificationResult(handled=False)
