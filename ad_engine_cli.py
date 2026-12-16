#!/usr/bin/env python3
"""
Meta Ad Library Prospecting & Free UGC Video Client Acquisition Engine
Inspired by Diptimai Sahoo's 72-Hour UGC Video Agency Playbook ($900 Earned).
Scrapes active mid-tier eCom ads, auto-harvests public direct brand emails,
and crafts personalized 'Free First UGC Video' pitches with portfolio proof.
"""

import argparse
import csv
import datetime
import json
import logging
import os
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ad_library_scraper import MetaAdLibraryScraper
from src.ad_enricher import AdLeadEnricher
from src.ad_outreach_generator import generate_free_ugc_pitch

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("ad_engine_cli")


def run_pipeline(
    query: str,
    country: str = "US",
    media_type: str = "ALL",
    min_days: int = 0,
    limit: int = 5,
    portfolio_url: str = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link",
    headless: bool = True
):
    print("=" * 80)
    print("🚀 Launching Diptimai-Style AI UGC Meta Ads Acquisition Engine")
    print(f"🎯 Target Niche: '{query}' | Market: {country} | Media: {media_type} | Limit: {limit}")
    print(f"📂 Portfolio Asset Link: {portfolio_url}")
    print("=" * 80)

    scraper = MetaAdLibraryScraper(headless=headless, skip_mega_brands=True)
    enricher = AdLeadEnricher()

    # Step 1: Scrape qualified mid-tier ads
    print(f"\n[1/3] 🔍 Sourcing live mid-tier eCommerce ads (excluding Amazon, Sephora, dropshippers)...")
    ads = scraper.scrape_ads(
        query=query,
        country=country,
        media_type=media_type,
        min_days_running=min_days,
        limit=limit
    )

    if not ads:
        print("❌ No ads retrieved matching your criteria. Try adjusting the query or country.")
        return []

    print(f"✅ Found {len(ads)} qualified mid-tier ads.\n")

    # Step 2: Auto-harvest emails and synthesize the Free UGC Video pitch
    print(f"[2/3] ✉️  Harvesting direct brand emails and generating 'Free First Video' pitches...\n")
    processed_leads = []
    
    for i, ad in enumerate(ads, 1):
        brand = ad["page_name"]
        product = ad["product_name"]
        domain = ad.get("destination_domain")
        print(f"[{i}/{len(ads)}] 🏷️  Brand: [{brand}] | Product: '{product}' (Ad ID: {ad['ad_id']})")

        # Enrich firmographics and auto-crawl website contact emails
        firmographics = enricher.enrich_company(domain, brand, ad_count=ad["days_running"] // 10 + 1)
        best_email = firmographics.get("best_email")
        source = firmographics.get("email_source", "Not Found")
        
        if best_email:
            print(f"   ↳ 📧 Verified Email: {best_email} (Source: {source})")
        else:
            print(f"   ↳ ⚠️ Email not found on site, checking executive records...")

        contact = firmographics.get("primary_contact", {})
        if contact.get("name"):
            print(f"   ↳ 👤 Decision Maker: {contact.get('name')} ({contact.get('title')})")
            if contact.get("linkedin"):
                print(f"   ↳ 🔗 LinkedIn: {contact.get('linkedin')}")

        # Synthesize Diptimai-style 'Free First Video' Pitch
        pitch = generate_free_ugc_pitch(ad, firmographics, portfolio_url=portfolio_url)
        print(f"   ↳ 📝 Subject: \"{pitch['subject_line']}\"")

        lead_record = {
            "brand_name": brand,
            "product_name": product,
            "best_contact_email": best_email or "Need Manual Check",
            "email_source": source,
            "ad_id": ad["ad_id"],
            "media_type": ad["media_type"],
            "days_active": ad["days_running"],
            "website_domain": domain,
            "destination_url": ad["destination_url"],
            "library_url": ad["library_url"],
            "headcount": firmographics.get("employee_count", "Unknown"),
            "monthly_ad_spend": firmographics["ad_spend"]["monthly_ad_spend_estimate"],
            "decision_maker_name": contact.get("name"),
            "decision_maker_title": contact.get("title"),
            "decision_maker_linkedin": contact.get("linkedin"),
            "cold_email_subject": pitch["subject_line"],
            "cold_email_body": pitch["cold_email_body"],
            "whatsapp_message": pitch["whatsapp_message"]
        }
        processed_leads.append(lead_record)
        print()

    # Step 3: Export results to structured CSV & JSON
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(PROJECT_ROOT / "data", exist_ok=True)
    json_path = PROJECT_ROOT / "data" / f"ugc_prospects_{timestamp}.json"
    csv_path = PROJECT_ROOT / "data" / f"ugc_prospects_{timestamp}.csv"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(processed_leads, f, indent=2, ensure_ascii=False)

    if processed_leads:
        keys = list(processed_leads[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            writer.writerows(processed_leads)

    print("=" * 80)
    print(f"🎉 Lead Generation Complete! {len(processed_leads)} direct brand prospects saved.")
    print(f"📁 CSV Spreadsheet: {csv_path}")
    print(f"📁 JSON File:       {json_path}")
    print("=" * 80)

    return processed_leads


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI UGC Meta Ads Prospecting Engine (Diptimai Sahoo Workflow)")
    parser.add_argument("--query", "-q", type=str, default="skincare", help="eCom niche (e.g. skincare, beauty, jewelry, apparel, supplements)")
    parser.add_argument("--country", "-c", type=str, default="US", help="Target country code (US, GB, CA, AU)")
    parser.add_argument("--media-type", "-m", type=str, default="IMAGE", choices=["ALL", "IMAGE", "VIDEO"], help="Filter (IMAGE is ideal for pitching video upgrades)")
    parser.add_argument("--min-days", "-d", type=int, default=0, help="Min days active")
    parser.add_argument("--limit", "-l", type=int, default=3, help="Number of prospects to find")
    parser.add_argument("--portfolio", "-p", type=str, default="https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link", help="Your public Google Drive portfolio link")
    parser.add_argument("--headed", action="store_true", help="Run browser visibly")

    args = parser.parse_args()
    run_pipeline(
        query=args.query,
        country=args.country,
        media_type=args.media_type,
        min_days=args.min_days,
        limit=args.limit,
        portfolio_url=args.portfolio,
        headless=not args.headed
    )
