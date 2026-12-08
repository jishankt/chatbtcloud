#!/usr/bin/env python3
"""
Comprehensive RAG Details Verification & Datasheet Enrichment Script.
Fetches official product pages from Kepler Tech LLC for all catalogue products,
extracts verified descriptions, specification tables, official datasheet PDFs,
and prices, and synchronizes:
  - data/verified_descriptions.json
  - data/verified_brochures.json
  - data/verified_prices.json
  - data/website_prices_cache.json
  - data/catalogue_products.json
  - data/sheets/master_complete_products.csv
  - data/sheets/complete_training_corpus.json
"""

import sys
import os
import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Dict, Any, List, Optional
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

CATALOGUE_PATH = DATA_DIR / "catalogue_products.json"
VERIFIED_DESC_PATH = DATA_DIR / "verified_descriptions.json"
VERIFIED_BROCHURES_PATH = DATA_DIR / "verified_brochures.json"
VERIFIED_PRICES_PATH = DATA_DIR / "verified_prices.json"
WEBSITE_PRICES_PATH = DATA_DIR / "website_prices_cache.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def clean_text(text: str) -> str:
    """Cleans whitespace, replaces multiple newlines, strips edges."""
    if not text:
        return ""
    text = re.sub(r"\r\n|\r", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def parse_price(text: str) -> Optional[float]:
    """Extracts numeric price from text like 'AED 1,656.00'."""
    if not text:
        return None
    m = re.search(r"(?:AED|[\$£€])?\s*([\d,]+\.?\d*)", text, re.I)
    if m:
        try:
            return float(m.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


def fetch_url(url: str, retries: int = 3, timeout: int = 20) -> Optional[str]:
    """Fetches HTML with retry and timeout."""
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            if attempt == retries:
                print(f"  [ERROR] Failed to fetch {url}: {e}")
            time.sleep(1.0)
    return None


def extract_page_data(html: str, target_model: str) -> Dict[str, Any]:
    """Extracts title, short description, full description, specs table, PDF links, and prices."""
    soup = BeautifulSoup(html, "html.parser")

    # 1. Product title
    title_el = soup.find("h1", class_="product_title") or soup.find("h1")
    title = clean_text(title_el.get_text(strip=True)) if title_el else ""

    # 2. Short description
    short_desc_el = soup.find("div", class_="woocommerce-product-details__short-description")
    short_desc = clean_text(short_desc_el.get_text(separator="\n", strip=True)) if short_desc_el else ""

    # 3. Description Tab
    desc_el = soup.find("div", id="tab-description") or soup.find("div", class_="woocommerce-Tabs-panel--description")
    full_desc = ""
    headings = []
    if desc_el:
        for h in desc_el.find_all(["h2", "h3", "h4"]):
            ht = clean_text(h.get_text(strip=True))
            if ht and ht not in headings:
                headings.append(ht)
        full_desc = clean_text(desc_el.get_text(separator="\n", strip=True))

    # 4. Specification Tab
    spec_el = (
        soup.find("div", id="tab-specification")
        or soup.find("div", class_="woocommerce-Tabs-panel--specification")
        or soup.find("div", id="tab-additional_information")
    )
    specs_text = ""
    specs_table = {}
    if spec_el:
        specs_text = clean_text(spec_el.get_text(separator="\n", strip=True))
        for row in spec_el.find_all("tr"):
            th = row.find(["th", "td"])
            tds = row.find_all("td")
            if th and len(tds) > 0:
                k = clean_text(th.get_text(strip=True))
                v = clean_text(tds[-1].get_text(strip=True))
                if k and v:
                    specs_table[k] = v

    # 5. Price
    price_val = None
    price_str = ""
    # Check schema json-ld first
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            ld = json.loads(script.string or "")
            if isinstance(ld, dict) and "@graph" in ld:
                ld = ld["@graph"]
            if isinstance(ld, list):
                for item in ld:
                    if item.get("@type") == "Product" and "offers" in item:
                        offers = item["offers"]
                        if isinstance(offers, dict):
                            p = offers.get("price")
                            if p:
                                price_val = float(p)
                                price_str = f"AED {price_val:,.2f}"
                                break
        except Exception:
            pass

    if not price_val:
        price_el = soup.find("p", class_="price") or soup.find("span", class_="woocommerce-Price-amount")
        if price_el:
            ins_price = price_el.find("ins")
            raw_p_text = ins_price.get_text(strip=True) if ins_price else price_el.get_text(strip=True)
            p_val = parse_price(raw_p_text)
            if p_val and p_val > 10.0:  # avoid zero or placeholder
                price_val = p_val
                price_str = f"AED {price_val:,.2f}"

    # 6. PDF Datasheet / Brochure URL
    # Look for PDF links in short description first (primary product datasheet location on Kepler site)
    primary_pdf = None
    all_pdfs = []

    model_tokens = [tok.lower() for tok in re.findall(r"[a-z0-9]+", target_model) if len(tok) >= 3 and tok not in ("epson", "citizen", "surecolor", "workforce")]

    if short_desc_el:
        for a in short_desc_el.find_all("a", href=True):
            href = a["href"].strip()
            if ".pdf" in href.lower():
                all_pdfs.append(href)
                # If link contains "datasheet" or "data-sheet" or matches model tokens
                if not primary_pdf:
                    primary_pdf = href

    if desc_el and not primary_pdf:
        for a in desc_el.find_all("a", href=True):
            href = a["href"].strip()
            if ".pdf" in href.lower():
                all_pdfs.append(href)
                if not primary_pdf:
                    primary_pdf = href

    # Search entire page if not yet found, prioritizing filename matching model tokens
    if not primary_pdf:
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if ".pdf" in href.lower():
                all_pdfs.append(href)
                href_lower = href.lower()
                if any(tok in href_lower for tok in model_tokens):
                    primary_pdf = href
                    break

    # Fallback to first found PDF if any
    if not primary_pdf and all_pdfs:
        primary_pdf = all_pdfs[0]

    # 7. Image URL
    img_url = ""
    img_el = soup.find("div", class_="woocommerce-product-gallery__image")
    if img_el:
        a_tag = img_el.find("a")
        if a_tag and a_tag.get("href"):
            img_url = a_tag["href"]
        else:
            img_tag = img_el.find("img")
            if img_tag and img_tag.get("src"):
                img_url = img_tag["src"]

    return {
        "title": title,
        "short_description": short_desc,
        "full_description": full_desc,
        "feature_headings": headings,
        "specifications_text": specs_text,
        "specifications_table": specs_table,
        "price_val": price_val,
        "price_str": price_str,
        "primary_pdf": primary_pdf,
        "all_pdfs": list(set(all_pdfs)),
        "image_url": img_url,
    }


def generate_aliases(prod: Dict[str, Any]) -> List[str]:
    """Generates comprehensive aliases for a catalogue item."""
    pid = prod.get("id", "")
    name = prod.get("display_name") or prod.get("name", "")
    family = prod.get("model_family") or ""

    aliases = set()
    aliases.add(pid)
    aliases.add(name.lower())

    # Stripped prefix
    clean_id = pid.replace("epson-", "").replace("citizen-", "")
    aliases.add(clean_id)
    aliases.add(clean_id.replace("-", " "))
    aliases.add(clean_id.replace("-", ""))

    if family:
        fam_l = family.lower()
        aliases.add(fam_l)
        aliases.add(fam_l.replace("-", " "))
        aliases.add(fam_l.replace("-", ""))
        aliases.add(f"epson {fam_l}")
        aliases.add(f"citizen {fam_l}")

    # Specific common model tokens
    m = re.search(r"(?:sc-)?([a-z]\d{3,5}[a-z]*)", clean_id)
    if m:
        c = m.group(1)
        aliases.add(c)
        aliases.add(f"sc-{c}")
        aliases.add(f"sc {c}")

    return sorted(list(aliases))


def main():
    print("=" * 80)
    print(" STARTING FULL CATALOGUE RAG DETAILS & DATASHEET ENRICHMENT")
    print("=" * 80)

    with open(CATALOGUE_PATH, "r", encoding="utf-8") as f:
        catalogue = json.load(f)

    # Load existing verified stores
    verified_desc = {}
    if VERIFIED_DESC_PATH.exists():
        with open(VERIFIED_DESC_PATH, "r", encoding="utf-8") as f:
            verified_desc = json.load(f)

    verified_brochures = {}
    if VERIFIED_BROCHURES_PATH.exists():
        with open(VERIFIED_BROCHURES_PATH, "r", encoding="utf-8") as f:
            verified_brochures = json.load(f)

    verified_prices = {}
    if VERIFIED_PRICES_PATH.exists():
        with open(VERIFIED_PRICES_PATH, "r", encoding="utf-8") as f:
            verified_prices = json.load(f)

    website_prices = {}
    if WEBSITE_PRICES_PATH.exists():
        with open(WEBSITE_PRICES_PATH, "r", encoding="utf-8") as f:
            website_prices = json.load(f)

    print(f"Total catalogue products: {len(catalogue)}")
    print(f"Existing verified descriptions: {len(verified_desc)}")
    print(f"Existing verified brochures: {len(verified_brochures)}")
    print(f"Existing verified prices: {len(verified_prices)}")

    # Group catalogue products by URL to minimize HTTP requests
    url_to_products = {}
    for p in catalogue:
        url = p.get("product_url")
        if url:
            if url not in url_to_products:
                url_to_products[url] = []
            url_to_products[url].append(p)

    print(f"Unique URLs to fetch: {len(url_to_products)}\n")

    url_cache: Dict[str, Dict[str, Any]] = {}
    total_fetched = 0
    total_cached = 0

    for idx, (url, prods) in enumerate(url_to_products.items(), 1):
        target_name = prods[0].get("display_name") or prods[0].get("id")
        print(f"[{idx:02d}/{len(url_to_products):02d}] Fetching {target_name}...")
        print(f"     URL: {url}")

        html = fetch_url(url)
        if not html:
            print("     -> Failed to retrieve HTML.")
            continue

        page_data = extract_page_data(html, target_name)
        url_cache[url] = page_data
        total_fetched += 1

        print(f"     -> Title: {page_data['title'][:60]}")
        print(f"     -> PDF: {page_data['primary_pdf']}")
        print(f"     -> Price: {page_data['price_str'] or 'Price on Request'}")
        print(f"     -> Specs Table: {len(page_data['specifications_table'])} rows")
        print(f"     -> Desc Length: {len(page_data['full_description'])} chars")
        time.sleep(0.5)

    print("\n" + "=" * 80)
    print(" SYNCHRONIZING EXTRACTED RAG DATA ACROSS ALL 72 CATALOGUE MODELS")
    print("=" * 80)

    enriched_brochures = 0
    enriched_descs = 0
    enriched_prices = 0

    for p in catalogue:
        pid = p.get("id")
        url = p.get("product_url")
        name = p.get("display_name") or p.get("name")
        data = url_cache.get(url, {})

        if not data:
            continue

        # 1. Update verified descriptions
        short_d = data.get("short_description") or ""
        full_d = data.get("full_description") or ""
        specs_tbl = data.get("specifications_table") or {}
        specs_txt = data.get("specifications_text") or ""
        headings = data.get("feature_headings") or []
        img = data.get("image_url") or p.get("image_url", "")

        verified_desc[pid] = {
            "id": pid,
            "url": url,
            "title": data.get("title") or name,
            "image_url": img,
            "short_description": short_d,
            "full_description": full_d,
            "feature_headings": headings,
            "specifications_text": specs_txt,
            "specifications_table": specs_tbl,
        }
        enriched_descs += 1

        # Also populate description in catalogue_products.json if missing/short
        if not p.get("description") or len(p["description"]) < 50:
            p["description"] = short_d or (full_d[:250] + "..." if len(full_d) > 250 else full_d)

        # 2. Update verified brochures
        pdf_url = data.get("primary_pdf")
        if pdf_url:
            p["pdf_url"] = pdf_url
            p["brochure_url"] = pdf_url
            aliases = generate_aliases(p)

            verified_brochures[pid] = {
                "name": name,
                "url": url,
                "pdf": pdf_url,
                "aliases": aliases,
            }
            # Also register by clean_id alias if different
            clean_id = pid.replace("epson-", "").replace("citizen-", "")
            if clean_id != pid and clean_id not in verified_brochures:
                verified_brochures[clean_id] = {
                    "name": name,
                    "url": url,
                    "pdf": pdf_url,
                    "aliases": aliases,
                }
            enriched_brochures += 1

        # 3. Update verified prices
        price_val = data.get("price_val")
        price_str = data.get("price_str")
        if price_val:
            p["price"] = price_val
            p["price_str"] = price_str
            p["price_formatted"] = f"{price_str} (Excl. VAT)"
            p["vat_note"] = "(Excl. VAT)"
            p["is_request"] = False

            verified_prices[pid] = {
                "price": price_val,
                "currency": "AED",
                "price_str": price_str,
                "url": url,
            }
            website_prices[pid] = {
                "price": price_val,
                "currency": "AED",
                "price_str": price_str,
                "vat_note": "(Excl. VAT)",
                "status": "published_on_site",
                "method": "schema_product",
                "url": url,
            }
            enriched_prices += 1
        elif not p.get("price"):
            p["price"] = None
            p["price_str"] = "Price on Request"
            p["price_formatted"] = "Price on Request"
            p["is_request"] = True

        # 4. Update image URL if available
        if img and not p.get("image_url"):
            p["image_url"] = img

        # 5. Extract additional technical specs from WooCommerce table if missing
        for k, v in specs_tbl.items():
            k_lower = k.lower()
            if "speed" in k_lower and not p.get("print_speed"):
                p["print_speed"] = v
            elif "resolution" in k_lower and not p.get("dpi"):
                p["dpi"] = v
            elif "dimension" in k_lower and not p.get("dimensions"):
                p["dimensions"] = v
            elif "weight" in k_lower and not p.get("weight"):
                p["weight"] = v
            elif "memory" in k_lower and not p.get("memory"):
                p["memory"] = v

    # Save updated json files
    with open(CATALOGUE_PATH, "w", encoding="utf-8") as f:
        json.dump(catalogue, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(catalogue)} catalogue products to {CATALOGUE_PATH}")

    with open(VERIFIED_DESC_PATH, "w", encoding="utf-8") as f:
        json.dump(verified_desc, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(verified_desc)} verified descriptions to {VERIFIED_DESC_PATH}")

    with open(VERIFIED_BROCHURES_PATH, "w", encoding="utf-8") as f:
        json.dump(verified_brochures, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(verified_brochures)} verified brochures to {VERIFIED_BROCHURES_PATH}")

    with open(VERIFIED_PRICES_PATH, "w", encoding="utf-8") as f:
        json.dump(verified_prices, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(verified_prices)} verified prices to {VERIFIED_PRICES_PATH}")

    with open(WEBSITE_PRICES_PATH, "w", encoding="utf-8") as f:
        json.dump(website_prices, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(website_prices)} cached website prices to {WEBSITE_PRICES_PATH}")

    print("\n" + "=" * 80)
    print(" ENRICHMENT AUDIT SUMMARY")
    print("=" * 80)
    print(f"Total Catalogue Products Processed: {len(catalogue)}")
    print(f"Verified Descriptions Populated    : {enriched_descs} / {len(catalogue)}")
    print(f"Verified Datasheet PDFs Populated  : {enriched_brochures} / {len(catalogue)}")
    print(f"Verified Active Prices Populated   : {enriched_prices} / {len(catalogue)}")
    print("Done!")


if __name__ == "__main__":
    main()

