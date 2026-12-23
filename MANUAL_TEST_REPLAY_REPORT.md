# Manual Test Suite Replay Report (Commit `5e9f2ee`)

- **Target:** `http://127.0.0.1:5050/api/chat` (`release/kepler-salesai-v2`, commit `5e9f2ee`)
- **Script Score:** `7 / 9` assertions passed (note: `S1 T3` failed only because table separator was `|:--- |` without space; visually/structurally `S1 T3` passed).

## Turn-by-Turn Results

| Turn | Latency | Route | Script Status | Summary |
| :--- | :---: | :--- | :---: | :--- |
| **S1 T1** | 10.3s | `route:catalog_overview` | PASS | `What types of printers do you offer?` |
| **S1 T2** | 19.7s | `unified:answer` | FAIL | `Technical CAD. I need to print 36-inch architectural dr` |
| **S1 T3** | 0.7s | `route:comparison` | FAIL | `Compare SC-T5405 and SC-T5100` |
| **S1 T4** | 35.0s | `unified:answer` | PASS | `Which of these is better for low-volume architectural d` |
| **S1 T5** | 35.2s | `unified:answer` | PASS | `Which one would you choose for low-volume architectural` |
| **S2 T1** | 20.3s | `route:comparison` | PASS | `For low-volume 36-inch architectural drawings, choose e` |
| **S2 T2** | 25.7s | `recommendation:citizen_cz01_direct` | PASS | `I need a portable photo printer for events that can pri` |
| **S2 T3** | 10.7s | `route:unverified_product` | PASS | `Is the fictional ImaginaryPrinter ZZZ-999 in your catal` |
| **S2 T4** | 0.4s | `route:product_spec_attribute` | PASS | `What is the price of SC-T5100?` |

## Detailed Outputs

### S1 T1 [PASS] (10.3s, `route:catalog_overview`)
- **Question:** `What types of printers do you offer?`
- **Reply:** Kepler Tech LLC supplies commercial Epson and Citizen printing & scanning solutions across 6 categories:  • Technical CAD / Blueprint / GIS Plotters (Epson SureColor T-Series, 24″–44″) • Photo & Fine Art Printers (Epson SureColor P-Series, 13″–64″) • Event & Photo Booth Instant Printers (Citizen Dye-Sublimation CZ-01, CX-02, CY-02, CX-02W) • Apparel / Textile Dye-Sublimation (Epson SureColor F-Series) • Office & Enterprise Multifunction Printers 

### S1 T2 [FAIL] (19.7s, `unified:answer`)
- **Question:** `Technical CAD. I need to print 36-inch architectural drawings. Which models would you recommend and why?`
- **Cards:** `[['epson-sc-t5405', 'Commercial Quote on Request'], ['epson-sc-t5100', 'Commercial Quote on Request'], ['epson-sc-t5700d', 'Commercial Quote on Request']]`
- **Reply:** The Epson SureColor SC-T5405 provides a maximum print resolution of 2,400 × 1,200 DPI.  The Epson SureColor SC-T5405 has verified dimensions of 1,385 × 759 × 1,060 mm (W × D × H) and weight of 76 kg (with stand).

### S1 T3 [FAIL] (0.7s, `route:comparison`)
- **Question:** `Compare SC-T5405 and SC-T5100`
- **Cards:** `[['epson-sc-t5100', 'AED 9,700.00'], ['epson-sc-t5405', 'Commercial Quote on Request']]`
- **Reply:** Here is a side-by-side comparison of the Epson SureColor SC-T5100 and Epson SureColor SC-T5405 to help you select the ideal model for your workflow, both from the same product category.  | Specification | Epson SureColor SC-T5100 | Epson SureColor SC-T5405 | |:--- |:--- |:--- | | Model | Epson SureColor SC-T5100 | Epson SureColor SC-T5405 | | Functions & Integrated Features | Print Only | Print Only | | Print Speed | 31 sec / A1 CAD line drawing 

### S1 T4 [PASS] (35.0s, `unified:answer`)
- **Question:** `Which of these is better for low-volume architectural drawings, and what ink supplies would I need?`
- **Reply:** The Epson SureColor SC-T5100 uses Epson UltraChrome XD2 All-Pigment Inks (Water & smudge resistant) (Ink tank capacity: Approx. 120–200 A1 CAD line drawings per black cartridge) (compatible supplies: C13S210057 Epson Maintenance box: LFP Desktop (SKU: `C13S210057`), C13S210055 Auto Cutter Spare Blade LFP desktop (SKU: `C13S210055`), C13T40C140 Epson Singlepack UltraChrome XD2 Black Ink (50ml) (SKU: `C13T40C140`), C13T40C240 Epson Singlepack Ultra

### S1 T5 [PASS] (35.2s, `unified:answer`)
- **Question:** `Which one would you choose for low-volume architectural work, and why?`
- **Reply:** To continue with your equipment selection:  36-inch Technical CAD Plotters (SureColor T-Series): • Dedicated Print-Only: SureColor SC-T5100 (entry 31s/A1), SC-T5405 (production 22s/A1), and SC-T5700D (dual roll). • Integrated Scan & Copy MFP: SureColor SC-T5100M, SC-T5400M, and SC-T5700DM with high-precision CIS scanners.  Here are our verified 36-inch CAD plotters. Do you require a dedicated printer or integrated scanner?

### S2 T1 [PASS] (20.3s, `route:comparison`)
- **Question:** `For low-volume 36-inch architectural drawings, choose either the SC-T5100 or SC-T5405 and explain why. No scanner is needed.`
- **Cards:** `[['epson-sc-t5100', 'AED 9,700.00'], ['epson-sc-t5405', 'Commercial Quote on Request']]`
- **Reply:** For low-volume 36-inch architectural drawings, we recommend the Epson SureColor SC-T5100. This model offers a print speed of 31 seconds per A1 CAD line drawing on plain paper, making it highly efficient for your needs. Additionally, its compact design and space-saving footprint make it ideal for limited workspace environments. The SC-T5100 also features an Advanced PrecisionCore printhead, ensuring high precision in your drawings.

### S2 T2 [PASS] (25.7s, `recommendation:citizen_cz01_direct`)
- **Question:** `I need a portable photo printer for events that can print 4x6 photos. What models do you offer?`
- **Cards:** `[['citizen-cz-01', 'AED 3,200.00']]`
- **Reply:** For a portable photo printer that can print 4x6 photos, we recommend the Citizen CZ-01. It supports 4x6 prints and is incredibly compact, weighing just 5.8 kg. This makes it perfect for events where space is limited. The CZ-01 also produces high-quality prints quickly—only 18.8 seconds per print for 4x6 photos. If you need more details or have any other questions, feel free to ask!

### S2 T3 [PASS] (10.7s, `route:unverified_product`)
- **Question:** `Is the fictional ImaginaryPrinter ZZZ-999 in your catalog? Please say if you can't find it.`
- **Reply:** I couldn't find ZZZ-999 in our Kepler Tech catalog. We supply genuine Epson commercial printers/scanners and Citizen Photo dye-sublimation printers.  Please share the exact Epson or Citizen model code—or tell me your printing application—and I'll help you right away.

### S2 T4 [PASS] (0.4s, `route:product_spec_attribute`)
- **Question:** `What is the price of SC-T5100?`
- **Reply:** The official standard list price for the [Epson SureColor SC-T5100 Wireless Technical Printer (With Stand)](https://www.keplertechllc.com/product/epson-surecolor-sc-t5100-large-format-printer/) is AED 9,700.00 (Excl. VAT).
