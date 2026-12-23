# Database Multi-Turn Replay Report (20 Real Customer Sessions / 104 Turns)

- **Sessions Tested:** 20 unique real UUID multi-turn sessions from `data/conversations.db`
- **Total Turns:** 104
- **Clean Turns:** 103 / 104 (99.0%)
- **Latency:** p50 = 10.75s, p95 = 28.5s
- **Target:** `http://127.0.0.1:5050/api/chat` (commit `c5bca7f`, `release/kepler-salesai-v2`)
- **Checks per Turn:** HTTP 200, non-empty reply, no `fallback:orchestrator_exception`, no `**` markdown asterisks, no dangling empty-price fragments, no unverified competitor brands, no unexpected category reset on follow-up.

## Session Summary

| # | Original Session | Replay Session | Clean / Total | Issues |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `d1b6bf64-905c` | `db20-d1b6bf64-e6f625` | 11/11 | None |
| 2 | `8bef1c67-5588` | `db20-8bef1c67-9bcd2b` | 9/9 | None |
| 3 | `eced202b-862b` | `db20-eced202b-e399ba` | 5/6 | T5: unexpected_category_reset (`what is the rate?`) |
| 4 | `f1ef0da6-33af` | `db20-f1ef0da6-bdc228` | 4/4 | None |
| 5 | `81067e96-5b83` | `db20-81067e96-4fa92d` | 6/6 | None |
| 6 | `85ef82fa-fc6a` | `db20-85ef82fa-bc30bb` | 3/3 | None |
| 7 | `59c73a3c-56e4` | `db20-59c73a3c-7bc066` | 6/6 | None |
| 8 | `e0d987a7-d5e6` | `db20-e0d987a7-d97174` | 7/7 | None |
| 9 | `867d420c-1666` | `db20-867d420c-e72ea6` | 12/12 | None |
| 10 | `c45c896a-227e` | `db20-c45c896a-a25f52` | 3/3 | None |
| 11 | `a24af4c2-a71d` | `db20-a24af4c2-ca4196` | 5/5 | None |
| 12 | `78979950-80bb` | `db20-78979950-6d9ee7` | 3/3 | None |
| 13 | `cf9e0e36-b9c3` | `db20-cf9e0e36-4d9eb8` | 3/3 | None |
| 14 | `aae11e68-e6f5` | `db20-aae11e68-4a80aa` | 4/4 | None |
| 15 | `55c8fdc0-aa9e` | `db20-55c8fdc0-2d59b2` | 4/4 | None |
| 16 | `8eabdf11-4170` | `db20-8eabdf11-eedb0b` | 3/3 | None |
| 17 | `582cc73c-eb25` | `db20-582cc73c-f79b47` | 4/4 | None |
| 18 | `038523a5-7eb4` | `db20-038523a5-f0bf20` | 4/4 | None |
| 19 | `b0369f7a-3234` | `db20-b0369f7a-fc93b9` | 3/3 | None |
| 20 | `62cfd4fe-d2eb` | `db20-62cfd4fe-3ab816` | 4/4 | None |

## Flagged Turn Details

- **Session `eced202b-862b-4a1c-ab77-33dac0f8c1ef` Turn 5** (`unified:clarify`, 16.9s): issues=`['unexpected_category_reset']`
  - **User:** `what is the rate?`
  - **Bot:** Please select your application.  How can I assist you with Kepler Tech commercial printing and scanning equipment?  • Office & Multifunction • CAD / Blueprint / GIS • Photo & Fine Art • Photo Booth / Instant Photo • Apparel / T-Shirt / Mug (Dye-Sub) • Professional Scanners