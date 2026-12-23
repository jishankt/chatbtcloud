# Full Possible Scenarios Evaluation Report (10 Sets / 47 Turns)

- **Score:** **42 / 47 (89/100)**
- **Latency:** `p50 = 10.5s`, `p95 = 30.2s`
- **Target:** `http://127.0.0.1:5050/api/chat` (`release/kepler-salesai-v2`, commit `a868200`)
- **Zero Failures On:** HTML `&amp;` leaks (`0`), markdown `**` leaks (`0`), exceptions (`0`), dangling empty prices (`0`), unverified competitor brand hallucinations (`0`).

## Set-by-Set Summary

| Set | Session | Full / Total | Notes |
| :--- | :--- | :---: | :--- |
| Set 1: Catalog Overview + 36" CAD + Compare + Choice & Supplies | `allscen-b4636a` | **2/5** | Failed: T2 (content_mismatch); T4 (content_mismatch); T5 (content_mismatch) |
| Set 2: Explicit CAD Choice + Unknown Model + Price Consistency + Category Switch | `allscen-94c211` | **4/4** | All FULL |
| Set 3: Event / Wedding / Citizen 6x8 / Comparison / Roll Media | `allscen-32d1ce` | **5/5** | All FULL |
| Set 4: Fine Art / Canvas 380 GSM / 24" Pivot / Quote | `allscen-d7e084` | **2/4** | Failed: T2 (content_mismatch); T3 (content_mismatch) |
| Set 5: Dye-Sublimation Apparel / Manglish / Cotton Trap / Training | `allscen-ceee3a` | **5/5** | All FULL |
| Set 6: Office 60ppm / A3 Scanners / Troubleshooting / WhatsApp + Showroom | `allscen-88b967` | **5/5** | All FULL |
| Set 7: Citizen 4" vs 8" / Yield / Consumables | `allscen-19f87d` | **5/5** | All FULL |
| Set 8: Malayalam Script & Manglish / Cheapest Citizen / CAD MFP | `allscen-30b116` | **5/5** | All FULL |
| Set 9: Identity / Competitor / Off-Scope / Commercial Terms / Discount | `allscen-5bd4eb` | **5/5** | All FULL |
| Set 10: Name Traps / Passport CAD Clarification / Repeat Complaint / Handover | `allscen-ffd459` | **4/4** | All FULL |

## Flagged Turns

- **Set 1: Catalog Overview + 36" CAD + Compare + Choice & Supplies T2** (`unified:answer`, 30.2s): `['content_mismatch']`
  - **Q:** `Technical CAD. I need to print 36-inch architectural drawings. Which models would you recommend and why?`
  - **A:** The Epson SureColor SC-T3100 is a great choice for printing 36-inch architectural drawings due to its high resolution of 2,400 × 1,200 DPI and fast print speed of approximately 34 seconds per A1 CAD line drawing. Additionally, it supports pigment inks, which are ideal for long-lasting prints on various media types.
- **Set 1: Catalog Overview + 36" CAD + Compare + Choice & Supplies T4** (`unified:answer`, 36.4s): `['content_mismatch']`
  - **Q:** `Which of these is better for low-volume architectural drawings, and what ink supplies would I need?`
  - **A:** For low-volume architectural drawings, the Epson SureColor SC-T3100 is recommended due to its high resolution of 2,400 × 1,200 DPI and fast print speed of approximately 34 seconds per A1 CAD line drawing on plain paper (approx. 106 A1/hr). This model ensures precise and reliable output for detailed technical drawings.  For ink supplies, you would n
- **Set 1: Catalog Overview + 36" CAD + Compare + Choice & Supplies T5** (`unified:answer`, 31.4s): `['content_mismatch']`
  - **Q:** `Which one would you choose for low-volume architectural work, and why?`
  - **A:** For low-volume architectural work, I would recommend the Epson SureColor SC-T3100. It offers a high resolution of 2,400 × 1,200 DPI and can print A1 CAD line drawings in approximately 34 seconds, making it ideal for quick turnaround times on architectural drawings. Additionally, the SC-T3100 is known for its reliability and precision, which are cru
- **Set 4: Fine Art / Canvas 380 GSM / 24" Pivot / Quote T2** (`unified:clarify`, 17.2s): `['content_mismatch']`
  - **Q:** `But i need mazimum width of 24"`
  - **A:** How can I best assist you with Kepler Tech printing equipment?  • Technical CAD Plotters • Professional Photo & Fine Art • Citizen Photo Booth / Events • Dye-Sublimation • Office Printers  Please select a category or ask a specific model question.
- **Set 4: Fine Art / Canvas 380 GSM / 24" Pivot / Quote T3** (`route:comparison`, 18.9s): `['content_mismatch']`
  - **Q:** `Which one is better between SC-P6500E and SC-P7500 for gallery colour accuracy, and why?`
  - **A:** The Epson SureColor SC-P6500E is recommended for gallery colour accuracy due to its PrecisionCore MicroTFP printhead and 6-colour UltraChrome Pro6 pigment ink set, which provide excellent color fidelity and detail. Additionally, it supports up to 18 m²/hr in photo quality, making it suitable for high-volume printing needs. The compatible consumable