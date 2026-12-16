"""
On-Demand Online Presence Quick Audit (src/online_presence_audit.py)

Triggered ONLY when an inbound WhatsApp prospect shows genuine interest and
is actively talking (never wasted on cold non-responders).

Checks:
1. Whether the business has a real dedicated website (vs no website or social-only link).
2. If they have a website: lightweight HTTP inspection for concrete SEO, UX, and
   AI-search (ChatGPT / Google Maps) gaps (missing meta description, H1, mobile viewport,
   JSON-LD LocalBusiness schema, HTTPS, instant booking/chat widget, slow load).
3. Optional single Serper organic/maps visibility check to confirm whether they rank
   in the top 3 for their city + category.
"""

import logging
import os
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger("online_presence_audit")

SOCIAL_ONLY_DOMAINS = (
    "facebook.com", "fb.com", "instagram.com", "linktr.ee", "wa.me",
    "tiktok.com", "youtube.com", "twitter.com", "x.com", "yelp.com",
    "google.com", "maps.google.com", "goo.gl", "bit.ly",
)


def is_real_website(url: str) -> bool:
    """Returns True only if the URL points to a real dedicated website (not social-only)."""
    raw = str(url or "").strip()
    if not raw:
        return False
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urlparse(raw).netloc or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        if not host or "." not in host:
            return False
        return not any(host == dom or host.endswith("." + dom) for dom in SOCIAL_ONLY_DOMAINS)
    except Exception:
        return False


def _check_serper_top_ranking(company: str, category: str, city: str) -> Optional[Dict[str, Any]]:
    """Checks via 1 Serper query whether the business ranks in the top 3 for its city + category."""
    api_key = os.getenv("SERPER_API_KEY", "").strip()
    if not api_key or not company:
        return None
    query = f"best {category or 'clinic'} in {city or 'Dubai'}".strip()
    try:
        resp = requests.post(
            "https://google.serper.dev/maps",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "gl": "ae" if "dubai" in (city or "").lower() or "uae" in (city or "").lower() else "us", "hl": "en"},
            timeout=8,
        )
        if resp.status_code != 200:
            return None
        places = resp.json().get("places", []) or []
        comp_clean = re.sub(r"[^a-z0-9]+", "", company.lower())
        rank = None
        for idx, p in enumerate(places[:10], 1):
            t_clean = re.sub(r"[^a-z0-9]+", "", str(p.get("title") or "").lower())
            if comp_clean and t_clean and (comp_clean in t_clean or t_clean in comp_clean):
                rank = idx
                break
        return {
            "query": query,
            "maps_rank": rank,
            "in_top_3": rank is not None and rank <= 3,
        }
    except Exception as e:
        logger.debug(f"Serper ranking check skipped: {e}")
        return None


def _search_business_online_if_missing(company: str, city: str) -> str:
    """If no website URL is on file, does 1 quick Serper search to check if a real website exists."""
    api_key = os.getenv("SERPER_API_KEY", "").strip()
    if not api_key or not company:
        return ""
    try:
        resp = requests.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": f'"{company}" {city}'.strip(), "num": 5},
            timeout=8,
        )
        if resp.status_code != 200:
            return ""
        comp_tokens = [t for t in re.findall(r"[a-z0-9]+", company.lower()) if len(t) >= 3]
        for item in (resp.json().get("organic", []) or [])[:5]:
            link = str(item.get("link") or "")
            if not is_real_website(link):
                continue
            host = (urlparse(link).netloc or "").lower()
            title = str(item.get("title") or "").lower()
            if any(tok in host or tok in title for tok in comp_tokens[:2]):
                return link
    except Exception as e:
        logger.debug(f"Serper online presence search skipped: {e}")
    return ""


def run_online_presence_audit(
    company_name: str,
    website: str = "",
    city: str = "Dubai",
    category: str = "",
    check_rankings: bool = True,
    timeout: float = 6.0,
) -> Dict[str, Any]:
    """
    Performs a fast, factual online presence audit for an engaged WhatsApp lead.
    Returns structured findings + a concise plain-text summary for the AI chat brain.
    """
    company = (company_name or "").strip()
    site_url = (website or "").strip()

    if not is_real_website(site_url) and company:
        discovered = _search_business_online_if_missing(company, city)
        if discovered:
            site_url = discovered

    has_site = is_real_website(site_url)
    issues: List[str] = []
    strengths: List[str] = []

    if not has_site:
        issues.append("No dedicated business website found online")
        issues.append("Missing structured web presence that Google Maps & ChatGPT rely on for top recommendations")
    else:
        if "://" not in site_url:
            site_url = "https://" + site_url
        if site_url.lower().startswith("http://"):
            issues.append("Website is not forcing secure HTTPS")

        try:
            t0 = time.time()
            resp = requests.get(
                site_url,
                headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
                timeout=timeout,
                allow_redirects=True,
            )
            load_ms = int((time.time() - t0) * 1000)

            if resp.status_code >= 400:
                issues.append(f"Website returned HTTP {resp.status_code} error")
            else:
                html = resp.text[:350000]
                html_low = html.lower()
                soup = BeautifulSoup(html, "html.parser")

                if load_ms > 2500:
                    issues.append(f"Slow initial page load ({round(load_ms / 1000, 1)}s)")

                title_txt = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
                if len(title_txt) < 12:
                    issues.append("Missing or weak SEO page title")

                meta_desc = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
                desc_txt = (meta_desc.get("content") or "").strip() if meta_desc else ""
                if len(desc_txt) < 35:
                    issues.append("Missing or weak SEO meta description")

                h1 = soup.find("h1")
                if not h1 or not h1.get_text(strip=True):
                    issues.append("Missing primary H1 heading for Google & AI search indexing")

                viewport = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
                if not viewport:
                    issues.append("Missing mobile-friendly viewport setup")

                has_schema = "application/ld+json" in html_low or "schema.org" in html_low
                if not has_schema:
                    issues.append("Missing structured schema markup that ChatGPT and Google use to rank top local businesses")
                else:
                    strengths.append("Has basic structured markup")

                has_chat = any(k in html_low for k in ("tawk.to", "intercom", "crisp.chat", "livechat", "tidio", "drift", "hubspot", "zendesk"))
                has_booking = any(k in html_low for k in ("calendly", "fresha", "cliniko", "book online", "book-appointment", "schedule"))
                if not has_chat:
                    issues.append("No 24/7 AI chat widget to capture after-hours visitors")
                if not has_booking:
                    issues.append("No instant online booking flow on the homepage")

        except Exception as e:
            issues.append(f"Website was slow or unreachable during quick check ({type(e).__name__})")

    ranking_info = _check_serper_top_ranking(company, category, city) if (check_rankings and company) else None
    if ranking_info and not ranking_info.get("in_top_3"):
        r = ranking_info.get("maps_rank")
        if r:
            issues.append(f"Currently ranking #{r} (outside top 3) on Google Maps for '{ranking_info['query']}'")
        else:
            issues.append(f"Not showing in top Google Maps / AI recommendations for '{ranking_info['query']}'")

    if not issues and has_site:
        issues.append("Room to improve local SEO, AI/ChatGPT visibility, and instant 24/7 lead capture")

    segment = "has_website" if has_site else "no_website"
    top_issues = issues[:3]
    if has_site:
        summary = (
            f"Online presence check for {company or 'this business'} ({site_url}): "
            f"Website exists, spotted key gaps: {'; '.join(top_issues)}."
        )
    else:
        summary = (
            f"Online presence check for {company or 'this business'}: "
            f"No dedicated website found online — missing Google Maps & ChatGPT visibility."
        )

    return {
        "segment": segment,
        "has_website": has_site,
        "website_url": site_url if has_site else "",
        "issues": issues,
        "top_issues": top_issues,
        "strengths": strengths,
        "ranking_info": ranking_info,
        "summary": summary,
    }
