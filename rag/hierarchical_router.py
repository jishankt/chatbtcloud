"""
Hierarchical Funnel RAG Router for Kepler Tech SalesAI.
Classifies customer inquiries into appropriate progressive disclosure funnel tiers:
- Tier 1: Company & Commercial Profile (Kepler Tech, showroom, delivery, warranty, distributor status)
- Tier 2: Brand & Technology Knowledge (Epson PrecisionCore/UltraChrome vs Citizen Dye-Sub)
- Tier 3: Category & Application Consultation (Sizing, format selection, media thickness, duty cycle)
- Tier 4: Deep Product Specifications & Consumables (Exact models, verified pricing, inks, dimensions)
"""

import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

class FunnelRouteDecision(BaseModel):
    active_tiers: List[str] = Field(default_factory=list)
    primary_tier: str
    rationale: str
    intent_tags: List[str] = Field(default_factory=list)
    target_category: Optional[str] = None
    target_brand: Optional[str] = None
    target_model_id: Optional[str] = None


class HierarchicalRagRouter:
    """Routes customer turns through the 4-tier progressive disclosure funnel."""

    @classmethod
    def route_query(
        cls,
        query: str,
        state: Optional[Any] = None,
        active_product_id: Optional[str] = None,
    ) -> FunnelRouteDecision:
        q_clean = query.strip()
        q_low = q_clean.lower()
        tags = []
        tiers = []

        # ── 1. Check Tier 1: Company Profile, Showroom, Logistics & Policies ─────
        company_patterns = [
            r"\b(?:kepler|company|who\s+are\s+you|about\s+you|distributor|dealer|partner|authorized)\b",
            r"\b(?:showroom|location|address|where\s+are\s+you|office|visit|khalid\s+bin\s+waleed|bur\s+dubai)\b",
            r"\b(?:delivery|shipping|deliver|courier|transport|ship\s+to|freight|aed\s*10)\b",
            r"\b(?:warranty|guarantee|amc|maintenance\s+contract|installation|engineer|technician|repair)\b",
            r"\b(?:payment|terms|invoice|trn|tax\s+invoice|vat|cheque|bank\s+transfer)\b",
            r"^\s*(?:hi|hello|hey|good\s+morning|good\s+afternoon|good\s+evening)\b"
        ]
        has_company_cue = any(bool(re.search(pat, q_low)) for pat in company_patterns)
        if has_company_cue:
            tiers.append("tier1_company")
            tags.append("company_or_policy")

        # ── 2. Check Tier 2: Brand Technology & Manufacturer Philosophy ─────────
        brand_patterns = [
            r"\b(?:epson|citizen|innova|olmec)\b",
            r"\b(?:precisioncore|heat[-\s]*free|micropiezo|ultrachrome|dye[-\s]*sublimation\s+technology)\b",
            r"\b(?:why\s+epson|why\s+citizen|epson\s+vs|laser\s+vs\s+inkjet|inkjet\s+vs\s+laser)\b",
            r"\b(?:driver\s+finish|glossy\s+or\s+matte|thermal\s+transfer)\b"
        ]
        has_brand_cue = any(bool(re.search(pat, q_low)) for pat in brand_patterns)
        if has_brand_cue:
            tiers.append("tier2_brands")
            tags.append("brand_technology")

        # ── 3. Check Tier 3: Category & Application Consultation ────────────────
        category_patterns = [
            r"\b(?:fine\s*art|artworks?|portraits?|gallery|exhibition|cotton\s*rag|1\.5\s*mm|canvas|museum)\b",
            r"\b(?:cad|blueprints?|architectural|engineering\s+plans?|gis|mapping|line\s+drawings?)\b",
            r"\b(?:office|business\s+documents?|copier|copies|pages\s+per\s+day|monthly\s+volume|duty\s+cycle|how\s+does\s+it\s+match)\b",
            r"\b(?:mugs?|t[-\s]*shirts?|textiles?|sublimation\s+merchandise|apparel)\b",
            r"\b(?:document\s+scanners?|dedicated\s+scanner|batch\s+scanning|archiving|records|ocr)\b",
            r"\b(?:photo\s*booth|photobooth|event\s+photos?|instant\s+prints?|party\s+prints?)\b",
            r"\b(?:24\s*(?:inch|in|\")|36\s*(?:inch|in|\")|44\s*(?:inch|in|\")|17\s*(?:inch|in|\")|a4|a3|a2|a1|a0)\b",
            r"\b(?:start\s+(?:a\s+)?business|buying\s+guide|recommend|suggest|which\s+is\s+best|which\s+one\s+should\s+i\s+buy)\b"
        ]
        has_category_cue = any(bool(re.search(pat, q_low)) for pat in category_patterns)
        if has_category_cue or (state and getattr(state, "stage", "") == "qualifying"):
            tiers.append("tier3_categories")
            tags.append("category_consultation")

        # ── 4. Check Tier 4: Product Specifications & Consumables ───────────────
        product_patterns = [
            r"\b(?:sc-p\d+|sc-t\d+|am-c\d+|wf-c\d+|sc-f\d+|ds-\d+|cz-01|cx-02|cy-02)\b",
            r"\b(?:p700|p900|p6500|p7500|p8500|p9500|t3100|t5100|t5400|t7700|c5890|c878|c879|c4000|c5000|c6000|f100|f500)\b",
            r"\b(?:price|cost|rate|quotation|quote|how\s+much|official\s+price)\b",
            r"\b(?:inks?|cartridges?|bottles?|t49n|ultra\s*chrome|ribbon|paper\s+roll|maintenance\s+box)\b",
            r"\b(?:dpi|resolution|dimensions?|weight|speed|ppm|ipm|wifi|ethernet|specs?|specifications?)\b",
            r"\b(?:which\s+size\s+does\s+it\s+print|what\s+size|print\s+size|formats?)\b"
        ]
        act_prod = active_product_id or (getattr(state, "active_product_id", None) if state else None)
        has_product_cue = any(bool(re.search(pat, q_low)) for pat in product_patterns) or bool(act_prod)
        if has_product_cue:
            tiers.append("tier4_products")
            tags.append("product_specifications")

        # ── Default Fallback if no specific cue was detected ────────────────────
        if not tiers:
            # Exploratory default: activate Company (T1) + Category Consultation (T3)
            tiers = ["tier1_company", "tier3_categories"]
            tags.append("exploratory_default")

        # Determine Primary Tier
        primary_tier = tiers[-1]  # deepest tier is typically primary
        if "tier4_products" in tiers and any(w in q_low for w in ["price", "cost", "spec", "ink", "size"]):
            primary_tier = "tier4_products"
        elif "tier3_categories" in tiers and any(w in q_low for w in ["business", "recommend", "suggest", "artwork", "blueprint", "which printer"]):
            primary_tier = "tier3_categories"
        elif "tier1_company" in tiers and any(w in q_low for w in ["showroom", "location", "address", "who are you", "delivery"]):
            primary_tier = "tier1_company"

        # Determine target category if evident
        target_cat = None
        if any(w in q_low for w in ["art", "portrait", "photo", "gallery", "cotton rag"]):
            target_cat = "photography_and_fine_art"
        elif any(w in q_low for w in ["cad", "blueprint", "architect", "engineering", "gis"]):
            target_cat = "technical_cad_and_gis"
        elif any(w in q_low for w in ["office", "copier", "copies per", "business doc"]):
            target_cat = "office_and_enterprise"
        elif any(w in q_low for w in ["mug", "t-shirt", "tshirt", "sublimation"]):
            target_cat = "dye_sublimation"
        elif any(w in q_low for w in ["document scanner", "scanner for", "scan around", "5000 docs"]):
            target_cat = "document_scanners"
        elif any(w in q_low for w in ["photo booth", "booth", "cz0", "cx0", "cy0"]):
            target_cat = "event_photo_booth"

        rationale = f"Activated {len(tiers)} tier(s): {', '.join(tiers)} based on intent tags: {', '.join(tags)}."

        return FunnelRouteDecision(
            active_tiers=tiers,
            primary_tier=primary_tier,
            rationale=rationale,
            intent_tags=tags,
            target_category=target_cat,
            target_model_id=act_prod
        )


hierarchical_router = HierarchicalRagRouter()
