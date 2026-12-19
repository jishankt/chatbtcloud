"""
Hierarchical Funnel RAG Retriever for Kepler Tech SalesAI.
Retrieves and compiles progressive disclosure context across:
- Tier 1: Company Profile, Showroom & Delivery Logistics
- Tier 2: Manufacturer Brand & Patented Core Technologies
- Tier 3: Category Taxonomy, Application Sizing & Workload Matching
- Tier 4: Deep Product Specifications, Verified Pricing & Inks
"""

import os
import json
import logging
import re
from typing import Dict, Any, List, Optional, Tuple
from pydantic import BaseModel, Field

from rag.hierarchical_router import hierarchical_router, FunnelRouteDecision

logger = logging.getLogger("rag.hierarchical_retriever")

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "rag")


class HierarchicalContextPayload(BaseModel):
    query: str
    primary_tier: str
    active_tiers: List[str]
    company_context: Optional[str] = None
    brand_context: Optional[str] = None
    category_context: Optional[str] = None
    product_context: Optional[str] = None
    assembled_prompt_context: str
    suggested_chips: List[str] = Field(default_factory=list)
    product_cards: List[Dict[str, Any]] = Field(default_factory=list)


class HierarchicalRagRetriever:
    """Multi-tier progressive disclosure retriever for Kepler Tech."""

    def __init__(self, data_dir: str = DATA_DIR):
        self.data_dir = data_dir
        self.tier1_data: Dict[str, Any] = {}
        self.tier2_data: Dict[str, Any] = {}
        self.tier3_data: Dict[str, Any] = {}
        self.tier4_data: Dict[str, Any] = {}
        self.products_by_id: Dict[str, Dict[str, Any]] = {}
        self.products_by_name: Dict[str, Dict[str, Any]] = {}
        self._load_stores()

    def _load_stores(self):
        """Loads all four progressive disclosure JSON stores."""
        t1_path = os.path.join(self.data_dir, "tier1_company.json")
        t2_path = os.path.join(self.data_dir, "tier2_brands.json")
        t3_path = os.path.join(self.data_dir, "tier3_categories.json")
        t4_path = os.path.join(self.data_dir, "tier4_products.json")

        if os.path.exists(t1_path):
            with open(t1_path, "r", encoding="utf-8") as f:
                self.tier1_data = json.load(f).get("company_profile", {})

        if os.path.exists(t2_path):
            with open(t2_path, "r", encoding="utf-8") as f:
                self.tier2_data = json.load(f).get("brands", {})

        if os.path.exists(t3_path):
            with open(t3_path, "r", encoding="utf-8") as f:
                self.tier3_data = json.load(f).get("categories", {})

        if os.path.exists(t4_path):
            with open(t4_path, "r", encoding="utf-8") as f:
                raw_t4 = json.load(f)
                prods = raw_t4.get("products", [])
                for p in prods:
                    pid = str(p.get("id", "")).lower()
                    if pid:
                        self.products_by_id[pid] = p
                    dname = str(p.get("display_name", "")).lower()
                    if dname:
                        self.products_by_name[dname] = p

        logger.info(
            f"HierarchicalRagRetriever loaded: T1 company profile, T2 {len(self.tier2_data)} brands, "
            f"T3 {len(self.tier3_data)} categories, T4 {len(self.products_by_id)} products."
        )

    # ── Tier 1: Company Profile ───────────────────────────────────────────────
    def get_company_context(self, query: str) -> str:
        """Formats relevant company, showroom, delivery, and warranty facts."""
        cp = self.tier1_data
        if not cp:
            return ""

        q_low = query.lower()
        parts = []

        # Always include basic identity + authorized partners
        parts.append(f"**Kepler Tech LLC**: {cp.get('name')} is an {cp.get('authorized_distributorships', [{}])[0].get('status', 'authorized distributor')} in Dubai, UAE.")

        if any(w in q_low for w in ["korejet", "innova", "olmec", "mirage", "aircast", "erp", "software", "paper", "partner", "brand", "distributor", "supplier"]):
            auth_lines = [
                f"  - **{b.get('brand')}** ({b.get('status')}): {b.get('portfolio')}"
                for b in cp.get("authorized_distributorships", [])
            ]
            if auth_lines:
                parts.append("• **Authorized Brands & Solutions**:\n" + "\n".join(auth_lines))

        comp_pos = cp.get("competitor_positioning", {})
        if comp_pos and any(w in q_low for w in ["canon", "hp", "brother", "ricoh", "xerox", "kyocera", "laser", "3d", "distributor", "supplier"]):
            parts.append(f"• **Brand Coverage**: {comp_pos.get('policy')}")

        # Showroom
        if any(w in q_low for w in ["showroom", "visit", "location", "address", "where", "office", "khalid"]):
            sr = cp.get("showroom", {})
            parts.append(
                f"• **Dubai Showroom & Experience Center**: {sr.get('address')}.\n"
                f"  - Visiting Hours: {sr.get('visiting_hours')}\n"
                f"  - Demos: {sr.get('experience_center')}"
            )

        # Delivery & Logistics
        if any(w in q_low for w in ["delivery", "shipping", "deliver", "aed 10", "dubai", "abu dhabi", "oman", "gcc"]):
            dl = cp.get("delivery_and_logistics", {})
            uae = dl.get("uae_domestic", {})
            gcc = dl.get("gcc_and_export", {})
            parts.append(
                f"• **Delivery Terms**:\n"
                f"  - UAE Delivery: {uae.get('rate')} ({uae.get('timing')}).\n"
                f"  - Free Store Pickup: Available at our Dubai Showroom on Khalid Bin Waleed Road.\n"
                f"  - GCC / Export: {gcc.get('destinations')} ({gcc.get('timing')})."
            )

        # Warranty & Services
        if any(w in q_low for w in ["warranty", "guarantee", "service", "installation", "amc", "repair"]):
            ts = cp.get("technical_services", {})
            wt = cp.get("warranty_and_commercial_terms", {})
            parts.append(
                f"• **Installation & Warranty**:\n"
                f"  - Certified Installation: {ts.get('certified_installation')}\n"
                f"  - Warranty: {wt.get('manufacturer_warranty')}"
            )

        # Pricing & Invoicing
        if any(w in q_low for w in ["price", "cost", "vat", "invoice", "tax", "payment"]):
            wt = cp.get("warranty_and_commercial_terms", {})
            parts.append(
                f"• **Commercial Tax & Invoicing**: {wt.get('pricing_transparency')}"
            )

        return "\n\n".join(parts)

    # ── Tier 2: Brand Technology ──────────────────────────────────────────────
    def get_brand_context(self, query: str, brand_hint: Optional[str] = None) -> str:
        """Formats brand technical advantages (Epson PrecisionCore/UltraChrome vs Citizen)."""
        q_low = query.lower()
        parts = []

        is_epson = brand_hint == "epson" or any(w in q_low for w in ["epson", "surecolor", "workforce", "precisioncore", "ultrachrome"])
        is_citizen = brand_hint == "citizen" or any(w in q_low for w in ["citizen", "photo booth", "booth", "dye sub", "cz-01", "cx-02", "cy-02"])

        if is_epson or not is_citizen:
            ep = self.tier2_data.get("epson", {})
            if ep:
                parts.append(f"**Epson Brand & Technology Foundations** ({ep.get('positioning', '')}):")
                for tech in ep.get("core_technologies", []):
                    t_name = tech.get("technology", "")
                    if "Heat-Free" in t_name or "PrecisionCore" in t_name:
                        adv = "; ".join(tech.get("advantages", [])[:2])
                        parts.append(f"• **{t_name}**: {tech.get('description')} ({adv}).")
                    elif "UltraChrome" in t_name and any(w in q_low for w in ["photo", "art", "color", "ink", "blueprints", "cad"]):
                        parts.append(f"• **UltraChrome Inks**: Dedicated Photo & Matte Black channels with zero switching waste, delivering up to 99% Pantone coverage and museum-grade archival permanence.")

        if is_citizen:
            cz = self.tier2_data.get("citizen", {})
            if cz:
                parts.append(f"**Citizen Systems Technology Foundations** ({cz.get('positioning', '')}):")
                for tech in cz.get("core_technologies", []):
                    t_name = tech.get("technology", "")
                    if "Finish" in t_name:
                        parts.append(f"• **Patented Driver-Controlled Finish**: Select Glossy or Matte finishes directly in the printer driver without changing media rolls or ribbons.")
                    elif "Dye-Sublimation" in t_name:
                        parts.append(f"• **Instant Dry Thermal Dye-Sub**: Prints emerge instantly dry, smudge-proof, and sealed with a protective overcoat.")

        return "\n\n".join(parts)

    # ── Tier 3: Category & Sizing Consultation ────────────────────────────────
    def get_category_context(self, category_key: Optional[str], query: str) -> str:
        """Formats category consultation, sizing guidelines, and workload matching."""
        q_low = query.lower()
        cats = self.tier3_data
        if not cats:
            return ""

        # Auto-detect category if not passed
        cat_key = category_key
        if not cat_key:
            if any(w in q_low for w in ["art", "portrait", "gallery", "cotton rag", "photo"]):
                cat_key = "photography_and_fine_art"
            elif any(w in q_low for w in ["cad", "blueprint", "architect", "engineering"]):
                cat_key = "technical_cad_and_gis"
            elif any(w in q_low for w in ["office", "copier", "copies per", "duty cycle"]):
                cat_key = "office_and_enterprise"
            elif any(w in q_low for w in ["mug", "t-shirt", "sublimation"]):
                cat_key = "dye_sublimation"
            elif any(w in q_low for w in ["scanner", "scanning", "5000 docs"]):
                cat_key = "document_scanners"
            elif any(w in q_low for w in ["booth", "wedding", "instant photo"]):
                cat_key = "event_photo_booth"

        if not cat_key or cat_key not in cats:
            return ""

        c_info = cats[cat_key]
        parts = [f"**Category Guidance: {c_info.get('display_name')}**\n{c_info.get('overview')}"]

        # Sizing / Format Guide
        if "format_and_sizing_guide" in c_info:
            parts.append("• **Recommended Sizing Options**:")
            for item in c_info["format_and_sizing_guide"]:
                models = ", ".join(item.get("recommended_models", []))
                parts.append(f"  - **{item.get('format')}**: Ideal for {item.get('typical_user')}. Models: {models}.")

        # Media Compatibility (Cotton Rag, Thickness)
        if "media_compatibility" in c_info:
            mc = c_info["media_compatibility"]
            parts.append(f"• **Media Thickness & Substrate Support**: {mc.get('thick_cotton_rag')}")

        # Workload / Volume vs Duty Cycle
        if "consultative_logic" in c_info:
            parts.append(f"• **Consultative Sizing Headroom**: {c_info['consultative_logic'].get('monthly_volume_vs_duty_cycle')}")
        if "workload_matching" in c_info:
            wm = c_info["workload_matching"]
            for k, v in wm.items():
                parts.append(f"• **Workload Match**: {v}")

        # Scanners Workload Guide
        if "workload_guide" in c_info:
            parts.append("• **Workload & Daily Duty Match**:")
            for item in c_info["workload_guide"]:
                parts.append(f"  - **{item.get('daily_volume')}**: {item.get('recommended_model')} — {item.get('specs_summary')} (Budget: {item.get('commercial_range')}).")

        return "\n\n".join(parts)

    # ── Tier 4: Product Specifications & Consumables ──────────────────────────
    def get_product_context(self, product_id_or_query: str) -> Tuple[Optional[Dict[str, Any]], str]:
        """Formats exact product specifications, pricing, and consumable pairings."""
        q_low = product_id_or_query.lower()

        # Find best matching product
        target_prod = None
        for pid, prod in self.products_by_id.items():
            if pid in q_low or q_low in pid:
                target_prod = prod
                break
            # Check model code aliases (e.g. p900 in epson-sc-p900)
            clean_pid = pid.replace("epson-sc-", "").replace("epson-", "").replace("workforce-", "")
            if clean_pid in q_low:
                target_prod = prod
                break

        if not target_prod:
            return None, ""

        p = target_prod
        p_name = p.get("display_name", "")
        p_price = p.get("price_str", "Price on Request")
        p_vat = p.get("vat_note", "(Excl. VAT)")
        p_speed = p.get("print_speed", "")
        p_res = p.get("optical_resolution", "")
        p_dim = p.get("dimensions", "")
        p_wt = p.get("weight", "")
        p_formats = p.get("supported_formats", "")
        p_thick = p.get("media_thickness", "")
        p_ink = p.get("ink_technology", "")
        p_war = p.get("warranty", "")
        p_desc = p.get("summary", "")
        p_roll = p.get("prints_per_roll", "")
        p_apps = p.get("typical_application", "")
        p_url = p.get("product_url", "")
        p_brochure = p.get("brochure_url", "")

        lines = [
            f"**Verified Product Specifications: {p_name}**",
            f"• **Official Price**: **{p_price}** {p_vat}",
        ]
        if p_desc:
            lines.append(f"• **Overview**: {p_desc}")
        if p_apps:
            lines.append(f"• **Typical Applications**: {p_apps}")
        if p_roll:
            lines.append(f"• **Prints per Roll**: {p_roll}")
        if p_ink:
            lines.append(f"• **Ink / Print Technology**: {p_ink}")
        if p_war:
            lines.append(f"• **Warranty**: {p_war}")
        if p_formats:
            fmt_str = ", ".join(p_formats) if isinstance(p_formats, list) else str(p_formats)
            lines.append(f"• **Supported Print Sizes / Width**: {fmt_str}")
        if p_thick:
            lines.append(f"• **Media Thickness Range**: {p_thick}")
        if p_speed:
            lines.append(f"• **Print / Scan Speed**: {p_speed}")
        if p_res:
            lines.append(f"• **Optical Resolution**: {p_res}")
        if p_dim:
            lines.append(f"• **Dimensions & Net Weight**: {p_dim} ({p_wt})")
        if p_brochure:
            lines.append(f"• **Official Datasheet**: [Download PDF Datasheet]({p_brochure})")
        if p_url:
            lines.append(f"• **Product Page**: [View on Kepler Tech]({p_url})")

        # Consumables
        consumables = p.get("consumables", [])
        if consumables:
            c_lines = []
            for c in consumables[:4]:
                if isinstance(c, dict):
                    c_name = c.get("name") or c.get("sku") or ""
                    c_sku = c.get("sku", "")
                    c_lines.append(f"{c_name} (SKU: {c_sku})")
                else:
                    c_lines.append(str(c))
            if c_lines:
                lines.append(f"• **Compatible Supplies**: {', '.join(c_lines)}")

        return target_prod, "\n".join(lines)

    # ── Hierarchical Context Assembler ────────────────────────────────────────
    def retrieve_hierarchical_context(
        self,
        query: str,
        state: Optional[Any] = None,
        forced_active_tiers: Optional[List[str]] = None,
    ) -> HierarchicalContextPayload:
        """
        Executes progressive disclosure funnel retrieval and compiles staged context.
        """
        decision = hierarchical_router.route_query(
            query=query,
            state=state,
            active_product_id=getattr(state, "active_product_id", None) if state else None
        )

        active_tiers = forced_active_tiers or decision.active_tiers
        company_ctx = None
        brand_ctx = None
        category_ctx = None
        product_ctx = None
        target_prod_card = None
        chips = []

        # 1. Company Tier
        if "tier1_company" in active_tiers:
            company_ctx = self.get_company_context(query)
            if not chips and any(w in query.lower() for w in ["showroom", "visit", "location"]):
                chips = ["Showroom Timings", "Book Live Demo", "Delivery Options"]

        # 2. Brand Tier
        if "tier2_brands" in active_tiers:
            brand_ctx = self.get_brand_context(query, brand_hint=decision.target_brand)
            if not chips:
                chips = ["PrecisionCore Advantages", "UltraChrome Inks", "Citizen Dye-Sub"]

        # 3. Category Tier
        if "tier3_categories" in active_tiers:
            category_ctx = self.get_category_context(decision.target_category, query)
            if not chips:
                if decision.target_category == "photography_and_fine_art":
                    chips = ["Epson SC-P900 (17″ A2+)", "SC-P7500 (24″ Studio)", "Cotton Rag Media Support"]
                elif decision.target_category == "technical_cad_and_gis":
                    chips = ["SC-T3100 (24″ CAD)", "SC-T5400M (36″ MFP)", "SC-T7700D (44″ Dual Roll)"]
                elif decision.target_category == "document_scanners":
                    chips = ["Epson DS-60000 (A3 Flatbed)", "Epson DS-70000", "Epson DS-30000"]
                elif decision.target_category == "office_and_enterprise":
                    chips = ["WorkForce WF-C5890", "WorkForce WF-C878R (A3)", "Enterprise AM-C4000"]

        # 4. Product Tier
        if "tier4_products" in active_tiers:
            search_key = decision.target_model_id or query
            target_prod_card, product_ctx = self.get_product_context(search_key)
            if target_prod_card:
                p_name = target_prod_card.get("display_name", "")
                chips = [f"Official Quote: {p_name}", "Compatible Inks", "Download Datasheet"]

        # Assemble staged prompt context
        prompt_sections = []
        if company_ctx:
            prompt_sections.append(f"### [TIER 1: KEPLER TECH COMPANY & COMMERCIAL CONTEXT]\n{company_ctx}")
        if brand_ctx:
            prompt_sections.append(f"### [TIER 2: BRAND TECHNOLOGY & ADVANTAGES]\n{brand_ctx}")
        if category_ctx:
            prompt_sections.append(f"### [TIER 3: CATEGORY & SIZING CONSULTATION]\n{category_ctx}")
        if product_ctx:
            prompt_sections.append(f"### [TIER 4: VERIFIED PRODUCT SPECIFICATIONS & PRICING]\n{product_ctx}")

        assembled = "\n\n".join(prompt_sections)

        cards = [target_prod_card] if target_prod_card else []

        return HierarchicalContextPayload(
            query=query,
            primary_tier=decision.primary_tier,
            active_tiers=active_tiers,
            company_context=company_ctx,
            brand_context=brand_ctx,
            category_context=category_ctx,
            product_context=product_ctx,
            assembled_prompt_context=assembled,
            suggested_chips=chips[:4],
            product_cards=cards
        )

    def tier1(self, query: str) -> List[Dict[str, Any]]:
        """Returns Tier 1 (company, showroom, delivery, warranty) records."""
        txt = self.get_company_context(query)
        if not txt:
            return []
        return [{"id": "tier1-company", "sku": "TIER1-COMPANY", "brand": "Kepler Tech", "category": "company_info", "text": txt, "tier": "tier1"}]

    def tier2(self, query: str) -> List[Dict[str, Any]]:
        """Returns Tier 2 (brand technology & distributor) records."""
        q_l = (query or "").lower()
        hint = "citizen" if "citizen" in q_l else ("epson" if "epson" in q_l else None)
        txt = self.get_brand_context(query, brand_hint=hint)
        if not txt:
            return []
        return [{"id": f"tier2-{hint or 'brands'}", "sku": f"TIER2-{(hint or 'BRANDS').upper()}", "brand": (hint or "Epson & Citizen").title(), "category": "brand_info", "text": txt, "tier": "tier2"}]

    def tier3(self, query: str) -> List[Dict[str, Any]]:
        """Returns Tier 3 (category taxonomy & options) records."""
        if not self.tier3_data:
            return []
        q_l = (query or "").lower()
        matched_key = None
        for k in self.tier3_data.keys():
            if k.replace("_", " ") in q_l:
                matched_key = k
                break
        if matched_key:
            txt = self.get_category_context(matched_key, query)
            return [{"id": f"tier3-{matched_key}", "sku": f"TIER3-{matched_key.upper()}", "brand": "Kepler Tech", "category": matched_key, "text": txt, "tier": "tier3"}]
        summary = "\n".join(f"• {k.replace('_', ' ').title()}" for k in self.tier3_data.keys())
        return [{"id": "tier3-all-categories", "sku": "TIER3-CATEGORIES", "brand": "Kepler Tech", "category": "category_list", "text": f"Kepler Tech equipment categories:\n{summary}", "tier": "tier3"}]

    def tier4_lookup(self, sku_or_id: str) -> Optional[Dict[str, Any]]:
        """Exact SKU, ID, or display-name lookup in Tier 4 (72 hardware models)."""
        key = (sku_or_id or "").strip().lower()
        if not key:
            return None
        if key in self.products_by_id:
            return dict(self.products_by_id[key])
        for prefix in ("epson-", "citizen-", "epson-workforce-"):
            if (prefix + key) in self.products_by_id:
                return dict(self.products_by_id[prefix + key])
        if key in self.products_by_name:
            return dict(self.products_by_name[key])
        for p in self.products_by_id.values():
            if str(p.get("sku", "")).strip().lower() == key:
                return dict(p)
        return None

    def tier4(self, query: str) -> List[Dict[str, Any]]:
        """Returns Tier 4 hardware model match(es) for a product query."""
        prod, ctx = self.get_product_context(query)
        if not prod:
            return []
        rec = dict(prod)
        rec.setdefault("text", ctx)
        rec.setdefault("tier", "tier4")
        return [rec]


hierarchical_retriever = HierarchicalRagRetriever()
