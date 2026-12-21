# Live Database Continuous-Chat Replay Report

**Date:** 2026-12-21  
**Target:** `http://127.0.0.1:5050/api/chat` (`salesai.service`, `qwen2.5:14b`)  
**Dataset:** `data/extracted_conversations/grouped_db_chats.json` (stratified sample: 3 multi-turn sessions per group × 7 groups = **21 sessions, 146 turns**; full dataset has 358 sessions / 2,629 turns)  
**Runner:** `scripts/run_live_db_replay.py --max-per-group 3`  
**Raw Results:** `data/extracted_conversations/live_db_replay_results.json`

---

## 1. Overall Summary

| Metric | Result |
| :--- | :--- |
| Sessions Tested | **21 / 21** (across all 7 DB groups) |
| Total Turns Replayed | **146** |
| HTTP 200 / Non-Fallback Turns | **146 / 146 (100.0%)** |
| Exceptions / Timeouts / Empty Replies | **0** |
| `unified:out_of_scope_redirect` / `latency_checkin` | **0** |
| LLM-Generated Turns | **72 / 146 (49.3%)** |
| Product & Consumable Cards Returned | **136** |
| Latency (`p50` / `p95` / `max`) | **10.67s / 26.96s / 38.22s** |
| Total Elapsed Time | **31m 14s** (`1,874.4s`) |

---

## 2. Per-Category Breakdown

| Group | Sessions | Turns | OK | LLM Turns | Cards Returned |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `general_inquiry` | 3 | 13 | 13 / 13 | 8 | 6 |
| `citizen_photo` | 3 | 29 | 29 / 29 | 24 | 13 |
| `office_mfp` | 3 | 12 | 12 / 12 | 9 | 3 |
| `technical_cad` | 3 | 20 | 20 / 20 | 9 | 27 |
| `scanners` | 3 | 25 | 25 / 25 | 14 | 27 |
| `fine_art_photo` | 3 | 35 | 35 / 35 | 8 | 36 |
| `consumables` | 3 | 12 | 12 / 12 | 0 | 24 |

---

## 3. Top Route Sources Observed

- `unified:clarify`: `38`
- `unified:answer`: `28`
- `greeting:instant_fastpath`: `13`
- `qualification:category_prompt`: `13`
- `route:consumables:verified_list`: `13`
- `route:model_detail`: `5`
- `route:product_or_consumable:consumables`: `4`
- `qualification:next_question`: `4`
- `route:product_spec_attribute`: `3`
- `route:dedicated_a3_document_scanners`: `3`
- `route:consumables:ask_model`: `3`
- `route:consumables:specific_item`: `3`

---

## 4. Notable Findings

1. **Zero crashes, zero timeouts, zero empty replies** across 146 sequential multi-turn live HTTP requests.
2. **Multi-turn continuity held cleanly** on scanner/office flows (`"i want buy a scanner"` -> `"just for office use"` -> `"documents"`) and typo tolerance (`"do you provide deluvery service"`).
3. **Minor polish opportunity (`unified:clarify`):** Vague follow-ups like `"what isthis"` and `"i want another one"` fell back to `"Hello! How can I assist you today?"` rather than a context-aware clarification (`"Could you clarify which printer model or detail you'd like to check next?"`).
4. **Full 358-session (2,629-turn) replay:** Resumable anytime via `python scripts/run_live_db_replay.py --resume` (estimated ~8–10 hours at live `qwen2.5:14b` speed).
