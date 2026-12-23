# Continuous Database Chats Accuracy Report (15 Real Chats / 90 Turns)

- **Turn-Level Accuracy:** **87 / 90 (96.7%)**
- **Full-Session Continuous Accuracy:** **13 / 15 (86.7%)**
- **Latency:** `p50 = 10.25s`, `p95 = 32.0s`
- **Target:** `http://127.0.0.1:5050/api/chat` (`release/kepler-salesai-v2`, commit `19c293a`)
- **Zero Failures On:** Crashes (`0`), HTML `&amp;` leaks (`0`), markdown `**` leaks (`0`), dangling empty prices (`0`), unverified competitor brands (`0`), name-extractor false positives (`0`).

## Chat-by-Chat Results

| # | DB Session | Replay Session | Clean / Total | Notes |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `620e343d-9eba` | `cont15-620e343d-918dc3` | **6/6** | All clean |
| 2 | `9ed98cac-f3ec` | `cont15-9ed98cac-517a87` | **3/3** | All clean |
| 3 | `e29e4924-416e` | `cont15-e29e4924-58c5e4` | **6/6** | All clean |
| 4 | `d1b6bf64-905c` | `cont15-d1b6bf64-f64e83` | **11/11** | All clean |
| 5 | `8bef1c67-5588` | `cont15-8bef1c67-8b373b` | **9/9** | All clean |
| 6 | `eced202b-862b` | `cont15-eced202b-55a1a9` | **4/6** | T3: repeated_exact_reply (`i want consumable for f100`); T5: unexpected_category_reset (`what is the rate?`) |
| 7 | `f1ef0da6-33af` | `cont15-f1ef0da6-216476` | **4/4** | All clean |
| 8 | `81067e96-5b83` | `cont15-81067e96-5bb740` | **6/6** | All clean |
| 9 | `85ef82fa-fc6a` | `cont15-85ef82fa-ac7313` | **3/3** | All clean |
| 10 | `59c73a3c-56e4` | `cont15-59c73a3c-de098c` | **5/6** | T6: repeated_exact_reply (`what is the memory capacity of CX-02`) |
| 11 | `e0d987a7-d5e6` | `cont15-e0d987a7-9634c5` | **7/7** | All clean |
| 12 | `867d420c-1666` | `cont15-867d420c-37280a` | **12/12** | All clean |
| 13 | `c45c896a-227e` | `cont15-c45c896a-263379` | **3/3** | All clean |
| 14 | `a24af4c2-a71d` | `cont15-a24af4c2-0e3505` | **5/5** | All clean |
| 15 | `78979950-80bb` | `cont15-78979950-c6a9cb` | **3/3** | All clean |

## Flagged Turns

- **DB `eced202b-862b-4a1c-ab77-33dac0f8c1ef` T3** (`route:product_or_consumable:consumables`, 0.4s): `['repeated_exact_reply']`
  - **User:** `i want consumable for f100`
  - **Bot:** Certainly! Here are the official compatible inks and media for the Epson SureColor SC-F100 Sublimation Printer:  • [Epson UltraChrome DS Dye-Sub Ink Bottle 140ml (Black)](https://www.keplertechllc.com/product/epson-dye-sublimation-black-t49n100-ink/) (SKU: `C13T49N100`): AED 110.00 • [Epson UltraChr
- **DB `eced202b-862b-4a1c-ab77-33dac0f8c1ef` T5** (`unified:clarify`, 17.4s): `['unexpected_category_reset']`
  - **User:** `what is the rate?`
  - **Bot:** Please select your application.  How can I assist you with Kepler Tech commercial printing and scanning equipment?  • Office & Multifunction • CAD / Blueprint / GIS • Photo & Fine Art • Photo Booth / Instant Photo • Apparel / T-Shirt / Mug (Dye-Sub) • Professional Scanners
- **DB `59c73a3c-56e4-442b-adf0-e0a0b532c215` T6** (`route:product_spec_attribute`, 2.9s): `['repeated_exact_reply']`
  - **User:** `what is the memory capacity of CX-02`
  - **Bot:** The [Citizen CX-02 Digital Photo Printer](https://www.keplertechllc.com/product/citizen-cx-02-photo-printer/) comes with 64 MB Internal Image Buffer memory.