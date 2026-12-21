# All-Scenarios Live E2E Test Report

**Passed:** **24 / 24** (100.0%)

| # | Scenario | Query | Source | Latency | Cards (P/C) | Status | Reply Preview |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| 1 | 1. Greeting | `hi` | `greeting:instant_fastpath` | 2698ms | 0/0 | **PASS** | Hello! I'm your Kepler Tech Assistant — how can I help you today? |
| 2 | 2. Bot Identity | `are you a bot?` | `unified:clarify` | 9500ms | 0/0 | **PASS** | I'm Kepler Tech's AI assistant. How can I best assist you with Kepler Tech printing equipment? |
| 3 | 3. Malayalam Script | `എപ്സൺ പ്രിന്റർ വില എത്രയാണ്?` | `unified:clarify` | 21078ms | 0/0 | **PASS** | Sorry, but I don't have the exact price of Epson printers right now. Can you tell me what specific model or ty |
| 4 | 4. Manglish Event Photo | `oru photo printer venam event nu` | `unified:clarify` | 25220ms | 0/0 | **PASS** | Understood.  Epson SureColor P-Series printers feature UltraChrome PRO pigment inksets, dedicated Photo/Matte  |
| 5 | 5. Arabic Showroom | `وين موقع المعرض في دبي؟` | `route:business_info:showroom` | 9421ms | 0/0 | **PASS** | Kepler Tech LLC — Dubai Headquarters & Showroom  📍 Address: D79, Khalid Bin Waleed Road, Office No. 1, Abdulla |
| 6 | 6. Showroom + UAE Delivery | `showroom location and delivery charges` | `route:business_info:showroom` | 308ms | 0/0 | **PASS** | Kepler Tech LLC — Dubai Headquarters & Showroom  📍 Address: D79, Khalid Bin Waleed Road, Office No. 1, Abdulla |
| 7 | 7. Competitor Refusal (Canon) | `do you sell Canon printers?` | `route:unverified_product` | 2209ms | 0/0 | **PASS** | We do not carry CANON products; that model is not present in our approved catalogue. As an authorized Kepler T |
| 8 | 8. Off-Scope (Weather) | `what is the weather in Dubai?` | `unified:out_of_scope_redirect` | 6863ms | 0/0 | **PASS** | The weather in Dubai is quite warm with temperatures around 30°C during the day and a gentle breeze at night.  |
| 9 | 9. Category List | `what printer categories do you sell?` | `qualification:category_prompt` | 9861ms | 0/0 | **PASS** | What type of printing solution are you looking for (e.g. Photo & Event, Technical CAD, or Office)? |
| 10 | 10. Brand Info (Citizen) | `do you sell Citizen printers?` | `qualification:category_prompt` | 2332ms | 0/0 | **PASS** | Great! For instant event photography, photo booths, and kiosks, Kepler Tech is the authorized distributor for  |
| 11 | 11. Citizen Cheapest | `cheapest citizen photo printer` | `route:affordable_photo_printer` | 11951ms | 1/0 | **PASS** | The Citizen CY02 Photo Printer is the cheapest option available at AED 3,800.00. It offers high-speed printing |
| 12 | 12. Citizen CZ-01 Weight | `weight of citizen cz-01` | `route:product_spec_attribute` | 520ms | 1/0 | **PASS** | Verified dimensions and weight for the [Citizen CZ-01 Photo Printer](https://www.keplertechllc.com/product/cit |
| 13 | 13. Citizen CX-02 macOS | `does Citizen CX-02 support macOS?` | `unified:answer` | 25139ms | 1/0 | **PASS** | The Citizen CX-02 supports macOS. |
| 14 | 14. Citizen Comparison | `compare CX-02 and CY-02` | `route:comparison` | 454ms | 2/0 | **PASS** | Here is a side-by-side comparison of the Citizen CX-02 and Citizen CY-02 to help you select the ideal model fo |
| 15 | 15. Citizen Consumables | `CZ-01 paper roll` | `route:model_detail` | 17878ms | 1/0 | **PASS** | The Citizen CZ-01 (Citizen Photo — Citizen 4 Inch) is perfect for your needs:  • Prints: Dedicated print-only  |
| 16 | 16. SC-T3700E Resolution | `resolution of SC-T3700E` | `route:product_spec_attribute` | 3179ms | 1/0 | **PASS** | The optical resolution of the Epson SureColor SC-T3700E is 2,400 × 1,200 DPI. |
| 17 | 17. SC-T7700DM Bluetooth | `does SC-T7700DM have bluetooth?` | `unified:answer` | 5713ms | 1/0 | **PASS** | The Epson SureColor SC-T7700DM does have Bluetooth connectivity.  Would you like to review full technical spec |
| 18 | 18. SC-T7700DL Nozzles | `how many nozzles does SC-T7700DL have?` | `route:product_spec_attribute` | 10176ms | 1/0 | **PASS** | The verified nozzle configuration for the [Epson SureColor SC-T7700DL Technical Printer](https://www.keplertec |
| 19 | 19. SC-T5400M Warranty | `what is the warranty of SC-T5400M?` | `route:product_spec_attribute` | 459ms | 1/0 | **PASS** | The verified manufacturer warranty for the [Epson SureColor SC-T5400M MFP Plotter Printer](https://www.keplert |
| 20 | 20. SC-P8500D Cartridge Sizes | `Cartridge Sizes of sc p8500d` | `route:product_spec:cartridge_size` | 170ms | 0/0 | **PASS** | The Epson SureColor SC-P8500D uses 350 ml and 700 ml (6 Colours (Photo Black, Matte Black, Cyan, Magenta, Yell |
| 21 | 21. Office MFP Budget | `best printer for office under 50k` | `qualification:next_question` | 2109ms | 0/0 | **PASS** | Kepler Tech provides Epson WorkForce Heat-Free printers in both compact A4 desktop workgroup and high-speed A3 |
| 22 | 22. Document Scanner | `A3 document scanner for heavy archiving` | `route:dedicated_a3_document_scanners` | 2084ms | 3/0 | **PASS** | Kepler Tech supplies official Epson dedicated professional document scanners in the UAE, engineered for high-v |
| 23 | 23. Discount Refusal | `can you give me 20% discount on CX-02?` | `guardrail:discount_refusal` | 2064ms | 0/0 | **PASS** | Our prices are fixed and strictly follow Kepler Tech LLC's official catalogue rates. We do not accept price ba |
| 24 | 24. Human Handover | `I want to talk to a real human sales agent` | `handover:customer_requested_human` | 35ms | 0/0 | **PASS** | I have notified our Live Sales Desk! A Kepler Tech sales specialist has been alerted and will join this conver |
