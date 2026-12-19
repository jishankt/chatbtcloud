"""
Unified Intent-Driven RAG Router for Kepler Tech SalesAI.
Routes queries deterministically across Hierarchical Tiers 1-4 and Dense Vector Search.

Dataset Authority Rule (804 vs 72 reconciliation — see RAG_DIAGNOSIS.md):
- `data/rag/tier4_products.json` (72 records): Authoritative for core hardware model specs
  and product-specific hardware lookups (`tier4` / `tier4_lookup`).
- `data/products.json` (804 records): Authoritative for consumables, media SKUs (e.g.
  CZ-MS46, CX2.4X6), policies, FAQs, and dense semantic fallback (`dense` / `get_by_sku`).
Both JSON datasets have distinct schemas/scopes and are intentionally kept separate
without deleting records.
"""

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional

from config import RERANK_ENABLED
from rag.hierarchical_retriever import hierarchical_retriever
from rag.reranker import rerank_hits
from rag.retriever import rag_retriever

# Empirical raw-cosine cutoff calibrated in RAG_DIAGNOSIS.md (STEP 1)
EMPIRICAL_CUTOFF = 0.60

_SKU_PAT = re.compile(
    r"\b(c1[123][a-z0-9]{5,9}|c13s\d+|c12c\d+|ifa\s*\d+|olm\s*\d+|"
    r"cx2\.(?:4x6|6x8)|cy-ms[a-z0-9.\-]*|cz-ms[a-z0-9.\-]*|cx2w\s*812|"
    r"sc-[tpf]\d{3,5}[a-z]?|wf-[cm]\d{3,5}[a-z]*|am-c\d{3,5}|em-c\d{3,5}|"
    r"ds-\d{3,5}[a-z]*|cx-?02w?|cy-?02|cz-?01)\b",
    re.IGNORECASE,
)


@dataclass
class RetrievalResult:
    """Structured retrieval result with tier, scores, and source metadata."""

    tier: str
    records: List[Dict[str, Any]] = field(default_factory=list)
    scores: List[float] = field(default_factory=list)
    query: str = ""
    intent: str = ""
    sku: Optional[str] = None
    reranked: bool = False


def extract_sku(query: str) -> Optional[str]:
    """Extracts an exact catalogue SKU or model code from the query if present."""
    m = _SKU_PAT.search(query or "")
    if not m:
        return None
    return m.group(1).strip().upper()


def _dense_search(
    query: str,
    top_k: int = 3,
    min_score: float = EMPIRICAL_CUTOFF,
    metadata_filter: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Calls dense search with min_score and optional metadata_filter."""
    if hasattr(rag_retriever, "search_with_filter"):
        return rag_retriever.search_with_filter(
            query=query, top_k=top_k, min_score=min_score, metadata_filter=metadata_filter
        )
    hits = rag_retriever.retrieve(query, top_k=top_k) or []
    return [h for h in hits if float(h.get("similarity_score", h.get("score", 0.0))) >= min_score]


def route_and_retrieve(
    query: str,
    intent: str,
    metadata_filter: Optional[Dict[str, Any]] = None,
) -> RetrievalResult:
    """Routes a customer query to the right RAG tier based on classified intent."""
    q = (query or "").strip()
    intent_l = (intent or "other").strip().lower()
    if not q:
        return RetrievalResult(tier="tier1", records=[], scores=[], query=q, intent=intent_l, sku=None)

    # 1. Exact SKU / model code lookup first
    sku = extract_sku(q)
    if sku:
        rec = rag_retriever.get_by_sku(sku) or hierarchical_retriever.tier4_lookup(sku)
        if rec:
            return RetrievalResult(
                tier="tier4",
                records=[dict(rec)],
                scores=[1.0],
                query=q,
                intent=intent_l,
                sku=sku,
            )

    # 2. Tier 1: company / warranty / delivery / showroom
    if intent_l in {"company_info", "warranty", "delivery", "showroom", "contact_showroom", "shipping_or_delivery"}:
        recs = hierarchical_retriever.tier1(q)
        return RetrievalResult(
            tier="tier1",
            records=recs,
            scores=[1.0] * len(recs),
            query=q,
            intent=intent_l,
            sku=sku,
        )

    # 3. Tier 2: brand info
    if intent_l == "brand_info":
        recs = hierarchical_retriever.tier2(q)
        return RetrievalResult(
            tier="tier2",
            records=recs,
            scores=[1.0] * len(recs),
            query=q,
            intent=intent_l,
            sku=sku,
        )

    # 4. Tier 3: category list / category info
    if intent_l in {"category_list", "category_info"}:
        recs = hierarchical_retriever.tier3(q)
        return RetrievalResult(
            tier="tier3",
            records=recs,
            scores=[1.0] * len(recs),
            query=q,
            intent=intent_l,
            sku=sku,
        )

    # 5. Tier 4 or dense product search
    if intent_l in {"product_specific", "product_info", "availability_or_price_policy", "price_inquiry", "compare"}:
        t4 = hierarchical_retriever.tier4(q)
        if t4:
            return RetrievalResult(
                tier="tier4",
                records=t4,
                scores=[1.0] * len(t4),
                query=q,
                intent=intent_l,
                sku=sku,
            )
        fetch_k = 6 if RERANK_ENABLED else 3
        dense_hits = _dense_search(q, top_k=fetch_k, min_score=EMPIRICAL_CUTOFF, metadata_filter=metadata_filter)
        reranked = False
        if RERANK_ENABLED and len(dense_hits) >= 4:
            dense_hits = rerank_hits(q, dense_hits, top_k=3)
            reranked = True
        else:
            dense_hits = dense_hits[:3]
        scores = [float(h.get("similarity_score", h.get("score", 0.0))) for h in dense_hits]
        return RetrievalResult(
            tier="dense",
            records=dense_hits,
            scores=scores,
            query=q,
            intent=intent_l,
            sku=sku,
            reranked=reranked,
        )

    # 6. Fallback: merge Tier 1 + top-2 dense hits
    t1_recs = hierarchical_retriever.tier1(q)
    dense_hits = _dense_search(q, top_k=2, min_score=EMPIRICAL_CUTOFF, metadata_filter=metadata_filter)
    merged = list(t1_recs) + list(dense_hits)
    scores = [1.0] * len(t1_recs) + [float(h.get("similarity_score", h.get("score", 0.0))) for h in dense_hits]
    return RetrievalResult(
        tier="merged",
        records=merged,
        scores=scores,
        query=q,
        intent=intent_l,
        sku=sku,
    )
