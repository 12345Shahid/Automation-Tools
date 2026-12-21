#!/usr/bin/env python3
"""
Mishkah AI Dedicated Automated Non-US Mosque Lead Harvester.

Discovers fresh non-US mosques via Google Maps (Serper /places) across 115+ cities in:
  - Slot 1 (12:30 BST): Australia, New Zealand, Singapore & Malaysia
  - Slot 2 (14:30 BST): UK & Ireland
  - Slot 3 (16:00 BST): Continental Europe (Germany, France, Netherlands, Belgium,
                         Nordics, Austria, Switzerland, Spain, Italy) & South Africa
  - Slot 4 (20:00 BST): Canada

Strictly excludes US mosques, resolves Google redirects, decodes Cloudflare-obfuscated
emails, crawls localized contact/impressum pages in parallel, runs live DNS MX
verification, enforces zero duplicate emails/domains against all historical sends &
CRM records, generates localized English/German/French outreach copy, and stages
verified prospects into `data/ugc_prospects_agent2.json` & `.csv`.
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
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_verifier import verify_email
from send_campaign_agent2 import load_sent_domains, load_sent_emails

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [mishkah_harvester]: %(message)s",
)
logger = logging.getLogger("mishkah_harvester")

DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_JSON = DATA_DIR / "ugc_prospects_agent2.json"
OUTPUT_CSV = DATA_DIR / "ugc_prospects_agent2.csv"
HARVESTER_STATE_FILE = DATA_DIR / "mishkah_harvester_state.json"

PUBLIC_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.co.uk",
    "live.com", "live.co.uk", "yahoo.com", "yahoo.co.uk", "yahoo.com.au",
    "yahoo.ca", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
    "btinternet.com", "sky.com", "gmx.de", "web.de", "t-online.de", "orange.fr",
    "free.fr", "wanadoo.fr", "laposte.net", "mail.com",
}

BLOCKED_SITE_DOMAINS = {
    "facebook.com", "m.facebook.com", "instagram.com", "youtube.com", "youtu.be",
    "twitter.com", "x.com", "tiktok.com", "linkedin.com", "wikipedia.org",
    "salatomatic.com", "islamicfinder.org", "muslimpro.com", "mawaqit.net",
    "muslimsinbritain.org", "mosques.muslimsinbritain.org", "yelp.com", "yelp.co.uk",
    "yelp.ca", "tripadvisor.com", "yellowpages.ca", "yell.com", "foursquare.com",
    "charitycommission.gov.uk", "acnc.gov.au", "gov.uk", "canada.ca", "maps.google.com",
    "google.com", "goo.gl", "linktr.ee", "eventbrite.com", "eventbrite.co.uk",
    "justgiving.com", "gofundme.com", "prayertimes.date", "mosquefinder.co.uk",
    "halaltrip.com", "zabihah.com", "ditib.de", "mosquedirectory.co.uk",
    "mosquedirectory.ca", "moonode.com", "charitychoice.co.uk", "bbc.co.uk",
    "bbc.com", "parliament.uk", "mapquest.com", "masjidconnect.app", "navigi.ca",
    "minbar.fr", "trouvetamosquee.fr", "guidemusulman.com", "moscheesuche.de",
    "prayertime.com", "salah.com", "namaztimes.to", "islamicity.org", "islamweb.net",
    "reddit.com", "quora.com", "pinterest.com", "amazon.com", "amazon.co.uk",
    "gelbeseiten.de", "prinz.de", "theummah.io", "muslimandquran.com", "themasjidapp.org",
    "themasjidapp.net", "11880.com", "meinestadt.de", "golocal.de", "cylex.de",
    "berliner-moscheen.de", "stadtbranchenbuch.com", "dasoertliche.de", "dastelefonbuch.de",
    "lonelyplanet.com", "aeroleads.com", "visitoslo.com", "dailytrust.com",
    "irishexaminer.com", "presscouncil.ie", "romeing.it", "estateromana.com",
    "budri.com", "crymbleandsons.com", "2summers.net", "goodhub.com",
    "wedframe.co.uk", "safwaboutique.com", "muslimviews.co.za", "salaamedia.com",
    "samnet.co.za", "sacc.org.za", "mcb.org.uk", "pakistanembassy.dk",
    "fondazione.groupmaire.com",
}

JUNK_EMAIL_SUBSTRINGS = (
    "noreply", "no-reply", "donotreply", "do-not-reply", "sentry", "wixpress",
    "wix.com", "wordpress", "cloudflare", "example.com", "domain.com", "yourdomain",
    "test@", "filler@", "placeholder", "privacy@", "gdpr@", "abuse@", "dmca@",
    "webmaster@wix", "support@squarespace", "email@email", "name@email",
    "info@yoursite", "user@domain", "w3.org", "schema.org", "googletagmanager",
    "google.com", "facebook.com", "instagram.com", "twitter.com", "sentry.io",
    "@www.", "bbc.co.uk", "parliament.uk", "charitychoice.co.uk", "minbar.fr",
    "mosquedirectory.", "salatomatic.", "islamicfinder.", "mawaqit.", "justgiving.",
)

BAD_TITLE_WORDS = (
    "restaurant", "halal meat", "butcher", "grill", "kebab", "bistro", "cafe",
    "bakery", "grocery", "supermarket", "travel", "hajj tour", "umrah agency",
    "clothing", "abaya", "hijab shop", "bookstore", "cemetery", "funeral",
    "hotel", "real estate", "law firm", "accounting", "barber", "salon",
    "church", "baptist", "cathedral", "chapel", "parish", "congregational",
    "synagogue", "temple", "zen ", "basilica", "basilique", "abbey",
    "gurdwara", "monastery", "diocese", "evangelical", "lutheran", "methodist",
    "presbyterian", "pentecostal", "catholic", "anglican", "quaker", "episcopal",
    "christian", "gospel", "bible", "buddhist", "hindu", "sikh", "gereja", "eglise",
    "église", "kirche", "iglesia", "chiesa", "embassy", "visiting guide",
    "inside the ", "opens in ", "email & phone", "horrified", "stand in solidarity",
    "stands in solidarity", "press council", "news", "dailytrust", "lonelyplanet",
    "boutique", "open day", "tag:", "profile",
)

MOSQUE_TITLE_HINTS = (
    "mosque", "masjid", "musjid", "islamic", "muslim", "jama", "jamia", "jame",
    "jaame", "jaamia", "darul", "dar-ul", "moschee", "mosquée", "mosquee",
    "moskee", "mezquita", "moschea", "camii", "cami", "markaz", "musalla",
    "mussalla", "prayer", "quba", "bilal", "noor", "nur", "falah", "taqwa",
    "rahma", "rahmah", "salam", "salaam", "huda", "iman", "ummah", "sunnah",
    "tawheed", "tawhid", "baitul", "baytul", "madina", "medina", "makkah",
    "fatih", "aqsa", "hijrah", "ansar", "muhajirin", "iman", "ihsan", "furqan",
    "badr", "uhud", "khalid", "umar", "omar", "abubakr", "abu bakr", "uthman",
    "ibrahim", "yusuf", "maryam", "aisha", "khadija", "shah jalal", "ghausia",
    "rizvia", "faizan", "madni", "minhaj", "tablig", "dawah", "association culturelle",
    "kulturverein", "islamisch", "musulman", "stichting",
)

US_BLOCK_MARKERS = (
    ", united states", ", usa", "united states of america",
)

US_STATE_ZIP_RE = re.compile(
    r",\s*(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\s+\d{5}\b"
)

SLOT_META = {
    "1": {
        "region_slot": "Slot 1: Australia, New Zealand, Singapore & Malaysia Mosques",
        "timezone": "AEST / NZST / SGT / MYT",
        "local_window": "06:30 PM – 09:30 PM Local",
        "optimal_bst_window": "12:30 PM BST (UTC+6)",
    },
    "2": {
        "region_slot": "Slot 2: UK & Ireland Mosques",
        "timezone": "Europe/London (GMT/BST)",
        "local_window": "08:30 AM – 11:00 AM Local",
        "optimal_bst_window": "02:30 PM BST (UTC+6)",
    },
    "3": {
        "region_slot": "Slot 3: Continental Europe & South Africa Mosques",
        "timezone": "CET / SAST",
        "local_window": "11:00 AM – 01:30 PM Local",
        "optimal_bst_window": "04:00 PM BST (UTC+6)",
    },
    "4": {
        "region_slot": "Slot 4: Canada Mosques",
        "timezone": "EST / CST / PST",
        "local_window": "09:00 AM – 11:30 AM Local",
        "optimal_bst_window": "08:00 PM BST (UTC+6)",
    },
}

# (slot_id, query, city, country, gl_code, lang)
CITY_QUERIES: List[Tuple[str, str, str, str, str, str]] = [
    # --- Slot 1: Australia, New Zealand, Singapore, Malaysia ---
    ("1", "mosque in Sydney Australia", "Sydney", "Australia", "au", "en"),
    ("1", "islamic centre in Melbourne Australia", "Melbourne", "Australia", "au", "en"),
    ("1", "mosque in Brisbane Australia", "Brisbane", "Australia", "au", "en"),
    ("1", "mosque in Perth Australia", "Perth", "Australia", "au", "en"),
    ("1", "mosque in Adelaide Australia", "Adelaide", "Australia", "au", "en"),
    ("1", "mosque in Canberra Australia", "Canberra", "Australia", "au", "en"),
    ("1", "masjid in Gold Coast Australia", "Gold Coast", "Australia", "au", "en"),
    ("1", "mosque in Auckland New Zealand", "Auckland", "New Zealand", "nz", "en"),
    ("1", "mosque in Wellington New Zealand", "Wellington", "New Zealand", "nz", "en"),
    ("1", "mosque in Christchurch New Zealand", "Christchurch", "New Zealand", "nz", "en"),
    ("1", "masjid in Hamilton New Zealand", "Hamilton", "New Zealand", "nz", "en"),
    ("1", "masjid in Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "islamic centre in Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "masjid in Kuala Lumpur Malaysia", "Kuala Lumpur", "Malaysia", "my", "en"),
    ("1", "masjid in Shah Alam Malaysia", "Shah Alam", "Malaysia", "my", "en"),
    ("1", "masjid in Petaling Jaya Malaysia", "Petaling Jaya", "Malaysia", "my", "en"),
    ("1", "masjid in Penang Malaysia", "Penang", "Malaysia", "my", "en"),
    ("1", "masjid in Johor Bahru Malaysia", "Johor Bahru", "Malaysia", "my", "en"),

    # --- Slot 2: UK & Ireland ---
    ("2", "mosque in Birmingham UK", "Birmingham", "UK", "gb", "en"),
    ("2", "mosque in Manchester UK", "Manchester", "UK", "gb", "en"),
    ("2", "mosque in Bradford UK", "Bradford", "UK", "gb", "en"),
    ("2", "mosque in Leeds UK", "Leeds", "UK", "gb", "en"),
    ("2", "mosque in Leicester UK", "Leicester", "UK", "gb", "en"),
    ("2", "mosque in Luton UK", "Luton", "UK", "gb", "en"),
    ("2", "mosque in Glasgow UK", "Glasgow", "UK", "gb", "en"),
    ("2", "mosque in Edinburgh UK", "Edinburgh", "UK", "gb", "en"),
    ("2", "mosque in Sheffield UK", "Sheffield", "UK", "gb", "en"),
    ("2", "mosque in Bristol UK", "Bristol", "UK", "gb", "en"),
    ("2", "mosque in Cardiff UK", "Cardiff", "UK", "gb", "en"),
    ("2", "mosque in Nottingham UK", "Nottingham", "UK", "gb", "en"),
    ("2", "mosque in Coventry UK", "Coventry", "UK", "gb", "en"),
    ("2", "mosque in Bolton UK", "Bolton", "UK", "gb", "en"),
    ("2", "mosque in Blackburn UK", "Blackburn", "UK", "gb", "en"),
    ("2", "mosque in Oldham UK", "Oldham", "UK", "gb", "en"),
    ("2", "mosque in Preston UK", "Preston", "UK", "gb", "en"),
    ("2", "mosque in Rochdale UK", "Rochdale", "UK", "gb", "en"),
    ("2", "mosque in Slough UK", "Slough", "UK", "gb", "en"),
    ("2", "mosque in Reading UK", "Reading", "UK", "gb", "en"),
    ("2", "mosque in Milton Keynes UK", "Milton Keynes", "UK", "gb", "en"),
    ("2", "mosque in Oxford UK", "Oxford", "UK", "gb", "en"),
    ("2", "mosque in Cambridge UK", "Cambridge", "UK", "gb", "en"),
    ("2", "mosque in Derby UK", "Derby", "UK", "gb", "en"),
    ("2", "mosque in Wolverhampton UK", "Wolverhampton", "UK", "gb", "en"),
    ("2", "mosque in Newcastle upon Tyne UK", "Newcastle", "UK", "gb", "en"),
    ("2", "mosque in Liverpool UK", "Liverpool", "UK", "gb", "en"),
    ("2", "mosque in Southampton UK", "Southampton", "UK", "gb", "en"),
    ("2", "mosque in Peterborough UK", "Peterborough", "UK", "gb", "en"),
    ("2", "mosque in Stoke-on-Trent UK", "Stoke-on-Trent", "UK", "gb", "en"),
    ("2", "islamic centre in North London UK", "London", "UK", "gb", "en"),
    ("2", "islamic centre in South London UK", "London", "UK", "gb", "en"),
    ("2", "islamic centre in West London UK", "London", "UK", "gb", "en"),
    ("2", "islamic centre in East London UK", "London", "UK", "gb", "en"),
    ("2", "mosque in Dublin Ireland", "Dublin", "Ireland", "ie", "en"),
    ("2", "mosque in Cork Ireland", "Cork", "Ireland", "ie", "en"),
    ("2", "mosque in Belfast UK", "Belfast", "UK", "gb", "en"),

    # --- Slot 3: Continental Europe & South Africa ---
    ("3", "Moschee in Berlin Germany", "Berlin", "Germany", "de", "de"),
    ("3", "Moschee in Hamburg Germany", "Hamburg", "Germany", "de", "de"),
    ("3", "Moschee in Munich Germany", "Munich", "Germany", "de", "de"),
    ("3", "Moschee in Frankfurt Germany", "Frankfurt", "Germany", "de", "de"),
    ("3", "Moschee in Cologne Germany", "Cologne", "Germany", "de", "de"),
    ("3", "Moschee in Stuttgart Germany", "Stuttgart", "Germany", "de", "de"),
    ("3", "Moschee in Dusseldorf Germany", "Dusseldorf", "Germany", "de", "de"),
    ("3", "Moschee in Dortmund Germany", "Dortmund", "Germany", "de", "de"),
    ("3", "Moschee in Hannover Germany", "Hannover", "Germany", "de", "de"),
    ("3", "Moschee in Vienna Austria", "Vienna", "Austria", "at", "de"),
    ("3", "Moschee in Zurich Switzerland", "Zurich", "Switzerland", "ch", "de"),
    ("3", "mosquée in Paris France", "Paris", "France", "fr", "fr"),
    ("3", "mosquée in Lyon France", "Lyon", "France", "fr", "fr"),
    ("3", "mosquée in Marseille France", "Marseille", "France", "fr", "fr"),
    ("3", "mosquée in Toulouse France", "Toulouse", "France", "fr", "fr"),
    ("3", "mosquée in Lille France", "Lille", "France", "fr", "fr"),
    ("3", "mosquée in Strasbourg France", "Strasbourg", "France", "fr", "fr"),
    ("3", "moskee in Amsterdam Netherlands", "Amsterdam", "Netherlands", "nl", "en"),
    ("3", "moskee in Rotterdam Netherlands", "Rotterdam", "Netherlands", "nl", "en"),
    ("3", "moskee in Utrecht Netherlands", "Utrecht", "Netherlands", "nl", "en"),
    ("3", "moskee in The Hague Netherlands", "The Hague", "Netherlands", "nl", "en"),
    ("3", "mosque in Brussels Belgium", "Brussels", "Belgium", "be", "fr"),
    ("3", "moskee in Antwerp Belgium", "Antwerp", "Belgium", "be", "en"),
    ("3", "mosque in Stockholm Sweden", "Stockholm", "Sweden", "se", "en"),
    ("3", "mosque in Gothenburg Sweden", "Gothenburg", "Sweden", "se", "en"),
    ("3", "mosque in Malmo Sweden", "Malmo", "Sweden", "se", "en"),
    ("3", "mosque in Oslo Norway", "Oslo", "Norway", "no", "en"),
    ("3", "mosque in Copenhagen Denmark", "Copenhagen", "Denmark", "dk", "en"),
    ("3", "mezquita in Madrid Spain", "Madrid", "Spain", "es", "en"),
    ("3", "mezquita in Barcelona Spain", "Barcelona", "Spain", "es", "en"),
    ("3", "moschea in Rome Italy", "Rome", "Italy", "it", "en"),
    ("3", "moschea in Milan Italy", "Milan", "Italy", "it", "en"),
    ("3", "mosque in Johannesburg South Africa", "Johannesburg", "South Africa", "za", "en"),
    ("3", "mosque in Cape Town South Africa", "Cape Town", "South Africa", "za", "en"),
    ("3", "mosque in Durban South Africa", "Durban", "South Africa", "za", "en"),
    ("3", "mosque in Pretoria South Africa", "Pretoria", "South Africa", "za", "en"),

    # --- Slot 4: Canada ---
    ("4", "mosque in Toronto Canada", "Toronto", "Canada", "ca", "en"),
    ("4", "islamic centre in Mississauga Canada", "Mississauga", "Canada", "ca", "en"),
    ("4", "mosque in Brampton Canada", "Brampton", "Canada", "ca", "en"),
    ("4", "mosque in Scarborough Canada", "Scarborough", "Canada", "ca", "en"),
    ("4", "mosque in Ottawa Canada", "Ottawa", "Canada", "ca", "en"),
    ("4", "mosque in Montreal Canada", "Montreal", "Canada", "ca", "en"),
    ("4", "mosque in Calgary Canada", "Calgary", "Canada", "ca", "en"),
    ("4", "mosque in Edmonton Canada", "Edmonton", "Canada", "ca", "en"),
    ("4", "mosque in Vancouver Canada", "Vancouver", "Canada", "ca", "en"),
    ("4", "mosque in Surrey BC Canada", "Surrey", "Canada", "ca", "en"),
    ("4", "mosque in Winnipeg Canada", "Winnipeg", "Canada", "ca", "en"),
    ("4", "mosque in Hamilton Ontario Canada", "Hamilton", "Canada", "ca", "en"),
    ("4", "mosque in London Ontario Canada", "London", "Canada", "ca", "en"),
    ("4", "mosque in Kitchener Waterloo Canada", "Kitchener", "Canada", "ca", "en"),
    ("4", "mosque in Windsor Ontario Canada", "Windsor", "Canada", "ca", "en"),
    ("4", "mosque in Oakville Ontario Canada", "Oakville", "Canada", "ca", "en"),
    ("4", "mosque in Markham Ontario Canada", "Markham", "Canada", "ca", "en"),
    ("4", "mosque in Milton Ontario Canada", "Milton", "Canada", "ca", "en"),
    ("4", "mosque in Ajax Pickering Canada", "Ajax", "Canada", "ca", "en"),
    ("4", "mosque in Halifax Canada", "Halifax", "Canada", "ca", "en"),
    ("4", "mosque in Saskatoon Canada", "Saskatoon", "Canada", "ca", "en"),
    ("4", "mosque in Regina Canada", "Regina", "Canada", "ca", "en"),
]


def norm_domain(url_or_dom: str) -> str:
    s = (url_or_dom or "").strip().lower()
    if not s:
        return ""
    if "://" in s:
        s = urlparse(s).netloc.lower()
    else:
        s = s.split("/")[0]
    s = s.split(":")[0]
    return s[4:] if s.startswith("www.") else s


def decode_cf_email(hex_str: str) -> Optional[str]:
    """Decodes Cloudflare data-cfemail XOR obfuscation."""
    try:
        key = int(hex_str[:2], 16)
        chars = [chr(int(hex_str[i : i + 2], 16) ^ key) for i in range(2, len(hex_str), 2)]
        res = "".join(chars).strip().lower()
        return res if "@" in res else None
    except Exception:
        return None


def is_us_address(address: str, domain: str) -> bool:
    low = (address or "").lower()
    if any(m in low for m in US_BLOCK_MARKERS):
        return True
    if US_STATE_ZIP_RE.search(address or ""):
        return True
    if domain.endswith(".us") or domain.endswith(".gov"):
        return True
    return False


def is_likely_mosque(title: str, category: str = "") -> bool:
    t_low = (title or "").lower()
    c_low = (category or "").lower()
    if any(b in t_low for b in BAD_TITLE_WORDS):
        return False
    if any(k in c_low for k in ("mosque", "islamic", "place of worship", "religious organization", "muslim")):
        return True
    return any(h in t_low for h in MOSQUE_TITLE_HINTS)


def is_blocked_domain(dom: str) -> bool:
    if not dom:
        return True
    if dom in BLOCKED_SITE_DOMAINS or any(dom.endswith("." + b) for b in BLOCKED_SITE_DOMAINS):
        return True
    # Block city municipal portals, embassies, news/press, and non-Islamic places of worship
    if dom.startswith("mairie") or ".gov." in dom or dom.endswith(".gov"):
        return True
    if any(k in dom for k in ("church", "embassy", "presscouncil", "lonelyplanet", "tripadvisor", "visitoslo")):
        return True
    return False


def resolve_website_url(raw_url: str) -> str:
    if not raw_url:
        return ""
    u = raw_url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    if "google.com/goto" in u or "google.com/url" in u:
        try:
            r = requests.get(
                u,
                timeout=3.5,
                allow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"},
            )
            if r.url and "google.com" not in r.url.lower():
                return r.url
        except Exception:
            return ""
        return ""
    return u


def _extract_emails_from_html(html: str) -> Set[str]:
    found: Set[str] = set()
    for cf_hex in re.findall(r'data-cfemail=["\']([0-9a-fA-F]+)["\']', html):
        dec = decode_cf_email(cf_hex)
        if dec:
            found.add(dec)
    for m in re.findall(r"mailto:([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})", html, flags=re.I):
        found.add(m.lower().strip())
    # Replace HTML tags with spaces BEFORE plain-text regex so adjacent tags never glue text onto an email
    plain = re.sub(r"<[^>]+>", " ", html)
    for m in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", plain):
        found.add(m.lower().strip())
    return found


def _discover_contact_links(html: str, root: str, expected_domain: str) -> List[str]:
    """Discovers up to 2 real contact/impressum internal links directly from the homepage."""
    links: List[str] = []
    seen: Set[str] = set()
    keywords = ("contact", "kontakt", "impressum", "contactez", "enquir", "get-in-touch", "reach-us", "about")
    for href in re.findall(r'href=["\']([^"\'#]+)["\']', html, flags=re.I):
        h = href.strip()
        if not h or h.startswith(("mailto:", "tel:", "javascript:")):
            continue
        low = h.lower()
        if not any(k in low for k in keywords):
            continue
        if h.startswith("http://") or h.startswith("https://"):
            if expected_domain and norm_domain(h) != expected_domain:
                continue
            full = h
        elif h.startswith("/"):
            full = f"{root}{h}"
        else:
            full = f"{root}/{h}"
        if full not in seen:
            seen.add(full)
            links.append(full)
    # Prioritize contact/kontakt/impressum ahead of about
    links.sort(key=lambda u: 0 if any(k in u.lower() for k in ("contact", "kontakt", "impressum", "contactez")) else 1)
    return links[:2]


def crawl_mosque_website_emails(base_url: str, expected_domain: str) -> List[str]:
    """
    Fast-fail mosque crawler: fetches homepage (timeout=3.5s), immediately bails if
    unreachable, discovers real internal contact/impressum links from homepage HTML,
    and checks at most 2 contact pages.
    """
    if not base_url:
        return []
    parsed = urlparse(base_url)
    root = f"{parsed.scheme or 'https'}://{parsed.netloc}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    found_raw: Set[str] = set()
    home_html = ""
    try:
        r = requests.get(base_url, timeout=3.5, headers=headers, allow_redirects=True)
        if r.status_code == 200 and r.text:
            home_html = r.text
            found_raw.update(_extract_emails_from_html(home_html))
    except Exception:
        # Fast-fail if primary URL does not respond
        return []

    has_direct_domain_email = any(
        em.endswith("@" + expected_domain) and not any(b in em for b in JUNK_EMAIL_SUBSTRINGS)
        for em in found_raw
    )

    if not has_direct_domain_email:
        follow_urls = _discover_contact_links(home_html, root, expected_domain)
        if not follow_urls:
            follow_urls = [f"{root}/contact", f"{root}/contact-us"]
        for url in follow_urls[:2]:
            if url == base_url:
                continue
            try:
                r = requests.get(url, timeout=3.5, headers=headers, allow_redirects=True)
                if r.status_code == 200 and r.text:
                    found_raw.update(_extract_emails_from_html(r.text))
                    if any(em.endswith("@" + expected_domain) for em in found_raw):
                        break
            except Exception:
                continue

    cleaned: Set[str] = set()
    for em in found_raw:
        em = em.strip(".,;:!?()[]<>'\"\\")
        if not em or "@" not in em or len(em) > 80:
            continue
        if any(em.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".css", ".js", ".pdf", ".woff", ".ico")):
            continue
        if any(bad in em for bad in JUNK_EMAIL_SUBSTRINGS):
            continue
        cleaned.add(em)

    def priority_key(em: str) -> Tuple[int, int, str]:
        ed = norm_domain(em.split("@", 1)[1])
        same_dom = 0 if (expected_domain and (ed == expected_domain or ed.endswith("." + expected_domain))) else (1 if ed in PUBLIC_DOMAINS else 2)
        local = em.split("@", 1)[0]
        if any(local.startswith(p) for p in ("imam", "secretary", "vorstand", "secretariat", "admin", "office", "board", "committee", "trustees", "chairman", "president")):
            role_rank = 0
        elif any(local.startswith(p) for p in ("info", "contact", "kontakt", "enquiries", "enquire", "enquiry", "hello", "mosque", "masjid", "general", "mail", "salam", "post")):
            role_rank = 1
        elif any(local.startswith(p) for p in ("donations", "zakat", "finance", "events", "education", "madrasa", "nikah")):
            role_rank = 3
        else:
            role_rank = 2
        return (same_dom, role_rank, em)

    return sorted(list(cleaned), key=priority_key)


def build_localized_pitch(name: str, city: str, country: str, lang: str) -> Tuple[str, str]:
    """Generates culturally tailored Email #1 (zero pricing, free Friday Jumu'ah trial)."""
    if lang == "de":
        subject = f"Live-Übersetzung der Freitagspredigt für {name} (Kostenloser Test)"
        body = f"""As-salamu alaykum liebes Team von {name},

ich hoffe, diese Nachricht erreicht Sie und Ihre Gemeinde in {city} bei bester Gesundheit und im besten Iman.

Ich schreibe Ihnen, weil {name} ein wichtiger Treffpunkt für vielfältige Familien, Jugendliche und Besucher in {city} ist. Wenn Gemeindemitglieder Deutsch, Türkisch, Arabisch, Englisch oder Urdu sprechen, ist es oft eine Herausforderung, sicherzustellen, dass Jugendliche und nicht-arabischsprachige Besucher die Freitagspredigt (Khutbah) vollständig verstehen.

Wir haben Mishkah AI speziell für Moscheen entwickelt: eine präzise KI-Live-Übersetzung der Khutbah (mit islamischer Fachterminologie) in über 30 Sprachen – direkt auf das Smartphone der Besucher oder auf Moschee-Bildschirme.

Besucher scannen einfach einen QR-Code am Eingang, um die Live-Übersetzung mitzulesen oder anzuhören – ohne Hardware-Installation und ohne Störung des Khatibs.

Gerne möchten wir {name} einen komplett kostenlosen Test für ein kommendes Freitagsgebet (Dschumu'a) anbieten, damit Vorstand und Gemeinde es selbst erleben können.

Hätten Sie Zeit für ein kurzes 10-Minuten-Gespräch oder eine kostenlose Live-Demo diesen Freitag?

JazakAllahu Khayran,

Shahid Hasan
Co-Founder, Mishkah AI"""
        return subject, body

    if lang == "fr":
        subject = f"Traduction en direct de la Khutbah pour {name} (Essai gratuit du vendredi)"
        body = f"""As-salamu alaykum à toute l'équipe de {name},

J'espère que ce message vous trouve, ainsi que votre communauté à {city}, en excellente santé et dans la meilleure foi.

Je vous contacte car {name} rassemble chaque semaine des familles, des jeunes et des fidèles d'horizons divers à {city}. Entre le français, l'arabe, l'anglais, le turc ou l'ourdou, permettre aux jeunes générations et aux non-arabophones de rester pleinement connectés à la Khutbah du vendredi est souvent un véritable défi.

Nous avons créé Mishkah AI spécialement pour les mosquées : une traduction IA en temps réel de la Khutbah (respectant la terminologie islamique) directement sur le téléphone des fidèles ou sur les écrans de la mosquée, dans plus de 30 langues.

Les fidèles scannent simplement un QR code à l'entrée pour lire ou écouter la traduction en direct — aucune installation matérielle et aucune perturbation pour le Khatib.

Nous serions ravis d'offrir à {name} un essai entièrement gratuit pour un prochain Jumu'ah afin que votre conseil et votre communauté puissent le découvrir concrètement.

Seriez-vous ouvert à un bref appel de 10 minutes ou à une démonstration gratuite ce vendredi ?

JazakAllahu Khayran,

Shahid Hasan
Co-Founder, Mishkah AI"""
        return subject, body

    # English (tailored language list by country)
    if country == "Canada":
        lang_list = "English, French, Arabic, Urdu, Somali, and Bengali"
        target_langs = "English, French, Arabic, Urdu, Somali, and more"
    elif country in ("Singapore", "Malaysia"):
        lang_list = "English, Bahasa Melayu, Mandarin, Tamil, Bengali, and Arabic"
        target_langs = "English, Bahasa, Mandarin, Tamil, and more"
    elif country == "Netherlands":
        lang_list = "Dutch, Arabic, Turkish, English, Somali, and Urdu"
        target_langs = "Dutch, English, Arabic, Turkish, Somali, and more"
    elif country in ("Sweden", "Norway", "Denmark"):
        lang_list = "local Nordic languages, Arabic, Somali, English, Turkish, and Urdu"
        target_langs = "Swedish, Norwegian, Danish, English, Arabic, Somali, and more"
    elif country == "Spain":
        lang_list = "Spanish, Arabic, English, French, and Urdu"
        target_langs = "Spanish, English, Arabic, French, and more"
    elif country == "Italy":
        lang_list = "Italian, Arabic, English, Bengali, and Urdu"
        target_langs = "Italian, English, Arabic, Bengali, and more"
    else:
        lang_list = "English, Arabic, Urdu, Somali, Turkish, Bahasa, and Bengali"
        target_langs = "English, Arabic, Somali, Turkish, Bahasa, and more"

    subject = f"Live Khutbah translation for {name}'s congregation (Free Friday trial)"
    body = f"""As-salamu alaykum {name} team,

I hope this message finds you and your congregation in {city} in the best of health and iman.

I am reaching out because {name} serves a diverse community of families, youth, and worshippers in {city}. With congregants speaking {lang_list}, ensuring younger generations, newcomers, and non-Arabic speakers stay deeply connected to the Friday Khutbah is a constant challenge.

We built Mishkah AI specifically for mosques to solve this—delivering accurate, real-time AI Khutbah translation (with Islamic terminology accuracy) directly to congregants' phones or mosque screens in 30+ languages ({target_langs}).

Congregants simply scan a QR code at the entrance to read or listen to the live translation on their phone—zero hardware installation and zero disruption to the Khatib.

We would love to offer {name} a completely free trial for an upcoming Jumu'ah so your board and congregation can experience it firsthand.

Would you be open to a quick 10-minute chat or a free Jumu'ah demo this Friday?

JazakAllahu Khayran,

Shahid Hasan
Co-Founder, Mishkah AI"""
    return subject, body


def load_harvester_state() -> Dict[str, Any]:
    if HARVESTER_STATE_FILE.exists():
        try:
            return json.loads(HARVESTER_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"completed_queries": [], "current_page": 1, "last_run": ""}


def save_harvester_state(st: Dict[str, Any]):
    HARVESTER_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    st["last_run"] = datetime.datetime.now().isoformat()
    HARVESTER_STATE_FILE.write_text(json.dumps(st, indent=2), encoding="utf-8")


class SerperCreditsExhausted(Exception):
    """Raised when Serper API returns out-of-credits / auth error."""


def serper_search_places(query: str, gl: str, page: int, api_key: str) -> List[Dict[str, Any]]:
    payload: Dict[str, Any] = {"q": query, "gl": gl, "num": 20}
    if page > 1:
        payload["page"] = page
    try:
        r = requests.post(
            "https://google.serper.dev/places",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=15,
        )
        if r.status_code == 200:
            return r.json().get("places", []) or []
        if r.status_code in (400, 401, 402, 403, 429):
            raise SerperCreditsExhausted(f"HTTP {r.status_code}: {r.text[:120]}")
        logger.warning(f"Serper /places status {r.status_code} for '{query}' (p{page}): {r.text[:120]}")
    except SerperCreditsExhausted:
        raise
    except Exception as e:
        logger.warning(f"Serper /places error for '{query}': {e}")
    return []


def serper_search_web(query: str, gl: str, page: int, api_key: str) -> List[Dict[str, Any]]:
    payload: Dict[str, Any] = {"q": query, "gl": gl, "num": 20}
    if page > 1:
        payload["page"] = page
    try:
        r = requests.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=12,
        )
        if r.status_code == 200:
            return r.json().get("organic", []) or []
        if r.status_code in (400, 401, 402, 403, 429):
            raise SerperCreditsExhausted(f"HTTP {r.status_code}: {r.text[:120]}")
        logger.warning(f"Serper /search status {r.status_code} for '{query}' (p{page}): {r.text[:120]}")
    except SerperCreditsExhausted:
        raise
    except Exception as e:
        logger.warning(f"Serper /search error for '{query}': {e}")
    return []


def _country_to_slot_lang(country: str) -> Tuple[str, str]:
    c = (country or "").strip().lower()
    if any(k in c for k in ("australia", "new zealand", "singapore", "malaysia", "indonesia", "japan", "south korea", "korea", "thailand", "india", "pakistan", "philippines", "hong kong", "taiwan", "brunei")):
        return "1", "en"
    if any(k in c for k in ("united kingdom", "uk", "england", "scotland", "wales", "northern ireland", "ireland")):
        return "2", "en"
    if any(k in c for k in ("canada", "mexico", "brazil", "argentina")):
        return "4", "en"
    if any(k in c for k in ("germany", "deutschland", "austria", "österreich")):
        return "3", "de"
    if any(k in c for k in ("france",)):
        return "3", "fr"
    return "3", "en"


def gather_free_wikidata_candidates(seen_domains: Set[str]) -> List[Dict[str, Any]]:
    """Zero-API-cost global non-US mosque discovery via Wikidata SPARQL (STRICTLY mosques wd:Q32815)."""
    sparql = """
    SELECT ?itemLabel ?countryLabel ?website ?email WHERE {
      ?item wdt:P31/wdt:P279* wd:Q32815 .
      ?item wdt:P17 ?country .
      FILTER(?country != wd:Q30)
      { ?item wdt:P856 ?website . } UNION { ?item wdt:P968 ?email . }
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en,de,fr,es". }
    }
    LIMIT 1500
    """
    candidates: List[Dict[str, Any]] = []
    local_doms: Set[str] = set()
    try:
        r = requests.get(
            "https://query.wikidata.org/sparql",
            params={"query": sparql, "format": "json"},
            headers={"User-Agent": "MishkahAI-MosqueFinder/1.0 (https://github.com/12345Shahid)"},
            timeout=25,
        )
        if r.status_code != 200:
            logger.warning(f"Wikidata SPARQL status {r.status_code}")
            return []
        rows = r.json().get("results", {}).get('bindings', [])
        for row in rows:
            title = (row.get("itemLabel", {}).get("value") or "").strip()
            country = (row.get("countryLabel", {}).get("value") or "").strip()
            website = (row.get("website", {}).get("value") or "").strip()
            wd_email = (row.get("email", {}).get("value") or "").strip().lower()
            if wd_email.startswith("mailto:"):
                wd_email = wd_email[7:]
            if not title or (title.startswith("Q") and title[1:].isdigit()):
                continue
            if not is_likely_mosque(title, "Mosque"):
                continue
            t_low = title.lower()
            if any(b in t_low for b in BAD_TITLE_WORDS):
                continue
            if not website and "@" in wd_email:
                website = "https://" + wd_email.split("@", 1)[1]
            if not website:
                continue
            dom = norm_domain(website)
            if is_blocked_domain(dom) or is_us_address(country, dom):
                continue
            if dom in seen_domains or dom in local_doms:
                continue
            local_doms.add(dom)
            slot_id, lang = _country_to_slot_lang(country)
            candidates.append({
                "brand_name": title,
                "raw_website": website,
                "address": country,
                "city": country,
                "country": country,
                "slot_id": slot_id,
                "language": lang,
                "snippet_emails": [wd_email] if wd_email else [],
            })
    except Exception as e:
        logger.warning(f"Wikidata fallback error: {e}")
    return candidates


def gather_free_canada_directory_candidates(seen_domains: Set[str], max_pages: int = 80) -> List[Dict[str, Any]]:
    """Zero-API-cost Canada mosque discovery via mosquedirectory.ca."""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0"}
    provinces = ["ontario", "quebec", "alberta", "british-columbia", "manitoba", "saskatchewan", "nova-scotia"]
    detail_urls: List[Tuple[str, str]] = []
    seen_det: Set[str] = set()

    for prov in provinces:
        try:
            r = requests.get(f"https://mosquedirectory.ca/{prov}/", headers=headers, timeout=10)
            if r.status_code != 200:
                continue
            for href in re.findall(r'href=["\']([^"\']+)["\']', r.text):
                if f"/{prov}/" in href and href.strip("/").count("/") >= 2:
                    full = href if href.startswith("http") else f"https://mosquedirectory.ca{href}"
                    if full not in seen_det:
                        seen_det.add(full)
                        city_slug = full.strip("/").split("/")[-2].replace("-", " ").title()
                        detail_urls.append((full, city_slug))
        except Exception:
            continue

    def _fetch_detail(item: Tuple[str, str]) -> Optional[Dict[str, Any]]:
        url, city_name = item
        try:
            rd = requests.get(url, headers=headers, timeout=8)
            if rd.status_code != 200:
                return None
            m_h1 = re.search(r"<h1[^>]*>(.*?)</h1>", rd.text, flags=re.S | re.I)
            title = re.sub(r"<[^>]+>", "", m_h1.group(1)).strip() if m_h1 else url.strip("/").split("/")[-1].replace("-", " ").title()
            ext_urls = []
            for ext in re.findall(r'href=["\'](https?://[^"\']+)["\']', rd.text):
                d = norm_domain(ext)
                if not d or "mosquedirectory.ca" in d or "googletagmanager.com" in d or "google-analytics" in d or is_blocked_domain(d):
                    continue
                if d not in seen_domains:
                    ext_urls.append(ext)
            raw_ems = [
                em.lower() for em in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", rd.text)
                if "mosquedirectory.ca" not in em.lower()
            ]
            if not ext_urls:
                return None
            if not is_likely_mosque(title, "Mosque"):
                return None
            t_low = title.lower()
            if any(b in t_low for b in BAD_TITLE_WORDS):
                return None
            return {
                "brand_name": title,
                "raw_website": ext_urls[0],
                "address": f"{city_name}, Canada",
                "city": city_name,
                "country": "Canada",
                "slot_id": "4",
                "language": "en",
                "snippet_emails": raw_ems,
            }
        except Exception:
            return None

    candidates: List[Dict[str, Any]] = []
    local_doms: Set[str] = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for res in ex.map(_fetch_detail, detail_urls[:max_pages]):
            if not res:
                continue
            d = norm_domain(res["raw_website"])
            if d in seen_domains or d in local_doms:
                continue
            local_doms.add(d)
            candidates.append(res)
    return candidates


def clean_mosque_title(raw_title: str, domain: str) -> str:
    t = (raw_title or "").strip()
    generic_pages = {
        "contact", "contact us", "contactus", "us", "kontakt", "impressum",
        "home", "homepage", "about", "about us", "welcome", "privacy policy",
        "privacy", "terms", "shahada", "donate", "donations", "prayer times",
        "resources", "events", "gallery", "news", "blog",
    }
    # Split on SEO title separators first so we pick the real organization segment
    for sep in (" | ", " — ", " – ", " I ", " - "):
        if sep in t:
            parts = [p.strip() for p in t.split(sep) if p.strip()]
            good_parts = [p for p in parts if p.lower() not in generic_pages and len(p) >= 4]
            if good_parts:
                # Prefer the segment that mentions mosque/masjid/islamic/center/muslim
                mosque_parts = [p for p in good_parts if is_likely_mosque(p)]
                t = mosque_parts[0] if mosque_parts else good_parts[0]
                break
    # Strip leading "Contact Us - " or "Visit "
    t = re.sub(r"^(contact\s+us|contact|visit|kontakt|impressum|home|about\s+us|contactez[\-\s]nous)\s*[\-\|–—:]*\s+", "", t, flags=re.I)
    # Strip trailing street addresses after a comma when overly long
    if "," in t and len(t) > 35:
        first_seg = t.split(",", 1)[0].strip()
        if len(first_seg) >= 6:
            t = first_seg
    t = t.strip(" -|–—:,")
    if not t or len(t) < 4 or t.isdigit() or t.lower() in generic_pages or "." in t:
        base = domain.split(".")[0].replace("-", " ").replace("_", " ").strip()
        base = re.sub(r"(masjid|mosque|moschee|centre|center|islamic)", r" \1 ", base, flags=re.I)
        base = re.sub(r"\s+", " ", base).strip().title()
        return base or "Mosque"
    return t[:75]


def enrich_single_candidate(cand: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Resolves URL, checks direct snippet emails or fast-crawls site, runs live DNS MX verification."""
    resolved_url = resolve_website_url(cand["raw_website"])
    dom = norm_domain(resolved_url)
    if is_blocked_domain(dom):
        return None
    if is_us_address(cand.get("address", ""), dom):
        return None

    candidate_emails: List[str] = []
    # Check pre-extracted snippet emails matching this mosque's own domain first
    for sem in cand.get("snippet_emails", []):
        sem_low = sem.strip().lower()
        if any(b in sem_low for b in JUNK_EMAIL_SUBSTRINGS):
            continue
        sed = norm_domain(sem_low.split("@", 1)[1]) if "@" in sem_low else ""
        if sed == dom or sed.endswith("." + dom) or sed in PUBLIC_DOMAINS:
            candidate_emails.append(sem_low)

    if not candidate_emails:
        candidate_emails = crawl_mosque_website_emails(resolved_url, dom)
    if not candidate_emails:
        return None

    for raw_em in candidate_emails:
        if any(w in raw_em.lower() for w in ("church", "bible", "temple", "synagogue", "baptist", "parish", "catholic", "anglican", "lutheran", "methodist")):
            continue
        ok, mx_reason, clean_em = verify_email(raw_em)
        if ok:
            return {
                **cand,
                "brand_name": clean_mosque_title(cand["brand_name"], dom),
                "website_url": resolved_url,
                "website_domain": dom,
                "best_contact_email": clean_em,
                "mx_server": mx_reason,
            }
    return None


def harvest_non_us_mosques(
    target_new: int = 80,
    max_queries: int = 45,
    preserve_existing: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    load_dotenv(override=True)
    api_key = os.getenv("SERPER_API_KEY", "").strip()

    sent_emails = load_sent_emails()
    sent_domains = load_sent_domains()

    existing_pending: List[Dict[str, Any]] = []
    seen_emails: Set[str] = set(sent_emails)
    seen_domains: Set[str] = set(sent_domains)

    if preserve_existing and OUTPUT_JSON.exists():
        try:
            prev = json.loads(OUTPUT_JSON.read_text(encoding="utf-8"))
            for item in prev:
                em = (item.get("best_contact_email") or "").strip().lower()
                dom = norm_domain(item.get("website_domain") or "")
                ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
                if not em or em in seen_emails:
                    continue
                if dom and dom not in PUBLIC_DOMAINS and dom in seen_domains:
                    continue
                if ed and ed not in PUBLIC_DOMAINS and ed in seen_domains:
                    continue
                if not item.get("schedule", {}).get("region_slot"):
                    continue
                seen_emails.add(em)
                if dom and dom not in PUBLIC_DOMAINS:
                    seen_domains.add(dom)
                if ed and ed not in PUBLIC_DOMAINS:
                    seen_domains.add(ed)
                existing_pending.append(item)
        except Exception as e:
            logger.warning(f"Could not read existing queue: {e}")

    h_state = load_harvester_state()
    completed_set: Set[str] = set(h_state.get("completed_queries", []))
    current_page = int(h_state.get("current_page", 1))

    # Count already-queued leads per slot so under-served slots (e.g. Slot 1 & Slot 4) get priority
    existing_slot_counts: Dict[str, int] = {"1": 0, "2": 0, "3": 0, "4": 0}
    for item in existing_pending:
        rs = (item.get("schedule", {}).get("region_slot") or "").lower()
        for s_id in ("1", "2", "3", "4"):
            if f"slot {s_id}" in rs:
                existing_slot_counts[s_id] += 1
                break

    # Interleave slots 1, 2, 3, 4 round-robin, putting lowest-queued slots first
    by_slot: Dict[str, List[Tuple[str, str, str, str, str, str]]] = {"1": [], "2": [], "3": [], "4": []}
    for q_tuple in CITY_QUERIES:
        by_slot[q_tuple[0]].append(q_tuple)

    slot_priority = sorted(("1", "2", "3", "4"), key=lambda s: existing_slot_counts[s])
    interleaved: List[Tuple[str, str, str, str, str, str]] = []
    max_len = max(len(v) for v in by_slot.values())
    for i in range(max_len):
        for s_id in slot_priority:
            if i < len(by_slot[s_id]):
                interleaved.append(by_slot[s_id][i])

    print("=" * 80)
    print(f"🕌 MISHKAH AI: Automated Non-US Mosque Harvester (Target: {target_new} NEW verified mosques)")
    print(f"🛡️  Deduplication Guard: {len(sent_emails)} contacted emails & {len(sent_domains)} mosque domains loaded")
    print(f"📦 Preserved Unsent Queue: {len(existing_pending)} mosques {existing_slot_counts} | Discovery Page: {current_page}")
    print("=" * 80)

    newly_verified: List[Dict[str, Any]] = []
    queries_used = 0
    per_slot_cap = max(15, int(target_new * 0.35))
    new_slot_counts = {"1": 0, "2": 0, "3": 0, "4": 0}
    serper_exhausted = not bool(api_key)
    pages_checked = 0

    while not serper_exhausted and len(newly_verified) < target_new and queries_used < max_queries and pages_checked < 3:
        pending_queries = [q for q in interleaved if f"{q[1]}::p{current_page}" not in completed_set]
        if not pending_queries:
            current_page = 1 if current_page >= 3 else current_page + 1
            h_state["current_page"] = current_page
            if current_page == 1:
                completed_set.clear()
            pages_checked += 1
            continue

        # Sort pending queries dynamically so slots with fewer total queued leads run first
        pending_queries.sort(key=lambda q: existing_slot_counts[q[0]] + new_slot_counts[q[0]])

        progressed_in_page = False
        for slot_id, query, city, country, gl, lang in pending_queries:
            if serper_exhausted or len(newly_verified) >= target_new or queries_used >= max_queries:
                break

            # Keep slots balanced so Slot 1 & Slot 4 don't starve
            total_s = existing_slot_counts[slot_id] + new_slot_counts[slot_id]
            min_total = min(existing_slot_counts[s] + new_slot_counts[s] for s in ("1", "2", "3", "4"))
            if total_s >= max(25, min_total + 15) and queries_used < max_queries - 6:
                continue

            q_key = f"{query}::p{current_page}"
            queries_used += 1
            progressed_in_page = True
            print(f"[{queries_used}/{max_queries}] 🔍 Slot {slot_id} | '{query}' (p{current_page}) | Verified: {len(newly_verified)}/{target_new}")

            try:
                places = serper_search_places(query, gl=gl, page=current_page, api_key=api_key)
                if lang == "de":
                    web_q = f"{query} Kontakt Impressum email"
                elif lang == "fr":
                    web_q = f"{query} contact email"
                else:
                    web_q = f"{query} contact email"
                organic = serper_search_web(web_q, gl=gl, page=current_page, api_key=api_key)
                completed_set.add(q_key)
            except SerperCreditsExhausted as e:
                logger.warning(f"⚠️ Serper unavailable ({e}). Switching immediately to free global mosque discovery!")
                serper_exhausted = True
                break

            raw_candidates: List[Dict[str, Any]] = []
            seen_query_domains: Set[str] = set()

            for pl in places:
                title = (pl.get("title") or "").strip()
                website = (pl.get("website") or "").strip()
                address = (pl.get("address") or "").strip()
                category = (pl.get("category") or "").strip()
                if not title or not website:
                    continue
                if not is_likely_mosque(title, category):
                    continue
                pre_dom = norm_domain(website)
                if is_us_address(address, pre_dom):
                    continue
                if pre_dom != "google.com" and (
                    is_blocked_domain(pre_dom) or pre_dom in seen_domains or pre_dom in seen_query_domains
                ):
                    continue
                if pre_dom and pre_dom != "google.com":
                    seen_query_domains.add(pre_dom)
                raw_candidates.append({
                    "brand_name": title,
                    "raw_website": website,
                    "address": address,
                    "city": city,
                    "country": country,
                    "slot_id": slot_id,
                    "language": lang,
                    "snippet_emails": [],
                })

            for item in organic:
                title = (item.get("title") or "").strip()
                link = (item.get("link") or "").strip()
                snippet = (item.get("snippet") or "").strip()
                if not link:
                    continue
                pre_dom = norm_domain(link)
                if is_blocked_domain(pre_dom) or pre_dom in seen_domains or pre_dom in seen_query_domains:
                    continue
                if is_us_address(snippet + " " + title, pre_dom):
                    continue
                if not is_likely_mosque(title + " " + pre_dom, ""):
                    continue
                # Require organic web results to have a mosque/islamic keyword in domain or URL path
                # so news articles / tourism guides / general directories are excluded
                link_low = link.lower()
                if not any(h in link_low for h in ("mosque", "masjid", "musjid", "islam", "muslim", "moschee", "mosquee", "moskee", "mezquita", "moschea", "camii", "markaz", "darul", "ditib", "igmg", "vikz")):
                    continue
                snip_ems = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", snippet)
                seen_query_domains.add(pre_dom)
                raw_candidates.append({
                    "brand_name": title,
                    "raw_website": link,
                    "address": f"{city}, {country}",
                    "city": city,
                    "country": country,
                    "slot_id": slot_id,
                    "language": lang,
                    "snippet_emails": snip_ems,
                })

            if not raw_candidates:
                continue

            print(f"   ↳ Enriching {len(raw_candidates)} candidate mosques (Maps + Web) in parallel...")
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
                results = list(ex.map(enrich_single_candidate, raw_candidates))

            for res in results:
                if not res or len(newly_verified) >= target_new:
                    continue
                em = res["best_contact_email"].strip().lower()
                dom = norm_domain(res["website_domain"])
                ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""

                if em in seen_emails:
                    continue
                if dom and dom not in PUBLIC_DOMAINS and dom in seen_domains:
                    continue
                if ed and ed not in PUBLIC_DOMAINS and ed in seen_domains:
                    continue

                seen_emails.add(em)
                if dom and dom not in PUBLIC_DOMAINS:
                    seen_domains.add(dom)
                if ed and ed not in PUBLIC_DOMAINS:
                    seen_domains.add(ed)

                subj, body = build_localized_pitch(res["brand_name"], res["city"], res["country"], res["language"])
                s_meta = SLOT_META[res["slot_id"]]

                prospect = {
                    "brand_name": res["brand_name"],
                    "best_contact_email": em,
                    "mx_server": res["mx_server"],
                    "website_domain": dom,
                    "product_name": "Mishkah AI (Real-Time Khutbah Translation)",
                    "product_price": "Free Friday Trial",
                    "city": res["city"],
                    "country": res["country"],
                    "language": res["language"],
                    "address": res["address"],
                    "schedule": {
                        "region_slot": s_meta["region_slot"],
                        "timezone": s_meta["timezone"],
                        "local_window": s_meta["local_window"],
                        "optimal_bst_window": s_meta["optimal_bst_window"],
                    },
                    "cold_email_subject": subj,
                    "cold_email_body": body,
                }
                newly_verified.append(prospect)
                new_slot_counts[res["slot_id"]] += 1
                print(f"   ✨ [{len(newly_verified)}/{target_new}] PASSED ({res['country']}/{res['language']}): {res['brand_name']} -> {em} (MX: {res['mx_server']})")

        if not progressed_in_page:
            current_page = 1 if current_page >= 3 else current_page + 1
            h_state["current_page"] = current_page
            if current_page == 1:
                completed_set.clear()
            pages_checked += 1

    # Free Zero-API-Credit Fallback (Wikidata SPARQL + Canada MosqueDirectory) whenever Serper is out or short
    if len(newly_verified) < target_new:
        print("🌐 Running Zero-API-Cost Global Mosque Discovery (Wikidata SPARQL + MosqueDirectory.ca)...")
        free_cands: List[Dict[str, Any]] = []
        wd_cands = gather_free_wikidata_candidates(seen_domains)
        ca_cands = gather_free_canada_directory_candidates(seen_domains, max_pages=90)
        # Interleave Wikidata across slots + Canada directory for balanced timezone batches
        by_s: Dict[str, List[Dict[str, Any]]] = {"1": [], "2": [], "3": [], "4": []}
        for c in wd_cands + ca_cands:
            by_s[c["slot_id"]].append(c)
        max_l = max((len(v) for v in by_s.values()), default=0)
        for idx in range(max_l):
            for sid in ("1", "2", "3", "4"):
                if idx < len(by_s[sid]):
                    free_cands.append(by_s[sid][idx])

        print(f"   ↳ Discovered {len(free_cands)} fresh unseen candidate mosque websites (WD={len(wd_cands)}, CA={len(ca_cands)}). Enriching...")
        chunk_size = 45
        for start in range(0, len(free_cands), chunk_size):
            if len(newly_verified) >= target_new:
                break
            batch = free_cands[start : start + chunk_size]
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
                results = list(ex.map(enrich_single_candidate, batch))
            for res in results:
                if not res or len(newly_verified) >= target_new:
                    continue
                em = res["best_contact_email"].strip().lower()
                dom = norm_domain(res["website_domain"])
                ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
                if em in seen_emails:
                    continue
                if dom and dom not in PUBLIC_DOMAINS and dom in seen_domains:
                    continue
                if ed and ed not in PUBLIC_DOMAINS and ed in seen_domains:
                    continue
                seen_emails.add(em)
                if dom and dom not in PUBLIC_DOMAINS:
                    seen_domains.add(dom)
                if ed and ed not in PUBLIC_DOMAINS:
                    seen_domains.add(ed)

                subj, body = build_localized_pitch(res["brand_name"], res["city"], res["country"], res["language"])
                s_meta = SLOT_META[res["slot_id"]]
                newly_verified.append({
                    "brand_name": res["brand_name"],
                    "best_contact_email": em,
                    "mx_server": res["mx_server"],
                    "website_domain": dom,
                    "product_name": "Mishkah AI (Real-Time Khutbah Translation)",
                    "product_price": "Free Friday Trial",
                    "city": res["city"],
                    "country": res["country"],
                    "language": res["language"],
                    "address": res["address"],
                    "schedule": {
                        "region_slot": s_meta["region_slot"],
                        "timezone": s_meta["timezone"],
                        "local_window": s_meta["local_window"],
                        "optimal_bst_window": s_meta["optimal_bst_window"],
                    },
                    "cold_email_subject": subj,
                    "cold_email_body": body,
                })
                new_slot_counts[res["slot_id"]] += 1
                print(f"   ✨ [{len(newly_verified)}/{target_new}] PASSED ({res['country']}/{res['language']}): {res['brand_name']} -> {em} (MX: {res['mx_server']})")

    combined = existing_pending + newly_verified

    if not dry_run:
        h_state["completed_queries"] = sorted(list(completed_set))
        h_state["current_page"] = current_page
        save_harvester_state(h_state)

        OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_JSON.write_text(json.dumps(combined, indent=2, ensure_ascii=False), encoding="utf-8")

        fieldnames = [
            "brand_name", "best_contact_email", "mx_server", "website_domain",
            "product_name", "product_price", "city", "country", "language",
            "region_slot", "timezone", "local_window", "optimal_bst_window",
            "cold_email_subject", "cold_email_body",
        ]
        with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for p in combined:
                sc = p.get("schedule", {})
                w.writerow({
                    "brand_name": p.get("brand_name", ""),
                    "best_contact_email": p.get("best_contact_email", ""),
                    "mx_server": p.get("mx_server", ""),
                    "website_domain": p.get("website_domain", ""),
                    "product_name": p.get("product_name", ""),
                    "product_price": p.get("product_price", ""),
                    "city": p.get("city", ""),
                    "country": p.get("country", ""),
                    "language": p.get("language", "en"),
                    "region_slot": sc.get("region_slot", ""),
                    "timezone": sc.get("timezone", ""),
                    "local_window": sc.get("local_window", ""),
                    "optimal_bst_window": sc.get("optimal_bst_window", ""),
                    "cold_email_subject": p.get("cold_email_subject", ""),
                    "cold_email_body": p.get("cold_email_body", ""),
                })

    slot_totals = {"1": 0, "2": 0, "3": 0, "4": 0}
    for p in combined:
        rs = p.get("schedule", {}).get("region_slot", "").lower()
        for sid in ("1", "2", "3", "4"):
            if f"slot {sid}" in rs:
                slot_totals[sid] += 1
                break

    print("=" * 80)
    print(f"🎉 Harvest Complete! New Verified: {len(newly_verified)} | Preserved: {len(existing_pending)} | Total Queued: {len(combined)}")
    print(f"📊 Slot Breakdown: Slot 1={slot_totals['1']} | Slot 2={slot_totals['2']} | Slot 3={slot_totals['3']} | Slot 4={slot_totals['4']}")
    if not dry_run:
        print(f"📁 JSON: file://{OUTPUT_JSON}")
        print(f"📁 CSV:  file://{OUTPUT_CSV}")
    print("=" * 80)

    return {
        "new_verified": len(newly_verified),
        "preserved": len(existing_pending),
        "total_queued": len(combined),
        "slot_totals": slot_totals,
        "queries_used": queries_used,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Mishkah AI Automated Non-US Mosque Harvester")
    parser.add_argument("--limit", "-l", type=int, default=85, help="Target NEW verified mosques to harvest (default: 85)")
    parser.add_argument("--max-queries", "-q", type=int, default=45, help="Max Serper /places queries per run (default: 45)")
    parser.add_argument("--no-preserve", action="store_true", help="Do not preserve existing unsent queue")
    parser.add_argument("--dry-run", action="store_true", help="Test harvest without saving files or advancing cursor")
    args = parser.parse_args()

    harvest_non_us_mosques(
        target_new=args.limit,
        max_queries=args.max_queries,
        preserve_existing=not args.no_preserve,
        dry_run=args.dry_run,
    )
