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

load_dotenv()
logger = logging.getLogger("ad_enricher")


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

    # Priority sort: partnerships / collabs / founder > hello / contact / info > support / help
    def email_priority(email: str) -> int:
        if any(email.startswith(p) for p in ["partnerships", "collabs", "marketing", "founder", "ceo"]):
            return 1
        if any(email.startswith(p) for p in ["hello", "contact", "info", "team"]):
            return 2
        if any(email.startswith(p) for p in ["support", "help", "care"]):
            return 3
        return 4

    return sorted(list(found_emails), key=email_priority)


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

        return result


if __name__ == "__main__":
    enricher = AdLeadEnricher()
    info = enricher.enrich_company("tarujskincare.com", "Taruj Skincare", ad_count=3)
    print(json.dumps(info, indent=2))
