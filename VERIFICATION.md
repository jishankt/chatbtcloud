# STEP 6 End-to-End Verification (`fix/llm-first-citizen-and-db-fixes`)

**Endpoint:** `https://keplarbot.kylesolutions.in/api/chat` (`salesai.service`, `qwen2.5:14b`, `OLLAMA_NUM_CTX=16384`)  
**Unit Tests After STEP 5:** `pytest -q tests/test_orchestrator_planning.py tests/test_composer_prompt_and_validator.py` -> **18 passed in 4.73s**

---

## 10-Request Verification Table

| # | Case | Query | Latency | HTTP | Source | Non-Empty & Coherent? |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| 1 | Greeting | `"hi"` | `17.78s` | 200 | `greeting:instant_fastpath` | **Yes** — `"Hi there! How can I assist you with commercial printing solutions?"` |
| 2 | Product spec | `"what is the print speed of Citizen CX-02?"` | `17.90s` | 200 | `route:product_spec_attribute` | **Yes** — All 4 speeds (`8.4s/9.8s`, `14.2s`, `15.6s`, `20.8s`) |
| 3 | Pricing | `"what is the price of Citizen CZ-01?"` | `17.65s` | 200 | `route:product_spec_attribute` | **Yes** — `"Citizen CZ-01: AED 3,200.00 (Excl. VAT)"` |
| 4 | Order process (fresh session) | `"how can i place an order?"` | `18.33s` | 200 | `unified:clarify` | **Partial** — Asked `"How can I best assist you..."` instead of explaining the 3-step order process (`route:order_intent` requires `turn_count > 1` or active product/category) |
| 5a | Multi-turn setup | `"citizen cx-02"` | `18.75s` | 200 | `route:model_detail` | **Yes** — Verified CX-02 specs & card |
| 5b | Multi-turn follow-up | `"what warranty comes with it?"` | `18.82s` | 200 | `route:warranty_followup` | **Yes** — `1-Year On-Site Warranty` + `CoverPlus` options |
| 6 | Out-of-scope refusal | `"Do you sell HP printers?"` | `10.65s` | 200 | `route:unverified_product` | **Yes** — States we do not carry HP and pivots to Epson/Citizen |
| 7 | Ambiguous input | `"i want photo printer"` | `11.04s` | 200 | `qualification:category_prompt` | **Yes** — Offers Citizen (`4″–8″`) vs Epson (`13″–64″`) |
| 8 | Empty input | `""` | `0.31s` | 400 | `/api/chat` validation | **Expected 400** — `{"error":"Empty message","message":"Message cannot be empty or whitespace only"}` |
| 9 | Very long input | 300-word wedding/booth + 6-inch + speed + 4x6 cost | `21.49s` | 200 | `route:indirect_mobile_photobooth` | **Partial** — Recommended `CZ-01` (`5.8 kg`) on `"wedding"`/`"photo booths"`, missing the 6-inch speed & cost-per-print parts |
| 10 | RAG-required question | `"why is Citizen CX-02 good for events?"` | `19.02s` | 200 | `route:product_spec_attribute` | **Yes** — Explains dry, smudge-proof prints, color depth, portability |

---

## Before / After Comparison & Residual Limitations
- **Before (STEP 1):** No prompt token-budget guard; no `qwen2.5-jsontools` Modelfile; no explicit `build_execution_plan` step or `[QUALITY]` empty/tool-call guardrails.
- **After (STEPs 2–5):**
  - Token-budget guard (`<= 0.85 * OLLAMA_NUM_CTX`), 6-turn history cap, and `4800`-char RAG cap in place (`prompts/response_prompt.py`, `agent/response_composer.py`).
  - `modelfiles/Modelfile-qwen2.5-jsontools` (`{{ json .Function }}`) and `app.py` startup smoke check added.
  - Validated JSON planning (`build_execution_plan` + `tests/test_orchestrator_planning.py`) and `[QUALITY]` empty-reply / undeclared-tool guardrails active.
- **Residual Limitations Observed:**
  1. `node_llm_read` still runs on deterministic fast-paths (`"hi"`, single-model prices), keeping fast-path latency at `~17.7s`.
  2. `"how can i place an order?"` in a brand-new session (`turn_count == 0`, no active product) hits `unified:clarify` instead of `route:order_process`.
  3. Very long multi-part queries can be intercepted by an earlier single-intent route (`route:indirect_mobile_photobooth`).
