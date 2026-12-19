# STEP 1 Diagnosis — Kepler Tech SalesAI (`fix/llm-first-citizen-and-db-fixes`)

**Date:** 2026-12-19  
**Backend:** `https://chatbotapi.kylesolutions.in` (`qwen2.5:14b`, `OLLAMA_NUM_CTX=16384`)

---

## 1. Hypothesis Verification

### Hypothesis 1 & 4: Prompt Truncation (`> OLLAMA_NUM_CTX`) / Bloated Orchestrator Prompt
- **Status:** **Not triggered on standard turns** (only ~10%–15% of `16384` `num_ctx` used), though no hard token-budget guard exists yet.
- **Observed Token Measurements** (`chars // 4` on `Orchestrator.process_turn()` across 2 turns: `"what size does CX-02 print"` -> `"why is it better than CY-02 for portable events?"`):
  - `GROUNDED_COMPOSER_SYSTEM_PROMPT`: `3,168` chars (`~792` tokens)
  - Turn 1 `compose` (initial): `9,750` chars (`~2,437` tokens = **14.9%** of `16,384`)
  - Turn 1 `compose` (regeneration): `9,821` chars (`~2,455` tokens = **15.0%** of `16,384`)
  - Turn 1 `naturalize_deterministic_reply`: `2,340` chars (`~585` tokens = **3.6%** of `16,384`)
  - Turn 2 `compose` (with history): `6,830` chars (`~1,707` tokens = **10.4%** of `16,384`)
  - Turn 2 `naturalize_deterministic_reply` (with hierarchical RAG): `4,035` chars (`~1,008` tokens = **6.2%** of `16,384`)
- **Logs:** Recent `journalctl --user -u salesai.service` logs show **zero** `"truncating input prompt"` warnings.

### Hypothesis 2: `qwen2.5:14b` Stock Ollama Template (`{{ .Function }}`)
- **Status:** **Template bug confirmed, but native Ollama `tools` is not currently used.**
- **Evidence (`/api/show` on `https://chatbotapi.kylesolutions.in` for `qwen2.5:14b`):**
  ```gotemplate
  <tools>
  {{- range .Tools }}
  {"type": "function", "function": {{ .Function }}}
  {{- end }}
  </tools>
  ```
  `{{ .Function }}` renders a Go struct rather than `{{ json .Function }}`.
- **Code check (`ollama_client.py`):** `ollama_client.py` never passes a `tools` parameter to `/api/chat`; all catalogue, pricing, and calculator calls execute deterministically in Python. Fixing the template (`{{ json .Function }}`) in `modelfiles/` prevents failures if native tool calling is enabled.

### Hypothesis 3 & Observed Root Causes
- **Confirmed:** No explicit LLM planning step exists before Python routing; `node_llm_read` (`understand_turn`) outputs intent/attributes, but routing is split across `PreClassificationResolver` regexes and `PolicyEngine`.
- **Additional Root Causes Observed in `task-18468`:**
  1. **Validator fallback + redundant 3rd LLM call:** On Turn 1 and Turn 2, `GroundedResponseComposer` failed `composer_output_validator` (`forbidden_markdown_asterisks`, `unknown_model_codes:CX02`, `missing_requested_attribute:*`), fell back to the deterministic draft, and then `orchestrator.py` invoked `naturalize_deterministic_reply` anyway (3 LLM compose calls on a single turn).
  2. **Un-gated `node_llm_read`:** Every turn (including `"hi"`, SKUs, and simple prices) waits for a `qwen2.5:14b` classifier call (~17s total).
  3. **Routing gaps verified in `qa_run.py`:** Troubleshooting (`"CX-02 not printing"`, `"how to install CZ-01 driver"`), FAQ (`"whatsapp number"`, `"can I get invoice"`), off-scope (`"are you a bot"`, `"weather in Dubai"`, `"I want to buy a laptop"`), Manglish event (`"oru photo printer venam event nu"`), and `"cheaper one"` fall into wrong routes.
