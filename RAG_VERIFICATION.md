# RAG Verification Report (STEP 7)

**Date:** 2026-12-19  
**Branch:** `fix/llm-first-citizen-and-db-fixes`  
**Service:** `salesai.service` (`http://127.0.0.1:5050`)  

## 1. Summary & Targets

- **20-Query Matrix Accuracy:** **19 / 20 (95%)** correct retrieval (Target: `>= 18 / 20`).
- **Hierarchical RAG Utilization:** **12 / 20 (60%)** direct hierarchical hits (`tier1`/`tier2`/`tier3`/`tier4`), plus `2 / 20` `merged` (`tier1` + empty dense) = **70%** reaching hierarchical tiers (was `~10%` before; Target: `>= 60%`).
- **Noise Rejection (`EMPIRICAL_CUTOFF = 0.60`):** Off-topic queries (`"hi"`, `"weather in Dubai"`) returned `0` dense product hits (previously injected `QA-125` at `0.550` and `POLICY-PICKUP-SAMEDAY` at `0.950`).
- **Reranker (`RERANK_ENABLED=true`):** Activated automatically when `>= 4` dense candidates pass `0.60`, capping output to top `3` and logging `RERANK: in=N out=M dropped=[skus]`.

---

## 2. `/debug/rag` Isolation Verification (6 Target Queries)

Verified directly against `GET http://127.0.0.1:5050/debug/rag?query=...` (no LLM call):

| Query | Resolved Intent | Expected Tier | Actual Tier | Top Record | Top Score | Reranked |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `"showroom evide?"` | `showroom` | `tier1` | **`tier1`** | `TIER1-COMPANY` | `1.000` | `False` |
| `"Epson undo?"` | `brand_info` | `tier2` | **`tier2`** | `TIER2-EPSON` | `1.000` | `False` |
| `"only photo and technical?"` | `category_list` | `tier3` | **`tier3`** | `TIER3-CATEGORIES` | `1.000` | `False` |
| `"CZ-MS46"` | `other` | exact SKU (`tier4`) | **`tier4`** | `CZ-MS46` | `1.000` | `False` |
| `"Epson warranty ethra varsham?"` | `warranty` | `tier1` (warranty) | **`tier1`** | `TIER1-COMPANY` | `1.000` | `False` |
| `"best printer for office under 50k"` | `product_specific` | `dense` + rerank | **`dense`** | `C11CJ42402BY` | `0.658` | **`True`** |

---

## 3. Before / After 20-Query Matrix

| # | Query | Intent | Old Tier | Old Top Score | Old Correct? | New Tier | New Top Score | New Correct? | Reranked? |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `"hi"` | `other` | `dense` (`QA-125`) | `0.550` | No | `merged` (`TIER1-COMPANY`, 0 dense) | `1.000` (0 dense) | Yes | `False` |
| 2 | `"only photo and technical?"` | `category_list` | `dense` (`QA-087`) | `0.934` | No | `tier3` (`TIER3-CATEGORIES`) | `1.000` | Yes | `False` |
| 3 | `"what printer categories do you sell?"` | `category_list` | `dense` (`C11CJ93402BY`) | `0.832` | No | `tier3` (`TIER3-CATEGORIES`) | `1.000` | Yes | `False` |
| 4 | `"Epson undo?"` | `brand_info` | `dense` (`C11CH13301A1`) | `0.950` | No | `tier2` (`TIER2-EPSON`) | `1.000` | Yes | `False` |
| 5 | `"do you sell Citizen printers?"` | `brand_info` | `dense` (`QA-077`) | `0.867` | No | `tier2` (`TIER2-CITIZEN`) | `1.000` | Yes | `False` |
| 6 | `"tell me about Kepler Tech"` | `company_info` | `dense` (`QA-060`) | `1.002` | No | `tier1` (`TIER1-COMPANY`) | `1.000` | Yes | `False` |
| 7 | `"showroom evide?"` | `showroom` | `dense` (`POLICY-PICKUP-SAMEDAY`) | `0.950` | Partial | `tier1` (`TIER1-COMPANY`) | `1.000` | Yes | `False` |
| 8 | `"Epson warranty ethra varsham?"` | `warranty` | `dense` (`QA-159`) | `1.067` | No | `tier1` (`TIER1-COMPANY`) | `1.000` | Yes | `False` |
| 9 | `"do you deliver to Abu Dhabi?"` | `delivery` | `dense` (`POLICY-DELIVERY-UAE`) | `0.692` | Yes | `tier1` (`TIER1-COMPANY`) | `1.000` | Yes | `False` |
| 10 | `"CZ-MS46"` | `other` | `sku` (`CZ-MS46`) | `1.000` | Yes | `tier4` (`CZ-MS46`) | `1.000` | Yes | `False` |
| 11 | `"I need CX2.4x6"` | `other` | `dense` (`CITIZEN-CX-02`) | `0.689` | Partial | `tier4` (`CX2.4x6`) | `1.000` | Yes | `False` |
| 12 | `"what is the speed of CX-02"` | `product_specific` | `dense` (`QA-077`) | `1.365` | Partial | `tier4` (`CX-02`) | `1.000` | Yes | `False` |
| 13 | `"citzen cx02 price"` | `product_specific` | `dense` (`CX-02`) | `0.950` | Yes | `dense` (`CX-02`) | `0.614` | Yes | `False` |
| 14 | `"compare CX-02 and CY-02"` | `product_specific` | `dense` (`QA-079`) | `1.181` | Partial | `tier4` (`CX-02` only) | `1.000` | **Partial/Fail** | `False` |
| 15 | `"best printer for office under 50k"` | `product_specific` | `dense` (`QA-014`) | `0.847` | Yes | `dense` (`C11CJ42402BY`) | `0.658` | Yes | **`True`** |
| 16 | `"36 inch CAD plotter for blueprints"` | `product_specific` | `dense` (`C11CJ54301A1`) | `0.919` | Yes | `dense` (`SC-T5100`) | `0.656` | Yes | **`True`** |
| 17 | `"weather in Dubai"` | `other` | `dense` (`POLICY-PICKUP-SAMEDAY`) | `0.950` | No | `merged` (`TIER1-COMPANY`, 0 dense) | `1.000` (0 dense) | Yes | `False` |
| 18 | `"i want photo printer"` | `product_specific` | `dense` (`C11CH13301A1`) | `0.950` | Partial | `dense` (`CZ-01`) | `0.691` | Yes | **`True`** |
| 19 | `""` | `other` | `—` | `—` | Guarded | `tier1` (empty `records=[]`) | `0.000` | Yes | `False` |
| 20 | `"I need a wedding photo booth Citizen 4x6..."` | `product_specific` | `dense` (`QA-078`) | `1.737` | Yes | `dense` (`CZ01-MEDIA-4X6`) | `0.730` | Yes | **`True`** |

---

## 4. Residual Gap Documented

- **Query #14 (`"compare CX-02 and CY-02"`):** `extract_sku()` returns the first matched SKU (`CX-02`), so `route_and_retrieve()` returns a single `tier4_lookup("CX-02")` record rather than aggregating both `CX-02` and `CY-02`. This is a minor routing gap for multi-SKU comparison queries (`extract_all_skus()` can aggregate them in a future pass; `orchestrator` currently handles comparisons via its deterministic comparison path).

---

## 5. Observability & Tests

- Live `/api/chat` requests emit `[RAG] intent=... tier=... records=... top_sku=... top_score=... reranked=... elapsed_ms=...` in `salesai.service` logs and append structured JSON lines to `logs/rag_turns.jsonl`.
- Unit tests in `tests/test_rag_router.py`: **12 passed** (`pytest -q /opt/salesai/tests/test_rag_router.py`).
