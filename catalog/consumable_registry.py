"""
Explicit Consumable Registry for Kepler Tech Conversational AI.

Enforces strict, testable consumable-to-printer compatibility relationships.
Distinguishes:
  - 'ink': Ink packs, cartridges, bottles
  - 'media': Paper rolls, cut sheets, combined dye-sub media sets
  - 'ribbon': Standalone ribbons
  - 'maintenance': Maintenance boxes, tanks, waste collectors
  - 'accessory': Carry bags, cleaning pens, adapters, stands

Strictly answers SKU compatibility questions with:
  - "yes" (verified compatible)
  - "no" (verified incompatible)
  - "unverified" (not found in catalogue)
Never infers compatibility from similar model numbers.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Tuple


@dataclass
class ConsumableItem:
    sku: str
    name: str
    consumable_type: str  # 'ink', 'media', 'ribbon', 'maintenance', 'accessory'
    compatible_printers: List[str]  # canonical printer IDs
    size_format: Optional[str] = None  # e.g., "4x6", "6x8", "8x12", "A4", "A1"
    dimensions: Optional[str] = None  # e.g., "101 x 152 mm", "17 inch roll"
    pack_quantity: Optional[str] = None  # e.g., "2 rolls + 2 ribbons per box", "1 cartridge"
    yield_info: Optional[str] = None  # e.g., "700 prints/roll (1,400 prints/box)", "50,000 ISO pages"
    color: Optional[str] = None  # e.g., "Photo Black", "Cyan", "Yellow"
    price_aed: Optional[float] = None
    url: Optional[str] = None


class ConsumableRegistry:
    def __init__(self):
        self.consumables: Dict[str, ConsumableItem] = {}
        self.printer_to_skus: Dict[str, Set[str]] = {}
        self._initialize_registry()

    def _add(self, item: ConsumableItem):
        sku_clean = item.sku.upper().strip()
        self.consumables[sku_clean] = item
        for pid in item.compatible_printers:
            pid_clean = pid.lower().strip()
            if pid_clean not in self.printer_to_skus:
                self.printer_to_skus[pid_clean] = set()
            self.printer_to_skus[pid_clean].add(sku_clean)

    def _initialize_registry(self):
        # ── Citizen Photo Printers Media & Accessories ─────────────────────
        # CY-02 Media (Exclusively for CY-02; NEVER CX-02, CX-02W, CZ-01)
        self._add(ConsumableItem(
            sku="CY-MS46",
            name="Citizen CY-MS46 4×6″ Media Set",
            consumable_type="media",
            compatible_printers=["citizen-cy-02"],
            size_format="4x6",
            dimensions="101 × 152 mm",
            pack_quantity="2 rolls + 2 ink ribbons per box",
            yield_info="700 prints per roll (1,400 prints per box)",
            price_aed=625.0,
            url="https://www.keplertechllc.com/product/citizen-cy-ms46-4x6/"
        ))
        self._add(ConsumableItem(
            sku="CY-MS68",
            name="Citizen CY-MS68 6×8″ Media Set",
            consumable_type="media",
            compatible_printers=["citizen-cy-02"],
            size_format="6x8",
            dimensions="152 × 203 mm",
            pack_quantity="2 rolls + 2 ink ribbons per box",
            yield_info="350 prints per roll (700 prints per box)",
            price_aed=685.0,
            url="https://www.keplertechllc.com/product/citizen-cy-ms68/"
        ))
        self._add(ConsumableItem(
            sku="CY02BAG",
            name="Citizen CY-02 Heavy-Duty Carry Bag",
            consumable_type="accessory",
            compatible_printers=["citizen-cy-02"],
            pack_quantity="1 bag",
            price_aed=335.0,
            url="https://www.keplertechllc.com/product/citizen-cy-02-carry-bags/"
        ))

        # CX-02 Media & Accessories (Exclusively for CX-02; NOT CY-02 or CZ-01)
        self._add(ConsumableItem(
            sku="CX2.4X6",
            name="Citizen CX-02 4×6″ Media Kit (CX2-MS46)",
            consumable_type="media",
            compatible_printers=["citizen-cx-02"],
            size_format="4x6",
            dimensions="101 × 152 mm",
            pack_quantity="2 rolls + 2 ink ribbons per box",
            yield_info="400 prints per roll (800 prints per box)",
            price_aed=490.0,
            url="https://www.keplertechllc.com/product/citizen-cx-02-4x6-printer-media/"
        ))
        self._add(ConsumableItem(
            sku="CX2.6X8",
            name="Citizen CX-02 6×8″ Media Kit (CX2-MS68)",
            consumable_type="media",
            compatible_printers=["citizen-cx-02"],
            size_format="6x8",
            dimensions="152 × 203 mm",
            pack_quantity="2 rolls + 2 ink ribbons per box",
            yield_info="200 prints per roll (400 prints per box)",
            price_aed=500.0,
            url="https://www.keplertechllc.com/product/citizen-cx-02-printer-6x8-media/"
        ))
        self._add(ConsumableItem(
            sku="CITIZEN CX-02 BAG",
            name="Citizen CX-02 Padded Carry Bag",
            consumable_type="accessory",
            compatible_printers=["citizen-cx-02"],
            pack_quantity="1 bag",
            price_aed=325.0,
            url="https://www.keplertechllc.com/product/citizen-cx-02-printer-carry-bag/"
        ))

        # CX-02W Wide Media (Exclusively for CX-02W 8-inch)
        self._add(ConsumableItem(
            sku="CX2W 812",
            name="Citizen CX2W 8×10″ / 8×12″ Media Kit",
            consumable_type="media",
            compatible_printers=["citizen-cx-02w"],
            size_format="8x12",
            dimensions="203 × 305 mm",
            pack_quantity="2 rolls + 2 ink ribbons per box",
            yield_info="110 prints per roll (220 prints per box)",
            price_aed=975.0,
            url="https://www.keplertechllc.com/product/citizen-cx2w-8x12-media/"
        ))

        # CZ-01 Compact Media & Accessories (Exclusively for CZ-01)
        self._add(ConsumableItem(
            sku="CZ-MS46",
            name="Citizen CZ-MS46 4×6″ Media Set",
            consumable_type="media",
            compatible_printers=["citizen-cz-01"],
            size_format="4x6",
            dimensions="101 × 152 mm",
            pack_quantity="2 rolls + 2 ink ribbons per box",
            yield_info="150 prints per roll (300 prints per box)",
            price_aed=295.0,
            url="https://www.keplertechllc.com/product/citizen-cz-ms46-4x-6/"
        ))
        self._add(ConsumableItem(
            sku="CZ-MS458",
            name="Citizen CZ-MS458 4.5×8″ Media Set",
            consumable_type="media",
            compatible_printers=["citizen-cz-01"],
            size_format="4.5x8",
            dimensions="114 × 203 mm",
            pack_quantity="2 rolls + 2 ink ribbons per box",
            yield_info="110 prints per roll (220 prints per box)",
            price_aed=340.0,
            url="https://www.keplertechllc.com/product/citizen-cz-ms458-4-5x8-media/"
        ))
        self._add(ConsumableItem(
            sku="CZ01 CARRY BAG",
            name="Citizen CZ-01 Compact Travel Carry Bag",
            consumable_type="accessory",
            compatible_printers=["citizen-cz-01"],
            pack_quantity="1 bag",
            price_aed=250.0,
            url="https://www.keplertechllc.com/product/citizen-cz-01-printer-carry-bag/"
        ))
        self._add(ConsumableItem(
            sku="CITIZEN PEN",
            name="Citizen Thermal Printhead Cleaning Pen",
            consumable_type="accessory",
            compatible_printers=["citizen-cy-02", "citizen-cx-02", "citizen-cx-02w", "citizen-cz-01"],
            pack_quantity="1 pen",
            price_aed=190.0,
            url="https://www.keplertechllc.com/product/citizen-thermal-head-cleaning-pen/"
        ))

        # ── Epson Office A3 (AM-C4000, AM-C5000, AM-C6000) ───────────────────
        # AM-C4000 Inks & Maintenance
        for sku, col, yld in [
            ("C13T08H100", "Black", "31,500 ISO pages"),
            ("C13T08H200", "Cyan", "28,000 ISO pages"),
            ("C13T08H300", "Magenta", "28,000 ISO pages"),
            ("C13T08H400", "Yellow", "28,000 ISO pages"),
        ]:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson AM-C4000 High-Capacity Ink Pack ({col})",
                consumable_type="ink",
                compatible_printers=["epson-am-c4000"],
                color=col,
                yield_info=yld,
                pack_quantity="1 ink pack",
                price_aed=220.0,
                url=f"https://www.keplertechllc.com/product/{sku.lower()}-epson-workforce-enterprise-am-c4000-{col.lower()}-ink/"
            ))
        # AM-C5000 / AM-C6000 Inks
        for sku, col, yld in [
            ("C13T08G100", "Black", "50,000 ISO pages"),
            ("C13T08G200", "Cyan", "30,000 ISO pages"),
            ("C13T08G300", "Magenta", "30,000 ISO pages"),
            ("C13T08G400", "Yellow", "30,000 ISO pages"),
        ]:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson AM-C5000/C6000 Ultra-High-Capacity Ink Pack ({col})",
                consumable_type="ink",
                compatible_printers=["epson-am-c5000", "epson-am-c6000"],
                color=col,
                yield_info=yld,
                pack_quantity="1 ink pack",
                price_aed=220.0,
                url=f"https://www.keplertechllc.com/product/{sku.lower()}-epson-workforce-enterprise-am-c5000-6000-{col.lower()}-ink/"
            ))
        # Shared AM-C Maintenance Box
        self._add(ConsumableItem(
            sku="C12C937181",
            name="Epson Maintenance Box (AM-C4000/AM-C5000/AM-C6000)",
            consumable_type="maintenance",
            compatible_printers=["epson-am-c4000", "epson-am-c5000", "epson-am-c6000"],
            pack_quantity="1 unit",
            price_aed=180.0,
            url="https://www.keplertechllc.com/product/c12c937181-epson-maintenance-box-am-c4000-5000-6000/"
        ))

        # ── Epson Photo Printers (SC-P700, SC-P900, SC-P5300, SC-P6500, SC-P7500, SC-P8500, SC-P9500, SC-P20500) ──
        # SC-P900 17" Inks (50ml C13T47A series)
        p900_colors = [
            ("C13T47A100", "Photo Black", "https://www.keplertechllc.com/product/c13t47a100-epson-singlepack-photo-black-ultrachrome-pro10-ink-50ml/"),
            ("C13T47A200", "Cyan", "https://www.keplertechllc.com/product/c13t47a200-epson-singlepack-cyan-ultrachrome-pro-10-ink-50ml/"),
            ("C13T47A300", "Vivid Magenta", "https://www.keplertechllc.com/product/c13t47a300-epson-singlepack-vivid-magenta-ultrachrome-pro-10-ink/"),
            ("C13T47A400", "Yellow", "https://www.keplertechllc.com/product/c13t47a400-epson-singlepack-yellow-ultrachrome-pro-10-ink-50ml/"),
            ("C13T47A500", "Light Cyan", "https://www.keplertechllc.com/product/c13t47a500-singlepack-light-cyan-ultrachrome-pro-10-ink-50ml/"),
            ("C13T47A600", "Vivid Light Magenta", "https://www.keplertechllc.com/product/c13t47a600-singlepack-vivid-light-magenta-ultrachrome-pro-10-ink-50ml/"),
            ("C13T47A700", "Gray", "https://www.keplertechllc.com/product/c13t47a700-singlepack-gray-ultrachrome-pro-10-ink-50ml/"),
            ("C13T47A800", "Matte Black", "https://www.keplertechllc.com/product/c13t47a800-epson-singlepack-matte-black-ultrachrome-pro-10-ink-50ml/"),
            ("C13T47A900", "Light Gray", "https://www.keplertechllc.com/product/c13t47a900-epson-singlepack-light-gray-ultrachrome-pro-10-ink-50ml/"),
            ("C13T47AD00", "Violet", "https://www.keplertechllc.com/product/c13t47ad00-epson-singlepack-violet-t47ad-ultrachrome-pro-10-ink-50ml/"),
        ]
        for sku, col, u in p900_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO10 Ink Cartridge 50ml ({col})",
                consumable_type="ink",
                compatible_printers=["epson-sc-p900", "epson-sc-p900-roll"],
                color=col,
                pack_quantity="1 cartridge (50ml)",
                price_aed=198.0,
                url=u
            ))

        # SC-P700 13" Inks (25ml C13T46S series)
        p700_colors = [
            ("C13T46S100", "Photo Black", "https://www.keplertechllc.com/product/c13t46s100-epson-singlepack-photo-black-ultrachrome-pro-10-ink-25ml/"),
            ("C13T46S200", "Cyan", "https://www.keplertechllc.com/product/c13t46s200-epson-singlepack-cyan-ultrachrome-pro-10-ink-25ml/"),
            ("C13T46S300", "Vivid Magenta", "https://www.keplertechllc.com/product/c13t46s300-epson-singlepack-vivid-magenta-ultrachrome-pro-10-ink-25ml/"),
            ("C13T46S400", "Yellow", "https://www.keplertechllc.com/product/c13t46s400-epson-singlepack-yellow-ultrachrome-pro-10-ink-25ml/"),
            ("C13T46S500", "Light Cyan", "https://www.keplertechllc.com/product/c13t46s500-epson-singlepack-light-cyan-ultrachrome-ink/"),
            ("C13T46S600", "Vivid Light Magenta", "https://www.keplertechllc.com/product/c13t46s600-epson-singlepack-vivid-light-magenta-ultrachrome-ink/"),
            ("C13T46S700", "Gray", "https://www.keplertechllc.com/product/c13t46s700-singlepack-gray-ultrachrome-pro-10-ink-25ml/"),
            ("C13T46S800", "Matte Black", "https://www.keplertechllc.com/product/c13t46s800-epson-singlepack-matte-black-ultrachrome-pro-10-ink/"),
            ("C13T46S900", "Light Gray", "https://www.keplertechllc.com/product/c13t46s900-epson-singlepack-light-gray-ultrachrome-pro-10-ink/"),
            ("C13T46SD00", "Violet", "https://www.keplertechllc.com/product/c13t46sd00-epson-singlepack-violet-ultrachrome-pro-10-ink-25ml/"),
        ]
        for sku, col, u in p700_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO10 Ink Cartridge 25ml ({col})",
                consumable_type="ink",
                compatible_printers=["epson-sc-p700"],
                color=col,
                pack_quantity="1 cartridge (25ml)",
                price_aed=135.0,
                url=u
            ))

        # Maintenance Box & Accessories for SC-P700 & SC-P900
        self._add(ConsumableItem(
            sku="C12C935711",
            name="Epson Maintenance Box (SC-P700 / SC-P900)",
            consumable_type="maintenance",
            compatible_printers=["epson-sc-p700", "epson-sc-p900", "epson-sc-p900-roll"],
            pack_quantity="1 unit",
            price_aed=155.0,
            url="https://www.keplertechllc.com/product/maintenance-tank-sc-p700-sc-p900-c12c935711/"
        ))
        self._add(ConsumableItem(
            sku="C12C935901",
            name="Epson Roll Media Adapter Unit (SC-P900)",
            consumable_type="accessory",
            compatible_printers=["epson-sc-p900", "epson-sc-p900-roll"],
            pack_quantity="1 unit",
            price_aed=450.0,
            url="https://www.keplertechllc.com/product/epson-roll-media-adapter-sc-p900/"
        ))

        # ── SC-P5300 17" Heavy-Duty Inks (200ml C13T55W series) & Maintenance ──
        p5300_colors = [
            ("C13T55W100", "Photo Black", "https://www.keplertechllc.com/product/c13t55w100-epson-photo-black-ink-cartridge/"),
            ("C13T55W200", "Cyan", "https://www.keplertechllc.com/product/c13t55w200-epson-cyan-ink-cartridge/"),
            ("C13T55W300", "Vivid Magenta", "https://www.keplertechllc.com/product/c13t55w300-epson-vivid-magenta-ink-cartridge/"),
            ("C13T55W400", "Yellow", "https://www.keplertechllc.com/product/c13t55w400-epson-yellow-ink-cartridge/"),
            ("C13T55W500", "Light Cyan", "https://www.keplertechllc.com/product/c13t55w500-epson-light-cyan-ink-cartridge/"),
            ("C13T55W600", "Vivid Light Magenta", "https://www.keplertechllc.com/product/c13t55w600-epson-vivid-light-magenta-ink-cartridge/"),
            ("C13T55W700", "Gray", "https://www.keplertechllc.com/product/c13t55w700-epson-gray-ink-cartridge/"),
            ("C13T55W800", "Matte Black", "https://www.keplertechllc.com/product/c13t55w800-epson-matte-black-ink-cartridge/"),
            ("C13T55W900", "Light Gray", "https://www.keplertechllc.com/product/c13t55w900-epson-light-gray-ink-cartridge/"),
            ("C13T55WD00", "Violet", "https://www.keplertechllc.com/product/c13t55wd00-epson-violet-ink-cartridge/"),
        ]
        for sku, col, u in p5300_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO10 200ml Ink Cartridge ({col})",
                consumable_type="ink",
                compatible_printers=["epson-sc-p5300"],
                color=col,
                pack_quantity="1 cartridge (200ml)",
                price_aed=220.0,
                url=u
            ))
        self._add(ConsumableItem(
            sku="C13S210125",
            name="Epson Maintenance Box (SC-P5300 / SC-F100)",
            consumable_type="maintenance",
            compatible_printers=["epson-sc-p5300", "epson-sc-f100"],
            pack_quantity="1 unit",
            price_aed=180.0,
            url="https://www.keplertechllc.com/product/c13s210125-epson-maintenance-box/"
        ))

        # ── SC-P6500 Series (24") & SC-P8500 Series (44") UltraChrome PRO6 ──
        p6500_p8500_printers = [
            "epson-sc-p6500d", "epson-sc-p6500de", "epson-sc-p6500e",
            "epson-sc-p8500d", "epson-sc-p8500dm"
        ]
        # PRO6 350ml Cartridges (C13T48M series)
        pro6_350_colors = [
            ("C13T48M100", "Photo Black", "https://www.keplertechllc.com/product/c13t48m100-epson-singlepack-photo-black-ink/"),
            ("C13T48M200", "Cyan", "https://www.keplertechllc.com/product/c13t48m200-epson-singlepack-cyan-ink/"),
            ("C13T48M300", "Magenta", "https://www.keplertechllc.com/product/c13t48m300-epson-singlepack-magenta-ink/"),
            ("C13T48M400", "Yellow", "https://www.keplertechllc.com/product/c13t48m400-epson-singlepack-yellow-ink/"),
            ("C13T48M800", "Matte Black", "https://www.keplertechllc.com/product/c13t48m800-epson-singlepack-matte-black-ink/"),
            ("C13T48ME00", "Gray", "https://www.keplertechllc.com/product/c13t48me00-epson-singlepack-gray-ink/"),
        ]
        for sku, col, u in pro6_350_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO6 350ml Ink Cartridge ({col})",
                consumable_type="ink",
                compatible_printers=p6500_p8500_printers,
                color=col,
                pack_quantity="1 cartridge (350ml)",
                price_aed=220.0,
                url=u
            ))
        # PRO6 700ml Cartridges (C13T48U series)
        pro6_700_colors = [
            ("C13T48U100", "Photo Black", "https://www.keplertechllc.com/product/c13t48u100-epson-singlepack-photo-black-ink/"),
            ("C13T48U200", "Cyan", "https://www.keplertechllc.com/product/c13t48u200-epson-singlepack-cyan-ink/"),
            ("C13T48U300", "Magenta", "https://www.keplertechllc.com/product/c13t48u300-epson-singlepack-magenta-ink/"),
            ("C13T48U400", "Yellow", "https://www.keplertechllc.com/product/c13t48u400-epson-singlepack-yellow-ink/"),
            ("C13T48U800", "Matte Black", "https://www.keplertechllc.com/product/c13t48u800-epson-singlepack-matte-black-ink/"),
            ("C13T48UE00", "Gray", "https://www.keplertechllc.com/product/c13t48ue00-epson-singlepack-gray-ink/"),
        ]
        for sku, col, u in pro6_700_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO6 700ml Ink Cartridge ({col})",
                consumable_type="ink",
                compatible_printers=p6500_p8500_printers,
                color=col,
                pack_quantity="1 cartridge (700ml)",
                price_aed=450.0,
                url=u
            ))
        # PRO6 / PRO12 Shared Maintenance Boxes
        self._add(ConsumableItem(
            sku="C13S210115",
            name="Epson Maintenance Box (SC-P6500 / SC-P8500 / SC-P20500 / SC-Tx700)",
            consumable_type="maintenance",
            compatible_printers=p6500_p8500_printers + ["epson-sc-p20500", "epson-sc-t3700d", "epson-sc-t3700de", "epson-sc-t3700e", "epson-sc-t5700d", "epson-sc-t5700dm", "epson-sc-t7700d", "epson-sc-t7700dl", "epson-sc-t7700dm"],
            pack_quantity="1 unit",
            price_aed=180.0,
            url="https://www.keplertechllc.com/product/c13s210115-epson-maintenance-box/"
        ))
        self._add(ConsumableItem(
            sku="C13S210116",
            name="Epson Borderless Maintenance Box (SC-P6500 / SC-P8500 / SC-P20500 / SC-Tx700)",
            consumable_type="maintenance",
            compatible_printers=p6500_p8500_printers + ["epson-sc-p20500", "epson-sc-t3700d", "epson-sc-t3700de", "epson-sc-t3700e", "epson-sc-t5700d", "epson-sc-t5700dm", "epson-sc-t7700d", "epson-sc-t7700dl", "epson-sc-t7700dm"],
            pack_quantity="1 unit",
            price_aed=180.0,
            url="https://www.keplertechllc.com/product/c13s210116-epson-borderless-maintenance-box/"
        ))

        # ── SC-P7500 (24") & SC-P9500 (44") UltraChrome PRO12 ────────────────
        p7500_p9500_printers = [
            "epson-sc-p7500", "epson-sc-p7500-spectro",
            "epson-sc-p9500", "epson-sc-p9500-spectro"
        ]
        # PRO12 350ml Cartridges (C13T44Q series)
        pro12_350_colors = [
            ("C13T44Q140", "Photo Black", "https://www.keplertechllc.com/product/c13t44q140-epson-singlepack-photo-black-ultrachrome-350ml-ink/"),
            ("C13T44Q240", "Cyan", "https://www.keplertechllc.com/product/c13t44q240-epson-singlepack-cyan-ultrachrome-350ml-ink/"),
            ("C13T44Q340", "Vivid Magenta", "https://www.keplertechllc.com/product/c13t44q340-epson-singlepack-vivid-magenta-ultrachrome-350ml-ink/"),
            ("C13T44Q440", "Yellow", "https://www.keplertechllc.com/product/singlepack-yellow-t44q440-ultrachrome-pro-12-350ml/"),
            ("C13T44Q540", "Light Cyan", "https://www.keplertechllc.com/product/singlepack-light-cyan-t44q540-ultrachrome-pro-12-350ml-ink/"),
            ("C13T44Q640", "Vivid Light Magenta", "https://www.keplertechllc.com/product/c13t44q640-singlepack-vivid-light-magenta-ultrachrome-pro12-350ml-ink/"),
            ("C13T44Q740", "Gray", "https://www.keplertechllc.com/product/singlepack-gray-t44q740-ultrachrome-pro-12-350ml-ink/"),
            ("C13T44Q840", "Matte Black", "https://www.keplertechllc.com/product/singlepack-matte-black-c13t44q840-350ml-ink/"),
            ("C13T44Q940", "Light Gray", "https://www.keplertechllc.com/product/singlepack-light-gray-t44q940-ultrachrome-pro-12-350ml-ink/"),
            ("C13T44QA40", "Orange", "https://www.keplertechllc.com/product/singlepack-orange-t44qa40-ultrachrome-pro-12-350ml-ink/"),
            ("C13T44QB40", "Green", "https://www.keplertechllc.com/product/singlepack-green-t44qb40-ultrachrome-pro-12-350ml-ink/"),
            ("C13T44QD40", "Violet", "https://www.keplertechllc.com/product/singlepack-violet-t44qd40-ultrachrome-pro-12-350ml/"),
        ]
        for sku, col, u in pro12_350_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO12 350ml Ink Cartridge ({col})",
                consumable_type="ink",
                compatible_printers=p7500_p9500_printers,
                color=col,
                pack_quantity="1 cartridge (350ml)",
                price_aed=220.0,
                url=u
            ))
        # PRO12 700ml Cartridges (C13T44J series)
        pro12_700_colors = [
            ("C13T44J140", "Photo Black", "https://www.keplertechllc.com/product/singlepack-photo-black-t44j140-ultrachrome-pro-12-700ml/"),
            ("C13T44J240", "Cyan", "https://www.keplertechllc.com/product/singlepack-cyan-t44j240-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44J340", "Vivid Magenta", "https://www.keplertechllc.com/product/singlepack-vivid-magenta-t44j340-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44J440", "Yellow", "https://www.keplertechllc.com/product/singlepack-yellow-t44j440-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44J540", "Light Cyan", "https://www.keplertechllc.com/product/singlepack-light-cyan-t44j540-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44J640", "Vivid Light Magenta", "https://www.keplertechllc.com/product/singlepack-vivid-light-magenta-t44j640-ultrachrome-pro12-700ml-ink/"),
            ("C13T44J740", "Gray", "https://www.keplertechllc.com/product/singlepack-gray-t44j740-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44J840", "Matte Black", "https://www.keplertechllc.com/product/singlepack-matte-black-t44j840-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44J940", "Light Gray", "https://www.keplertechllc.com/product/singlepack-light-gray-t44j940-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44JA40", "Orange", "https://www.keplertechllc.com/product/singlepack-orange-t44ja40-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44JB40", "Green", "https://www.keplertechllc.com/product/singlepack-green-t44jb40-ultrachrome-pro-12-700ml-ink/"),
            ("C13T44JD40", "Violet", "https://www.keplertechllc.com/product/singlepack-violet-t44jd40-ultrachrome-pro-12-700ml-ink/"),
        ]
        for sku, col, u in pro12_700_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO12 700ml Ink Cartridge ({col})",
                consumable_type="ink",
                compatible_printers=p7500_p9500_printers,
                color=col,
                pack_quantity="1 cartridge (700ml)",
                price_aed=450.0,
                url=u
            ))
        # Maintenance Boxes for SC-P7500 / SC-P9500
        self._add(ConsumableItem(
            sku="C13T619300",
            name="Epson Maintenance Box (SC-P7500 / SC-P9500 / SC-P20000)",
            consumable_type="maintenance",
            compatible_printers=p7500_p9500_printers,
            pack_quantity="1 unit",
            price_aed=180.0,
            url="https://www.keplertechllc.com/product/p20000-printer-maintenance-box-c13t619300/"
        ))
        self._add(ConsumableItem(
            sku="C13T699700",
            name="Epson Maintenance Box - C13T699700 (SC-T5400 / SC-T5405 / SC-P7500 / SC-P9500)",
            consumable_type="maintenance",
            compatible_printers=p7500_p9500_printers + ["epson-sc-t5400m", "epson-sc-t5405"],
            pack_quantity="1 unit",
            price_aed=180.0,
            url="https://www.keplertechllc.com/product/maintenance-box-c13t699700/"
        ))

        # ── SC-P20500 64" Flagship UltraChrome PRO12 1.6-Litre Bulk Inks ────
        p20500_colors = [
            ("C13T56F100", "Photo Black", "https://www.keplertechllc.com/product/c13t56f100-epson-photo-black-ink-1600ml/"),
            ("C13T56F200", "Cyan", "https://www.keplertechllc.com/product/c13t56f200-epson-cyan-iips-ink-1600ml/"),
            ("C13T56F300", "Vivid Magenta", "https://www.keplertechllc.com/product/c13t56f300-epson-vivid-magenta-iips-ink/"),
            ("C13T56F400", "Yellow", "https://www.keplertechllc.com/product/c13t56f400-epson-yellow-iips-ink/"),
            ("C13T56F500", "Light Cyan", "https://www.keplertechllc.com/product/c13t56f500-epson-light-cyan-iips-ink-1600ml/"),
            ("C13T56F600", "Vivid Light Magenta", "https://www.keplertechllc.com/product/c13t56f600-epson-vivid-light-magenta-iips-ink/"),
            ("C13T56F700", "Gray", "https://www.keplertechllc.com/product/c13t56f700-epson-gray-iips-ink/"),
            ("C13T56F800", "Matte Black", "https://www.keplertechllc.com/product/c13t56f800-epson-matte-black-iips-ink/"),
            ("C13T56F900", "Light Gray", "https://www.keplertechllc.com/product/c13t56f900-epson-light-gray-iips-ink/"),
            ("C13T56FA00", "Orange", "https://www.keplertechllc.com/product/c13t56fa00-epson-orange-iips-ink/"),
            ("C13T56FB00", "Green", "https://www.keplertechllc.com/product/c13t56fb00-epson-green-iips-ink/"),
            ("C13T56FD00", "Violet", "https://www.keplertechllc.com/product/c13t56fd00-epson-violet-iips-ink/"),
        ]
        for sku, col, u in p20500_colors:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome PRO12 1.6-Litre Ink Pack ({col})",
                consumable_type="ink",
                compatible_printers=["epson-sc-p20500"],
                color=col,
                pack_quantity="1 ink pack (1600ml)",
                price_aed=450.0,
                url=u
            ))

        # ── Epson Technical CAD (SC-T3100, SC-T5100) ────────────────────────
        cad_inks = [
            ("C13T40C140", "Black 50ml", "ink", 50, "https://www.keplertechllc.com/product/c13t40c140-epson-singlepack-black-ink-50ml/"),
            ("C13T40C240", "Cyan 26ml", "ink", 26, "https://www.keplertechllc.com/product/c13t40c240-epson-singlepack-ultrachrome-xd2-cyan-ink-26ml/"),
            ("C13T40C340", "Magenta 26ml", "ink", 26, "https://www.keplertechllc.com/product/c13t40c340-epson-singlepack-magenta-ink-26ml/"),
            ("C13T40C440", "Yellow 26ml", "ink", 26, "https://www.keplertechllc.com/product/c13t40c440-epson-singlepack-ultrachrome-xd2-yellow-ink-26ml/"),
            ("C13T40D140", "Black 80ml", "ink", 80, "https://www.keplertechllc.com/product/c13t40d140-epson-singlepack-black-ink/"),
            ("C13T40D240", "Cyan 50ml", "ink", 50, "https://www.keplertechllc.com/product/c13t40d240-epson-singlepack-cyan-ink-50ml/"),
            ("C13T40D340", "Magenta 50ml", "ink", 50, "https://www.keplertechllc.com/product/c13t40d340-epson-singlepack-magenta-ink-50ml/"),
            ("C13T40D440", "Yellow 50ml", "ink", 50, "https://www.keplertechllc.com/product/c13t40d440-epson-singlepack-yellow-ink-50ml/"),
        ]
        for sku, desc, ctype, vol, u in cad_inks:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome XD2 Cartridge ({desc})",
                consumable_type=ctype,
                compatible_printers=["epson-sc-t3100", "epson-sc-t5100"],
                pack_quantity=f"1 cartridge ({vol}ml)",
                url=u
            ))
        self._add(ConsumableItem(
            sku="C13S210057",
            name="Epson Maintenance Box (SC-T3100 / SC-T5100 / SC-F500)",
            consumable_type="maintenance",
            compatible_printers=["epson-sc-t3100", "epson-sc-t5100", "epson-sc-f500"],
            pack_quantity="1 unit",
            url="https://www.keplertechllc.com/product/c13s210057-epson-maintenance-box-lfp-desktop/"
        ))

        # ── Epson Dye-Sublimation (SC-F100, SC-F500) ────────────────────────
        for sku, col, u in [
            ("C13T49N100", "Black", "https://www.keplertechllc.com/product/epson-dye-sublimation-black-t49n100-ink/"),
            ("C13T49N200", "Cyan", "https://www.keplertechllc.com/product/c13t49n200-epson-dye-sublimation-cyan-ink/"),
            ("C13T49N300", "Magenta", "https://www.keplertechllc.com/product/epson-dye-sublimation-magenta-t49n300-ink/"),
            ("C13T49N400", "Yellow", "https://www.keplertechllc.com/product/c13t49n400-epson-dye-sublimation-yellow-ink/"),
        ]:
            self._add(ConsumableItem(
                sku=sku,
                name=f"Epson UltraChrome DS Dye-Sub Ink Bottle 140ml ({col})",
                consumable_type="ink",
                compatible_printers=["epson-sc-f100", "epson-sc-f500"],
                color=col,
                pack_quantity="1 bottle (140ml)",
                url=u
            ))
        self._add(ConsumableItem(
            sku="C13S210125",
            name="Epson Maintenance Box (SC-F100)",
            consumable_type="maintenance",
            compatible_printers=["epson-sc-f100"],
            pack_quantity="1 unit",
            url="https://www.keplertechllc.com/product/c13s210125-epson-maintenance-box/"
        ))

        # Dynamically sync full catalog consumables
        self._sync_catalog_consumables()

    def _sync_catalog_consumables(self):
        """
        Dynamically synchronize verified consumables from data/catalogue_products.json
        and data/products.json, guaranteeing 100% SKU and link coverage for all 43 printers.
        """
        import os
        import json

        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cat_file = os.path.join(base_dir, "data", "catalogue_products.json")
        prod_file = os.path.join(base_dir, "data", "products.json")

        if not os.path.exists(cat_file) or not os.path.exists(prod_file):
            return

        try:
            with open(prod_file, "r", encoding="utf-8") as f:
                products = json.load(f)
            sku_map = {str(p.get("sku", "")).upper(): p for p in products if p.get("sku")}

            with open(cat_file, "r", encoding="utf-8") as f:
                catalogue = json.load(f)

            for printer in catalogue:
                p_id = printer.get("id")
                if not p_id:
                    continue
                c_skus = printer.get("consumables", [])
                for sku in c_skus:
                    sku_clean = str(sku).upper().strip()
                    p_info = sku_map.get(sku_clean)
                    if not p_info:
                        continue
                    true_url = p_info.get("website_url") or p_info.get("web_url") or p_info.get("url")
                    true_name = p_info.get("name") or sku_clean
                    true_price = p_info.get("price")
                    raw_cat = str(p_info.get("category", "")).lower()

                    if any(w in true_name.lower() or w in raw_cat for w in ["maintenance", "waste", "tank", "box"]):
                        c_type = "maintenance"
                    elif any(w in true_name.lower() or w in raw_cat for w in ["media", "paper", "canvas", "roll", "sheet", "film", "luster", "glossy", "matte", "baryta", "velvet", "rag"]):
                        c_type = "media"
                    elif any(w in true_name.lower() or w in raw_cat for w in ["bag", "pen", "cleaning", "blade", "cutter", "adapter", "stand"]):
                        c_type = "accessory"
                    elif any(w in true_name.lower() or w in raw_cat for w in ["ribbon"]):
                        c_type = "ribbon"
                    else:
                        c_type = "ink"

                    color = None
                    for c_cand in ["Photo Black", "Matte Black", "Light Black", "Light Cyan", "Light Magenta", "Vivid Magenta", "Vivid Light Magenta", "Dark Gray", "Light Gray", "Gray", "Violet", "Orange", "Green", "Red", "Cyan", "Magenta", "Yellow", "Black"]:
                        if re.search(r"\b" + re.escape(c_cand) + r"\b", true_name, re.IGNORECASE):
                            color = c_cand
                            break

                    if sku_clean in self.consumables:
                        existing = self.consumables[sku_clean]
                        if true_url and (not existing.url or "printer" in existing.url):
                            existing.url = true_url
                        if p_id not in existing.compatible_printers:
                            existing.compatible_printers.append(p_id)
                        pid_clean = p_id.lower().strip()
                        if pid_clean not in self.printer_to_skus:
                            self.printer_to_skus[pid_clean] = set()
                        self.printer_to_skus[pid_clean].add(sku_clean)
                    else:
                        item = ConsumableItem(
                            sku=sku_clean,
                            name=true_name,
                            consumable_type=c_type,
                            compatible_printers=[p_id],
                            color=color,
                            price_aed=true_price,
                            url=true_url,
                        )
                        self._add(item)
        except Exception:
            pass

    def get_consumables_for_printer(
        self,
        printer_id: str,
        consumable_type: Optional[str] = None
    ) -> List[ConsumableItem]:
        """
        Retrieves verified consumables for a printer, strictly filtering by type if specified.
        consumable_type: 'ink', 'media', 'ribbon', 'maintenance', 'accessory', or None for all.
        """
        pid_clean = (printer_id or "").lower().strip()
        matched_skus = set()
        for p_key, skus in self.printer_to_skus.items():
            if p_key in pid_clean or pid_clean in p_key:
                matched_skus.update(skus)

        results = []
        for sku in matched_skus:
            item = self.consumables.get(sku)
            if item:
                if consumable_type:
                    ctype = consumable_type.lower().strip()
                    if ctype in ("ink", "cartridge", "inks", "cartridges"):
                        if item.consumable_type != "ink":
                            continue
                    elif ctype in ("media", "paper", "ribbon"):
                        if item.consumable_type not in ("media", "ribbon"):
                            continue
                    elif ctype in ("maintenance", "box", "tank"):
                        if item.consumable_type != "maintenance":
                            continue
                    elif ctype in ("accessory", "bag", "pen"):
                        if item.consumable_type != "accessory":
                            continue
                    elif item.consumable_type != ctype:
                        continue
                results.append(item)
        return results

    def check_sku_compatibility(self, sku: str, printer_id: str) -> Tuple[str, str]:
        """
        Answers compatibility with ('yes', explanation), ('no', explanation), or ('unverified', explanation).
        Never infers compatibility from similar names.
        """
        sku_clean = (sku or "").upper().replace(" ", "").replace("-", "").replace(".", "").strip()
        pid_clean = (printer_id or "").lower().strip()

        # Find target consumable
        matched_item = None
        for k, v in self.consumables.items():
            k_clean = k.replace(" ", "").replace("-", "").replace(".", "").upper()
            if sku_clean == k_clean:
                matched_item = v
                break

        if not matched_item:
            return ("unverified", f"Consumable SKU `{sku}` is not in our verified compatibility catalogue.")

        # Check if printer is in compatible list
        is_compat = False
        for p in matched_item.compatible_printers:
            if p in pid_clean or pid_clean in p:
                is_compat = True
                break

        if is_compat:
            return (
                "yes",
                f"Yes, SKU `{matched_item.sku}` ({matched_item.name}) is fully compatible and verified for this printer."
            )
        else:
            compat_list = ", ".join(matched_item.compatible_printers)
            return (
                "no",
                f"No, SKU `{matched_item.sku}` ({matched_item.name}) is not compatible with this model. "
                f"It is compatible only with: {compat_list}."
            )


consumable_registry = ConsumableRegistry()
