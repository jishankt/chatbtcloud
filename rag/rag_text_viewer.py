"""Human-readable text formatter for Kepler Tech SalesAI RAG knowledge files."""

from pathlib import Path
import json
from typing import Any, Dict, List

_ROOT = Path(__file__).resolve().parent.parent

RAG_DOCUMENTS: List[Dict[str, str]] = [
    {
        "id": "tier1_company",
        "label": "Tier 1 — Company, Showroom & Policy",
        "filename": "tier1_company.txt",
        "rel_path": "data/rag/tier1_company.json",
        "description": "Company profile, Dubai showroom, working hours, delivery, warranty & technical services.",
    },
    {
        "id": "tier2_brands",
        "label": "Tier 2 — Brands (Epson & Citizen)",
        "filename": "tier2_brands.txt",
        "rel_path": "data/rag/tier2_brands.json",
        "description": "Authorized brand positioning, Epson & Citizen product lines and advantages.",
    },
    {
        "id": "tier3_categories",
        "label": "Tier 3 — Categories & Sizing Guide",
        "filename": "tier3_categories.txt",
        "rel_path": "data/rag/tier3_categories.json",
        "description": "6 core product categories, format sizing, workload matching & media compatibility.",
    },
    {
        "id": "tier4_products",
        "label": "Tier 4 — 72 Core Hardware Models",
        "filename": "tier4_products.txt",
        "rel_path": "data/rag/tier4_products.json",
        "description": "Authoritative hardware specs, warranties, print speeds, resolutions, formats & consumables.",
    },
    {
        "id": "products_dense",
        "label": "Dense Index — 804 Products & Q&A",
        "filename": "products_804.txt",
        "rel_path": "data/products.json",
        "description": "Full dense vector catalogue: hardware, consumables, media SKUs, policies & Q&A.",
    },
    {
        "id": "rag_turns",
        "label": "Live RAG Telemetry (rag_turns.jsonl)",
        "filename": "rag_turns.txt",
        "rel_path": "logs/rag_turns.jsonl",
        "description": "Recent /api/chat RAG routing traces, scores, tiers, and final answers.",
    },
    {
        "id": "rag_diagnosis",
        "label": "RAG Diagnosis Report",
        "filename": "RAG_DIAGNOSIS.md",
        "rel_path": "RAG_DIAGNOSIS.md",
        "description": "Call-graph audit, 20-query baseline matrix, 804-vs-72 finding, empirical cutoff.",
    },
    {
        "id": "rag_verification",
        "label": "RAG Verification Report",
        "filename": "RAG_VERIFICATION.md",
        "rel_path": "RAG_VERIFICATION.md",
        "description": "Before/after 20-query verification matrix and /debug/rag test results.",
    },
]

_DOC_BY_ID = {d["id"]: d for d in RAG_DOCUMENTS}


def _format_kv_block(obj: Any, indent: int = 0) -> List[str]:
    """Recursively formats nested dicts/lists as clean, readable plain text lines."""
    pad = "  " * indent
    lines: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            key_lbl = str(k).replace("_", " ").title()
            if isinstance(v, (dict, list)):
                lines.append(f"{pad}{key_lbl}:")
                lines.extend(_format_kv_block(v, indent + 1))
            elif v not in (None, "", []):
                lines.append(f"{pad}{key_lbl}: {v}")
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                lines.append(f"{pad}-")
                lines.extend(_format_kv_block(item, indent + 1))
            elif item not in (None, ""):
                lines.append(f"{pad}- {item}")
    elif obj not in (None, ""):
        lines.append(f"{pad}{obj}")
    return lines


def _format_tier4(items: List[Dict[str, Any]]) -> str:
    """Formats Tier 4 hardware products as structured plain-text product sheets."""
    blocks: List[str] = [
        "KEPLER TECH — TIER 4 AUTHORITATIVE HARDWARE CATALOGUE",
        f"Total Hardware Models: {len(items)}",
        "=" * 72,
        "",
    ]
    fields = [
        ("id", "ID"),
        ("brand", "Brand"),
        ("category", "Category"),
        ("subcategory", "Subcategory"),
        ("sku", "SKU"),
        ("price_str", "Price"),
        ("warranty", "Warranty"),
        ("print_speed", "Print Speed"),
        ("optical_resolution", "Resolution"),
        ("ink_technology", "Ink Technology"),
        ("colors", "Colors"),
        ("nozzle_configuration", "Nozzle Configuration"),
        ("max_width_inches", "Max Width (in)"),
        ("supported_formats", "Supported Formats"),
        ("connectivity", "Connectivity"),
        ("memory", "Memory"),
        ("duty_cycle", "Duty Cycle"),
        ("dimensions", "Dimensions"),
        ("weight", "Weight"),
        ("consumables", "Consumables"),
        ("features", "Features"),
        ("product_url", "Product URL"),
        ("brochure_url", "Brochure URL"),
    ]
    for idx, it in enumerate(items, 1):
        name = it.get("display_name") or it.get("name") or it.get("id")
        blocks.append(f"[{idx}] {name}")
        blocks.append("-" * 60)
        for key, label in fields:
            val = it.get(key)
            if val in (None, "", []):
                continue
            if isinstance(val, list):
                val = ", ".join(str(x) for x in val)
            blocks.append(f"  {label}: {val}")
        if it.get("summary"):
            blocks.append(f"  Summary: {it['summary']}")
        blocks.append("")
    return "\n".join(blocks)


def _format_products_dense(items: List[Dict[str, Any]]) -> str:
    """Formats the 804 dense-index records as clean plain-text entries."""
    blocks: List[str] = [
        "KEPLER TECH — DENSE VECTOR INDEX (products.json)",
        f"Total Records: {len(items)}",
        "=" * 72,
        "",
    ]
    for idx, it in enumerate(items, 1):
        sku = it.get("sku") or it.get("id") or f"ITEM-{idx}"
        title = it.get("title") or it.get("name") or sku
        cat = it.get("category") or ""
        price = it.get("price_str") or it.get("price") or ""
        blocks.append(f"[{idx}] {title} (SKU: {sku})")
        if cat or price:
            blocks.append(f"  Category: {cat} | Price: {price}")
        text = str(it.get("description") or it.get("text") or "").strip()
        if text:
            blocks.append(f"  Text: {text}")
        blocks.append("")
    return "\n".join(blocks)


def _format_jsonl(raw_text: str) -> tuple[str, int]:
    """Formats JSONL telemetry lines into readable blocks."""
    lines_out: List[str] = [
        "KEPLER TECH — LIVE RAG TELEMETRY LOG (logs/rag_turns.jsonl)",
        "=" * 72,
        "",
    ]
    count = 0
    for raw_line in raw_text.splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        count += 1
        try:
            obj = json.loads(raw_line)
            lines_out.append(
                f"[{count}] query={obj.get('query')!r} | intent={obj.get('intent')} | "
                f"tier={obj.get('tier')} | elapsed_ms={obj.get('elapsed_ms')}"
            )
            lines_out.append(f"  scores={obj.get('scores')} | reranked={obj.get('reranked')}")
            if obj.get("records"):
                lines_out.append(f"  records={json.dumps(obj['records'], ensure_ascii=False)}")
            if obj.get("final_answer"):
                lines_out.append(f"  answer={obj['final_answer']}")
            lines_out.append("")
        except Exception:
            lines_out.append(raw_line)
    return "\n".join(lines_out), count


def list_rag_documents() -> List[Dict[str, Any]]:
    """Returns metadata for all RAG documents available in the admin viewer."""
    out: List[Dict[str, Any]] = []
    for doc in RAG_DOCUMENTS:
        p = _ROOT / doc["rel_path"]
        exists = p.exists()
        size_bytes = p.stat().st_size if exists else 0
        out.append({
            **doc,
            "exists": exists,
            "size_bytes": size_bytes,
            "size_kb": round(size_bytes / 1024.0, 1),
        })
    return out


def get_rag_document_text(file_id: str) -> Dict[str, Any]:
    """Loads a RAG document and returns formatted plain text + raw content."""
    doc = _DOC_BY_ID.get(file_id)
    if not doc:
        raise KeyError(f"Unknown RAG document id: {file_id}")

    p = _ROOT / doc["rel_path"]
    if not p.exists():
        return {
            **doc,
            "exists": False,
            "size_bytes": 0,
            "record_count": 0,
            "text": f"(File not found: {doc['rel_path']})",
            "raw": "",
        }

    raw_text = p.read_text(encoding="utf-8", errors="replace")
    size_bytes = p.stat().st_size
    record_count = 0

    if p.suffix == ".json":
        parsed = json.loads(raw_text)
        if file_id == "tier4_products":
            items = parsed if isinstance(parsed, list) else parsed.get("products", [])
            record_count = len(items)
            formatted = _format_tier4(items)
        elif file_id == "products_dense":
            items = parsed if isinstance(parsed, list) else parsed.get("products", [])
            record_count = len(items)
            formatted = _format_products_dense(items)
        else:
            record_count = 1
            formatted = "\n".join([
                doc["label"].upper(),
                "=" * 72,
                "",
                *_format_kv_block(parsed),
            ])
    elif p.suffix == ".jsonl":
        formatted, record_count = _format_jsonl(raw_text)
    else:
        record_count = len(raw_text.splitlines())
        formatted = raw_text

    return {
        **doc,
        "exists": True,
        "size_bytes": size_bytes,
        "record_count": record_count,
        "text": formatted,
        "raw": raw_text,
    }
