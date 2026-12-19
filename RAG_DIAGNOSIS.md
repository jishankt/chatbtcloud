# STEP 1 RAG Diagnosis — Kepler Tech SalesAI (`fix/llm-first-citizen-and-db-fixes`)

**Date:** 2026-12-19  
**Codebase:** `/opt/salesai`

---

## 1. Hypotheses Verification (H1–H6)

- **H1 (Hierarchical RAG bypassed for ~90% of queries): CONFIRMED.**  
  `rag/hierarchical_retriever.py` is called ONLY in:
  1. `agent/orchestrator.py` (`unified:out_of_scope_redirect` / `is_company_or_market_rag`)
  2. `agent/response_composer.py` (`naturalize_deterministic_reply`) **gated by** `is_explanation_q` (`why|how does|how do|difference|compare|suitable|fit|suggest|recommend|business|startup`).  
  Category-list (`"only photo and technical?"`), brand (`"Epson undo?"`), warranty (`"Epson warranty ethra varsham?"`), and showroom queries bypass hierarchical RAG completely.
- **H2 (Dense threshold `0.35` too low -> noise): CONFIRMED.**  
  Raw cosine similarity on `data/product_embeddings.npz` (`804` docs) scores `"hi"` at `0.514` (`QA-125`), `"only photo and technical?"` at `0.575`, and `"weather in Dubai"` at `0.595` (`POLICY-DELIVERY-UAE`), all passing `d_max >= 0.35`.
- **H3 (No metadata filter on dense retrieval): CONFIRMED.**  
  `rag/retriever.py` has no `filter={"brand": ..., "category": ...}` parameter on `search()` / `retrieve()`, and heuristic boosts (`0.95` hardcoded for `"Dubai"`, `"Epson"`, etc.) push policy/QA/wrong-brand docs to the top.
- **H4 (`products.json` 804 vs `tier4_products.json` 72 drift): CONFIRMED.**  
  `data/products.json` has `804` records (hardware + consumables/media + `QA-*` + `POLICY-*`), whereas `data/rag/tier4_products.json` has `72` structured hardware models. Only **12** IDs/SKUs match directly by string key (`60` `tier4_products` IDs use canonical hardware IDs while `products.json` also contains WooCommerce SKUs, media, and QA entries). They are **different dataset schemas/scopes**, not a clean 1-to-1 subset: `tier4_products.json` is authoritative for **72 core hardware model specs**, while `products.json` is authoritative for **consumables, media SKUs, policies, and semantic Q&A search**.
- **H5 (No source tracking in RAG results): CONFIRMED.**  
  Neither `rag_retriever` nor `hierarchical_retriever` returns a unified `RetrievalResult` with `tier`, `sku`, `brand`, `category`, and `scores`.
- **H6 (Reranker not integrated into unified retrieval): CONFIRMED.**  
  `rag/reranker.py` (`RequirementReranker`) exists (`107` lines) but is never invoked on a unified `route_and_retrieve()` pipeline.

---

## 2. Call-Graph Summary

| Caller | Module Called | Condition |
| :--- | :--- | :--- |
| `agent/orchestrator.py` | `hierarchical_retriever` | `unified:out_of_scope_redirect` or company/competitor keywords |
| `agent/response_composer.py` | `hierarchical_retriever` | `naturalize_deterministic_reply` when `is_explanation_q` matches |
| `agent/orchestrator.py`, `evidence_planner.py`, `tool_executor.py`, `reference_resolver.py`, `consumables_engine.py` | `rag_retriever.get_by_sku` / `search` / `retrieve` | SKU lookups, tool search, comparison fallback, admin RAG |

---

## 3. 20-Query Baseline Matrix (`rag_retriever.retrieve(q, top_k=5)`)

| # | Tag | Query | Deterministic Intent | Top Dense Hit (Boosted Score) | Was It Correct? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `greeting` | `"hi"` | `other` | `QA-125` (`0.550`) | No (should not search RAG) |
| 2 | `category_list` | `"only photo and technical?"` | `recommend` | `QA-087` (`0.934`), `KJP250PLXDL` (`0.803`) | No (needed `tier3_categories`) |
| 3 | `category_info` | `"what printer categories do you sell?"` | `other` | `C11CJ93402BY` (`0.832`) | No (needed `tier3_categories`) |
| 4 | `brand_info` | `"Epson undo?"` | `other` | `C11CH13301A1` (`0.950`) | No (needed `tier2_brands`) |
| 5 | `brand_info` | `"do you sell Citizen printers?"` | `other` | `QA-077` (`0.867`) | No (needed `tier2_brands`) |
| 6 | `company_info` | `"tell me about Kepler Tech"` | `recommend` | `QA-060` (`1.002`) | No (needed `tier1_company`) |
| 7 | `showroom` | `"showroom evide?"` | `contact_showroom` | `POLICY-PICKUP-SAMEDAY` (`0.950`) | Partial (needed `tier1_company`) |
| 8 | `warranty` | `"Epson warranty ethra varsham?"` | `other` | `QA-159` (`1.067`) | No (needed `tier1_company`) |
| 9 | `delivery` | `"do you deliver to Abu Dhabi?"` | `shipping_or_delivery` | `POLICY-DELIVERY-UAE` (`0.692`) | Yes |
| 10 | `sku` | `"CZ-MS46"` | `product_info` | `CZ-MS46` (`1.000`) | Yes |
| 11 | `sku` | `"I need CX2.4x6"` | `recommend` | `CITIZEN-CX-02` (`0.689`), `CX2.4x6` (`0.669`) | Partial (SKU should rank #1) |
| 12 | `product_specific` | `"what is the speed of CX-02"` | `product_info` | `QA-077` (`1.365`) | Partial (QA hit instead of `tier4`) |
| 13 | `fuzzy_product` | `"citzen cx02 price"` | `availability_or_price_policy` | `CX-02` (`0.950`) | Yes |
| 14 | `comparison` | `"compare CX-02 and CY-02"` | `compare` | `QA-079` (`1.181`) | Partial (QA hit above `CY-02`) |
| 15 | `office_budget` | `"best printer for office under 50k"` | `recommend` | `QA-014` (`0.847`), `C11CJ42402BY` (`0.826`) | Yes |
| 16 | `cad_usecase` | `"36 inch CAD plotter for blueprints"` | `recommend` | `C11CJ54301A1` (`0.919`) | Yes |
| 17 | `out_of_scope` | `"weather in Dubai"` | `shipping_or_delivery` | `POLICY-PICKUP-SAMEDAY` (`0.950`) | No (false `Dubai` boost) |
| 18 | `ambiguous` | `"i want photo printer"` | `recommend` | `C11CH13301A1` (`0.950`) | Partial (needed `tier3` / Citizen+Epson) |
| 19 | `empty` | `""` | `—` | `—` | Guarded |
| 20 | `long` | Wedding photo booth Citizen 4x6/6x8... | `availability_or_price_policy` | `QA-078` (`1.737`), `CY-02` (`1.661`) | Yes |

---

## 4. Empirical Dense Threshold Calibration (Raw Cosine Similarity)

Measured directly via `rag_retriever.embeddings_engine.compute_similarity(query)` without heuristic boosts:
- `"hi"` -> `0.514` (`QA-125`) — **Noise**
- `"only photo and technical?"` -> `0.575` (`EPSON-SC-P5300`) — **Noise**
- `"weather in Dubai"` -> `0.595` (`POLICY-DELIVERY-UAE`) — **Noise**
- `"36 inch CAD plotter for blueprints"` -> `0.656` (`C11CJ54301A1`), `0.649` (`SC-T5100`) — **Relevant**
- `"best printer for office under 50k"` -> `0.658` (`C11CJ42402BY`), `0.637` (`epson-am-c6000`) — **Relevant**
- `"what is the speed of CX-02"` -> `0.676` (`CITIZEN-CX-02`) — **Relevant**

**Empirical Cutoff Recommendation:** **`0.60`** (separates off-topic/noise `<= 0.595` from genuine product matches `>= 0.63`).
