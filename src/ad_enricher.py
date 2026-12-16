"""
Ad Lead & Company Firmographic Enrichment Module
Enriches advertisers with direct brand emails, company size, estimated annual revenue,
estimated ad spend, and key decision makers (CEO, Founder, CMO) using Apollo.io,
Google Serper, and real-time website contact page crawling.
"""

import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_verifier import verify_email

load_dotenv()
logger = logging.getLogger("ad_enricher")


def classify_schedule(country: Optional[str], state: Optional[str], city: Optional[str], raw_address: Optional[str], domain: Optional[str]) -> Dict[str, Any]:
    """
    Classifies company location into an actionable sending timezone & scheduling slot.
    Calculates recipient local time and optimal dispatch window in Bangladesh Time (BST, UTC+6).
    """
    country_str = (country or "").strip().upper()
    state_str = (state or "").strip().upper()
    city_str = (city or "").strip().upper()
    raw_str = (raw_address or "").strip().upper()
    domain_str = (domain or "").strip().lower()

    # 1. UK / Europe
    if any(c in country_str for c in ["UNITED KINGDOM", "UK", "ENGLAND", "GREAT BRITAIN", "IRELAND", "GERMANY", "FRANCE", "NETHERLANDS", "SWEDEN", "SPAIN", "ITALY"]) or domain_str.endswith((".uk", ".co.uk", ".de", ".fr", ".ie")):
        return {
            "region_slot": "Slot 1: UK / Europe (Prime Afternoon Window)",
            "timezone": "Europe/London (GMT/CET)",
            "local_window": "09:00 AM – 12:00 PM Local",
            "optimal_bst_window": "03:00 PM – 06:30 PM BST (Current window)",
            "slot_id": "UK_EUROPE",
            "sort_order": 1
        }

    # 2. Canada
    if country_str in ["CANADA", "CA"] or domain_str.endswith(".ca"):
        if any(p in state_str or p in raw_str for p in ["BC", "BRITISH COLUMBIA", "VANCOUVER"]):
            return {
                "region_slot": "Slot 5: US & Canada Pacific (Late Night Window)",
                "timezone": "America/Vancouver (PST)",
                "local_window": "09:00 AM – 11:30 AM PST",
                "optimal_bst_window": "11:00 PM – 01:30 AM BST (Tonight)",
                "slot_id": "PACIFIC",
                "sort_order": 5
            }
        else:
            return {
                "region_slot": "Slot 2: US & Canada Eastern (Prime Evening Window)",
                "timezone": "America/Toronto (EST)",
                "local_window": "09:00 AM – 11:30 AM EST",
                "optimal_bst_window": "08:00 PM – 10:30 PM BST (Tonight)",
                "slot_id": "EASTERN",
                "sort_order": 2
            }

    # 3. Australia / New Zealand
    if country_str in ["AUSTRALIA", "NEW ZEALAND", "AU", "NZ"] or domain_str.endswith((".au", ".com.au", ".nz")):
        return {
            "region_slot": "Slot 6: Australia / NZ (Early Morning Window)",
            "timezone": "Australia/Sydney (AEST)",
            "local_window": "09:00 AM – 11:30 AM AEST",
            "optimal_bst_window": "05:00 AM – 07:30 AM BST (Tomorrow Morning)",
            "slot_id": "AUSTRALIA",
            "sort_order": 6
        }

    # 4. US Regions
    pacific_exact = {"CA", "WA", "OR"}
    pacific_words = ["CALIFORNIA", "WASHINGTON", "OREGON", "LOS ANGELES", "SAN FRANCISCO", "SEATTLE", "PORTLAND", "SAN DIEGO"]
    if state_str in pacific_exact or any(w in state_str or w in city_str or w in raw_str for w in pacific_words):
        return {
            "region_slot": "Slot 5: US Pacific (Late Night Window)",
            "timezone": "America/Los_Angeles (PST)",
            "local_window": "09:00 AM – 11:30 AM PST",
            "optimal_bst_window": "11:00 PM – 01:30 AM BST (Tonight)",
            "slot_id": "PACIFIC",
            "sort_order": 5
        }

    mountain_exact = {"CO", "AZ", "UT", "NM", "NV", "ID", "MT", "WY"}
    mountain_words = ["COLORADO", "ARIZONA", "UTAH", "NEW MEXICO", "NEVADA", "IDAHO", "MONTANA", "WYOMING", "DENVER", "PHOENIX", "SALT LAKE", "LAS VEGAS"]
    if state_str in mountain_exact or any(w in state_str or w in city_str or w in raw_str for w in mountain_words):
        return {
            "region_slot": "Slot 4: US Mountain (Night Window)",
            "timezone": "America/Denver (MST)",
            "local_window": "09:00 AM – 11:30 AM MST",
            "optimal_bst_window": "10:00 PM – 12:30 AM BST (Tonight)",
            "slot_id": "MOUNTAIN",
            "sort_order": 4
        }

    central_exact = {"TX", "IL", "MO", "TN", "MN", "WI", "AL", "LA", "OK", "KS", "IA", "MS", "AR", "NE", "ND", "SD"}
    central_words = ["TEXAS", "ILLINOIS", "MISSOURI", "TENNESSEE", "MINNESOTA", "WISCONSIN", "ALABAMA", "LOUISIANA", "OKLAHOMA", "KANSAS", "IOWA", "CHICAGO", "HOUSTON", "DALLAS", "AUSTIN", "NASHVILLE", "MINNEAPOLIS"]
    if state_str in central_exact or any(w in state_str or w in city_str or w in raw_str for w in central_words):
        return {
            "region_slot": "Slot 3: US Central (Evening Window)",
            "timezone": "America/Chicago (CST)",
            "local_window": "09:00 AM – 11:30 AM CST",
            "optimal_bst_window": "09:00 PM – 11:30 PM BST (Tonight)",
            "slot_id": "CENTRAL",
            "sort_order": 3
        }

    # Default to US Eastern (covers NY, FL, GA, NC, SC, VA, PA, MA, NJ, etc. and general US advertisers)
    return {
        "region_slot": "Slot 2: US Eastern (Prime Evening Window)",
        "timezone": "America/New_York (EST)",
        "local_window": "09:00 AM – 11:30 AM EST",
        "optimal_bst_window": "08:00 PM – 10:30 PM BST (Tonight)",
        "slot_id": "EASTERN",
        "sort_order": 2
    }


def crawl_brand_emails(domain: str) -> List[str]:
    """
    Crawls brand website root and /contact /about pages to extract public contact emails.
    """
    if not domain:
        return []
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    found_emails: Set[str] = set()

    paths = ["", "/pages/contact", "/contact", "/pages/contact-us", "/about-us", "/pages/about"]
    for path in paths:
        url = f"https://{domain}{path}"
        try:
            r = requests.get(url, timeout=3, headers=headers)
            if r.status_code == 200:
                matches = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", r.text)
                for m in matches:
                    clean = m.lower().strip()
                    # Filter junk extensions & dummy services
                    if not any(clean.endswith(x) for x in [".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".css", ".js", ".mp4"]):
                        if not any(ign in clean for ign in ["sentry", "wix", "example", "domain", "shopify", "cloudflare", "w3.org", "schema.org"]):
                            found_emails.add(clean)
            if found_emails and path in ("/pages/contact", "/contact"):
                break
        except Exception:
            continue

    verified_emails: Set[str] = set()
    for raw_em in found_emails:
        is_valid, reason, clean_em = verify_email(raw_em)
        if is_valid:
            verified_emails.add(clean_em)
        else:
            logger.debug(f"Filtered out invalid email '{raw_em}': {reason}")

    # Priority sort: partnerships / collabs / founder > hello / contact / info > support / help
    def email_priority(email: str) -> int:
        if any(email.startswith(p) for p in ["partnerships", "collabs", "marketing", "founder", "ceo"]):
            return 1
        if any(email.startswith(p) for p in ["hello", "contact", "info", "team"]):
            return 2
        if any(email.startswith(p) for p in ["support", "help", "care"]):
            return 3
        return 4

    return sorted(list(verified_emails), key=email_priority)


def calculate_estimated_ad_spend(active_ads_count: int) -> Dict[str, Any]:
    """Estimates monthly ad spend bracket."""
    count = max(1, active_ads_count)
    if count >= 30:
        monthly_spend = "$50,000 – $150,000+/mo"
        bracket = "Enterprise Scaler"
    elif count >= 10:
        monthly_spend = "$15,000 – $45,000/mo"
        bracket = "High Growth"
    elif count >= 4:
        monthly_spend = "$4,000 – $12,000/mo"
        bracket = "Active Consistent Spender"
    else:
        monthly_spend = "$1,000 – $3,500/mo"
        bracket = "Early Stage / Testing"

    return {
        "monthly_ad_spend_estimate": monthly_spend,
        "spender_bracket": bracket,
        "ad_count_analyzed": count
    }


class AdLeadEnricher:
    """Enriches company data using Apollo, Serper, and Website Contact Crawling."""

    def __init__(self):
        self.apollo_key = os.getenv("APOLLO_API_KEY")
        self.serper_key = os.getenv("SERPER_API_KEY")

    def enrich_company(self, domain: Optional[str], brand_name: str, ad_count: int = 1) -> Dict[str, Any]:
        """
        Enriches organization details, verified website emails, revenue, headcount, and decision makers.
        """
        result = {
            "company_name": brand_name,
            "domain": domain,
            "employee_count": "Unknown",
            "annual_revenue": "Unknown",
            "industry": "Unknown",
            "location": "Unknown",
            "phone": None,
            "direct_brand_emails": [],
            "best_email": None,
            "email_source": None,
            "ad_spend": calculate_estimated_ad_spend(ad_count),
            "decision_makers": [],
            "primary_contact": {
                "name": None,
                "title": None,
                "linkedin": None,
                "email": None
            }
        }

        # 1. Real-Time Website Email Harvesting (Diptimai Strategy)
        if domain:
            direct_emails = crawl_brand_emails(domain)
            result["direct_brand_emails"] = direct_emails
            if direct_emails:
                result["best_email"] = direct_emails[0]
                result["email_source"] = "Direct Website / Contact Page"
                logger.info(f"Harvested direct brand email for {domain}: {result['best_email']}")

        # 2. Apollo Organization Firmographics
        if domain and self.apollo_key:
            try:
                headers = {"X-Api-Key": self.apollo_key, "Content-Type": "application/json"}
                resp = requests.get(
                    "https://api.apollo.io/api/v1/organizations/enrich",
                    headers=headers,
                    params={"domain": domain},
                    timeout=5
                )
                if resp.status_code == 200:
                    org = resp.json().get("organization", {})
                    if org:
                        result["company_name"] = org.get("name") or brand_name
                        result["employee_count"] = org.get("estimated_num_employees") or "Unknown"
                        result["annual_revenue"] = org.get("annual_revenue_printed") or "Unknown"
                        result["industry"] = org.get("industry") or "Unknown"
                        result["location"] = org.get("raw_address") or f"{org.get('city', '')}, {org.get('country', '')}".strip(", ")
                        if org.get("phone"):
                            result["phone"] = org.get("phone")
            except Exception as e:
                logger.debug(f"Apollo enrichment error for {domain}: {e}")

        # 3. Serper Decision Maker Lookup (CEO / Founder LinkedIn)
        lookup_name = result["company_name"] or brand_name
        if self.serper_key and lookup_name:
            try:
                serper_headers = {"X-API-KEY": self.serper_key, "Content-Type": "application/json"}
                query = f'site:linkedin.com/in "{lookup_name}" (CEO OR Founder OR "Managing Director" OR Owner OR "Chief Marketing Officer")'
                resp = requests.post(
                    "https://google.serper.dev/search",
                    headers=serper_headers,
                    json={"q": query, "num": 3},
                    timeout=5
                )
                if resp.status_code == 200:
                    for res in resp.json().get("organic", []):
                        raw_title = res.get("title", "")
                        link = res.get("link", "")
                        parts = re.split(r"[-–|]", raw_title)
                        person_name = parts[0].strip() if len(parts) > 0 else "Decision Maker"
                        person_title = parts[1].strip() if len(parts) > 1 else "Executive"

                        contact = {
                            "name": person_name,
                            "title": person_title,
                            "linkedin": link,
                            "email": None
                        }
                        result["decision_makers"].append(contact)

                    if result["decision_makers"]:
                        result["primary_contact"] = result["decision_makers"][0]
            except Exception as e:
                logger.debug(f"Serper executive lookup error: {e}")

        # 4. If no website email was found, fallback to CEO pattern email
        if not result["best_email"] and domain and result["primary_contact"]["name"]:
            full_name = result["primary_contact"]["name"]
            name_parts = full_name.lower().split()
            if len(name_parts) >= 2:
                first, last = name_parts[0], name_parts[-1]
                first = re.sub(r"[^a-z]", "", first)
                last = re.sub(r"[^a-z]", "", last)
                result["best_email"] = f"{first}@{domain}"
                result["email_source"] = "Executive Pattern Match"
                result["primary_contact"]["likely_email"] = f"{first}@{domain}"

        # 5. Location & Timezone Scheduling Classification
        c_country = org.get("country") if "org" in locals() and org else None
        c_state = org.get("state") if "org" in locals() and org else None
        c_city = org.get("city") if "org" in locals() and org else None
        c_raw = org.get("raw_address") if "org" in locals() and org else None

        result["country"] = c_country or "United States"
        result["state"] = c_state or "Unknown"
        result["city"] = c_city or "Unknown"
        result["schedule"] = classify_schedule(c_country, c_state, c_city, c_raw, domain)

        return result


if __name__ == "__main__":
    enricher = AdLeadEnricher()
    info = enricher.enrich_company("tarujskincare.com", "Taruj Skincare", ad_count=3)
    print(json.dumps(info, indent=2))
