#!/usr/bin/env python3
"""
High-Speed Meta Ad Library Harvester: 100 Verified Brand Emails with Timezone Scheduling
Scrapes live active Meta ads across high-intent DTC beauty/skincare niches in US, UK, and CA.
Extracts verified brand emails, firmographics, and categorizes into optimal sending time slots.
"""

import argparse
import concurrent.futures
import csv
import datetime
import json
import logging
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("harvest_100")

from src.ad_enricher import AdLeadEnricher, classify_schedule, crawl_brand_emails
from src.ad_library_scraper import MEGA_BRAND_DOMAINS, extract_clean_domain, parse_start_date, unshorten_meta_link, extract_product_mention
from src.ad_outreach_generator import generate_free_ugc_pitch

DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_JSON = DATA_DIR / "ugc_prospects_100_scheduled.json"
OUTPUT_CSV = DATA_DIR / "ugc_prospects_100_scheduled.csv"
TRACKING_SHEET = DATA_DIR / "ugc_tracking_sheet.csv"

TARGET_QUERIES: List[Tuple[str, str]] = [
    ("skincare", "US"),
    ("serum", "US"),
    ("beauty", "US"),
    ("lip oil", "US"),
    ("haircare", "US"),
    ("cosmetics", "US"),
    ("face cream", "US"),
    ("clean beauty", "US"),
    ("anti aging", "US"),
    ("sunscreen", "US"),
    ("body care", "US"),
    ("wellness", "US"),
    ("perfume", "US"),
    ("skincare", "GB"),
    ("beauty", "GB"),
    ("skincare", "CA"),
    ("beauty", "CA"),
    ("candle", "US"),
    ("activewear", "US"),
    ("collagen", "US"),
    ("moisturizer", "US"),
    ("cleanser", "US"),
    ("body scrub", "US"),
]


def load_previously_contacted_emails() -> Set[str]:
    """Reads master tracking sheet to avoid contacting previously pitched brands."""
    contacted = set()
    if TRACKING_SHEET.exists():
        try:
            with open(TRACKING_SHEET, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for r in reader:
                    e = (r.get("Brand Email") or "").strip().lower()
                    if e:
                        contacted.add(e)
        except Exception:
            pass
    return contacted


def load_existing_verified_leads(target_limit: int = 100) -> Tuple[List[Dict[str, Any]], Set[str], Set[str]]:
    """Loads any already scraped and verified leads from previous batches to prevent duplicate effort."""
    verified = []
    seen_emails = set()
    seen_domains = set()

    candidate_files = []
    if OUTPUT_JSON.exists():
        candidate_files.append(OUTPUT_JSON)
    candidate_files.extend(sorted(DATA_DIR.glob("ugc_prospects_*.json"), reverse=True))

    for p in candidate_files:
        try:
            with open(p, "r", encoding="utf-8") as f:
                items = json.load(f)
                for it in items:
                    email = (it.get("best_contact_email") or "").strip().lower()
                    domain = (it.get("website_domain") or "").strip().lower()
                    if email and "@" in email and email != "need manual check" and email not in seen_emails:
                        seen_emails.add(email)
                        if domain:
                            seen_domains.add(domain)
                        
                        # Ensure schedule metadata is present
                        if "schedule" not in it or not it["schedule"]:
                            it["schedule"] = classify_schedule(
                                it.get("country"),
                                it.get("state"),
                                it.get("city"),
                                it.get("location"),
                                domain
                            )
                        verified.append(it)
                        if len(verified) >= target_limit:
                            return verified, seen_emails, seen_domains
        except Exception:
            pass
    return verified, seen_emails, seen_domains


def save_prospects(leads: List[Dict[str, Any]]):
    """Atomically saves the verified leads to JSON and CSV."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(leads, f, indent=2)

    fieldnames = [
        "Brand Name",
        "Best Contact Email",
        "Website Domain",
        "Product Name",
        "Timezone",
        "Scheduling Slot",
        "Optimal Local Window",
        "Optimal BST Window",
        "Country",
        "State",
        "City",
        "Employee Count",
        "Annual Revenue",
        "Est Monthly Ad Spend",
        "Decision Maker Name",
        "Decision Maker Title",
        "Decision Maker LinkedIn",
        "Cold Email Subject",
        "Cold Email Body",
        "Ad ID",
        "Days Active",
        "Media Type"
    ]

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for l in leads:
            sched = l.get("schedule", {})
            dm = l.get("decision_maker", {})
            row = {
                "Brand Name": l.get("brand_name", ""),
                "Best Contact Email": l.get("best_contact_email", ""),
                "Website Domain": l.get("website_domain", ""),
                "Product Name": l.get("product_name", ""),
                "Timezone": sched.get("timezone", ""),
                "Scheduling Slot": sched.get("region_slot", ""),
                "Optimal Local Window": sched.get("local_window", ""),
                "Optimal BST Window": sched.get("optimal_bst_window", ""),
                "Country": l.get("country", ""),
                "State": l.get("state", ""),
                "City": l.get("city", ""),
                "Employee Count": l.get("employee_count", "Unknown"),
                "Annual Revenue": l.get("annual_revenue", "Unknown"),
                "Est Monthly Ad Spend": l.get("estimated_monthly_ad_spend", ""),
                "Decision Maker Name": dm.get("name", ""),
                "Decision Maker Title": dm.get("title", ""),
                "Decision Maker LinkedIn": dm.get("linkedin", ""),
                "Cold Email Subject": l.get("cold_email_subject", ""),
                "Cold Email Body": l.get("cold_email_body", ""),
                "Ad ID": l.get("ad_id", ""),
                "Days Active": l.get("days_active", 0),
                "Media Type": l.get("media_type", "")
            }
            writer.writerow(row)


def harvest_campaign(target_count: int = 100):
    enricher = AdLeadEnricher()
    contacted_emails = load_previously_contacted_emails()
    
    verified_leads, seen_emails, seen_domains = load_existing_verified_leads(target_count)
    seen_emails.update(contacted_emails)

    print("=" * 80)
    print(f"🚀 Meta Ad Library High-Yield Harvester: Target {target_count} Verified Brand Leads")
    print(f"📂 Active Drive Portfolio: https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link")
    print(f"📦 Starting with {len(verified_leads)} previously verified leads. Need {target_count - len(verified_leads)} more.")
    print("=" * 80)

    if len(verified_leads) >= target_count:
        print(f"✅ Already have {len(verified_leads)} verified leads ready!")
        save_prospects(verified_leads[:target_count])
        print_summary_table(verified_leads[:target_count])
        return

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900}
        )
        page = context.new_page()

        for q_idx, (query, country) in enumerate(TARGET_QUERIES, 1):
            if len(verified_leads) >= target_count:
                break

            search_params = {
                "active_status": "active",
                "ad_type": "all",
                "country": country,
                "q": query,
                "sort_data[direction]": "desc",
                "sort_data[mode]": "relevancy_monthly_grouped",
                "search_type": "keyword_unordered",
                "media_type": "all"
            }
            search_url = f"https://www.facebook.com/ads/library/?{urllib.parse.urlencode(search_params)}"
            print(f"\n[{q_idx}/{len(TARGET_QUERIES)}] 🔍 Scraping '{query}' in {country} ({len(verified_leads)}/{target_count} leads collected)...")

            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
                try:
                    page.wait_for_selector("text=Library ID:", timeout=9000)
                except Exception:
                    print(f"   ⚠️ Timeout or no ads for '{query}' in {country}. Moving to next query.")
                    continue

                # Scroll 4 times to load ad cards
                for _ in range(4):
                    page.mouse.wheel(0, 3500)
                    time.sleep(1.0)

                id_elements = page.locator("text=Library ID:").all()
                candidates = []

                for id_el in id_elements:
                    try:
                        raw_id_text = id_el.inner_text().strip()
                        ad_id_m = re.search(r"Library ID:\s*(\d+)", raw_id_text)
                        ad_id = ad_id_m.group(1) if ad_id_m else None
                        if not ad_id:
                            continue

                        # Climb to container
                        curr = id_el
                        for _ in range(7):
                            curr = curr.locator("xpath=..")
                        card_text = curr.inner_text()
                        if not card_text:
                            continue

                        # Extract landing page
                        raw_links = curr.locator("a[href*='l.facebook.com']").all()
                        landing_page = None
                        if raw_links:
                            for lnk in raw_links:
                                href = lnk.get_attribute("href")
                                if href:
                                    clean_href = unshorten_meta_link(href)
                                    if clean_href and "facebook.com" not in clean_href and "instagram.com" not in clean_href:
                                        landing_page = clean_href
                                        break

                        domain = extract_clean_domain(landing_page)
                        if not domain or domain in MEGA_BRAND_DOMAINS or domain in seen_domains:
                            continue

                        # Extract page / brand name
                        lines = [l.strip() for l in card_text.split("\n") if l.strip()]
                        page_name = "Unknown Brand"
                        for idx, line in enumerate(lines):
                            if "Sponsored" in line and idx > 0:
                                page_name = lines[idx - 1]
                                break

                        product = extract_product_mention(card_text, page_name)
                        media_type = "VIDEO" if curr.locator("video").count() > 0 else "IMAGE"
                        dt, days_active = parse_start_date(card_text)

                        seen_domains.add(domain)
                        candidates.append({
                            "brand_name": page_name,
                            "domain": domain,
                            "landing_page": landing_page,
                            "product_name": product,
                            "ad_id": ad_id,
                            "media_type": media_type,
                            "days_active": days_active,
                            "card_text": card_text
                        })
                    except Exception:
                        continue

                print(f"   ↳ Found {len(candidates)} new candidate brand domains to enrich.")

                # High-speed concurrent email & firmographic enrichment
                def process_candidate(cand: Dict[str, Any]) -> Optional[Dict[str, Any]]:
                    dom = cand["domain"]
                    emails = crawl_brand_emails(dom)
                    if not emails:
                        return None
                    best_email = emails[0]
                    if best_email in seen_emails:
                        return None

                    # Enrich firmographics & location
                    info = enricher.enrich_company(dom, cand["brand_name"], ad_count=3)
                    
                    # Generate personalized pitch
                    ad_obj = {
                        "page_name": cand["brand_name"],
                        "product_name": cand["product_name"]
                    }
                    pitches = generate_free_ugc_pitch(ad_obj, info)

                    return {
                        "brand_name": info.get("company_name") or cand["brand_name"],
                        "best_contact_email": best_email,
                        "direct_emails": emails,
                        "website_domain": dom,
                        "product_name": cand["product_name"],
                        "ad_id": cand["ad_id"],
                        "media_type": cand["media_type"],
                        "days_active": cand["days_active"],
                        "employee_count": info.get("employee_count", "Unknown"),
                        "annual_revenue": info.get("annual_revenue", "Unknown"),
                        "estimated_monthly_ad_spend": info.get("ad_spend", {}).get("monthly_ad_spend_estimate", "$1,000 – $4,000/mo"),
                        "country": info.get("country", country),
                        "state": info.get("state", "Unknown"),
                        "city": info.get("city", "Unknown"),
                        "location": info.get("location", ""),
                        "schedule": info.get("schedule", {}),
                        "decision_maker": info.get("primary_contact", {}),
                        "cold_email_subject": pitches.get("subject_line", f"Quick video idea for {cand['brand_name']}"),
                        "cold_email_body": pitches.get("cold_email_body", ""),
                        "harvested_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                    }

                with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
                    futures = [executor.submit(process_candidate, c) for c in candidates]
                    for fut in concurrent.futures.as_completed(futures):
                        res = fut.result()
                        if res and res["best_contact_email"] not in seen_emails:
                            seen_emails.add(res["best_contact_email"])
                            verified_leads.append(res)
                            print(f"   ✨ [{len(verified_leads)}/{target_count}] Lead: [{res['brand_name']}] -> {res['best_contact_email']} | {res['schedule'].get('region_slot', '')}")
                            if len(verified_leads) >= target_count:
                                break

                # Save intermediate progress after every query
                save_prospects(verified_leads)

            except Exception as e:
                logger.error(f"Error scraping query '{query}': {e}")
                continue

        browser.close()

    print("\n" + "=" * 80)
    print(f"🎉 Harvest Complete! Total Verified Brand Leads: {len(verified_leads)}")
    print(f"📁 JSON: file://{OUTPUT_JSON}")
    print(f"📁 CSV:  file://{OUTPUT_CSV}")
    print("=" * 80)

    print_summary_table(verified_leads)


def print_summary_table(leads: List[Dict[str, Any]]):
    slots: Dict[str, List[Dict[str, Any]]] = {}
    for l in leads:
        slot_name = l.get("schedule", {}).get("region_slot", "Slot 2: US Eastern (Prime Evening Window)")
        slots.setdefault(slot_name, []).append(l)

    print("\n📅 CAMPAIGN GROUPING & SCHEDULING DISPATCH SLOTS:")
    print("-" * 80)
    for slot_name, slot_leads in sorted(slots.items()):
        sample = slot_leads[0].get("schedule", {})
        bst_time = sample.get("optimal_bst_window", "Evening")
        tz = sample.get("timezone", "EST")
        print(f"📍 {slot_name}")
        print(f"   • Brand Count:           {len(slot_leads)} brands")
        print(f"   • Recipient Local Time:   {sample.get('local_window', '09:00 AM – 11:30 AM')}")
        print(f"   • Send Window (BST):     {bst_time}")
        print(f"   • Target Timezone:       {tz}")
        print(f"   • Sample Brands:         {', '.join([b.get('brand_name', '') for b in slot_leads[:4]])}...")
        print("-" * 80)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Harvest 100 Verified Brand Emails with Timezone Scheduling")
    parser.add_argument("--limit", "-l", type=int, default=100, help="Target verified leads (default: 100)")
    args = parser.parse_args()
    harvest_campaign(target_count=args.limit)
