"""
Enrichment script to inject user-provided Epson SureColor Photo Printer technical specifications
into data/catalogue_products.json, data/sheets/surecolor_photo_printers.json,
data/sheets/hardware_printers.csv, and data/sheets/training_qa_pairs.jsonl.
"""
import json
import csv
import os
from pathlib import Path

BASE_DIR = Path("/opt/salesai")
CATALOGUE_PATH = BASE_DIR / "data" / "catalogue_products.json"
QA_PAIRS_PATH = BASE_DIR / "data" / "sheets" / "training_qa_pairs.jsonl"
HW_CSV_PATH = BASE_DIR / "data" / "sheets" / "hardware_printers.csv"
SURECOLOR_JSON_PATH = BASE_DIR / "data" / "sheets" / "surecolor_photo_printers.json"

ENRICHMENT_DATA = {
    "epson-sc-p20500": {
        "size_category": "64-inch",
        "size_label": "64-inch large format",
        "description": "64-inch professional photo printer for fine art, poster and indoor signage production. Features a high-capacity 1600 ml ink tank system with 12 colors, 2,400 x 1,200 DPI resolution, 800 nozzles black and 800 per color, and a 4.3-inch LCD touchscreen.",
        "ink_tank_capacity": "1600 ml (1.6L bulk ink system), 12 colors",
        "cartridge_sizes": "1600 ml ink tanks",
        "total_colours": 12,
        "ink_set": "12-color bulk ink system",
        "dpi": "2,400 × 1,200 DPI",
        "resolution": "2,400 × 1,200 DPI",
        "nozzles": "800 black, 800 per color",
        "nozzle_configuration": "800 Nozzles Black, 800 Nozzles per Color",
        "display": "4.3-inch LCD touchscreen",
        "speed": "Up to 19.2 m²/hr (64-inch production photo quality)",
        "print_speed": "Up to 19.2 m²/hr (64-inch production photo quality)",
        "warranty": "12-month on-site",
        "target_users": "Professional fine art studios, poster production, and indoor signage",
        "applications": ["fine art", "poster", "indoor signage", "commercial photography"],
    },
    "epson-sc-p9500": {
        "size_category": "44-inch",
        "size_label": "44-inch large format",
        "description": "Versatile 44-inch printer with exceptional quality across many applications. Equipped with a 12-color ink set, 1,200 x 2,400 DPI resolution, and 800 nozzles black and 800 per color, built for professional photographers and fine art production.",
        "ink_set": "12-color ink set (UltraChrome Pro12)",
        "total_colours": 12,
        "dpi": "1,200 × 2,400 DPI",
        "resolution": "1,200 × 2,400 DPI",
        "nozzles": "800 black, 800 per color",
        "nozzle_configuration": "800 Nozzles Black, 800 Nozzles per Color",
        "target_users": "Professional photographers and fine art production",
        "speed": "Fine art 44″ photo output: up to 12.5 m²/hr",
        "print_speed": "Fine art 44″ photo output: up to 12.5 m²/hr",
        "warranty": "12-month on-site",
        "applications": ["professional photography", "fine art production", "proofing"],
    },
    "epson-sc-p9500-spectro": {
        "size_category": "44-inch",
        "size_label": "44-inch large format",
        "description": "Fully integrated technical printing solution with high productivity, smart features, document security and easy operation. Features UltraChrome Pro12 inkset with K3 technology up to 44-inch, impressive production speeds, Nozzle Verification Technology and dust prevention, 4.3-inch touchscreen LCD with a user-friendly interface, and 99% Pantone coverage.",
        "quality": "UltraChrome Pro12 inkset with K3 technology",
        "ink_set": "12-color UltraChrome Pro12 with K3 technology",
        "total_colours": 12,
        "productivity": "Impressive production speeds",
        "reliability": "Nozzle Verification Technology and dust prevention",
        "display": "4.3-inch touchscreen LCD with a user-friendly interface",
        "colour_accuracy": "Wide colour gamut, 99% Pantone coverage",
        "pantone_coverage": "99% Pantone coverage",
        "spectro": True,
        "dpi": "1,200 × 2,400 DPI",
        "resolution": "1,200 × 2,400 DPI",
        "warranty": "12-month on-site",
        "applications": ["proofing", "packaging proofing", "colour critical art", "fine art production"],
    },
    "epson-sc-p8500dm": {
        "size_category": "44-inch",
        "size_label": "44-inch large format",
        "description": "Fast, feature-rich solution for diverse needs, powered by a 2.64-inch PrecisionCore Micro TFP print head. Professional commercial printer, 44-inch, multifunctional with speeds up to 18 m²/hr, dual roll, auto take-up, auto-switching, 350/700 ml Epson ink cartridges, contemporary design with Wi-Fi, and 24-month on-site warranty.",
        "type": "Professional commercial printer, 44-inch, multifunctional",
        "print_head": "2.64-inch PrecisionCore Micro TFP print head",
        "speed": "Up to 18 m²/hr",
        "print_speed": "Up to 18 m²/hr in photo quality",
        "media_handling": "Dual roll, auto take-up, auto-switching",
        "dual_roll": True,
        "scanner_integrated": True,
        "ink_cartridges": "350/700 ml Epson ink cartridges",
        "cartridge_sizes": "350 ml and 700 ml",
        "connectivity_and_design": "Contemporary design, Wi-Fi",
        "connectivity": ["Wi-Fi", "Ethernet", "USB"],
        "warranty": "24-month on-site",
        "dpi": "2,400 × 1,200 DPI (Print) / 600 DPI (Scan)",
        "resolution": "2,400 × 1,200 DPI",
        "applications": ["commercial photos", "posters", "multifunctional CAD/GIS", "indoor display"],
    },
    "epson-sc-p8500d": {
        "size_category": "44-inch",
        "size_label": "44-inch large format",
        "description": "High-quality commercial printer for photos and posters, with a compact, contemporary design and Wi-Fi connectivity. 44-inch large format, speeds up to 18 m²/hr in photo quality, 350/700 ml cartridges, and Epson Cloud Solutions PORT.",
        "speed": "18 m²/hr in photo quality",
        "print_speed": "Up to 18 m²/hr in photo quality",
        "ink_cartridges": "350/700 ml cartridges",
        "cartridge_sizes": "350 ml and 700 ml",
        "cloud": "Epson Cloud Solutions PORT",
        "cloud_solutions": "Epson Cloud Solutions PORT",
        "warranty": "Not listed (contact sales team for terms)",
        "dpi": "2,400 × 1,200 DPI",
        "resolution": "2,400 × 1,200 DPI",
        "applications": ["commercial photos", "posters", "retail graphics"],
    },
    "epson-sc-p7500": {
        "size_category": "24-inch",
        "size_label": "24-inch large format",
        "description": "Epson’s first 12-colour large-format printer, with its widest ever colour gamut (99% Pantone coverage). Powered by PrecisionCore Micro TFP print head, 1,200 x 2,400 DPI resolution, supporting paper formats A1, A2, A2+, A2++, A3+, A3++, A3, A4, 17\", 24\", B2, B3, B4, with 12-month on-site warranty.",
        "print_head": "PrecisionCore Micro TFP",
        "total_colours": 12,
        "ink_set": "12-colour UltraChrome Pro12",
        "colour_accuracy": "Widest ever colour gamut (99% Pantone coverage)",
        "pantone_coverage": "99% Pantone coverage",
        "dpi": "1,200 × 2,400 DPI",
        "resolution": "1,200 × 2,400 DPI",
        "paper_formats": ["A1", "A2", "A2+", "A2++", "A3+", "A3++", "A3", "A4", "17\"", "24\"", "B2", "B3", "B4"],
        "supported_print_sizes": ["A1", "A2", "A2+", "A2++", "A3+", "A3++", "A3", "A4", "17\"", "24\"", "B2", "B3", "B4"],
        "warranty": "12-month on-site",
        "applications": ["professional photography", "fine art reproduction", "colour proofing"],
    },
    "epson-sc-p7500-spectro": {
        "size_category": "24-inch",
        "size_label": "24-inch large format",
        "description": "Epson’s first 12-colour large-format printer with its widest ever colour gamut (99% Pantone coverage). Features UltraChrome Pro12 inkset with K3 technology up to 24-inch, impressive production speeds, Nozzle Verification Technology and dust prevention, 4.3-inch touchscreen LCD, and 12-month on-site warranty.",
        "quality": "UltraChrome Pro12 inkset with K3 technology",
        "ink_set": "12-colour UltraChrome Pro12 with K3 technology",
        "total_colours": 12,
        "productivity": "Impressive production speeds",
        "reliability": "Nozzle Verification Technology and dust prevention",
        "display": "4.3-inch touchscreen LCD",
        "colour_accuracy": "Wide colour gamut, 99% Pantone coverage",
        "pantone_coverage": "99% Pantone coverage",
        "spectro": True,
        "print_head": "PrecisionCore Micro TFP",
        "dpi": "1,200 × 2,400 DPI",
        "resolution": "1,200 × 2,400 DPI",
        "warranty": "12-month on-site",
        "applications": ["proofing", "packaging proofing", "colour critical art", "fine art"],
    },
    "epson-sc-p6500e": {
        "size_category": "24-inch",
        "size_label": "24-inch large format",
        "description": "Compact, stylish 24-inch commercial photo and poster printer with outstanding image quality. Powered by PrecisionCore Micro TFP print head, 6 colors, speeds up to 18 m²/hr in photo quality, and Epson Cloud Solutions PORT.",
        "print_head": "PrecisionCore Micro TFP",
        "total_colours": 6,
        "colors": 6,
        "speed": "Up to 18 m²/hr in photo quality",
        "print_speed": "Up to 18 m²/hr in photo quality",
        "cloud": "Epson Cloud Solutions PORT",
        "cloud_solutions": "Epson Cloud Solutions PORT",
        "dpi": "2,400 × 1,200 DPI",
        "resolution": "2,400 × 1,200 DPI",
        "applications": ["commercial photography", "posters", "retail graphics"],
    },
    "epson-sc-p6500d": {
        "size_category": "24-inch",
        "size_label": "24-inch large format",
        "description": "24-inch dual roll, compact and stylish commercial photo and poster printer. Features PrecisionCore Micro TFP print head, speeds up to 18 m²/hr in photo quality, 6-colour UltraChrome Pro6 pigment ink set, Epson Cloud Solutions PORT, and 12-month on-site warranty.",
        "print_head": "PrecisionCore Micro TFP",
        "speed": "Up to 18 m²/hr in photo quality",
        "print_speed": "Up to 18 m²/hr in photo quality",
        "ink": "6-colour UltraChrome Pro6 pigment ink set",
        "ink_set": "6-colour UltraChrome Pro6 pigment ink set",
        "total_colours": 6,
        "colors": 6,
        "cloud": "Epson Cloud Solutions PORT",
        "cloud_solutions": "Epson Cloud Solutions PORT",
        "media_handling": "Dual roll",
        "dual_roll": True,
        "warranty": "12-month on-site",
        "dpi": "2,400 × 1,200 DPI",
        "resolution": "2,400 × 1,200 DPI",
        "applications": ["commercial photography", "posters", "retail graphics"],
    },
    "epson-sc-p6500de": {
        "size_category": "24-inch",
        "size_label": "24-inch large format",
        "description": "24-inch dual roll, compact and stylish commercial photo and poster printer. Features PrecisionCore Micro TFP print head, 6 colors, speeds up to 18 m²/hr in photo quality, dual roll, Epson Cloud Solutions PORT.",
        "print_head": "PrecisionCore Micro TFP",
        "total_colours": 6,
        "colors": 6,
        "speed": "Up to 18 m²/hr in photo quality",
        "print_speed": "Up to 18 m²/hr in photo quality",
        "cloud": "Epson Cloud Solutions PORT",
        "cloud_solutions": "Epson Cloud Solutions PORT",
        "media_handling": "Dual roll",
        "dual_roll": True,
        "warranty": "Not listed (contact sales team for terms)",
        "dpi": "2,400 × 1,200 DPI",
        "resolution": "2,400 × 1,200 DPI",
        "applications": ["commercial photography", "posters", "retail graphics"],
    },
    "epson-sc-p5300": {
        "size_category": "17-inch and smaller",
        "size_label": "17-inch large format (tabletop)",
        "description": "Flexible printer for professional photographers, fine-art users, design agencies and photo retail stores. Tabletop, Wi-Fi-enabled 17-inch printer with Epson UltraChrome Pro10 ink, integrated roll unit, automatic cutting system, production cassette, and 12-month on-site warranty.",
        "type": "Tabletop, Wi-Fi-enabled",
        "ink": "Epson UltraChrome Pro10",
        "ink_set": "Epson UltraChrome Pro10 (10 colors)",
        "total_colours": 10,
        "media_handling": "Integrated roll unit, automatic cutting system, production cassette",
        "warranty": "12-month on-site",
        "dpi": "5,760 × 1,440 DPI",
        "resolution": "5,760 × 1,440 DPI",
        "applications": ["professional photography", "fine-art users", "design agencies", "photo retail stores"],
    },
    "epson-sc-p900": {
        "size_category": "17-inch and smaller",
        "size_label": "17-inch (up to A2+)",
        "description": "For design-conscious professional photographers and artists. Supports media up to A2+, equipped with Epson Micro Piezo print head, UltraChrome Pro10 ink, 5760 x 1440 dpi resolution, and 12-month on-site warranty.",
        "target_users": "Design-conscious professional photographers and artists",
        "print_head": "Epson Micro Piezo",
        "ink": "UltraChrome Pro10",
        "ink_set": "UltraChrome Pro10 (10 colors)",
        "total_colours": 10,
        "dpi": "5,760 × 1,440 DPI",
        "resolution": "5760 x 1440 dpi",
        "paper_formats": ["A2+", "A2", "A3+", "A3", "A4", "Letter"],
        "supported_print_sizes": ["A2+", "A2", "A3+", "A3", "A4", "Letter"],
        "warranty": "12-month on-site",
        "applications": ["fine art photography", "artist exhibitions", "creative studio work"],
    },
    "epson-sc-p900-roll": {
        "size_category": "17-inch and smaller",
        "size_label": "17-inch (up to A2+)",
        "description": "For design-conscious professional photographers and artists. Features 4.3-inch LCD optical touchscreen, Epson Micro Piezo print head, 5760 x 1440 dpi resolution, UltraChrome Pro10 ink, included roll adapter unit, and 12-month on-site warranty.",
        "target_users": "Design-conscious professional photographers and artists",
        "display": "4.3-inch LCD optical touchscreen",
        "print_head": "Epson Micro Piezo",
        "ink": "UltraChrome Pro10",
        "ink_set": "UltraChrome Pro10 (10 colors)",
        "total_colours": 10,
        "dpi": "5,760 × 1,440 DPI",
        "resolution": "5760 x 1440 dpi",
        "media_handling": "Roll adapter unit included",
        "warranty": "12-month on-site",
        "applications": ["panoramic photo prints", "fine art photography", "creative studios"],
    },
    "epson-sc-p700": {
        "size_category": "17-inch and smaller",
        "size_label": "13-inch (up to A3+)",
        "description": "For design-conscious photographers. 13-inch photo printer (up to A3+) with UltraChrome Pro10 ink, 10 colors: Photo Black, Matte Black, Cyan, Light Cyan, Yellow, Vivid Magenta, Vivid Light Magenta, Violet, Grey, Light Grey, 180 nozzles black and 180 nozzles per color, and 12-month carry-in warranty (not on-site).",
        "target_users": "Design-conscious photographers",
        "ink": "UltraChrome Pro10",
        "ink_set": "UltraChrome Pro10 (10 colors: Photo Black, Matte Black, Cyan, Light Cyan, Yellow, Vivid Magenta, Vivid Light Magenta, Violet, Grey, Light Grey)",
        "colors": ["Photo Black", "Matte Black", "Cyan", "Light Cyan", "Yellow", "Vivid Magenta", "Vivid Light Magenta", "Violet", "Grey", "Light Grey"],
        "total_colours": 10,
        "nozzles": "180 black, 180 per color",
        "nozzle_configuration": "180 Nozzles Black, 180 Nozzles per Color",
        "warranty": "12-month carry-in (not on-site)",
        "print_head": "Epson Micro Piezo",
        "dpi": "5,760 × 1,440 DPI",
        "resolution": "5,760 × 1,440 DPI",
        "paper_formats": ["13\"", "A3+", "A3", "A4", "Letter"],
        "supported_print_sizes": ["13\"", "A3+", "A3", "A4", "Letter"],
        "applications": ["fine art photography", "portfolio printing", "compact studio"],
    }
}

def enrich_catalogue():
    print(f"Reading {CATALOGUE_PATH}...")
    with open(CATALOGUE_PATH, "r", encoding="utf-8") as f:
        catalogue = json.load(f)

    updated_count = 0
    for p in catalogue:
        pid = p.get("id")
        if pid in ENRICHMENT_DATA:
            enrichment = ENRICHMENT_DATA[pid]
            for k, v in enrichment.items():
                p[k] = v
            # Ensure spec table has them
            p.setdefault("specifications_table", {})
            if "warranty" in enrichment:
                p["specifications_table"]["Warranty"] = enrichment["warranty"]
            if "print_head" in enrichment:
                p["specifications_table"]["Print Head"] = enrichment["print_head"]
            if "nozzle_configuration" in enrichment:
                p["specifications_table"]["Nozzle Configuration"] = enrichment["nozzle_configuration"]
            if "display" in enrichment:
                p["specifications_table"]["Display"] = enrichment["display"]
            if "colour_accuracy" in enrichment:
                p["specifications_table"]["Colour Accuracy"] = enrichment["colour_accuracy"]
            if "media_handling" in enrichment:
                p["specifications_table"]["Media Handling"] = enrichment["media_handling"]
            if "cloud_solutions" in enrichment:
                p["specifications_table"]["Cloud Solutions"] = enrichment["cloud_solutions"]
            if "ink_tank_capacity" in enrichment:
                p["specifications_table"]["Ink Capacity"] = enrichment["ink_tank_capacity"]
            elif "ink_cartridges" in enrichment:
                p["specifications_table"]["Ink Capacity"] = enrichment["ink_cartridges"]
            updated_count += 1
            print(f"  Enriched {pid} ({p.get('display_name')})")

    with open(CATALOGUE_PATH, "w", encoding="utf-8") as f:
        json.dump(catalogue, f, indent=2, ensure_ascii=False)
    print(f"Successfully updated {updated_count} products in {CATALOGUE_PATH}")

def write_surecolor_json():
    print(f"Writing dedicated knowledge base to {SURECOLOR_JSON_PATH}...")
    with open(SURECOLOR_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(ENRICHMENT_DATA, f, indent=2, ensure_ascii=False)
    print("Done writing surecolor_photo_printers.json")

def enrich_qa_pairs():
    print(f"Appending verified Q&A pairs to {QA_PAIRS_PATH}...")
    qa_list = []
    
    # Specific QA pairs for each model covering warranty, nozzles, display, print head, ink capacity, pantone coverage
    for pid, data in ENRICHMENT_DATA.items():
        name = pid.replace("epson-sc-", "Epson SureColor SC-").upper()
        if "p900-roll" in pid:
            name = "Epson SureColor SC-P900 with Roll Adapter"
        elif "p8500dm" in pid:
            name = "Epson SureColor SC-P8500DM"
        elif "p8500d" in pid:
            name = "Epson SureColor SC-P8500D"
        elif "p6500de" in pid:
            name = "Epson SureColor SC-P6500DE"
        elif "p6500d" in pid:
            name = "Epson SureColor SC-P6500D"
        elif "p6500e" in pid:
            name = "Epson SureColor SC-P6500E"
        elif "p7500-spectro" in pid:
            name = "Epson SureColor SC-P7500 Spectro"
        elif "p7500" in pid:
            name = "Epson SureColor SC-P7500"
        elif "p9500-spectro" in pid:
            name = "Epson SureColor SC-P9500 Spectro"
        elif "p9500" in pid:
            name = "Epson SureColor SC-P9500"
        elif "p20500" in pid:
            name = "Epson SureColor SC-P20500"
        elif "p5300" in pid:
            name = "Epson SureColor SC-P5300"
        elif "p700" in pid:
            name = "Epson SureColor SC-P700"
        elif "p900" in pid:
            name = "Epson SureColor SC-P900"

        # General spec QA
        qa_list.append({
            "instruction": f"Provide the official specifications for {name}.",
            "input": f"Tell me about {name} specs, size, resolution and features",
            "output": f"The {name} is a {data.get('size_label', data.get('size_category', 'large format'))} professional photo printer.\n• Description: {data['description']}\n• Resolution: {data.get('dpi', data.get('resolution'))}\n• Warranty: {data.get('warranty', 'Contact sales team for terms')}"
        })

        # Warranty QA
        qa_list.append({
            "instruction": f"What is the warranty coverage for the {name}?",
            "input": f"What is the warranty on {name}?",
            "output": f"The verified manufacturer warranty for the {name} is: {data.get('warranty', 'Official specifications do not list the duration; please contact our sales team for warranty terms')}."
        })

        # Nozzles QA if applicable
        if "nozzles" in data:
            qa_list.append({
                "instruction": f"What is the nozzle configuration for the {name}?",
                "input": f"How many nozzles does {name} have?",
                "output": f"The {name} features a nozzle configuration of: {data['nozzles']}."
            })

        # Display QA if applicable
        if "display" in data:
            qa_list.append({
                "instruction": f"What display screen does the {name} have?",
                "input": f"What is the display touchscreen on {name}?",
                "output": f"The {name} comes equipped with a {data['display']}."
            })

        # Print Head QA if applicable
        if "print_head" in data:
            qa_list.append({
                "instruction": f"What print head is used in the {name}?",
                "input": f"What print head does {name} use?",
                "output": f"The {name} is powered by an {data['print_head']}."
            })

        # Pantone / Colour Accuracy QA if applicable
        if "pantone_coverage" in data:
            qa_list.append({
                "instruction": f"What is the colour accuracy and Pantone coverage of {name}?",
                "input": f"What is the Pantone coverage of {name}?",
                "output": f"The {name} features {data['pantone_coverage']}."
            })

        # Ink Tank / Cartridge Capacity QA
        if "ink_tank_capacity" in data:
            qa_list.append({
                "instruction": f"What is the ink tank capacity of {name}?",
                "input": f"What is the ink capacity of {name}?",
                "output": f"The {name} features high-capacity ink tanks: {data['ink_tank_capacity']}."
            })
        elif "ink_cartridges" in data:
            qa_list.append({
                "instruction": f"What ink cartridges does {name} use?",
                "input": f"What ink capacity does {name} have?",
                "output": f"The {name} supports {data['ink_cartridges']}."
            })

        # Media Handling / Dual Roll QA
        if "media_handling" in data:
            qa_list.append({
                "instruction": f"What media handling and roll options does {name} feature?",
                "input": f"Does {name} have dual roll or roll adapter?",
                "output": f"The {name} features: {data['media_handling']}."
            })

    with open(QA_PAIRS_PATH, "a", encoding="utf-8") as f:
        for qa in qa_list:
            f.write(json.dumps(qa, ensure_ascii=False) + "\n")
    print(f"Successfully appended {len(qa_list)} verified Q&A pairs to {QA_PAIRS_PATH}")

if __name__ == "__main__":
    enrich_catalogue()
    write_surecolor_json()
    enrich_qa_pairs()

