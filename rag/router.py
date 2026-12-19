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
import json
import logging
from pathlib import Path
import re
import threading
import time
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
    r"sc-[tpf]\d{3,5}[a-z]{0,2}|wf-[cm]\d{3,5}[a-z]*|am-c\d{3,5}|em-c\d{3,5}|"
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
    elapsed_ms: float = 0.0


_rag_logger = logging.getLogger(__name__)
_last_rag_local = threading.local()
_RAG_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "rag_turns.jsonl"


def reset_last_rag_result() -> None:
    """Clears the thread-local last RetrievalResult at the start of a chat turn."""
    _last_rag_local.result = None


def get_last_rag_result() -> Optional[RetrievalResult]:
    """Returns the last RetrievalResult produced on the current thread, if any."""
    return getattr(_last_rag_local, "result", None)


def infer_rag_intent(query: str, hint_intent: str = "") -> str:
    """Maps empty/coarse intents to canonical router intents without calling the LLM."""
    hint = (hint_intent or "").strip().lower()
    explicit = {
        "company_info", "warranty", "delivery", "showroom", "contact_showroom",
        "shipping_or_delivery", "brand_info", "category_list", "category_info",
        "product_specific", "product_info", "availability_or_price_policy",
        "price_inquiry", "compare", "unknown_intent",
    }
    if hint in explicit:
        return hint

    ql = (query or "").strip().lower()
    if not ql:
        return "other"
    if re.search(r"\b(?:warranty|guarantee|varsham|support|after.?sales|repair)\b", ql):
        return "warranty"
    if re.search(r"\b(?:showroom|location|address|where\s+are\s+you|evide|dubai\s+office|visit|directions)\b", ql):
        return "showroom"
    if re.search(r"\b(?:delivery|shipping|ship|deliver|courier|lead\s+time)\b", ql):
        return "delivery"
    if re.search(r"\b(?:company|kepler|about\s+you|hours|timing|open|contact|whatsapp|phone|email)\b", ql):
        return "company_info"
    if re.search(r"\b(?:categor(?:y|ies)|only\s+photo|photo\s+and\s+tech|what\s+(?:printers|products|types|lines)\s+do\s+you)\b", ql):
        return "category_list"
    if re.search(r"\b(?:epson|citizen|brands?)\b", ql) and not re.search(
        r"\b(?:price|cost|speed|weight|spec|compare|best|recommend|for\s+office|under\s+\d|sc-|cx-|cy-|cz-|wf-|am-|em-|ds-)\b", ql
    ):
        return "brand_info"
    if re.search(r"\b(?:best|recommend|suggest|printer\s+for|scanner\s+for|under\s+\d|price|cost|speed|spec|compare|office|photo|cad|booth)\b", ql):
        return "product_specific"
    return hint or "other"


_RAG_LOG_MAX_BYTES = 5 * 1024 * 1024
_PII_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PII_PHONE_RE = re.compile(r"(?<!\d)\+?\d[\d\s\-]{6,}\d(?!\d)")


def _scrub_pii(text: str) -> str:
    """Customers sometimes type contact details into chat; never persist them in telemetry."""
    return _PII_PHONE_RE.sub("[phone]", _PII_EMAIL_RE.sub("[email]", text or ""))


def _rotate_rag_log_if_needed() -> None:
    try:
        if _RAG_LOG_PATH.exists() and _RAG_LOG_PATH.stat().st_size > _RAG_LOG_MAX_BYTES:
            backup = _RAG_LOG_PATH.with_suffix(".jsonl.1")
            if backup.exists():
                backup.unlink()
            _RAG_LOG_PATH.rename(backup)
    except OSError:
        pass


def record_rag_turn(result: RetrievalResult, final_answer: str = "") -> None:
    """Logs structured [RAG] telemetry and appends the turn to logs/rag_turns.jsonl."""
    top_sku = result.sku or ""
    if not top_sku and result.records:
        first = result.records[0]
        top_sku = str(first.get("sku") or first.get("id") or first.get("name") or "")
    top_score = max(result.scores) if result.scores else 0.0
    _rag_logger.info(
        f"[RAG] intent={result.intent} tier={result.tier} records={len(result.records)} "
        f"top_sku={top_sku or 'none'} top_score={top_score:.3f} "
        f"reranked={str(result.reranked).lower()} elapsed_ms={result.elapsed_ms:.1f}"
    )
    try:
        _RAG_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        _rotate_rag_log_if_needed()
        entry = {
            "ts": round(time.time(), 3),
            "query": _scrub_pii(result.query),
            "intent": result.intent,
            "tier": result.tier,
            "sku": result.sku,
            "reranked": result.reranked,
            "elapsed_ms": round(result.elapsed_ms, 2),
            "scores": [round(float(s), 4) for s in (result.scores or [])],
            "records": [
                {
                    "sku": r.get("sku") or r.get("id"),
                    "brand": r.get("brand"),
                    "category": r.get("category"),
                    "title": r.get("title") or r.get("name"),
                }
                for r in (result.records or [])
            ],
            "final_answer": _scrub_pii((final_answer or "")[:1000]),
        }
        with _RAG_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as exc:
        _rag_logger.debug(f"[RAG] failed writing rag_turns.jsonl: {exc}")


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


def _route_and_retrieve_inner(
    query: str,
    intent: str,
    metadata_filter: Optional[Dict[str, Any]] = None,
) -> RetrievalResult:
    """Routes a customer query to the right RAG tier based on classified intent."""
    q = (query or "").strip()
    intent_l = (intent or "other").strip().lower()
    if not q:
        return RetrievalResult(tier="tier1", records=[], scores=[], query=q, intent=intent_l, sku=None)

    # 1. Exact SKU / model code lookup first (Tier 4 authoritative for hardware; dense for consumables/media)
    sku = extract_sku(q)
    if sku:
        rec = hierarchical_retriever.tier4_lookup(sku) or rag_retriever.get_by_sku(sku)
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


def route_and_retrieve(
    query: str,
    intent: str,
    metadata_filter: Optional[Dict[str, Any]] = None,
) -> RetrievalResult:
    """Routes a customer query to the right RAG tier and records timing/thread-local trace."""
    t0 = time.perf_counter()
    res = _route_and_retrieve_inner(query=query, intent=intent, metadata_filter=metadata_filter)
    res.elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _last_rag_local.result = res
    return res
