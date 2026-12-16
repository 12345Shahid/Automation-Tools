"""
Careful Google Maps (Serper) Lead Harvester, Website Enricher & Personalized Opener
(src/lead_harvester.py)

1. Queries Serper Google Maps API (`https://google.serper.dev/maps`) with pagination
   and smart district expansion across market-researched presets.
2. Enriches each business from its website (lightweight HTTP GET) to extract:
   - Direct WhatsApp links (wa.me / api.whatsapp.com)
   - Additional mobile tel: numbers (crucial when Google Maps only shows a landline)
   - Public contact emails & Instagram/Facebook/LinkedIn handles
   - Website conversion signals (WhatsApp widget, online booking, live chat, headline)
3. Generates concise, human, personalized WhatsApp openers grounded in harvested data.
"""

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import phonenumbers
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from phonenumbers import PhoneNumberFormat, PhoneNumberType

from src.lead_store import make_lead_id
from src.online_presence_audit import is_real_website

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv()

logger = logging.getLogger("lead_harvester")

SERPER_MAPS_URL = "https://google.serper.dev/maps"
SERPER_PLACES_URL = "https://google.serper.dev/places"

# Market-researched target presets tailored to WhatsApp AI + Lead Reactivation offers
MARKET_PRESETS: Dict[str, Dict[str, Any]] = {
    "dubai_dental": {
        "label": "UAE Cosmetic, Dental & Aesthetic Clinics (Dubai / Abu Dhabi / Sharjah) — #1 Overall Best",
        "industry": "Dental & Aesthetic Clinics",
        "location": "Dubai, UAE",
        "country": "AE",
        "gl": "ae",
        "queries": [
            "cosmetic dental clinic in Dubai",
            "dental implants clinic in Dubai Marina",
            "veneers dental clinic in Business Bay Dubai",
            "aesthetic dental clinic in Jumeirah Dubai",
            "dental clinic in Downtown Dubai",
            "dental clinic in Al Barsha Dubai",
            "dental clinic in Deira Dubai",
            "dental clinic in Bur Dubai",
            "dental clinic in JVC Dubai",
            "dental clinic in Al Nahda Dubai",
            "dental clinic in International City Dubai",
            "dental clinic in Karama Dubai",
            "aesthetic medical clinic in Dubai",
            "dermatology clinic in Dubai",
            "laser skin clinic in Dubai",
            "dental clinic in Sharjah",
            "cosmetic dental clinic in Sharjah",
            "dental clinic in Abu Dhabi",
            "cosmetic dentist in Abu Dhabi",
            "aesthetic clinic in Abu Dhabi",
        ],
        "service_label": "implant, veneer, and clinic consultation inquiries",
    },
    "dubai_aesthetics": {
        "label": "Dubai Aesthetic & Dermatology Clinics (UAE)",
        "industry": "Aesthetic & Medical Dermatology Clinics",
        "location": "Dubai, UAE",
        "country": "AE",
        "gl": "ae",
        "queries": [
            "aesthetic clinic in Dubai",
            "dermatology clinic in Jumeirah Dubai",
            "laser skin clinic in Dubai Marina",
            "cosmetic medical clinic in Business Bay Dubai",
        ],
        "service_label": "aesthetic and skin consultation inquiries",
    },
    "dubai_realestate": {
        "label": "Dubai Real Estate Agencies (UAE) — #2 Runner-Up",
        "industry": "Real Estate Agencies",
        "location": "Dubai, UAE",
        "country": "AE",
        "gl": "ae",
        "queries": [
            "real estate agency in Business Bay Dubai",
            "real estate agency in Dubai Marina",
            "luxury real estate broker in Downtown Dubai",
            "property agency in JVC Dubai",
        ],
        "service_label": "buyer and off-plan viewing inquiries",
    },
    "uk_dental": {
        "label": "London Private Cosmetic Dental Clinics (UK) — Top Western Market",
        "industry": "Private Cosmetic Dental Clinics",
        "location": "London, UK",
        "country": "GB",
        "gl": "gb",
        "queries": [
            "private cosmetic dentist in London",
            "dental implants clinic in Kensington London",
            "invisalign dental clinic in Canary Wharf London",
            "aesthetic dental clinic in Manchester",
        ],
        "service_label": "private implant, Invisalign, and cosmetic dental inquiries",
    },
    "texas_roofers": {
        "label": "Roofing Contractors in Texas (USA — Lower WhatsApp Hit Rate)",
        "industry": "Roofing Contractors",
        "location": "Dallas, TX",
        "country": "US",
        "gl": "us",
        "queries": [
            "roofing contractor in Dallas TX",
            "roofing company in Austin TX",
            "roofing contractor in Houston TX",
        ],
        "service_label": "roof inspection and replacement estimates",
    },
}

DEFAULT_PRESET = "dubai_dental"

COUNTRY_HINTS: List[Tuple[Tuple[str, ...], str, str]] = [
    (("dubai", "abu dhabi", "sharjah", "uae", "united arab emirates", "emirates"), "AE", "ae"),
    (("london", "manchester", "birmingham", "leeds", "uk", "united kingdom", "england"), "GB", "gb"),
    (("doha", "qatar"), "QA", "qa"),
    (("riyadh", "jeddah", "saudi", "ksa"), "SA", "sa"),
    (("singapore",), "SG", "sg"),
    (("dhaka", "chittagong", "bangladesh"), "BD", "bd"),
    (("sydney", "melbourne", "australia"), "AU", "au"),
    (("toronto", "vancouver", "canada"), "CA", "ca"),
    (("texas", "dallas", "houston", "austin", "miami", "new york", "usa", "united states", ", tx", ", fl", ", ca"), "US", "us"),
]

JUNK_EMAIL_DOMAINS = {
    "example.com", "domain.com", "email.com", "sentry.io", "wixpress.com",
    "wordpress.org", "w3.org", "schema.org", "googleapis.com", "gstatic.com",
    "cloudflare.com", "facebook.com", "instagram.com", "twitter.com",
    "googletagmanager.com", "doubleclick.net",
}
JUNK_EMAIL_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js", ".woff", ".woff2")

BOOKING_KEYWORDS = (
    "calendly.com", "fresha.com", "cliniko.com", "doctolib", "practo",
    "acuityscheduling", "zocdoc", "setmore", "square.site", "book-appointment",
    "book appointment", "book online", "schedule appointment", "online booking",
)
LIVE_CHAT_KEYWORDS = (
    "tawk.to", "intercom.io", "crisp.chat", "drift.com", "livechatinc",
    "zendesk.com/embeddable", "hubspot.com/conversations", "tidio.co", "freshchat",
)


def infer_country_and_gl(location: str, fallback_country: str = "AE") -> Tuple[str, str]:
    loc_low = (location or "").lower()
    for tokens, iso_code, gl_code in COUNTRY_HINTS:
        if any(tok in loc_low for tok in tokens):
            return iso_code, gl_code
    return fallback_country.upper(), fallback_country.lower()


def clean_company_name(raw_name: str) -> str:
    """Strips legal suffixes and keyword-stuffed SEO tails for natural outreach."""
    if not raw_name:
        return "Business"
    name = re.sub(r"\s*\(.*?\)", "", raw_name)
    name = re.sub(r"\s*\|\s*.*$", "", name)
    name = re.sub(r"\s*[-–—]\s*(Best|Top|Premier|24/7|Dubai|Abu Dhabi|London|Dallas|Al\s+\w+|Business Bay|Jumeirah|Marina).*$", "", name, flags=re.I)
    name = re.sub(r",?\s*\b(L\.?L\.?C\.?|Inc\.?|Corp\.?|Ltd\.?|Limited|Co\.?|P\.?L\.?C\.?)\b\.?", "", name, flags=re.I)
    name = re.sub(r"\s{2,}", " ", name).strip(" -–—,")
    return name or raw_name.strip()


def normalize_phone_e164(raw_phone: str, default_country: str = "AE") -> Tuple[str, str, bool]:
    """
    Normalizes a phone string into E.164 format and classifies line type.
    Returns (e164, phone_type_label, is_mobile_likely).
    """
    if not raw_phone:
        return "", "UNKNOWN", False
    cleaned = re.split(r"(?:ext|x|#)\s*\d+", str(raw_phone).strip(), flags=re.I)[0].strip()
    cleaned = re.sub(r"[^\d+]", "", cleaned)
    if not cleaned:
        return "", "UNKNOWN", False

    # Handle bare international digits without '+' (e.g., wa.me/971566643427)
    candidates = [cleaned]
    if not cleaned.startswith("+") and len(cleaned) >= 10:
        candidates.append("+" + cleaned)

    for cand in candidates:
        try:
            parsed = phonenumbers.parse(cand, default_country.upper())
            if not phonenumbers.is_possible_number(parsed):
                continue
            if not phonenumbers.is_valid_number(parsed):
                continue
            e164 = phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
            ptype_code = phonenumbers.number_type(parsed)
            type_map = {
                PhoneNumberType.MOBILE: "MOBILE",
                PhoneNumberType.FIXED_LINE_OR_MOBILE: "MOBILE_OR_LANDLINE",
                PhoneNumberType.FIXED_LINE: "LANDLINE",
                PhoneNumberType.VOIP: "VOIP",
                PhoneNumberType.TOLL_FREE: "TOLL_FREE",
            }
            label = type_map.get(ptype_code, "OTHER")
            is_mobile = label in ("MOBILE", "MOBILE_OR_LANDLINE")
            return e164, label, is_mobile
        except Exception:
            continue

    return "", "INVALID", False


def _extract_from_html(html: str, page_url: str, default_country: str) -> Dict[str, Any]:
    """Parses HTML text for WhatsApp links, mobile tel: links, emails, socials, and conversion signals."""
    wa_phones: List[str] = []
    tel_mobiles: List[str] = []
    tel_others: List[str] = []
    emails: List[str] = []
    instagram = ""
    facebook = ""
    linkedin = ""

    # 1. Direct WhatsApp links (goldmine for WhatsApp outreach)
    wa_patterns = [
        r"(?:https?://)?(?:api\.whatsapp\.com/send/?\?[^\s\"'<>]*?phone=|wa\.me/|whatsapp\.com/send/?\?[^\s\"'<>]*?phone=)(\+?\d[\d\s\-]{7,18})",
        r"whatsapp://send\?[^\s\"'<>]*?phone=(\+?\d[\d\s\-]{7,18})",
    ]
    for pat in wa_patterns:
        for m in re.findall(pat, html, flags=re.I):
            e164, _, _ = normalize_phone_e164(m, default_country=default_country)
            if e164 and e164 not in wa_phones:
                wa_phones.append(e164)

    soup = BeautifulSoup(html, "html.parser")

    # 2. Scan anchor tags for tel:, mailto:, and social handles
    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        href_low = href.lower()

        if href_low.startswith("tel:"):
            raw_tel = href[4:].split("?")[0]
            e164, _, is_mob = normalize_phone_e164(raw_tel, default_country=default_country)
            if e164:
                if is_mob and e164 not in tel_mobiles:
                    tel_mobiles.append(e164)
                elif not is_mob and e164 not in tel_others:
                    tel_others.append(e164)
        elif href_low.startswith("mailto:"):
            raw_em = href[7:].split("?")[0].strip().lower()
            if raw_em and "@" in raw_em:
                emails.append(raw_em)
        elif "instagram.com/" in href_low and not instagram:
            if not any(skip in href_low for skip in ("/p/", "/reel/", "/explore/", "sharer")):
                instagram = href.split("?")[0].rstrip("/")
        elif "facebook.com/" in href_low and not facebook:
            if not any(skip in href_low for skip in ("sharer", "share.php", "/plugins/")):
                facebook = href.split("?")[0].rstrip("/")
        elif "linkedin.com/" in href_low and not linkedin:
            if any(k in href_low for k in ("/company/", "/in/")):
                linkedin = href.split("?")[0].rstrip("/")

    # 3. Regex emails in text/HTML as backup
    for em in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", html):
        emails.append(em.lower())

    clean_emails: List[str] = []
    seen_em = set()
    for em in emails:
        if em in seen_em:
            continue
        if em.endswith(JUNK_EMAIL_EXTENSIONS):
            continue
        dom = em.split("@")[-1]
        if dom in JUNK_EMAIL_DOMAINS or any(dom.endswith("." + jd) for jd in JUNK_EMAIL_DOMAINS):
            continue
        if len(em) > 75 or ".." in em:
            continue
        seen_em.add(em)
        clean_emails.append(em)

    # 4. Website conversion signals
    html_low = html.lower()
    has_wa_widget = bool(wa_phones) or ("whatsapp" in html_low and ("wa.me" in html_low or "whatsapp-widget" in html_low or "chat on whatsapp" in html_low))
    has_booking = any(kw in html_low for kw in BOOKING_KEYWORDS)
    has_live_chat = any(kw in html_low for kw in LIVE_CHAT_KEYWORDS)

    # 5. Clean title / meta description
    headline = ""
    if soup.title and soup.title.string:
        headline = re.sub(r"\s+", " ", soup.title.string).strip()[:140]
    if not headline:
        meta_desc = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
        if meta_desc and meta_desc.get("content"):
            headline = re.sub(r"\s+", " ", meta_desc["content"]).strip()[:140]

    # Contact page URL candidate if homepage missed WhatsApp/email
    contact_url = ""
    for a in soup.find_all("a", href=True):
        txt = (a.get_text(" ", strip=True) or "").lower()
        href = (a.get("href") or "").strip()
        if any(k in href.lower() or k in txt for k in ("contact", "book", "appointment")):
            if href.startswith(("http://", "https://", "/")):
                full = urljoin(page_url, href)
                if urlparse(full).netloc == urlparse(page_url).netloc and full.rstrip("/") != page_url.rstrip("/"):
                    contact_url = full
                    break

    return {
        "wa_phones": wa_phones,
        "tel_mobiles": tel_mobiles,
        "tel_others": tel_others,
        "emails": clean_emails,
        "instagram_url": instagram,
        "facebook_url": facebook,
        "linkedin_url": linkedin,
        "has_whatsapp_widget": has_wa_widget,
        "has_booking_widget": has_booking,
        "has_live_chat": has_live_chat,
        "site_headline": headline,
        "contact_url": contact_url,
    }


def enrich_lead_from_website(website: str, default_country: str = "AE", timeout: float = 6.0) -> Dict[str, Any]:
    """
    Fetches a business's homepage (and /contact if needed) to find direct WhatsApp
    links, mobile numbers, emails, social profiles, and booking/chat signals.
    """
    empty = {
        "website_whatsapp_phone": "",
        "extra_phones": [],
        "email": "",
        "instagram_url": "",
        "facebook_url": "",
        "linkedin_url": "",
        "has_whatsapp_widget": "no",
        "has_booking_widget": "no",
        "has_live_chat": "no",
        "site_headline": "",
    }
    if not website:
        return empty

    url = website.strip()
    if "://" not in url:
        url = "https://" + url

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        if resp.status_code >= 400 or not resp.text:
            return empty
        data = _extract_from_html(resp.text[:350000], resp.url, default_country)

        # Follow contact page once if we didn't find a direct WhatsApp link or email yet
        if (not data["wa_phones"] or not data["emails"]) and data.get("contact_url"):
            try:
                c_resp = requests.get(data["contact_url"], headers=headers, timeout=max(4.0, timeout - 1.5), allow_redirects=True)
                if c_resp.status_code < 400 and c_resp.text:
                    c_data = _extract_from_html(c_resp.text[:250000], c_resp.url, default_country)
                    for k in ("wa_phones", "tel_mobiles", "tel_others", "emails"):
                        for v in c_data[k]:
                            if v not in data[k]:
                                data[k].append(v)
                    for k in ("instagram_url", "facebook_url", "linkedin_url"):
                        if not data[k] and c_data[k]:
                            data[k] = c_data[k]
                    data["has_whatsapp_widget"] = data["has_whatsapp_widget"] or c_data["has_whatsapp_widget"]
                    data["has_booking_widget"] = data["has_booking_widget"] or c_data["has_booking_widget"]
                    data["has_live_chat"] = data["has_live_chat"] or c_data["has_live_chat"]
            except Exception:
                pass

        extra_phones: List[str] = []
        for p in data["wa_phones"] + data["tel_mobiles"] + data["tel_others"]:
            if p not in extra_phones:
                extra_phones.append(p)

        return {
            "website_whatsapp_phone": data["wa_phones"][0] if data["wa_phones"] else "",
            "extra_phones": extra_phones[:4],
            "email": data["emails"][0] if data["emails"] else "",
            "instagram_url": data["instagram_url"],
            "facebook_url": data["facebook_url"],
            "linkedin_url": data["linkedin_url"],
            "has_whatsapp_widget": "yes" if data["has_whatsapp_widget"] else "no",
            "has_booking_widget": "yes" if data["has_booking_widget"] else "no",
            "has_live_chat": "yes" if data["has_live_chat"] else "no",
            "site_headline": data["site_headline"],
        }
    except Exception as e:
        logger.debug(f"Website enrich skip ({url}): {e}")
        return empty


def build_pitch_angle(lead: Dict[str, Any]) -> str:
    """Determines the strongest dual-track outreach hook from harvested metadata."""
    seg = lead.get("campaign_segment") or ("has_website" if is_real_website(lead.get("website", "")) else "no_website")
    if seg == "no_website":
        return "no_website_free_site_plus_zero_risk_reactivation_maps_chatgpt"

    has_chat = str(lead.get("has_live_chat", "no")).lower() == "yes"
    has_booking = str(lead.get("has_booking_widget", "no")).lower() == "yes"
    if not has_chat and not has_booking:
        return "has_website_free_seo_ux_1mo_chatbot_reactivation_maps_chatgpt"
    return "has_website_free_seo_chatgpt_ranking_1mo_chatbot_reactivation"


def fetch_serper_maps_places(
    query: str,
    gl: str = "ae",
    hl: str = "en",
    page: int = 1,
    api_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Queries Serper Google Maps endpoint (with /places fallback if needed)."""
    key = api_key or os.getenv("SERPER_API_KEY", "").strip()
    if not key:
        raise ValueError("SERPER_API_KEY is not configured in .env")

    headers = {"X-API-KEY": key, "Content-Type": "application/json"}
    payload: Dict[str, Any] = {"q": query, "gl": gl, "hl": hl}
    if page > 1:
        payload["page"] = page

    resp = requests.post(SERPER_MAPS_URL, headers=headers, json=payload, timeout=18)
    if resp.status_code == 200:
        places = resp.json().get("places", []) or []
        if places:
            return places

    # Fallback to /places if /maps returned empty on page 1
    if page == 1:
        fb = requests.post(SERPER_PLACES_URL, headers=headers, json={"q": query, "gl": gl, "hl": hl, "num": 20}, timeout=18)
        if fb.status_code == 200:
            return fb.json().get("places", []) or []

    logger.warning(f"Serper Maps query '{query}' (page {page}) returned HTTP {resp.status_code}")
    return []


def harvest_google_maps_leads(
    preset: str = DEFAULT_PRESET,
    industry: Optional[str] = None,
    location: Optional[str] = None,
    count: int = 15,
    enrich_websites: bool = True,
    max_workers: int = 6,
    skip_existing_cids: Optional[set] = None,
    skip_existing_phones: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """
    Carefully harvests unique business leads via Serper Google Maps, enriches each
    lead from its website in parallel, prioritizes mobile/WhatsApp phone candidates,
    and returns structured lead dicts ready for LocalLeadStore.
    """
    preset_cfg = MARKET_PRESETS.get(preset) if preset in MARKET_PRESETS else None

    if industry and location:
        eff_preset = preset if preset_cfg else "custom"
        eff_industry = industry.strip()
        eff_location = location.strip()
        country, gl = infer_country_and_gl(eff_location)
        queries = [f"{eff_industry} in {eff_location}"]
    elif preset_cfg:
        eff_preset = preset
        eff_industry = industry or preset_cfg["industry"]
        eff_location = location or preset_cfg["location"]
        country = preset_cfg["country"]
        gl = preset_cfg["gl"]
        queries = list(preset_cfg["queries"])
    else:
        eff_preset = DEFAULT_PRESET
        p_def = MARKET_PRESETS[DEFAULT_PRESET]
        eff_industry = p_def["industry"]
        eff_location = p_def["location"]
        country = p_def["country"]
        gl = p_def["gl"]
        queries = list(p_def["queries"])

    seen_cids = set(skip_existing_cids or set())
    seen_phones = set(skip_existing_phones or set())
    seen_titles = set()
    raw_candidates: List[Dict[str, Any]] = []

    target_buffer = max(count + 5, int(count * 1.4))

    for q in queries:
        if len(raw_candidates) >= target_buffer:
            break
        for page_num in (1, 2):
            if len(raw_candidates) >= target_buffer:
                break
            places = fetch_serper_maps_places(q, gl=gl, page=page_num)
            if not places:
                break
            for p in places:
                cid = str(p.get("cid") or p.get("placeId") or "").strip()
                raw_title = str(p.get("title") or "").strip()
                if not raw_title:
                    continue
                norm_title = re.sub(r"[^a-z0-9]+", "", raw_title.lower())
                if cid and cid in seen_cids:
                    continue
                if norm_title in seen_titles:
                    continue

                raw_phone = str(p.get("phoneNumber") or "").strip()
                maps_e164, phone_type, is_mobile = normalize_phone_e164(raw_phone, default_country=country)
                website = str(p.get("website") or "").strip()

                # Skip listings that have neither a phone nor a website to extract WhatsApp from
                if not maps_e164 and not website:
                    continue
                digits = re.sub(r"\D", "", maps_e164)
                if digits and digits in seen_phones:
                    continue

                if cid:
                    seen_cids.add(cid)
                if digits:
                    seen_phones.add(digits)
                seen_titles.add(norm_title)

                raw_candidates.append({
                    "raw_title": raw_title,
                    "company_name": clean_company_name(raw_title),
                    "category": str(p.get("type") or p.get("category") or eff_industry),
                    "rating": str(p.get("rating") or ""),
                    "review_count": str(p.get("ratingCount") or ""),
                    "address": str(p.get("address") or eff_location),
                    "website": website,
                    "maps_phone": maps_e164,
                    "phone_type": phone_type,
                    "is_mobile_maps": is_mobile,
                    "place_cid": cid,
                })
                if len(raw_candidates) >= target_buffer:
                    break

    # Parallel lightweight website enrichment
    enriched_map: Dict[int, Dict[str, Any]] = {}
    if enrich_websites and raw_candidates:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            fut_map = {
                pool.submit(enrich_lead_from_website, item["website"], country): idx
                for idx, item in enumerate(raw_candidates)
                if item.get("website")
            }
            for fut in as_completed(fut_map):
                idx = fut_map[fut]
                try:
                    enriched_map[idx] = fut.result()
                except Exception:
                    enriched_map[idx] = {}

    now_iso = datetime.now().isoformat(timespec="seconds")
    final_leads: List[Dict[str, Any]] = []

    for idx, item in enumerate(raw_candidates):
        enr = enriched_map.get(idx, {})
        site_wa = enr.get("website_whatsapp_phone", "")
        extra_phones = enr.get("extra_phones", []) or []

        # Order candidate phones: website wa.me -> mobile Maps phone -> website mobile -> landline Maps phone
        ordered_candidates: List[str] = []
        seen_c = set()

        def _push(ph: str):
            d = re.sub(r"\D", "", str(ph or ""))
            if len(d) >= 7 and d not in seen_c:
                seen_c.add(d)
                ordered_candidates.append(ph)

        if site_wa:
            _push(site_wa)
        if item["maps_phone"] and item["is_mobile_maps"]:
            _push(item["maps_phone"])
        for ep in extra_phones:
            _push(ep)
        if item["maps_phone"] and not item["is_mobile_maps"]:
            _push(item["maps_phone"])

        if not ordered_candidates:
            continue

        seg = "has_website" if is_real_website(item["website"]) else "no_website"
        lead_dict: Dict[str, Any] = {
            "lead_id": make_lead_id(
                item["company_name"],
                ordered_candidates[0],
                item["place_cid"],
                item["website"],
            ),
            "harvested_at": now_iso,
            "preset": eff_preset,
            "campaign_segment": seg,
            "industry": eff_industry,
            "location": eff_location,
            "country": country,
            "company_name": item["company_name"],
            "raw_title": item["raw_title"],
            "category": item["category"],
            "rating": item["rating"],
            "review_count": item["review_count"],
            "address": item["address"],
            "website": item["website"],
            "maps_phone": item["maps_phone"],
            "website_whatsapp_phone": site_wa,
            "candidate_phones": "|".join(ordered_candidates),
            "phone_type": "WHATSAPP_LINK" if site_wa else item["phone_type"],
            "email": enr.get("email", ""),
            "instagram_url": enr.get("instagram_url", ""),
            "facebook_url": enr.get("facebook_url", ""),
            "linkedin_url": enr.get("linkedin_url", ""),
            "has_whatsapp_widget": enr.get("has_whatsapp_widget", "no"),
            "has_booking_widget": enr.get("has_booking_widget", "no"),
            "has_live_chat": enr.get("has_live_chat", "no"),
            "site_headline": enr.get("site_headline", ""),
            "whatsapp_status": "pending",
            "whatsapp_verified_phone": "",
            "whatsapp_checked_at": "",
            "outreach_status": "pending",
            "outreach_message": "",
            "outreach_sent_at": "",
            "reply_status": "",
            "preferred_time": "",
            "meeting_platform": "",
            "online_audit_summary": "",
            "place_cid": item["place_cid"],
            "notes": "",
        }
        lead_dict["pitch_angle"] = build_pitch_angle(lead_dict)
        final_leads.append(lead_dict)

    # Sort so leads with direct website WhatsApp links or mobile numbers go first!
    def _priority_key(ld: Dict[str, Any]):
        has_site_wa = 0 if ld.get("website_whatsapp_phone") else 1
        is_mob = 0 if ld.get("phone_type") in ("WHATSAPP_LINK", "MOBILE", "MOBILE_OR_LANDLINE") else 1
        try:
            rev = -int(float(ld.get("review_count") or 0))
        except Exception:
            rev = 0
        return (has_site_wa, is_mob, rev)

    final_leads.sort(key=_priority_key)
    return final_leads[:count]


def _clean_opener_text(text: str) -> str:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", cleaned, flags=re.I)
    cleaned = cleaned.strip().strip('"').strip("'")
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.M)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def generate_personalized_opener(lead: Dict[str, Any], use_ai: bool = True) -> str:
    """
    Generates a concise, natural, human WhatsApp opening message tailored to the
    lead's segment (`no_website` vs `has_website`) with the Google Maps + ChatGPT
    ranking hook and zero-risk free offers.
    """
    company = (lead.get("company_name") or "your team").strip()
    location = (lead.get("location") or "Dubai").split(",")[0].strip()
    category = (lead.get("category") or lead.get("industry") or "business").strip()
    rating = str(lead.get("rating") or "").strip()
    reviews = str(lead.get("review_count") or "").strip()
    seg = lead.get("campaign_segment") or ("has_website" if is_real_website(lead.get("website", "")) else "no_website")

    if seg == "no_website":
        offer_summary = (
            "a free custom website + a zero-risk database reactivation campaign "
            "(you only pay if reactivated leads actually bring you money)"
        )
        ranking_hook = (
            f"they don't have a website yet and aren't ranking at the top on Google Maps "
            f"or when people ask ChatGPT for the best {category} in {location}"
        )
    else:
        offer_summary = (
            "a free website SEO & user-friendliness upgrade, a free 1-month AI chatbot, "
            "and a zero-risk database reactivation campaign"
        )
        ranking_hook = (
            f"when searching Google Maps or asking ChatGPT (how most people search now) "
            f"for the best {category} in {location}, {company} doesn't rank at the top"
        )

    if use_ai:
        try:
            from src.ai_provider import call_active_llm

            sys_prompt = (
                "You are Sarah from Digital Growth Partners writing a first WhatsApp message to a local business owner or clinic manager. "
                "STRICT RULES: Plain conversational text only (NO markdown, NO emojis, NO bullet points, NO subject lines). "
                "Write numbers naturally as digits (e.g., 1-month, 10-15, 24/7, 4.9) instead of spelling them out. "
                "Write exactly 2 short natural sentences (under 50 words total). "
                "Sentence 1: Greet them warmly by business name and mention that when searching Google Maps or asking ChatGPT for the best local option in their city, they aren't ranking at the top. "
                "Sentence 2: Offer the exact free package for their segment (zero risk) and end with a light question asking if they'd like to claim it."
            )
            user_prompt = (
                f"Business: {company}\n"
                f"City: {location}\n"
                f"Category: {category}\n"
                f"Segment: {seg}\n"
                f"Google Rating: {rating or 'N/A'} ({reviews or '0'} reviews)\n"
                f"Ranking observation: {ranking_hook}\n"
                f"Exact free offer to pitch: {offer_summary}\n"
                "Write the 2-sentence WhatsApp opener now:"
            )
            raw = call_active_llm(user_prompt, system_prompt=sys_prompt)
            cleaned = _clean_opener_text(raw)
            if cleaned and 30 <= len(cleaned) <= 420 and "{" not in cleaned:
                return cleaned
        except Exception as e:
            logger.debug(f"AI opener generation fallback for {company}: {e}")

    # Rock-solid natural dual-track fallback templates
    if seg == "no_website":
        return (
            f"Hi {company} team, I noticed you don't have a website up yet and aren't showing at the top on Google Maps or when people ask ChatGPT for the best {category.lower()} in {location}. "
            f"We're offering a free custom website plus a zero-risk database reactivation campaign (you only pay if it brings you money)—would you like us to set that up for you?"
        )
    return (
        f"Hi {company} team, I just checked Google Maps and ChatGPT for the best {category.lower()} in {location} and noticed {company} isn't ranking at the top yet. "
        f"We're offering a free website SEO and user-friendliness upgrade, a free 1-month AI chatbot, and zero-risk database reactivation—open to seeing how we can get you ranking at the top?"
    )
