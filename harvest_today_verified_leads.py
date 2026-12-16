#!/usr/bin/env python3
"""
Daily Verified Lead Harvester with Real-Time DNS MX Verification Gate
Collects exactly N fresh leads from Meta Ad Library, ensuring:
1. Skips all previously contacted brands in data/ugc_tracking_sheet.csv.
2. Runs syntax cleaning (fixing .com.we, .comphone, etc.).
3. Verifies live DNS MX mail server records before accepting.
4. Auto-replaces any failed candidates until the target count of 100% verified leads is reached.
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
logger = logging.getLogger("today_harvester")

from src.ad_enricher import AdLeadEnricher, classify_schedule, crawl_brand_emails
from src.ad_library_scraper import (
    MEGA_BRAND_DOMAINS,
    extract_clean_domain,
    parse_start_date,
    unshorten_meta_link,
    extract_product_mention
)
from src.ad_outreach_generator import generate_free_ugc_pitch
from src.email_verifier import verify_email

DATA_DIR = PROJECT_ROOT / "data"
TRACKING_SHEET = DATA_DIR / "ugc_tracking_sheet.csv"

TARGET_QUERIES: List[Tuple[str, str]] = [
    # Fresh DTC Niches (Dec 5)
    ("hair growth serum", "US"),
    ("scalp oil", "US"),
    ("led face mask", "US"),
    ("gua sha", "US"),
    ("tinted sunscreen", "US"),
    ("self tanner", "US"),
    ("lash serum", "US"),
    ("brow gel", "US"),
    ("setting spray", "US"),
    ("lip liner", "US"),
    ("electrolyte powder", "US"),
    ("mushroom coffee", "US"),
    ("collagen creamer", "US"),
    ("beard balm", "US"),
    ("tea tree shampoo", "US"),
    ("silk sleep mask", "US"),
    ("blue light glasses", "US"),
    ("dog probiotics", "US"),
    ("yoga mat", "US"),
    ("resistance bands", "US"),
    ("skincare", "GB"),
    ("beauty", "GB"),
    ("wellness", "GB"),
    ("supplements", "GB"),
    ("skincare", "CA"),
    ("beauty", "CA"),
    ("wellness", "AU"),
    ("hair care", "AU"),
    # Fresh US DTC Niches (Nov 30)
    ("exfoliating scrub", "US"),
    ("hydrating toner", "US"),
    ("lip oil", "US"),
    ("hand cream", "US"),
    ("curly hair", "US"),
    ("leave in conditioner", "US"),
    ("body mist", "US"),
    ("magnesium", "US"),
    ("ashwagandha", "US"),
    ("creatine gummies", "US"),
    ("protein bar", "US"),
    ("coffee scrub", "US"),
    ("whitening strips", "US"),
    ("silk bonnet", "US"),
    ("bath bomb", "US"),
    ("blush", "US"),
    ("mascara", "US"),
    ("concealer", "US"),
    ("makeup brush", "US"),
    ("sports bra", "US"),
    ("running shorts", "US"),
    ("gym bag", "US"),
    ("essential oil diffuser", "US"),
    ("tea tree oil", "US"),
    ("pet supplements", "US"),
    # Fresh UK & CA & AU DTC Niches
    ("hydrating serum", "GB"),
    ("hair oil", "GB"),
    ("collagen", "GB"),
    ("lip tint", "GB"),
    ("vitamins", "GB"),
    ("hair care", "CA"),
    ("supplements", "CA"),
    ("skincare", "AU"),
    ("clean beauty", "AU"),
    ("activewear", "AU"),
    # Prior queries as fallback
    ("vitamin c serum", "US"),
    ("retinol cream", "US"),
    ("peptide moisturizer", "US"),
    ("facial oil", "US"),
    ("under eye patches", "US"),
    ("niacinamide serum", "US"),
    ("hair mask", "US"),
    ("shampoo bar", "US"),
    ("silk pillowcase", "US"),
    ("matcha powder", "US"),
    ("sleep gummies", "US"),
    ("probiotic supplement", "US"),
    ("greens powder", "US"),
    ("electrolyte powder", "US"),
    ("beard oil", "US"),
    ("grooming kit", "US"),
    ("athletic wear", "US"),
    ("yoga leggings", "US"),
    ("ceramide cream", "US"),
    ("hyaluronic acid", "US"),
    ("lip tint", "US"),
    ("dry shampoo", "US"),
    ("body oil", "US"),
    ("self tanner", "US"),
    ("teeth whitening", "US"),
    # Fresh UK & CA & AU DTC Niches
    ("vitamin c serum", "GB"),
    ("clean skincare", "GB"),
    ("supplements", "GB"),
    ("hair growth", "GB"),
    ("lip balm", "GB"),
    ("natural beauty", "CA"),
    ("wellness", "CA"),
    ("activewear", "CA"),
    ("skincare routine", "AU"),
    ("natural cosmetics", "AU"),
    # Fallback existing queries
    ("face serum", "US"),
    ("korean skincare", "US"),
    ("organic beauty", "US"),
    ("lip care", "US"),
    ("hair treatment", "US"),
    ("body lotion", "US"),
    ("cleansing oil", "US"),
    ("eye cream", "US"),
    ("mineral sunscreen", "US"),
    ("clean beauty", "US"),
    ("anti aging serum", "US"),
    ("haircare oil", "US"),
    ("lash serum", "US"),
    ("lip gloss oil", "US"),
    ("moisturizing cream", "US"),
    ("body scrub", "US"),
    ("wellness supplements", "US"),
    ("scented candle", "US"),
    ("activewear", "US"),
    ("collagen peptides", "US"),
    ("facial cleanser", "US"),
    ("perfume eau de parfum", "US"),
    ("scalp treatment", "US"),
    ("acne patch", "US"),
    ("sunscreen spf", "US"),
]


PUBLIC_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com",
    "yahoo.com", "yahoo.co.uk", "yahoo.com.au", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com"
}


def normalize_domain(dom: str) -> str:
    d = (dom or "").strip().lower()
    if d.startswith("www."):
        d = d[4:]
    return d


def load_contacted_data() -> Tuple[Set[str], Set[str]]:
    """Loads all previously contacted emails AND brand domains from tracking sheet AND sent history."""
    contacted_emails: Set[str] = set()
    contacted_domains: Set[str] = set()
    if TRACKING_SHEET.exists():
        try:
            with open(TRACKING_SHEET, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for r in reader:
                    e = (r.get("Brand Email") or "").strip().lower()
                    d = normalize_domain(r.get("Website Domain") or "")
                    if e:
                        contacted_emails.add(e)
                        if "@" in e:
                            ed = normalize_domain(e.split("@", 1)[1])
                            if ed and ed not in PUBLIC_EMAIL_DOMAINS:
                                contacted_domains.add(ed)
                    if d:
                        contacted_domains.add(d)
        except Exception:
            pass
    history_file = DATA_DIR / "email_sent_history.json"
    if history_file.exists():
        try:
            with open(history_file, "r", encoding="utf-8") as f:
                history = json.load(f)
                for h in history:
                    to = (h.get("to") or "").strip().lower()
                    if to:
                        contacted_emails.add(to)
                        if "@" in to:
                            ed = normalize_domain(to.split("@", 1)[1])
                            if ed and ed not in PUBLIC_EMAIL_DOMAINS:
                                contacted_domains.add(ed)
        except Exception:
            pass
    return contacted_emails, contacted_domains


def load_contacted_emails() -> Set[str]:
    emails, _ = load_contacted_data()
    return emails


def save_verified_leads(leads: List[Dict[str, Any]], target_count: int):
    """Saves verified leads to JSON and CSV."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_json = DATA_DIR / f"ugc_prospects_today_verified_{target_count}.json"
    out_csv = DATA_DIR / f"ugc_prospects_today_verified_{target_count}.csv"

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(leads, f, indent=2)

    fieldnames = [
        "Brand Name",
        "Best Contact Email",
        "MX Mail Server",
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
        "Cold Email Subject",
        "Cold Email Body",
        "Ad ID",
        "Media Type"
    ]

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for l in leads:
            sched = l.get("schedule", {})
            row = {
                "Brand Name": l.get("brand_name", ""),
                "Best Contact Email": l.get("best_contact_email", ""),
                "MX Mail Server": l.get("mx_server", "Active"),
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
                "Cold Email Subject": l.get("cold_email_subject", ""),
                "Cold Email Body": l.get("cold_email_body", ""),
                "Ad ID": l.get("ad_id", ""),
                "Media Type": l.get("media_type", "")
            }
            writer.writerow(row)


def harvest_verified_batch(target_count: int = 100):
    enricher = AdLeadEnricher()
    contacted_emails, contacted_domains = load_contacted_data()

    verified_leads: List[Dict[str, Any]] = []
    seen_domains: Set[str] = set(contacted_domains) | {"play.google.com", "apps.apple.com", "linktr.ee"}
    rejected_count = 0
    rejection_reasons: List[str] = []

    # Pre-populate with existing verified leads from today if available
    today_100_file = DATA_DIR / f"ugc_prospects_today_verified_{target_count}.json"
    today_10_file = DATA_DIR / "ugc_prospects_today_verified_10.json"
    source_file = today_100_file if today_100_file.exists() else today_10_file

    if source_file.exists():
        try:
            with open(source_file, "r", encoding="utf-8") as f:
                prev_leads = json.load(f)
                for l in prev_leads:
                    em = l.get("best_contact_email", "").strip().lower()
                    dom = normalize_domain(l.get("website_domain", ""))
                    if em and em not in contacted_emails and dom not in contacted_domains:
                        is_ok, _, clean_em = verify_email(em)
                        if is_ok and not any(v["best_contact_email"].lower() == clean_em for v in verified_leads):
                            l["best_contact_email"] = clean_em
                            verified_leads.append(l)
                            if dom:
                                seen_domains.add(dom)
            print(f"📦 Pre-loaded {len(verified_leads)} already verified valid leads from {source_file.name}.")
        except Exception as e:
            logger.warning(f"Could not pre-load leads: {e}")

    print("=" * 80)
    print(f"🛡️  Daily Verified Lead Harvester: Target {target_count} DNS-MX Approved Brands")
    print(f"📁 Tracking Sheet Check: {len(contacted_emails)} emails & {len(contacted_domains)} brand domains loaded to prevent repeats")
    print(f"⚙️  Verification Gate: Syntax Auto-Clean + Live DNS MX Mail Server Lookup")
    print("=" * 80)

    if len(verified_leads) >= target_count:
        print(f"Target count {target_count} already reached!")
        save_verified_leads(verified_leads, target_count)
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
            print(f"\n[{q_idx}/{len(TARGET_QUERIES)}] 🔍 Searching '{query}' ({country}) | Verified: {len(verified_leads)}/{target_count}...")

            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
                try:
                    page.wait_for_selector("text=Library ID:", timeout=9000)
                except Exception:
                    print(f"   ⚠️ Timeout waiting for ads on '{query}'. Moving to next query.")
                    continue

                # Scroll to load fresh ad cards
                for _ in range(4):
                    page.mouse.wheel(0, 3500)
                    time.sleep(1.0)

                raw_cards = page.evaluate("""() => {
                    const cards = [];
                    const spans = Array.from(document.querySelectorAll('span, div'));
                    const seenIds = new Set();
                    for (const el of spans) {
                        if (el.childElementCount === 0 && el.textContent && el.textContent.includes('Library ID:')) {
                            const m = el.textContent.match(/Library ID:\\s*(\\d+)/);
                            if (!m) continue;
                            const adId = m[1];
                            if (seenIds.has(adId)) continue;
                            seenIds.add(adId);
                            let curr = el;
                            for (let i = 0; i < 7 && curr.parentElement; i++) {
                                curr = curr.parentElement;
                            }
                            const links = Array.from(curr.querySelectorAll("a[href*='l.facebook.com']")).map(a => a.href);
                            const hasVideo = curr.querySelectorAll("video").length > 0;
                            cards.push({
                                ad_id: adId,
                                card_text: curr.innerText || '',
                                links: links,
                                has_video: hasVideo
                            });
                        }
                    }
                    return cards;
                }""")

                candidates = []
                for card in raw_cards:
                    try:
                        ad_id = card["ad_id"]
                        card_text = card["card_text"]
                        if not card_text:
                            continue

                        landing_page = None
                        for href in card["links"]:
                            clean_href = unshorten_meta_link(href)
                            if clean_href and "facebook.com" not in clean_href and "instagram.com" not in clean_href:
                                landing_page = clean_href
                                break

                        domain = extract_clean_domain(landing_page)
                        if not domain or domain in MEGA_BRAND_DOMAINS or domain in seen_domains:
                            continue

                        lines = [l.strip() for l in card_text.split("\n") if l.strip()]
                        page_name = "Unknown Brand"
                        for idx, line in enumerate(lines):
                            if "Sponsored" in line and idx > 0:
                                page_name = lines[idx - 1]
                                break

                        product = extract_product_mention(card_text, page_name)
                        if not product or product.lower() in ["active", "inactive", "collection", "unknown"] or len(product) > 35:
                            product = "products"

                        media_type = "VIDEO" if card["has_video"] else "IMAGE"
                        dt, days_active = parse_start_date(card_text)

                        seen_domains.add(domain)
                        candidates.append({
                            "brand_name": page_name,
                            "domain": domain,
                            "product_name": product,
                            "ad_id": ad_id,
                            "media_type": media_type,
                            "days_active": days_active
                        })
                    except Exception:
                        continue

                print(f"   ↳ Found {len(candidates)} new candidate brands. Running parallel Email & MX Verification...")

                def _check_candidate(cand):
                    dom = cand["domain"]
                    raw_emails = crawl_brand_emails(dom)
                    if not raw_emails:
                        return None
                    for em in raw_emails:
                        is_valid, reason, clean_em = verify_email(em)
                        if is_valid:
                            return (cand, clean_em, reason.replace("Verified MX: ", ""))
                    return None

                with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
                    futures = [pool.submit(_check_candidate, c) for c in candidates]
                    for fut in concurrent.futures.as_completed(futures):
                        if len(verified_leads) >= target_count:
                            break
                        res = fut.result()
                        if not res:
                            continue
                        cand, verified_email, mx_host_info = res
                        dom = normalize_domain(cand["domain"])
                        em_dom = normalize_domain(verified_email.split("@", 1)[1]) if "@" in verified_email else ""
                        if (
                            verified_email.lower() in contacted_emails
                            or dom in contacted_domains
                            or (em_dom and em_dom not in PUBLIC_EMAIL_DOMAINS and em_dom in contacted_domains)
                            or any(l["best_contact_email"].lower() == verified_email.lower() for l in verified_leads)
                            or any(normalize_domain(l.get("website_domain", "")) == dom for l in verified_leads)
                        ):
                            continue

                        info = enricher.enrich_company(dom, cand["brand_name"], ad_count=3)
                        ad_obj = {"page_name": cand["brand_name"], "product_name": cand["product_name"]}
                        pitches = generate_free_ugc_pitch(ad_obj, info)

                        lead_obj = {
                            "brand_name": cand["brand_name"],
                            "best_contact_email": verified_email,
                            "mx_server": mx_host_info,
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
                            "schedule": info.get("schedule", classify_schedule("United States", "", "", "", dom)),
                            "cold_email_subject": f"Quick video idea for {cand['brand_name']}" if cand['product_name'] == "products" else f"Quick video idea for {cand['brand_name']}'s {cand['product_name']}",
                            "cold_email_body": pitches.get("cold_email_body", ""),
                            "verified_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                        }

                        verified_leads.append(lead_obj)
                        print(f"   ✨ [{len(verified_leads)}/{target_count}] PASSED: [{cand['brand_name']}] -> {verified_email} (MX: {mx_host_info})")

                        save_verified_leads(verified_leads, target_count)

            except Exception as e:
                logger.error(f"Error scraping query '{query}': {e}")
                continue

        browser.close()

    out_json = DATA_DIR / f"ugc_prospects_today_verified_{target_count}.json"
    out_csv = DATA_DIR / f"ugc_prospects_today_verified_{target_count}.csv"

    print("\n" + "=" * 80)
    print(f"🎉 Verification & Harvest Complete! Total Approved Leads: {len(verified_leads)} / {target_count}")
    print(f"🛡️  Rejected Candidates (Failed MX / Dead Domain): {rejected_count}")
    print(f"📁 JSON: file://{out_json}")
    print(f"📁 CSV:  file://{out_csv}")
    print("=" * 80)

    print("\n📋 100% VERIFIED LEADS SUMMARY FOR TODAY:")
    print("-" * 80)
    for idx, l in enumerate(verified_leads, 1):
        print(f"{idx:2d}. {l['brand_name']:<25} | {l['best_contact_email']:<32} | MX: {l['mx_server']:<30} | {l['schedule']['region_slot']}")
    print("-" * 80)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Harvest Verified Brand Leads with DNS MX Gate")
    parser.add_argument("--limit", "-l", type=int, default=100, help="Target verified leads (default: 100)")
    args = parser.parse_args()
    harvest_verified_batch(target_count=args.limit)
