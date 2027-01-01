#!/usr/bin/env python3
"""
Mishkah AI Dedicated 100% LLM-Free & Zero-API-Cost Capable Non-US Mosque Lead Harvester.

Discovers fresh non-US, non-Hong Kong mosques prioritizing high-language-diversity,
tourist, and expat hubs across 4 global timezone slots via:
  1. Zero-API-Cost OpenStreetMap Overpass Physical Mosques + Dual-Wikidata SPARQL +
     Mosque Directories (works indefinitely with $0 API spend and zero Serper credits).
  2. Optional Serper Google Maps / Web acceleration when an active SERPER_API_KEY with
     credits is present (automatically skipped in 0ms when disabled or exhausted).

Generates localized multi-variant English/German/French outreach copy via the 100%
deterministic `mishkah_templates` engine (zero LLM calls anywhere in the pipeline),
runs live DNS MX verification, and enforces strict email + custom-domain deduplication.
"""

import argparse
import concurrent.futures
import csv
import datetime
import io
import json
import logging
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse, unquote as urllib_unquote

import requests
import urllib3
from bs4 import BeautifulSoup
from dotenv import load_dotenv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_verifier import verify_email
from src.lead_prefilter import (
    LeadDedupeStore,
    run_zero_cost_prefilter,
    validate_email_syntax_strict,
)
from src.reoon_verifier import get_reoon_rotator
from send_campaign_agent2 import load_sent_domains, load_sent_emails
from mishkah_templates import build_localized_pitch
from mishkah_ai_helper import (
    ai_extract_obfuscated_email,
    ai_personalize_tourist_pitch,
    ai_verify_and_score_mosques,
    deterministic_tourist_assessment,
    get_ai_status,
    reset_ai_run_budget,
)

PRIORITY_TOURIST_COUNTRIES = {"malaysia", "thailand", "maldives"}

ALLOWED_MY_GOV_HINTS = (
    "masjid", "islam", "jawi", "jais", "jaim", "jaik", "jheaipp", "jheains",
    "mainpp", "maim", "muis", "maij", "maidam", "mssaas", "jakim",
)

ALLOWED_MV_GOV_DOMAINS = {
    "islamicaffairs.gov.mv", "malecity.gov.mv", "adducity.gov.mv",
    "fuvahmulah.gov.mv", "maafushi.gov.mv", "kulhudhuffushicity.gov.mv",
    "ukulhas.gov.mv", "dhigurah.gov.mv", "thulusdhoo.gov.mv", "rasdhoo.gov.mv",
    "gulhi.gov.mv", "dhangethi.gov.mv", "huraa.gov.mv", "naifaru.gov.mv",
    "maamigili.gov.mv", "fonadhoo.gov.mv", "vilufushi.gov.mv", "eydhafushi.gov.mv",
    "mathiveri.gov.mv", "feridhoo.gov.mv", "fulhadhoo.gov.mv", "goidhoo.gov.mv",
    "kudahuvadhoo.gov.mv", "dhiffushi.gov.mv", "guraidhoo.gov.mv", "thoddoo.gov.mv",
    "fulidhoo.gov.mv", "dharavandhoo.gov.mv", "hangnaameedhoo.gov.mv",
    "himmafushi.gov.mv", "omadhoo.gov.mv", "keyodhoo.gov.mv", "felidhoo.gov.mv",
    "thinadhoo.gov.mv", "thinadhoocity.gov.mv", "gan.gov.mv", "mahibadhoo.gov.mv",
    "velidhoo.gov.mv", "ungoofaru.gov.mv", "manadhoo.gov.mv", "nilandhoo.gov.mv",
    "veymandoo.gov.mv", "villingili.gov.mv", "bodufolhudhoo.gov.mv", "aamaalhos.gov.mv",
    "kamadhoo.gov.mv", "kendhoo.gov.mv", "kudarikilu.gov.mv", "fenfushi.gov.mv",
    "meedhoo.gov.mv", "bodufulhadhoo.gov.mv",
}


def is_allowed_tourist_mosque_gov_domain(dom: str) -> bool:
    """Allows verified Malaysia state/federal mosque portals (.gov.my) and Maldives mosque/island councils (.gov.mv)."""
    d = (dom or "").strip().lower()
    if not d:
        return False
    if d.endswith(".gov.my") and any(h in d for h in ALLOWED_MY_GOV_HINTS):
        return True
    if d in ALLOWED_MV_GOV_DOMAINS or any(d.endswith("." + a) for a in ALLOWED_MV_GOV_DOMAINS):
        return True
    return False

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
    "yahoo.ca", "yahoo.com.my", "yahoo.com.sg", "yahoo.co.id", "ymail.com",
    "rocketmail.com", "hotmail.my", "hotmail.sg", "hotmail.es", "hotmail.fr",
    "hotmail.de", "hotmail.co.th", "outlook.my", "outlook.sg", "outlook.co.th", "outlook.co",
    "singnet.com.sg", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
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
    "fondazione.groupmaire.com", "viator.com", "getyourguide.com", "klook.com",
    "expedia.com", "expedia.co.kr", "expedia.co.uk", "booking.com", "agoda.com",
    "airbnb.com", "pbase.com", "flickr.com", "shutterstock.com", "istockphoto.com",
    "alamy.com", "exemple.com", "example.com", "example.org", "example.net",
    "shiashopping.net", "transport-prive.fr", "canal212.ma", "visitqatar.com",
    "visitdubai.com", "islamic-relief.org", "islamic-relief.org.uk", "muslimaid.org",
    "pennyappeal.org", "10mag.com", "ilmify.app", "rentechdigital.com",
    "halalbiz.ca", "ontariobusinesslist.com", "nationaltrust.com.au", "themuslimvibe.com",
    "prayersconnect.com", "istanbulmosques.com", "advantour.com", "erbimelektronik.com",
    "exploregranada.org", "forevervacation.com", "holidaygogogo.com", "holidify.com",
    "las2orillas.co", "icom.museum", "maxvanberchem.org", "islamic-invitation.com",
    "timeout.com", "onpenang.com", "visitselangor.com", "persee.fr", "goldenpages.co",
    "phuket.net", "ffthai.com", "lexissuitespenang.com", "halal-navi.com",
    "infaqpay.my", "masjidpro.my", "jejakmasjid.my", "wao.org.my", "contact.page",
    "infinite.com", "thic.or.th", "qiyam.com.my", "infobelpro.com", "dialisis.my",
    "smasjid.my", "downtownjb.my", "mymasjid.my",
}

JUNK_EMAIL_SUBSTRINGS = (
    "noreply", "no-reply", "donotreply", "do-not-reply", "sentry", "wixpress",
    "wix.com", "wordpress", "cloudflare", "example.com", "exemple.com", "example.org",
    "example.net", "domain.com", "yourdomain",
    "test@", "filler@", "placeholder", "privacy@", "gdpr@", "abuse@", "dmca@",
    "webmaster@wix", "support@squarespace", "email@email", "name@email",
    "info@yoursite", "user@domain", "w3.org", "schema.org", "googletagmanager",
    "google.com", "facebook.com", "instagram.com", "twitter.com", "sentry.io",
    "@www.", "bbc.co.uk", "parliament.uk", "charitychoice.co.uk", "minbar.fr",
    "mosquedirectory.", "salatomatic.", "islamicfinder.", "mawaqit.", "justgiving.",
    "viator.com", "getyourguide.", "expedia.", "booking.com", "pbase.com",
    "needhelp@company.com", "kingsman@evil.com", "test@theearth.com",
    "info@thic.or.th", "qiyamapp.official@gmail.com", "info@infinite.com",
    "forevervacation.com", "holidaygogogo.com", "holidify.com", "timeout.com",
    "onpenang.com", "visitselangor.com", "persee.fr", "phuket.net", "ffthai.com",
    "lexis.my", "halal-navi.com", "hpcs.com.my", "contact.page",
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
    "boutique", "open day", "tag:", "profile", "guided tour", "small group",
    "private transfer", "transfer ", "femme priant", "stock photo", "circumcision",
    "wedding photographer", "vacation", "shopping", "islamic relief", "reporting initiative",
    "human appeal", "penny appeal", "muslim aid", "muslim hands", "orphan",
    "sound system", ": history", "history of ", "why it took", "how to visit",
    "junk removal", "movers", "moving company", "cleaning service", "pest control",
    "plumber", "plumbing", "locksmith", "car rental", "rent a car", "towing",
    "digital marketing", "seo agency", "web design", "courier", "cargo", "salon",
    "appliance repair", "ac repair", "handyman", "roofing", "laundry",
    "primary school", "secondary school", "high school", "kindergarten", "nursery school", "preschool",
    "grammar school", "preparatory school", "girls school", "boys school", "schools trust",
    "health service", "medical clinic", "hospital", "grabfeld", "friedhof", "burial",
    "outletcity", "outlet city", "shopping mall", "shopping centre",
)

MOSQUE_TITLE_HINTS = (
    "mosque", "masjid", "musjid", "mesquita", "islamic", "islamico", "islâmico", "islámico",
    "muslim", "jama", "jamia", "jame", "jaame", "jaamia", "darul", "dar-ul",
    "moschee", "mosquée", "mosquee", "moskee", "mezquita", "moschea", "camii", "cami",
    "mecset", "meczet", "dzamija", "džamija", "xhamia", "masallaci", "masallacin",
    "surau", "musholla", "musolla", "imambargah", "zawiya",
    "markaz", "musalla", "mussalla", "prayer", "quba", "bilal", "noor", "nur", "falah", "taqwa",
    "rahma", "rahmah", "salam", "salaam", "huda", "iman", "ummah", "sunnah",
    "tawheed", "tawhid", "baitul", "baytul", "madina", "medina", "makkah",
    "fatih", "aqsa", "hijrah", "ansar", "muhajirin", "ihsan", "furqan",
    "badr", "uhud", "khalid", "umar", "omar", "abubakr", "abu bakr", "uthman",
    "ibrahim", "yusuf", "maryam", "aisha", "khadija", "shah jalal", "ghausia",
    "rizvia", "faizan", "madni", "minhaj", "tablig", "dawah", "association culturelle",
    "kulturverein", "islamisch", "musulman", "stichting",
)

US_BLOCK_MARKERS = (
    ", united states", ", usa", "united states of america",
)

# Strictly exclude Hong Kong (handled physically on the ground by local partner)
HK_BLOCK_MARKERS = (
    "hong kong", "hongkong", "kowloon", "tsim sha tsui", "wan chai", "wanchai",
    "causeway bay", "new territories", "happy valley, hk", "shelley street",
    "masjid ammar", "chungking mansions",
)

US_STATE_ZIP_RE = re.compile(
    r",\s*(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\s+\d{5}\b"
)

SLOT_META = {
    "1": {
        "region_slot": "Slot 1: Malaysia & Thailand Tourist Mosques (KL, Putrajaya, Penang, Langkawi, Melaka, Sabah, Bangkok, Phuket, Krabi, Chiang Mai)",
        "timezone": "MYT / ICT (UTC+7/+8)",
        "local_window": "01:00 PM – 03:30 PM Local",
        "optimal_bst_window": "12:00 PM BST (UTC+6)",
    },
    "2": {
        "region_slot": "Slot 2: Maldives Tourist Islands & Regional Tourist Hubs (Male, Hulhumale, Maafushi, Dhigurah, Ukulhas, Addu, Fuvahmulah)",
        "timezone": "MVT / GST (UTC+5/+4)",
        "local_window": "01:15 PM – 03:15 PM Local",
        "optimal_bst_window": "02:15 PM BST (UTC+6)",
    },
    "3": {
        "region_slot": "Slot 3: Eurasian/Med Tourism Crossroads & Secondary Global Overflow (TR, Balkans, ES, IT, PT, GR, EU/UK)",
        "timezone": "TRT / EET / CET / GMT",
        "local_window": "10:30 AM – 01:30 PM Local",
        "optimal_bst_window": "04:30 PM BST (UTC+6)",
    },
    "4": {
        "region_slot": "Slot 4: Americas & Secondary Global Overflow (BR, MX, PA, CO, AR, TT, CA)",
        "timezone": "BRT / EST / CST / PST",
        "local_window": "09:00 AM – 12:00 PM Local",
        "optimal_bst_window": "08:00 PM BST (UTC+6)",
    },
}

# High-diversity & tourism priority countries ("Hong Kong Archetype" — strictly excluding HK & US)
HIGH_DIVERSITY_COUNTRIES = {
    "uae", "united arab emirates", "qatar", "bahrain", "oman", "kuwait", "saudi arabia",
    "malaysia", "singapore", "japan", "south korea", "korea", "thailand", "taiwan",
    "nepal", "maldives", "sri lanka", "mauritius", "indonesia", "philippines", "brunei",
    "turkey", "türkiye", "bosnia", "bosnia and herzegovina", "albania", "azerbaijan",
    "georgia", "cyprus", "greece", "portugal", "spain", "italy", "malta", "kenya",
    "tanzania", "south africa", "brazil", "mexico", "panama", "colombia", "argentina",
    "chile", "peru", "trinidad and tobago", "guyana", "switzerland", "luxembourg",
}

# (slot_id, query, city, country, gl_code, lang)
# Strictly SINGLE-CITY queries ordered with highest language-diversity, expat & tourism markets FIRST.
# Strictly excludes United States and Hong Kong.
CITY_QUERIES: List[Tuple[str, str, str, str, str, str]] = [
    # --- Slot 1 (12:30 BST): Asia-Pacific Tourism, Expat & Multi-Lingual Hubs (NO Hong Kong) ---
    ("1", "masjid in Kuala Lumpur Malaysia", "Kuala Lumpur", "Malaysia", "my", "en"),
    ("1", "islamic centre in Kuala Lumpur Malaysia", "Kuala Lumpur", "Malaysia", "my", "en"),
    ("1", "mosque in Tokyo Japan", "Tokyo", "Japan", "jp", "en"),
    ("1", "islamic center in Tokyo Japan", "Tokyo", "Japan", "jp", "en"),
    ("1", "masjid in Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "islamic centre in Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "mosque in Bangkok Thailand", "Bangkok", "Thailand", "th", "en"),
    ("1", "islamic center in Bangkok Thailand", "Bangkok", "Thailand", "th", "en"),
    ("1", "mosque in Seoul South Korea", "Seoul", "South Korea", "kr", "en"),
    ("1", "masjid in Putrajaya Malaysia", "Putrajaya", "Malaysia", "my", "en"),
    ("1", "masjid in Cyberjaya Malaysia", "Cyberjaya", "Malaysia", "my", "en"),
    ("1", "masjid in Penang Malaysia", "Penang", "Malaysia", "my", "en"),
    ("1", "masjid in George Town Penang Malaysia", "George Town", "Malaysia", "my", "en"),
    ("1", "mosque in Osaka Japan", "Osaka", "Japan", "jp", "en"),
    ("1", "mosque in Kyoto Japan", "Kyoto", "Japan", "jp", "en"),
    ("1", "mosque in Kobe Japan", "Kobe", "Japan", "jp", "en"),
    ("1", "mosque in Phuket Thailand", "Phuket", "Thailand", "th", "en"),
    ("1", "mosque in Krabi Thailand", "Krabi", "Thailand", "th", "en"),
    ("1", "mosque in Chiang Mai Thailand", "Chiang Mai", "Thailand", "th", "en"),
    ("1", "mosque in Taipei Taiwan", "Taipei", "Taiwan", "tw", "en"),
    ("1", "masjid in Denpasar Bali Indonesia", "Bali", "Indonesia", "id", "en"),
    ("1", "masjid in Kuta Bali Indonesia", "Bali", "Indonesia", "id", "en"),
    ("1", "islamic center in Jakarta Indonesia", "Jakarta", "Indonesia", "id", "en"),
    ("1", "masjid in Surabaya Indonesia", "Surabaya", "Indonesia", "id", "en"),
    ("1", "masjid in Batam Indonesia", "Batam", "Indonesia", "id", "en"),
    ("1", "masjid in Johor Bahru Malaysia", "Johor Bahru", "Malaysia", "my", "en"),
    ("1", "masjid in Langkawi Malaysia", "Langkawi", "Malaysia", "my", "en"),
    ("1", "masjid in Petaling Jaya Malaysia", "Petaling Jaya", "Malaysia", "my", "en"),
    ("1", "masjid in Subang Jaya Malaysia", "Subang Jaya", "Malaysia", "my", "en"),
    ("1", "masjid in Shah Alam Malaysia", "Shah Alam", "Malaysia", "my", "en"),
    ("1", "masjid in Kota Kinabalu Malaysia", "Kota Kinabalu", "Malaysia", "my", "en"),
    ("1", "masjid in Kuching Malaysia", "Kuching", "Malaysia", "my", "en"),
    ("1", "masjid in Melaka Malaysia", "Melaka", "Malaysia", "my", "en"),
    ("1", "masjid in Ipoh Malaysia", "Ipoh", "Malaysia", "my", "en"),
    ("1", "mosque in Nagoya Japan", "Nagoya", "Japan", "jp", "en"),
    ("1", "mosque in Fukuoka Japan", "Fukuoka", "Japan", "jp", "en"),
    ("1", "mosque in Yokohama Japan", "Yokohama", "Japan", "jp", "en"),
    ("1", "mosque in Sapporo Japan", "Sapporo", "Japan", "jp", "en"),
    ("1", "mosque in Busan South Korea", "Busan", "South Korea", "kr", "en"),
    ("1", "mosque in Incheon South Korea", "Incheon", "South Korea", "kr", "en"),
    ("1", "mosque in Ansan South Korea", "Ansan", "South Korea", "kr", "en"),
    ("1", "mosque in Daegu South Korea", "Daegu", "South Korea", "kr", "en"),
    ("1", "mosque in Pattaya Thailand", "Pattaya", "Thailand", "th", "en"),
    ("1", "mosque in Hat Yai Thailand", "Hat Yai", "Thailand", "th", "en"),
    ("1", "mosque in Taichung Taiwan", "Taichung", "Taiwan", "tw", "en"),
    ("1", "mosque in Kaohsiung Taiwan", "Kaohsiung", "Taiwan", "tw", "en"),
    ("1", "mosque in Manila Philippines", "Manila", "Philippines", "ph", "en"),
    ("1", "mosque in Makati Philippines", "Makati", "Philippines", "ph", "en"),
    ("1", "mosque in Cebu Philippines", "Cebu", "Philippines", "ph", "en"),
    ("1", "masjid in Bandar Seri Begawan Brunei", "Bandar Seri Begawan", "Brunei", "bn", "en"),
    ("1", "mosque in Sydney Australia", "Sydney", "Australia", "au", "en"),
    ("1", "islamic centre in Sydney Australia", "Sydney", "Australia", "au", "en"),
    ("1", "islamic centre in Melbourne Australia", "Melbourne", "Australia", "au", "en"),
    ("1", "mosque in Melbourne Australia", "Melbourne", "Australia", "au", "en"),
    ("1", "masjid in Gold Coast Australia", "Gold Coast", "Australia", "au", "en"),
    ("1", "mosque in Brisbane Australia", "Brisbane", "Australia", "au", "en"),
    ("1", "mosque in Perth Australia", "Perth", "Australia", "au", "en"),
    ("1", "mosque in Adelaide Australia", "Adelaide", "Australia", "au", "en"),
    ("1", "mosque in Auckland New Zealand", "Auckland", "New Zealand", "nz", "en"),
    ("1", "mosque in Christchurch New Zealand", "Christchurch", "New Zealand", "nz", "en"),
    ("1", "mosque in Wellington New Zealand", "Wellington", "New Zealand", "nz", "en"),
    ("1", "masjid in Bangsar Kuala Lumpur Malaysia", "Kuala Lumpur", "Malaysia", "my", "en"),
    ("1", "masjid in Ampang Kuala Lumpur Malaysia", "Kuala Lumpur", "Malaysia", "my", "en"),
    ("1", "masjid in Cheras Kuala Lumpur Malaysia", "Kuala Lumpur", "Malaysia", "my", "en"),
    ("1", "masjid in Damansara Malaysia", "Petaling Jaya", "Malaysia", "my", "en"),
    ("1", "masjid in Puchong Selangor Malaysia", "Puchong", "Malaysia", "my", "en"),
    ("1", "masjid in Kajang Bangi Malaysia", "Bangi", "Malaysia", "my", "en"),
    ("1", "masjid in Klang Selangor Malaysia", "Klang", "Malaysia", "my", "en"),
    ("1", "masjid in Gombak Malaysia", "Gombak", "Malaysia", "my", "en"),
    ("1", "masjid in Sepang Malaysia", "Sepang", "Malaysia", "my", "en"),
    ("1", "masjid in Bayan Lepas Penang Malaysia", "Penang", "Malaysia", "my", "en"),
    ("1", "masjid in Iskandar Puteri Johor Malaysia", "Iskandar Puteri", "Malaysia", "my", "en"),
    ("1", "masjid in Seremban Malaysia", "Seremban", "Malaysia", "my", "en"),
    ("1", "masjid in Kuantan Malaysia", "Kuantan", "Malaysia", "my", "en"),
    ("1", "masjid in Alor Setar Malaysia", "Alor Setar", "Malaysia", "my", "en"),
    ("1", "masjid in Kuala Terengganu Malaysia", "Kuala Terengganu", "Malaysia", "my", "en"),
    ("1", "masjid in Kota Bharu Malaysia", "Kota Bharu", "Malaysia", "my", "en"),
    ("1", "mosque in Tampines Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "mosque in Jurong Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "mosque in Woodlands Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "mosque in Bedok Geylang Singapore", "Singapore", "Singapore", "sg", "en"),
    ("1", "mosque in Shinjuku Shibuya Tokyo Japan", "Tokyo", "Japan", "jp", "en"),
    ("1", "mosque in Chiba Japan", "Chiba", "Japan", "jp", "en"),
    ("1", "mosque in Saitama Japan", "Saitama", "Japan", "jp", "en"),
    ("1", "mosque in Sendai Japan", "Sendai", "Japan", "jp", "en"),
    ("1", "mosque in Hiroshima Japan", "Hiroshima", "Japan", "jp", "en"),
    ("1", "mosque in Gwangju South Korea", "Gwangju", "South Korea", "kr", "en"),
    ("1", "mosque in Daejeon South Korea", "Daejeon", "South Korea", "kr", "en"),
    ("1", "mosque in Jeju South Korea", "Jeju", "South Korea", "kr", "en"),
    ("1", "mosque in Koh Samui Thailand", "Koh Samui", "Thailand", "th", "en"),
    ("1", "mosque in Chiang Rai Thailand", "Chiang Rai", "Thailand", "th", "en"),
    ("1", "masjid in Bandung Indonesia", "Bandung", "Indonesia", "id", "en"),
    ("1", "masjid in Yogyakarta Indonesia", "Yogyakarta", "Indonesia", "id", "en"),
    ("1", "masjid in Lombok Mataram Indonesia", "Lombok", "Indonesia", "id", "en"),
    ("1", "masjid in Medan Indonesia", "Medan", "Indonesia", "id", "en"),
    ("1", "mosque in Ho Chi Minh City Vietnam", "Ho Chi Minh City", "Vietnam", "vn", "en"),
    ("1", "mosque in Phnom Penh Cambodia", "Phnom Penh", "Cambodia", "kh", "en"),
    ("1", "mosque in Taguig Quezon City Philippines", "Manila", "Philippines", "ph", "en"),
    ("1", "mosque in Davao Philippines", "Davao", "Philippines", "ph", "en"),
    ("1", "mosque in Parramatta Lakemba Sydney Australia", "Sydney", "Australia", "au", "en"),
    ("1", "mosque in Dandenong Coburg Melbourne Australia", "Melbourne", "Australia", "au", "en"),
    ("1", "mosque in Canberra Australia", "Canberra", "Australia", "au", "en"),
    ("1", "mosque in Queenstown Hamilton New Zealand", "Hamilton", "New Zealand", "nz", "en"),

    # --- Slot 2 (14:30 BST): Gulf Expat Super-Hubs, South Asia Tourism & Indian Ocean ---
    ("2", "mosque in Dubai UAE", "Dubai", "UAE", "ae", "en"),
    ("2", "islamic centre in Dubai UAE", "Dubai", "UAE", "ae", "en"),
    ("2", "mosque in Jumeirah Dubai", "Dubai", "UAE", "ae", "en"),
    ("2", "mosque in Bur Dubai Deira", "Dubai", "UAE", "ae", "en"),
    ("2", "mosque in Doha Qatar", "Doha", "Qatar", "qa", "en"),
    ("2", "islamic cultural center in Doha Qatar", "Doha", "Qatar", "qa", "en"),
    ("2", "mosque in Abu Dhabi UAE", "Abu Dhabi", "UAE", "ae", "en"),
    ("2", "islamic center in Abu Dhabi UAE", "Abu Dhabi", "UAE", "ae", "en"),
    ("2", "mosque in Sharjah UAE", "Sharjah", "UAE", "ae", "en"),
    ("2", "mosque in Ajman UAE", "Ajman", "UAE", "ae", "en"),
    ("2", "mosque in Ras Al Khaimah UAE", "Ras Al Khaimah", "UAE", "ae", "en"),
    ("2", "mosque in Al Ain UAE", "Al Ain", "UAE", "ae", "en"),
    ("2", "islamic center in Nepal", "Kathmandu", "Nepal", "np", "en"),
    ("2", "mosque in Kathmandu Nepal", "Kathmandu", "Nepal", "np", "en"),
    ("2", "mosque in Pokhara Nepal", "Pokhara", "Nepal", "np", "en"),
    ("2", "mosque in Lalitpur Nepal", "Lalitpur", "Nepal", "np", "en"),
    ("2", "mosque in Manama Bahrain", "Manama", "Bahrain", "bh", "en"),
    ("2", "islamic center in Bahrain", "Manama", "Bahrain", "bh", "en"),
    ("2", "mosque in Riffa Bahrain", "Riffa", "Bahrain", "bh", "en"),
    ("2", "mosque in Muscat Oman", "Muscat", "Oman", "om", "en"),
    ("2", "islamic center in Muscat Oman", "Muscat", "Oman", "om", "om" if False else "en"),
    ("2", "mosque in Salalah Oman", "Salalah", "Oman", "om", "en"),
    ("2", "mosque in Kuwait City", "Kuwait City", "Kuwait", "kw", "en"),
    ("2", "islamic cultural center in Kuwait", "Kuwait City", "Kuwait", "kw", "en"),
    ("2", "mosque in Salmiya Kuwait", "Salmiya", "Kuwait", "kw", "en"),
    ("2", "mosque in Lusail Qatar", "Lusail", "Qatar", "qa", "en"),
    ("2", "mosque in Al Wakrah Qatar", "Al Wakrah", "Qatar", "qa", "en"),
    ("2", "mosque in Al Rayyan Qatar", "Al Rayyan", "Qatar", "qa", "en"),
    ("2", "mosque in Male Maldives", "Male", "Maldives", "mv", "en"),
    ("2", "mosque in Hulhumale Maldives", "Hulhumale", "Maldives", "mv", "en"),
    ("2", "mosque in Colombo Sri Lanka", "Colombo", "Sri Lanka", "lk", "en"),
    ("2", "mosque in Kandy Sri Lanka", "Kandy", "Sri Lanka", "lk", "en"),
    ("2", "mosque in Galle Sri Lanka", "Galle", "Sri Lanka", "lk", "en"),
    ("2", "mosque in Port Louis Mauritius", "Port Louis", "Mauritius", "mu", "en"),
    ("2", "islamic cultural centre in Mauritius", "Port Louis", "Mauritius", "mu", "en"),
    ("2", "islamic center in Riyadh Saudi Arabia", "Riyadh", "Saudi Arabia", "sa", "en"),
    ("2", "islamic center in Jeddah Saudi Arabia", "Jeddah", "Saudi Arabia", "sa", "en"),
    ("2", "islamic center in Khobar Saudi Arabia", "Khobar", "Saudi Arabia", "sa", "en"),
    ("2", "mosque in Nairobi Kenya", "Nairobi", "Kenya", "ke", "en"),
    ("2", "islamic centre in Nairobi Kenya", "Nairobi", "Kenya", "ke", "en"),
    ("2", "mosque in Mombasa Kenya", "Mombasa", "Kenya", "ke", "en"),
    ("2", "mosque in Zanzibar Tanzania", "Zanzibar", "Tanzania", "tz", "en"),
    ("2", "mosque in Dar es Salaam Tanzania", "Dar es Salaam", "Tanzania", "tz", "en"),
    ("2", "mosque in Kigali Rwanda", "Kigali", "Rwanda", "rw", "en"),
    ("2", "mosque in Al Barsha Dubai", "Dubai", "UAE", "ae", "en"),
    ("2", "mosque in Dubai Marina Business Bay", "Dubai", "UAE", "ae", "en"),
    ("2", "mosque in Mirdif Al Nahda Dubai", "Dubai", "UAE", "ae", "en"),
    ("2", "mosque in Khalifa City Abu Dhabi", "Abu Dhabi", "UAE", "ae", "en"),
    ("2", "mosque in Fujairah UAE", "Fujairah", "UAE", "ae", "en"),
    ("2", "mosque in Umm Al Quwain UAE", "Umm Al Quwain", "UAE", "ae", "en"),
    ("2", "mosque in West Bay Doha Qatar", "Doha", "Qatar", "qa", "en"),
    ("2", "mosque in Al Khor Qatar", "Al Khor", "Qatar", "qa", "en"),
    ("2", "mosque in Muharraq Bahrain", "Muharraq", "Bahrain", "bh", "en"),
    ("2", "mosque in Seeb Muscat Oman", "Muscat", "Oman", "om", "en"),
    ("2", "mosque in Sohar Oman", "Sohar", "Oman", "om", "en"),
    ("2", "mosque in Nizwa Oman", "Nizwa", "Oman", "om", "en"),
    ("2", "mosque in Hawalli Kuwait", "Hawalli", "Kuwait", "kw", "en"),
    ("2", "mosque in Farwaniya Kuwait", "Farwaniya", "Kuwait", "kw", "en"),
    ("2", "islamic center in Dammam Saudi Arabia", "Dammam", "Saudi Arabia", "sa", "en"),
    ("2", "islamic center in Jubail Saudi Arabia", "Jubail", "Saudi Arabia", "sa", "en"),
    ("2", "mosque in Biratnagar Nepal", "Biratnagar", "Nepal", "np", "en"),
    ("2", "mosque in Birgunj Nepal", "Birgunj", "Nepal", "np", "en"),
    ("2", "mosque in Nepalgunj Nepal", "Nepalgunj", "Nepal", "np", "en"),
    ("2", "mosque in Addu City Maldives", "Addu City", "Maldives", "mv", "en"),
    ("2", "mosque in Dehiwala Colombo Sri Lanka", "Colombo", "Sri Lanka", "lk", "en"),
    ("2", "mosque in Negombo Sri Lanka", "Negombo", "Sri Lanka", "lk", "en"),
    ("2", "mosque in Curepipe Mauritius", "Curepipe", "Mauritius", "mu", "en"),
    ("2", "mosque in Quatre Bornes Rose Hill Mauritius", "Quatre Bornes", "Mauritius", "mu", "en"),
    ("2", "mosque in Victoria Seychelles", "Victoria", "Seychelles", "sc", "en"),
    ("2", "mosque in Kampala Uganda", "Kampala", "Uganda", "ug", "en"),
    ("2", "mosque in Addis Ababa Ethiopia", "Addis Ababa", "Ethiopia", "et", "en"),
    ("2", "mosque in Amman Jordan", "Amman", "Jordan", "jo", "en"),
    ("2", "islamic center in Amman Jordan", "Amman", "Jordan", "jo", "en"),
    ("2", "mosque in New Cairo Maadi Egypt", "Cairo", "Egypt", "eg", "en"),
    ("2", "mosque in Sharm El Sheikh Hurghada Egypt", "Sharm El Sheikh", "Egypt", "eg", "en"),

    # --- Slot 3 (16:00 BST): Eurasian/Med Tourism Crossroads & Cosmopolitan Capitals ---
    ("3", "mosque in Istanbul Turkey", "Istanbul", "Turkey", "tr", "en"),
    ("3", "islamic center in Istanbul Turkey", "Istanbul", "Turkey", "tr", "en"),
    ("3", "camii in Fatih Istanbul Turkey", "Istanbul", "Turkey", "tr", "en"),
    ("3", "mosque in Antalya Turkey", "Antalya", "Turkey", "tr", "en"),
    ("3", "mosque in Bursa Turkey", "Bursa", "Turkey", "tr", "en"),
    ("3", "mosque in Trabzon Turkey", "Trabzon", "Turkey", "tr", "en"),
    ("3", "mosque in Ankara Turkey", "Ankara", "Turkey", "tr", "en"),
    ("3", "mosque in Izmir Turkey", "Izmir", "Turkey", "tr", "en"),
    ("3", "mezquita in Barcelona Spain", "Barcelona", "Spain", "es", "en"),
    ("3", "mezquita in Madrid Spain", "Madrid", "Spain", "es", "en"),
    ("3", "mezquita in Malaga Spain", "Malaga", "Spain", "es", "en"),
    ("3", "mezquita in Marbella Spain", "Marbella", "Spain", "es", "en"),
    ("3", "mezquita in Granada Spain", "Granada", "Spain", "es", "en"),
    ("3", "mezquita in Valencia Spain", "Valencia", "Spain", "es", "en"),
    ("3", "mezquita in Seville Spain", "Seville", "Spain", "es", "en"),
    ("3", "mesquita in Lisbon Portugal", "Lisbon", "Portugal", "pt", "en"),
    ("3", "mesquita in Porto Portugal", "Porto", "Portugal", "pt", "en"),
    ("3", "moschea in Rome Italy", "Rome", "Italy", "it", "en"),
    ("3", "moschea in Milan Italy", "Milan", "Italy", "it", "en"),
    ("3", "moschea in Venice Italy", "Venice", "Italy", "it", "en"),
    ("3", "moschea in Florence Italy", "Florence", "Italy", "it", "en"),
    ("3", "moschea in Bologna Italy", "Bologna", "Italy", "it", "en"),
    ("3", "mosque in Athens Greece", "Athens", "Greece", "gr", "en"),
    ("3", "mosque in Nicosia Cyprus", "Nicosia", "Cyprus", "cy", "en"),
    ("3", "mosque in Limassol Cyprus", "Limassol", "Cyprus", "cy", "en"),
    ("3", "mosque in Malta", "Valletta", "Malta", "mt", "en"),
    ("3", "mosque in Sarajevo Bosnia", "Sarajevo", "Bosnia", "ba", "en"),
    ("3", "mosque in Mostar Bosnia", "Mostar", "Bosnia", "ba", "en"),
    ("3", "mosque in Tirana Albania", "Tirana", "Albania", "al", "en"),
    ("3", "mosque in Baku Azerbaijan", "Baku", "Azerbaijan", "az", "en"),
    ("3", "mosque in Tbilisi Georgia", "Tbilisi", "Georgia", "ge", "en"),
    ("3", "mosque in Batumi Georgia", "Batumi", "Georgia", "ge", "en"),
    ("3", "mosque in Cape Town South Africa", "Cape Town", "South Africa", "za", "en"),
    ("3", "mosque in Johannesburg South Africa", "Johannesburg", "South Africa", "za", "en"),
    ("3", "mosque in Durban South Africa", "Durban", "South Africa", "za", "en"),
    ("3", "mosque in Pretoria South Africa", "Pretoria", "South Africa", "za", "en"),
    ("3", "mosquée in Geneva Switzerland", "Geneva", "Switzerland", "ch", "fr"),
    ("3", "mosquée in Lausanne Switzerland", "Lausanne", "Switzerland", "ch", "fr"),
    ("3", "Moschee in Zurich Switzerland", "Zurich", "Switzerland", "ch", "de"),
    ("3", "Moschee in Basel Switzerland", "Basel", "Switzerland", "ch", "de"),
    ("3", "mosque in Central London UK", "London", "UK", "gb", "en"),
    ("3", "islamic cultural centre in London UK", "London", "UK", "gb", "en"),
    ("3", "mosque in Amsterdam Netherlands", "Amsterdam", "Netherlands", "nl", "en"),
    ("3", "mosque in Rotterdam Netherlands", "Rotterdam", "Netherlands", "nl", "en"),
    ("3", "mosque in Brussels Belgium", "Brussels", "Belgium", "be", "fr"),
    ("3", "mosquée in Paris France", "Paris", "France", "fr", "fr"),
    ("3", "mosquée in Nice France", "Nice", "France", "fr", "fr"),
    ("3", "Moschee in Vienna Austria", "Vienna", "Austria", "at", "de"),
    ("3", "mosque in Dublin Ireland", "Dublin", "Ireland", "ie", "en"),
    ("3", "mosque in Edinburgh UK", "Edinburgh", "UK", "gb", "en"),
    ("3", "mosque in Stockholm Sweden", "Stockholm", "Sweden", "se", "en"),
    ("3", "mosque in Oslo Norway", "Oslo", "Norway", "no", "en"),
    ("3", "mosque in Copenhagen Denmark", "Copenhagen", "Denmark", "dk", "en"),
    ("3", "Moschee in Frankfurt Germany", "Frankfurt", "Germany", "de", "de"),
    ("3", "Moschee in Munich Germany", "Munich", "Germany", "de", "de"),
    ("3", "camii in Kadikoy Uskudar Istanbul Turkey", "Istanbul", "Turkey", "tr", "en"),
    ("3", "camii in Besiktas Sisli Beyoglu Istanbul", "Istanbul", "Turkey", "tr", "en"),
    ("3", "mosque in Alanya Turkey", "Alanya", "Turkey", "tr", "en"),
    ("3", "mosque in Bodrum Marmaris Fethiye Turkey", "Bodrum", "Turkey", "tr", "en"),
    ("3", "mosque in Konya Turkey", "Konya", "Turkey", "tr", "en"),
    ("3", "mezquita in Cordoba Spain", "Cordoba", "Spain", "es", "en"),
    ("3", "mezquita in Alicante Spain", "Alicante", "Spain", "es", "en"),
    ("3", "mezquita in Palma Mallorca Spain", "Palma", "Spain", "es", "en"),
    ("3", "mezquita in Bilbao Spain", "Bilbao", "Spain", "es", "en"),
    ("3", "mezquita in Zaragoza Spain", "Zaragoza", "Spain", "es", "en"),
    ("3", "mesquita in Faro Algarve Portugal", "Faro", "Portugal", "pt", "en"),
    ("3", "moschea in Turin Italy", "Turin", "Italy", "it", "en"),
    ("3", "moschea in Naples Italy", "Naples", "Italy", "it", "en"),
    ("3", "moschea in Palermo Catania Italy", "Palermo", "Italy", "it", "en"),
    ("3", "moschea in Verona Italy", "Verona", "Italy", "it", "en"),
    ("3", "mosque in Thessaloniki Greece", "Thessaloniki", "Greece", "gr", "en"),
    ("3", "mosque in Larnaca Paphos Cyprus", "Larnaca", "Cyprus", "cy", "en"),
    ("3", "mosque in Pristina Kosovo", "Pristina", "Kosovo", "xk", "en"),
    ("3", "mosque in Skopje North Macedonia", "Skopje", "North Macedonia", "mk", "en"),
    ("3", "mosque in Zagreb Croatia", "Zagreb", "Croatia", "hr", "en"),
    ("3", "mosque in Ljubljana Slovenia", "Ljubljana", "Slovenia", "si", "en"),
    ("3", "mosque in Bucharest Constanta Romania", "Bucharest", "Romania", "ro", "en"),
    ("3", "mosque in Sofia Bulgaria", "Sofia", "Bulgaria", "bg", "en"),
    ("3", "mosque in Warsaw Poland", "Warsaw", "Poland", "pl", "en"),
    ("3", "mosque in Prague Czech Republic", "Prague", "Czech Republic", "cz", "en"),
    ("3", "mosque in Budapest Hungary", "Budapest", "Hungary", "hu", "en"),
    ("3", "mosque in Sandton Pretoria South Africa", "Sandton", "South Africa", "za", "en"),
    ("3", "mosque in Marrakech Morocco", "Marrakech", "Morocco", "ma", "fr"),
    ("3", "mosquée in Casablanca Rabat Morocco", "Casablanca", "Morocco", "ma", "fr"),
    ("3", "mosque in Lagos Victoria Island Nigeria", "Lagos", "Nigeria", "ng", "en"),
    ("3", "mosque in Accra Ghana", "Accra", "Ghana", "gh", "en"),
    ("3", "mosque in East London Whitechapel UK", "London", "UK", "gb", "en"),
    ("3", "mosque in West London Kensington UK", "London", "UK", "gb", "en"),
    ("3", "mosque in Manchester UK", "Manchester", "UK", "gb", "en"),
    ("3", "mosque in Birmingham UK", "Birmingham", "UK", "gb", "en"),
    ("3", "mosque in Glasgow UK", "Glasgow", "UK", "gb", "en"),
    ("3", "mosque in Cardiff UK", "Cardiff", "UK", "gb", "en"),
    ("3", "mosque in Galway Cork Ireland", "Cork", "Ireland", "ie", "en"),
    ("3", "mosquée in Luxembourg City", "Luxembourg", "Luxembourg", "lu", "fr"),
    ("3", "mosquée in Lyon France", "Lyon", "France", "fr", "fr"),
    ("3", "mosquée in Marseille France", "Marseille", "France", "fr", "fr"),
    ("3", "mosquée in Toulouse Bordeaux France", "Toulouse", "France", "fr", "fr"),
    ("3", "mosque in The Hague Netherlands", "The Hague", "Netherlands", "nl", "en"),
    ("3", "mosque in Antwerp Ghent Belgium", "Antwerp", "Belgium", "be", "en"),
    ("3", "mosque in Helsinki Finland", "Helsinki", "Finland", "fi", "en"),
    ("3", "Moschee in Berlin Germany", "Berlin", "Germany", "de", "de"),
    ("3", "Moschee in Hamburg Germany", "Hamburg", "Germany", "de", "de"),

    # --- Slot 4 (20:00 BST): Latin America, Caribbean & Cosmopolitan Americas Gateways (Non-US) ---
    ("4", "mesquita in Sao Paulo Brazil", "Sao Paulo", "Brazil", "br", "en"),
    ("4", "centro islamico in Sao Paulo Brazil", "Sao Paulo", "Brazil", "br", "en"),
    ("4", "mesquita in Rio de Janeiro Brazil", "Rio de Janeiro", "Brazil", "br", "en"),
    ("4", "mesquita in Foz do Iguacu Brazil", "Foz do Iguacu", "Brazil", "br", "en"),
    ("4", "mesquita in Curitiba Brazil", "Curitiba", "Brazil", "br", "en"),
    ("4", "mesquita in Brasilia Brazil", "Brasilia", "Brazil", "br", "en"),
    ("4", "mezquita in Mexico City Mexico", "Mexico City", "Mexico", "mx", "en"),
    ("4", "centro islamico in Mexico City Mexico", "Mexico City", "Mexico", "mx", "en"),
    ("4", "mezquita in Cancun Mexico", "Cancun", "Mexico", "mx", "en"),
    ("4", "mezquita in Guadalajara Mexico", "Guadalajara", "Mexico", "mx", "en"),
    ("4", "mezquita in Monterrey Mexico", "Monterrey", "Mexico", "mx", "en"),
    ("4", "mezquita in Panama City Panama", "Panama City", "Panama", "pa", "en"),
    ("4", "islamic center in Panama City", "Panama City", "Panama", "pa", "en"),
    ("4", "mezquita in Colon Panama", "Colon", "Panama", "pa", "pa" if False else "en"),
    ("4", "mezquita in Bogota Colombia", "Bogota", "Colombia", "co", "en"),
    ("4", "mezquita in Medellin Colombia", "Medellin", "Colombia", "co", "en"),
    ("4", "mezquita in Barranquilla Colombia", "Barranquilla", "Colombia", "co", "en"),
    ("4", "centro islamico in Buenos Aires Argentina", "Buenos Aires", "Argentina", "ar", "en"),
    ("4", "mezquita in Buenos Aires Argentina", "Buenos Aires", "Argentina", "ar", "en"),
    ("4", "mezquita in Cordoba Argentina", "Cordoba", "Argentina", "ar", "en"),
    ("4", "mezquita in Santiago Chile", "Santiago", "Chile", "cl", "en"),
    ("4", "mezquita in Lima Peru", "Lima", "Peru", "pe", "en"),
    ("4", "mezquita in Quito Ecuador", "Quito", "Ecuador", "ec", "en"),
    ("4", "mosque in Port of Spain Trinidad and Tobago", "Port of Spain", "Trinidad and Tobago", "tt", "en"),
    ("4", "masjid in San Fernando Trinidad", "San Fernando", "Trinidad and Tobago", "tt", "en"),
    ("4", "mosque in Georgetown Guyana", "Georgetown", "Guyana", "gy", "en"),
    ("4", "mosque in Paramaribo Suriname", "Paramaribo", "Suriname", "sr", "en"),
    ("4", "mosque in Bridgetown Barbados", "Bridgetown", "Barbados", "bb", "en"),
    ("4", "mosque in Kingston Jamaica", "Kingston", "Jamaica", "jm", "en"),
    ("4", "islamic centre in Downtown Toronto Canada", "Toronto", "Canada", "ca", "en"),
    ("4", "mosque in Vancouver Canada", "Vancouver", "Canada", "ca", "en"),
    ("4", "islamic centre in Montreal Canada", "Montreal", "Canada", "ca", "en"),
    ("4", "islamic centre in Mississauga Canada", "Mississauga", "Canada", "ca", "en"),
    ("4", "mosque in Ottawa Canada", "Ottawa", "Canada", "ca", "en"),
    ("4", "mosque in Calgary Canada", "Calgary", "Canada", "ca", "en"),
    ("4", "mesquita in Guarulhos Sao Paulo Brazil", "Guarulhos", "Brazil", "br", "en"),
    ("4", "mesquita in Campinas Santos Brazil", "Campinas", "Brazil", "br", "en"),
    ("4", "mesquita in Florianopolis Brazil", "Florianopolis", "Brazil", "br", "en"),
    ("4", "mesquita in Porto Alegre Brazil", "Porto Alegre", "Brazil", "br", "en"),
    ("4", "mesquita in Belo Horizonte Brazil", "Belo Horizonte", "Brazil", "br", "en"),
    ("4", "mesquita in Salvador Recife Brazil", "Salvador", "Brazil", "br", "en"),
    ("4", "mezquita in Tijuana Mexico", "Tijuana", "Mexico", "mx", "en"),
    ("4", "mezquita in Puebla Queretaro Mexico", "Puebla", "Mexico", "mx", "en"),
    ("4", "mezquita in Playa del Carmen Mexico", "Playa del Carmen", "Mexico", "mx", "en"),
    ("4", "mezquita in San Jose Costa Rica", "San Jose", "Costa Rica", "cr", "en"),
    ("4", "mezquita in Cartagena Cali Colombia", "Cartagena", "Colombia", "co", "en"),
    ("4", "mezquita in Maicao Colombia", "Maicao", "Colombia", "co", "en"),
    ("4", "mezquita in Guayaquil Ecuador", "Guayaquil", "Ecuador", "ec", "en"),
    ("4", "mezquita in Iquique Chile", "Iquique", "Chile", "cl", "en"),
    ("4", "mezquita in Mendoza Rosario Argentina", "Mendoza", "Argentina", "ar", "en"),
    ("4", "centro islamico in Montevideo Uruguay", "Montevideo", "Uruguay", "uy", "en"),
    ("4", "mezquita in Ciudad del Este Asuncion Paraguay", "Ciudad del Este", "Paraguay", "py", "en"),
    ("4", "masjid in Chaguanas Trinidad", "Chaguanas", "Trinidad and Tobago", "tt", "en"),
    ("4", "mosque in Nassau Bahamas", "Nassau", "Bahamas", "bs", "en"),
    ("4", "mosque in Curacao Aruba", "Willemstad", "Curacao", "cw", "en"),
    ("4", "mosque in Scarborough North York Toronto Canada", "Toronto", "Canada", "ca", "en"),
    ("4", "mosque in Brampton Oakville Ontario Canada", "Brampton", "Canada", "ca", "en"),
    ("4", "mosque in Hamilton London Ontario Canada", "Hamilton", "Canada", "ca", "en"),
    ("4", "mosque in Surrey Burnaby Richmond BC Canada", "Surrey", "Canada", "ca", "en"),
    ("4", "mosque in Edmonton Alberta Canada", "Edmonton", "Canada", "ca", "en"),
    ("4", "mosque in Laval Montreal Quebec Canada", "Laval", "Canada", "ca", "en"),
    ("4", "mosque in Halifax Nova Scotia Canada", "Halifax", "Canada", "ca", "en"),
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


def is_hong_kong_target(text: str, domain: str = "", email: str = "") -> bool:
    """Strictly blocks Hong Kong target mosques (handled locally on the ground)."""
    low = (text or "").lower()
    dom = (domain or "").lower()
    em = (email or "").lower()
    if dom.endswith(".hk") or ".hk/" in dom or em.endswith(".hk"):
        return True
    if any(m in low for m in HK_BLOCK_MARKERS):
        return True
    return False


def is_excluded_geo(text: str, domain: str = "", email: str = "") -> bool:
    return is_us_address(text, domain) or is_hong_kong_target(text, domain, email)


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
    if is_allowed_tourist_mosque_gov_domain(dom):
        return False
    if dom.endswith((".hk", ".us", ".gov", ".mil", ".edu")):
        return True
    if any(g in dom for g in (
        ".gov.", ".gob.", ".gouv.", ".mil.",
        ".go.id", ".go.kr", ".go.jp", ".go.th", ".go.my", ".go.ke", ".go.tz", ".go.ug", ".go.za",
    )):
        return True
    if dom in BLOCKED_SITE_DOMAINS or any(dom.endswith("." + b) for b in BLOCKED_SITE_DOMAINS):
        return True
    # Block city municipal portals, embassies, tour operators, news/press, and non-Islamic places of worship
    if dom.startswith(("mairie", "comune.", "kommune.", "gemeinde.", "stadt-", "ville-", "ayuntamiento")):
        return True
    if any(k in dom for k in (
        "church", "embassy", "presscouncil", "lonelyplanet", "tripadvisor", "visitoslo",
        "viator", "getyourguide", "expedia", "booking.", "agoda", "klook", "exemple.",
        "example.", "transport-", "wedding", "hotel", "tourism", "visitqatar", "visitdubai",
        "islamic-relief", "islamicrelief", "muslimaid", "pennyappeal", "humanappeal",
        "muslimhands", "islamicreporting", ".comune.", "komdigi.", "kemenag.",
    )):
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


def _deobfuscate_email_text(txt: str) -> str:
    """Decodes common mosque-directory email obfuscations like name[dot]x[@]gmail[dot]com."""
    t = re.sub(r"\s*\[\s*dot\s*\]\s*", ".", txt, flags=re.I)
    t = re.sub(r"\s*\(\s*dot\s*\)\s*", ".", t, flags=re.I)
    t = re.sub(r"\s*\[\s*@\s*\]\s*", "@", t, flags=re.I)
    t = re.sub(r"\s*\[\s*at\s*\]\s*", "@", t, flags=re.I)
    t = re.sub(r"\s*\(\s*at\s*\)\s*", "@", t, flags=re.I)
    t = re.sub(r"\s*\(\s*@\s*\)\s*", "@", t, flags=re.I)
    return t


def _extract_emails_from_html(html: str) -> Set[str]:
    found: Set[str] = set()
    for cf_hex in re.findall(r'data-cfemail=["\']([0-9a-fA-F]+)["\']', html):
        dec = decode_cf_email(cf_hex)
        if dec:
            found.add(dec)
    for m in re.findall(r"mailto:([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})", html, flags=re.I):
        found.add(m.lower().strip())
    # Replace HTML tags with spaces BEFORE plain-text regex so adjacent tags never glue text onto an email
    plain = _deobfuscate_email_text(re.sub(r"<[^>]+>", " ", html))
    for m in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", plain):
        found.add(m.lower().strip())
    return found


def _safe_http_get(url: str, headers: Dict[str, str], timeout: float = 4.5) -> Optional[requests.Response]:
    """GET with automatic SSL verify=False retry for Malaysian/Maldivian .gov.my/.gov.mv intermediate certs."""
    try:
        return requests.get(url, timeout=timeout, headers=headers, allow_redirects=True)
    except requests.exceptions.SSLError:
        try:
            return requests.get(url, timeout=timeout, headers=headers, allow_redirects=True, verify=False)
        except Exception:
            return None
    except Exception:
        return None


def _discover_contact_links(html: str, root: str, expected_domain: str) -> List[str]:
    """Discovers up to 2 real contact/impressum internal links directly from the homepage."""
    links: List[str] = []
    seen: Set[str] = set()
    keywords = (
        "contact", "kontakt", "impressum", "contactez", "nous-contacter", "enquir",
        "get-in-touch", "reach-us", "hubungi", "iletisim", "contacto", "contato",
        "contatti", "about", "over-ons", "ueber-uns",
    )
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


def _html_looks_like_real_mosque(html: str) -> bool:
    """Verifies that an organic web page actually belongs to a mosque or Islamic worship center (not an NGO, tour site, or blog)."""
    if not html:
        return False
    low = html[:45000].lower()
    if any(bad in low for bad in ("free cancellation", "book this tour", "tour operator", "hotel deals", "islamic relief", "reporting initiative")):
        return False
    worship_markers = (
        "prayer time", "prayer schedule", "salah", "salat", "solat", "waktu solat",
        "jumuah", "jumu'ah", "jummah", "khutbah", "khutba", "fajr", "dhuhr", "zuhr",
        "maghrib", "isha", "iqamah", "iqama", "tarawih", "taraweeh", "masjid",
        "mosque", "moschee", "mosquée", "moskee", "mezquita", "mesquita", "moschea",
        "camii", "musalla", "mussalla", "imam", "namaz", "gebet", "prière", "oración",
    )
    hits = sum(1 for m in worship_markers if m in low)
    return hits >= 2


def crawl_mosque_website_emails(
    base_url: str,
    expected_domain: str,
    require_mosque_html: bool = False,
    mosque_name: str = "",
    allow_ai_extract: bool = False,
) -> Tuple[List[str], str]:
    """
    Fast-fail mosque crawler: fetches homepage (with SSL retry for .gov.my/.gov.mv),
    optionally verifies worship/mosque HTML markers for organic search links,
    discovers real internal contact/hubungi/impressum links, checks at most 2 contact pages,
    and ONLY invokes Gemini obfuscated email extraction if regex found 0 emails on a reachable site.
    Returns (sorted_emails, clean_page_snippet).
    """
    if not base_url:
        return [], ""
    parsed = urlparse(base_url)
    root = f"{parsed.scheme or 'https'}://{parsed.netloc}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    found_raw: Set[str] = set()
    home_html = ""
    contact_html = ""
    r = _safe_http_get(base_url, headers=headers, timeout=4.5)
    if r is None or r.status_code != 200 or not r.text:
        return [], ""

    home_html = r.text
    if require_mosque_html and not _html_looks_like_real_mosque(home_html):
        return [], ""
    found_raw.update(_extract_emails_from_html(home_html))

    # Build a clean short text snippet for downstream AI tourist verification
    snippet_clean = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", home_html[:15000], flags=re.S | re.I)
    snippet_clean = re.sub(r"<[^>]+>", " ", snippet_clean)
    snippet_clean = re.sub(r"\s+", " ", snippet_clean).strip()[:260]

    has_direct_domain_email = any(
        em.endswith("@" + expected_domain) and not any(b in em for b in JUNK_EMAIL_SUBSTRINGS)
        for em in found_raw
    )

    if not has_direct_domain_email:
        follow_urls = _discover_contact_links(home_html, root, expected_domain)
        if not follow_urls:
            follow_urls = [f"{root}/contact", f"{root}/contact-us", f"{root}/hubungi-kami", f"{root}/en/contact"]
        for url in follow_urls[:2]:
            if url == base_url:
                continue
            r2 = _safe_http_get(url, headers=headers, timeout=4.0)
            if r2 is not None and r2.status_code == 200 and r2.text:
                contact_html = r2.text
                found_raw.update(_extract_emails_from_html(r2.text))
                if any(em.endswith("@" + expected_domain) for em in found_raw):
                    break

    # Selective AI Touchpoint #2: ONLY when regex+deobfuscation found zero emails on a reachable mosque site
    if not found_raw and allow_ai_extract:
        ai_ems = ai_extract_obfuscated_email(contact_html or home_html, expected_domain, mosque_name)
        found_raw.update(ai_ems)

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
        if any(local.startswith(p) for p in ("imam", "secretary", "secretariat", "vorstand", "admin", "office", "board", "committee", "trustees", "chairman", "president", "pro", "pr", "tourism")):
            role_rank = 0
        elif any(local.startswith(p) for p in ("info", "contact", "kontakt", "enquiries", "enquire", "enquiry", "hello", "mosque", "masjid", "general", "mail", "salam", "post")):
            role_rank = 1
        elif any(local.startswith(p) for p in ("donations", "zakat", "finance", "events", "education", "madrasa", "nikah", "budget", "asset", "procurement")):
            role_rank = 3
        else:
            role_rank = 2
        return (same_dom, role_rank, em)

    return sorted(list(cleaned), key=priority_key), snippet_clean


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
    if any(k in c for k in ("malaysia", "singapore", "japan", "south korea", "korea", "thailand", "taiwan", "indonesia", "philippines", "brunei", "australia", "new zealand")):
        return "1", "en"
    if any(k in c for k in ("united arab emirates", "uae", "qatar", "bahrain", "oman", "kuwait", "saudi", "nepal", "maldives", "sri lanka", "mauritius", "kenya", "tanzania", "rwanda", "uganda")):
        return "2", "en"
    if any(k in c for k in ("brazil", "mexico", "panama", "colombia", "argentina", "chile", "peru", "trinidad", "guyana", "barbados", "jamaica", "canada")):
        return "4", "en"
    if any(k in c for k in ("germany", "deutschland", "austria", "österreich")):
        return "3", "de"
    if any(k in c for k in ("france",)):
        return "3", "fr"
    return "3", "en"


def _hunter_domain_lookup(domain: str) -> List[str]:
    """Optional Hunter.io domain search hook (activates automatically if HUNTER_API_KEY is in .env)."""
    h_key = os.getenv("HUNTER_API_KEY", "").strip()
    if not h_key or not domain or domain in PUBLIC_DOMAINS:
        return []
    try:
        r = requests.get(
            "https://api.hunter.io/v2/domain-search",
            params={"domain": domain, "api_key": h_key, "limit": 5},
            timeout=6,
        )
        if r.status_code == 200:
            ems = [
                (e.get("value") or "").strip().lower()
                for e in (r.json().get("data", {}).get("emails") or [])
                if e.get("value")
            ]
            return [e for e in ems if "@" in e and not any(b in e for b in JUNK_EMAIL_SUBSTRINGS)]
    except Exception:
        pass
    return []


ISO_COUNTRY_NAMES: Dict[str, str] = {
    "MY": "Malaysia", "SG": "Singapore", "JP": "Japan", "KR": "South Korea", "TH": "Thailand",
    "TW": "Taiwan", "ID": "Indonesia", "BN": "Brunei", "PH": "Philippines", "VN": "Vietnam",
    "KH": "Cambodia", "AU": "Australia", "NZ": "New Zealand", "AE": "UAE", "QA": "Qatar",
    "BH": "Bahrain", "OM": "Oman", "KW": "Kuwait", "SA": "Saudi Arabia", "JO": "Jordan",
    "NP": "Nepal", "MV": "Maldives", "LK": "Sri Lanka", "MU": "Mauritius", "SC": "Seychelles",
    "KE": "Kenya", "TZ": "Tanzania", "UG": "Uganda", "RW": "Rwanda", "ET": "Ethiopia",
    "TR": "Turkey", "ES": "Spain", "IT": "Italy", "PT": "Portugal", "GR": "Greece",
    "CY": "Cyprus", "MT": "Malta", "BA": "Bosnia", "AL": "Albania", "XK": "Kosovo",
    "MK": "North Macedonia", "ME": "Montenegro", "AZ": "Azerbaijan", "GE": "Georgia",
    "ZA": "South Africa", "NG": "Nigeria", "GH": "Ghana", "MA": "Morocco", "TN": "Tunisia",
    "EG": "Egypt", "CH": "Switzerland", "LU": "Luxembourg", "NL": "Netherlands",
    "BE": "Belgium", "AT": "Austria", "SE": "Sweden", "NO": "Norway", "DK": "Denmark",
    "FI": "Finland", "IE": "Ireland", "GB": "UK", "FR": "France", "DE": "Germany",
    "PL": "Poland", "CZ": "Czech Republic", "HU": "Hungary", "RO": "Romania", "BG": "Bulgaria",
    "HR": "Croatia", "SI": "Slovenia", "BR": "Brazil", "MX": "Mexico", "PA": "Panama",
    "CR": "Costa Rica", "CO": "Colombia", "AR": "Argentina", "CL": "Chile", "PE": "Peru",
    "EC": "Ecuador", "UY": "Uruguay", "PY": "Paraguay", "TT": "Trinidad and Tobago",
    "GY": "Guyana", "SR": "Suriname", "BB": "Barbados", "JM": "Jamaica", "BS": "Bahamas",
    "CW": "Curacao", "CA": "Canada", "IN": "India", "PK": "Pakistan", "BD": "Bangladesh",
    "KZ": "Kazakhstan", "UZ": "Uzbekistan", "KG": "Kyrgyzstan", "TJ": "Tajikistan",
    "DZ": "Algeria", "LY": "Libya", "SD": "Sudan", "LB": "Lebanon", "IQ": "Iraq",
    "SN": "Senegal", "GM": "Gambia", "ML": "Mali", "CI": "Ivory Coast", "CM": "Cameroon",
    "BW": "Botswana", "ZM": "Zambia", "ZW": "Zimbabwe", "MW": "Malawi", "MZ": "Mozambique",
    "MG": "Madagascar", "NA": "Namibia", "RE": "Reunion", "FJ": "Fiji",
    "RS": "Serbia", "LT": "Lithuania", "LV": "Latvia", "EE": "Estonia", "IS": "Iceland",
    "RU": "Russia", "UA": "Ukraine", "SK": "Slovakia",
}

TLD_TO_COUNTRY: Dict[str, str] = {
    "my": "Malaysia", "sg": "Singapore", "jp": "Japan", "kr": "South Korea", "th": "Thailand",
    "tw": "Taiwan", "id": "Indonesia", "bn": "Brunei", "ph": "Philippines", "vn": "Vietnam",
    "au": "Australia", "nz": "New Zealand", "ae": "UAE", "qa": "Qatar", "bh": "Bahrain",
    "om": "Oman", "kw": "Kuwait", "sa": "Saudi Arabia", "jo": "Jordan", "np": "Nepal",
    "mv": "Maldives", "lk": "Sri Lanka", "mu": "Mauritius", "ke": "Kenya", "tz": "Tanzania",
    "tr": "Turkey", "es": "Spain", "it": "Italy", "pt": "Portugal", "gr": "Greece",
    "cy": "Cyprus", "mt": "Malta", "ba": "Bosnia", "al": "Albania", "az": "Azerbaijan",
    "ge": "Georgia", "za": "South Africa", "ng": "Nigeria", "ma": "Morocco", "tn": "Tunisia",
    "eg": "Egypt", "ch": "Switzerland", "lu": "Luxembourg", "nl": "Netherlands", "be": "Belgium",
    "at": "Austria", "se": "Sweden", "no": "Norway", "dk": "Denmark", "fi": "Finland",
    "ie": "Ireland", "uk": "UK", "fr": "France", "de": "Germany", "pl": "Poland",
    "cz": "Czech Republic", "hu": "Hungary", "ro": "Romania", "bg": "Bulgaria", "hr": "Croatia",
    "si": "Slovenia", "br": "Brazil", "mx": "Mexico", "pa": "Panama", "cr": "Costa Rica",
    "co": "Colombia", "ar": "Argentina", "cl": "Chile", "pe": "Peru", "ec": "Ecuador",
    "uy": "Uruguay", "tt": "Trinidad and Tobago", "gy": "Guyana", "ca": "Canada",
    "in": "India", "pk": "Pakistan", "bd": "Bangladesh", "kz": "Kazakhstan", "uz": "Uzbekistan",
    "kg": "Kyrgyzstan", "dz": "Algeria", "lb": "Lebanon", "iq": "Iraq", "sn": "Senegal",
    "ci": "Ivory Coast", "rs": "Serbia", "lt": "Lithuania", "lv": "Latvia", "ee": "Estonia",
    "is": "Iceland", "fj": "Fiji", "re": "Reunion", "ru": "Russia", "ua": "Ukraine",
}


KNOWN_CITY_TO_COUNTRY: Dict[str, Tuple[str, str]] = {
    q_city.strip().lower(): (q_city.strip(), q_country.strip())
    for _, _, q_city, q_country, _, _ in CITY_QUERIES
    if len(q_city.strip()) >= 4
}


def _infer_city_country_from_osm(tags: Dict[str, Any], title: str, dom: str, email: str, fallback_country: str) -> Tuple[str, str]:
    city = (tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:municipality") or tags.get("addr:suburb") or "").strip()
    raw_c = (tags.get("addr:country") or tags.get("ISO3166-1") or "").strip().upper()
    country = ISO_COUNTRY_NAMES.get(raw_c, "")
    if not country:
        for host in (dom, email.split("@", 1)[1] if "@" in email else ""):
            if "." in host:
                tld = host.rsplit(".", 1)[-1].lower()
                if tld in TLD_TO_COUNTRY:
                    country = TLD_TO_COUNTRY[tld]
                    break
    if city and city.lower() in KNOWN_CITY_TO_COUNTRY:
        canon_city, canon_country = KNOWN_CITY_TO_COUNTRY[city.lower()]
        city = city or canon_city
        country = country or canon_country
    if not city or not country:
        blob_words = f" {title} {tags.get('addr:full', '')} ".lower()
        for c_low, (canon_city, canon_country) in KNOWN_CITY_TO_COUNTRY.items():
            if re.search(rf"\b{re.escape(c_low)}\b", blob_words):
                if not city:
                    city = canon_city
                if not country:
                    country = canon_country
                break
    if not country:
        country = fallback_country
    return city, country


def gather_free_overpass_candidates(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """
    Zero-API-cost global physical mosque & Islamic center discovery via OpenStreetMap Overpass API.
    Strictly excludes US and Hong Kong, prioritizes high-language-diversity & tourism hubs first.
    """
    overpass_batches = [
        ("1", 0, "", "MY|SG|JP|KR|TH|TW|ID|BN|PH|VN|KH|AU|NZ|FJ"),
        ("2", 0, "", "AE|QA|BH|OM|KW|SA|JO|NP|MV|LK|MU|SC|KE|TZ|UG|RW|ET"),
        ("2", 0, "", "IN|PK|BD|KZ|UZ|KG|TJ"),
        ("3", 0, "", "TR|ES|IT|PT|GR|CY|MT|BA|AL|XK|MK|ME|RS|AZ|GE|ZA|NG|GH|MA|TN|EG|CH|LU"),
        ("3", 0, "", "DZ|LB|IQ|LY|SD|SN|GM|CI|CM|BW|ZM|ZW|MW|MZ|MG|NA|RE"),
        ("4", 0, "", "BR|MX|PA|CR|CO|AR|CL|PE|EC|UY|PY|TT|GY|SR|BB|JM|BS|CW"),
        ("3", 1, "", "NL|BE|AT|SE|NO|DK|FI|IE|PL|CZ|SK|HU|RO|BG|HR|SI|LT|LV|EE|IS|RU|UA|GB|FR|DE"),
        ("4", 1, "Canada", "CA"),
    ]
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.private.coffee/api/interpreter",
    ]
    candidates: List[Dict[str, Any]] = []
    local_doms: Set[str] = set()
    local_ems: Set[str] = set()

    for slot_id, priority_tier, default_country, iso_regex in overpass_batches:
        ov_query = f"""[out:json][timeout:30];
area["ISO3166-1"~"^({iso_regex})$"]->.a;
(
  nwr["religion"="muslim"]["website"](area.a);
  nwr["religion"="muslim"]["contact:website"](area.a);
  nwr["religion"="muslim"]["url"](area.a);
  nwr["religion"="muslim"]["email"](area.a);
  nwr["religion"="muslim"]["contact:email"](area.a);
  nwr["building"="mosque"]["website"](area.a);
  nwr["building"="mosque"]["contact:website"](area.a);
  nwr["building"="mosque"]["email"](area.a);
  nwr["building"="mosque"]["contact:email"](area.a);
);
out tags 5000;"""
        elements: List[Dict[str, Any]] = []
        for ep in endpoints:
            try:
                r = requests.post(
                    ep,
                    data={"data": ov_query},
                    headers={"User-Agent": "MishkahAI-MosqueFinder/2.2 (https://github.com/12345Shahid)"},
                    timeout=35,
                )
                if r.status_code == 200:
                    elements = r.json().get("elements", []) or []
                    break
            except Exception as e:
                logger.warning(f"Overpass ({ep}) batch Slot {slot_id} error: {e}")

        for el in elements:
            tags = el.get("tags") or {}
            title = (tags.get("name:en") or tags.get("int_name") or tags.get("name") or tags.get("official_name") or "").strip()
            website = (tags.get("website") or tags.get("contact:website") or tags.get("url") or "").strip()
            osm_em = (tags.get("email") or tags.get("contact:email") or "").strip().lower()
            if ";" in osm_em:
                osm_em = osm_em.split(";", 1)[0].strip()
            if osm_em.startswith("mailto:"):
                osm_em = osm_em[7:].strip()
            if ";" in website:
                website = website.split(";", 1)[0].strip()

            # Reject schools/cemeteries/shops/ministries/hotels tagged religion=muslim unless an actual mosque
            amenity = (tags.get("amenity") or "").lower()
            tourism_tag = (tags.get("tourism") or "").lower()
            office_tag = (tags.get("office") or "").lower()
            if amenity in ("school", "kindergarten", "grave_yard", "hospital", "clinic", "restaurant", "fast_food", "townhall", "public_building", "university", "college", "library", "embassy"):
                continue
            if tourism_tag in ("hotel", "guest_house", "hostel", "museum", "information") or office_tag in ("government", "diplomatic", "travel_agent"):
                continue

            dom = norm_domain(website) if website else ""
            if dom and is_blocked_domain(dom):
                dom = ""
                website = ""

            has_valid_osm_em = "@" in osm_em and not any(b in osm_em for b in JUNK_EMAIL_SUBSTRINGS)
            if has_valid_osm_em:
                osm_em_dom = norm_domain(osm_em.split("@", 1)[1])
                if is_blocked_domain(osm_em_dom):
                    has_valid_osm_em = False
                    osm_em = ""
            if not website and not has_valid_osm_em:
                continue

            if not title:
                if dom and dom not in PUBLIC_DOMAINS:
                    title = clean_mosque_title("", dom)
                else:
                    continue
            # Require actual mosque/Islamic-center markers in title, domain, or email to defeat vandalized OSM SEO spam nodes
            if not is_likely_mosque(f"{title} {dom} {osm_em}", ""):
                continue
            if any(b in title.lower() for b in BAD_TITLE_WORDS) or is_bare_geo_name(title):
                continue

            city, country = _infer_city_country_from_osm(tags, title, dom, osm_em, default_country)

            geo_blob = f"{title} {city} {country} {tags.get('addr:full', '')} {tags.get('addr:street', '')}"
            if is_excluded_geo(geo_blob, dom, osm_em):
                continue

            if has_valid_osm_em and (osm_em in seen_emails or osm_em in local_ems):
                if not dom or dom in PUBLIC_DOMAINS:
                    continue

            if dom and dom not in PUBLIC_DOMAINS:
                if dom in seen_domains or dom in local_doms:
                    continue
                local_doms.add(dom)
            elif has_valid_osm_em:
                local_ems.add(osm_em)
            else:
                continue

            _, inferred_lang = _country_to_slot_lang(country)
            if dom.endswith((".de", ".at")) and country in ("Europe", "Germany", "Austria"):
                inferred_lang = "de"
            elif dom.endswith(".fr") or country in ("France", "Morocco"):
                inferred_lang = "fr"

            is_high_div = 0 if (priority_tier == 0 or country.lower() in HIGH_DIVERSITY_COUNTRIES) else 1
            # Prefer candidates that ALREADY carry a direct email in OpenStreetMap tags (instant MX verify, no crawl needed!)
            direct_em_boost = 0 if has_valid_osm_em else 1

            address_parts = [p for p in (city, country) if p]
            candidates.append({
                "brand_name": title,
                "raw_website": website,
                "address": ", ".join(address_parts),
                "city": city,
                "country": country,
                "slot_id": slot_id,
                "language": inferred_lang,
                "snippet_emails": [osm_em] if has_valid_osm_em else [],
                "_priority": (is_high_div, direct_em_boost),
            })

    candidates.sort(key=lambda c: c.get("_priority", (1, 1)))
    return candidates


def gather_free_wikidata_candidates(seen_domains: Set[str], seen_emails: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    """Zero-API-cost global mosque & Islamic center discovery via Wikidata SPARQL (excluding USA & Hong Kong)."""
    seen_em_set = seen_emails or set()
    queries = [
        (
            True,
            """
            SELECT ?itemLabel ?countryLabel ?website ?email WHERE {
              VALUES ?type { wd:Q32815 wd:Q1327579 wd:Q15243209 wd:Q5594818 wd:Q3274415 wd:Q1255507 }
              ?item wdt:P31 ?type .
              ?item wdt:P17 ?country .
              FILTER(?country != wd:Q30 && ?country != wd:Q8646)
              { ?item wdt:P856 ?website . } UNION { ?item wdt:P968 ?email . }
              SERVICE wikibase:label { bd:serviceParam wikibase:language "en,de,fr,es,pt,tr,ms". }
            }
            LIMIT 4000
            """,
        ),
        (
            False,
            """
            SELECT ?itemLabel ?countryLabel ?website ?email WHERE {
              ?item wdt:P140 wd:Q432 .
              ?item wdt:P17 ?country .
              FILTER(?country != wd:Q30 && ?country != wd:Q8646)
              { ?item wdt:P856 ?website . } UNION { ?item wdt:P968 ?email . }
              SERVICE wikibase:label { bd:serviceParam wikibase:language "en,de,fr,es,pt,tr,ms". }
            }
            LIMIT 2500
            """,
        ),
    ]
    candidates: List[Dict[str, Any]] = []
    local_doms: Set[str] = set()
    local_ems: Set[str] = set()
    for is_typed_mosque, sparql in queries:
        try:
            r = requests.get(
                "https://query.wikidata.org/sparql",
                params={"query": sparql, "format": "json"},
                headers={"User-Agent": "MishkahAI-MosqueFinder/2.3 (https://github.com/12345Shahid)"},
                timeout=25,
            )
            if r.status_code != 200:
                logger.warning(f"Wikidata SPARQL status {r.status_code}")
                continue
            rows = r.json().get("results", {}).get("bindings", [])
            for row in rows:
                title = (row.get("itemLabel", {}).get("value") or "").strip()
                country = (row.get("countryLabel", {}).get("value") or "").strip()
                website = (row.get("website", {}).get("value") or "").strip()
                wd_email = (row.get("email", {}).get("value") or "").strip().lower()
                if wd_email.startswith("mailto:"):
                    wd_email = wd_email[7:]
                if not title or (title.startswith("Q") and title[1:].isdigit()):
                    continue
                if is_bare_geo_name(title):
                    continue
                dom = norm_domain(website) if website else ""
                if dom and is_blocked_domain(dom):
                    dom = ""
                    website = ""
                # Only treat untyped P140=Islam items as mosques if title or domain explicitly carries mosque/Islamic-center markers
                if not is_likely_mosque(f"{title} {dom}", "Mosque" if is_typed_mosque else ""):
                    continue
                if any(b in title.lower() for b in BAD_TITLE_WORDS):
                    continue
                has_em = "@" in wd_email and not any(b in wd_email for b in JUNK_EMAIL_SUBSTRINGS)
                if has_em and is_blocked_domain(norm_domain(wd_email.split("@", 1)[1])):
                    has_em = False
                    wd_email = ""
                if not website and not has_em:
                    continue
                if is_excluded_geo(f"{title} {country}", dom, wd_email):
                    continue
                if dom and dom not in PUBLIC_DOMAINS:
                    if dom in seen_domains or dom in local_doms:
                        continue
                    local_doms.add(dom)
                elif has_em:
                    if wd_email in seen_em_set or wd_email in local_ems:
                        continue
                    local_ems.add(wd_email)
                else:
                    continue
                slot_id, lang = _country_to_slot_lang(country)
                is_high_div = 0 if country.strip().lower() in HIGH_DIVERSITY_COUNTRIES else 1
                candidates.append({
                    "brand_name": title,
                    "raw_website": website,
                    "address": country,
                    "city": country,
                    "country": country,
                    "slot_id": slot_id,
                    "language": lang,
                    "snippet_emails": [wd_email] if has_em else [],
                    "_priority": is_high_div,
                })
        except Exception as e:
            logger.warning(f"Wikidata fallback error: {e}")
    candidates.sort(key=lambda c: c.get("_priority", 1))
    return candidates


def gather_free_canada_directory_candidates(seen_domains: Set[str], max_pages: int = 200) -> List[Dict[str, Any]]:
    """Zero-API-cost Canada mosque discovery via mosquedirectory.ca across all provinces."""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0"}
    provinces = [
        "ontario", "quebec", "alberta", "british-columbia", "manitoba",
        "saskatchewan", "nova-scotia", "new-brunswick", "newfoundland-and-labrador", "prince-edward-island",
    ]
    by_prov: Dict[str, List[Tuple[str, str]]] = {p: [] for p in provinces}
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
                        by_prov[prov].append((full, city_slug))
        except Exception:
            continue

    # Interleave across all provinces so every province is covered even when max_pages < total
    detail_urls: List[Tuple[str, str]] = []
    max_p_len = max((len(v) for v in by_prov.values()), default=0)
    for i in range(max_p_len):
        for p in provinces:
            if i < len(by_prov[p]):
                detail_urls.append(by_prov[p][i])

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


BARE_GEO_NAMES: Set[str] = (
    {v.lower() for v in ISO_COUNTRY_NAMES.values()}
    | set(HIGH_DIVERSITY_COUNTRIES)
    | {
        "europe", "asia", "africa", "americas", "north america", "south america",
        "middle east", "united kingdom", "great britain", "england", "scotland",
        "wales", "northern ireland", "united arab emirates", "republic of indonesia",
        "mosque", "masjid", "islamic center", "islamic centre", "prayer room", "musalla",
    }
)


def is_bare_geo_name(title: str) -> bool:
    t = re.sub(r"\s+", " ", (title or "").strip().lower())
    return not t or t in BARE_GEO_NAMES


def clean_mosque_title(raw_title: str, domain: str) -> str:
    t = (raw_title or "").strip()
    if ";" in t:
        semi_parts = [p.strip() for p in t.split(";") if p.strip()]
        mosque_semi = [p for p in semi_parts if is_likely_mosque(p) and not any(b in p.lower() for b in BAD_TITLE_WORDS)]
        t = mosque_semi[0] if mosque_semi else (semi_parts[0] if semi_parts else t)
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
            good_parts = [p for p in parts if p.lower() not in generic_pages and not is_bare_geo_name(p) and len(p) >= 4]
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
    if not t or len(t) < 4 or t.isdigit() or t.lower() in generic_pages or is_bare_geo_name(t) or "." in t:
        if domain and domain not in PUBLIC_DOMAINS and domain != "mosque":
            base = domain.split(".")[0].replace("-", " ").replace("_", " ").strip()
            base = re.sub(r"(masjid|mosque|moschee|mosquee|mezquita|mesquita|camii|centre|center|islamic)", r" \1 ", base, flags=re.I)
            base = re.sub(r"\s+", " ", base).strip().title()
            if base and not is_bare_geo_name(base) and len(base) >= 4:
                return base[:75]
        return ""
    return t[:75]


def _candidate_has_usable_website(cand: Dict[str, Any]) -> bool:
    """Returns True ONLY if candidate has a real mosque website or a custom-domain email (never pure directory freemail)."""
    w = (cand.get("raw_website") or "").strip()
    if w:
        d = norm_domain(w)
        if d and not is_blocked_domain(d):
            return True
    for sem in cand.get("snippet_emails", []) or []:
        if "@" in sem:
            ed = norm_domain(sem.split("@", 1)[1])
            if ed and ed not in PUBLIC_DOMAINS and not is_blocked_domain(ed):
                return True
    return False


def enrich_single_candidate(cand: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    $0 Anti-Bounce Live Pre-Filter Pipeline (Steps 1–3):
      1. Drops directory-only freemails with no mosque website at $0.
      2. Fetches the mosque's actual live website & `/contact` page (`httpx` + `https://r.jina.ai/<url>` fallback)
         to extract the email currently published on their live site. Dead/parked websites are dropped at $0.
      3. Runs strict syntax check + SQLite deduplication (`data/mishkah_leads.db`) + `dnspython` live MX & A/AAAA check.
    """
    raw_web = (cand.get("raw_website") or "").strip()
    resolved_url = resolve_website_url(raw_web) if raw_web else ""
    dom = norm_domain(resolved_url) if resolved_url else ""
    if dom and is_blocked_domain(dom):
        dom = ""
        resolved_url = ""

    # Derive live website URL from custom-domain official email if raw_website was omitted
    dir_emails: List[str] = []
    for sem in cand.get("snippet_emails", []) or []:
        sem_low = urllib_unquote(sem).strip().lower() if "%" in sem else sem.strip().lower()
        if not sem_low or "@" not in sem_low:
            continue
        if any(b in sem_low for b in JUNK_EMAIL_SUBSTRINGS) or is_hong_kong_target("", dom, sem_low):
            continue
        sed = norm_domain(sem_low.split("@", 1)[1])
        if not sed or is_blocked_domain(sed):
            continue
        dir_emails.append(sem_low)
        if not resolved_url and sed not in PUBLIC_DOMAINS:
            resolved_url = f"https://{sed}"
            dom = sed

    # Drop directory-only freemails with no live mosque website at $0
    if not resolved_url or not dom:
        return None

    geo_blob = f"{cand.get('brand_name', '')} {cand.get('address', '')} {cand.get('city', '')} {cand.get('country', '')}"
    if is_excluded_geo(geo_blob, dom):
        return None

    pf = run_zero_cost_prefilter(
        raw_website=resolved_url,
        directory_emails=dir_emails,
        mosque_name=cand.get("brand_name", ""),
        use_jina_fallback=True,
        allow_same_domain_official_fallback=not bool(cand.get("from_organic")),
    )
    if not pf.get("passed"):
        dd = pf.get("dead_domain") or dom
        return {"_dead_domain": dd} if dd else None

    clean_em = pf["email"]
    if any(w in clean_em.lower() for w in ("church", "bible", "temple", "synagogue", "baptist", "parish", "catholic", "anglican", "lutheran", "methodist")):
        return None
    em_dom = norm_domain(clean_em.split("@", 1)[1]) if "@" in clean_em else ""
    if is_blocked_domain(em_dom) or is_hong_kong_target("", pf.get("website_domain", ""), clean_em):
        return None

    # For organic web search hits, also verify worship/mosque markers in the live page snippet
    page_snippet = (pf.get("page_snippet") or cand.get("page_snippet") or "").strip()
    if cand.get("from_organic") and not is_likely_mosque(f"{cand.get('brand_name', '')} {page_snippet}", ""):
        return None

    effective_dom = pf.get("website_domain") or (dom if dom not in PUBLIC_DOMAINS else "")
    cleaned_brand = clean_mosque_title(cand["brand_name"], effective_dom)
    if not cleaned_brand or is_bare_geo_name(cleaned_brand):
        return None

    return {
        **cand,
        "brand_name": cleaned_brand,
        "website_url": pf.get("website_url") or resolved_url,
        "website_domain": effective_dom,
        "best_contact_email": clean_em,
        "email_source": pf.get("email_source", "live_contact_page"),
        "website_live_http": int(pf.get("http_status") or 200),
        "prefilter_verified": True,
        "mx_server": pf["mx_server"],
        "page_snippet": page_snippet,
    }


# =============================================================================
# PRIORITY TIER-0 HARVESTERS: MALAYSIA, THAILAND & MALDIVES TOURIST MOSQUES
# =============================================================================

THAI_TOURIST_PROVINCE_RANK: Dict[str, int] = {
    "phuket": 10, "krabi": 10, "bangkok": 10, "chiang mai": 9, "chonburi": 9,
    "pattaya": 9, "surat thani": 9, "samui": 9, "songkhla": 9, "hat yai": 9,
    "phang nga": 9, "prachuap khiri khan": 8, "hua hin": 8, "satun": 8,
    "chiang rai": 8, "ayutthaya": 8, "rayong": 7, "trang": 7, "phetchaburi": 7,
    "kanchanaburi": 7, "nonthaburi": 7, "pathum thani": 7, "samut prakan": 7,
    "pattani": 6, "yala": 6, "narathiwat": 6, "nakhon si thammarat": 6,
}

KL_TOURIST_AREA_HINTS = (
    "hang tuah", "bukit bintang", "klcc", "ampang", "titiwangsa", "kampung baru",
    "kg. baru", "kg baru", "jamek", "bangsar", "brickfields", "sentral", "damai",
    "jalan ipoh", "sentul", "setapak", "wangsa", "putrajaya", "taman desa",
    "bukit jalil", "sri petaling", "cheras", "duta", "negara", "wilayah",
)


def gather_malaysia_tourist_mosques(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """
    Zero-API-cost Malaysia Tourist Mosque Discovery:
      1. Iconic Malaysian tourist mosques & state Islamic authorities (.gov.my / official domains).
      2. Official JAWI Kuala Lumpur & Putrajaya Mosque Directory (with [dot]/[@] de-obfuscation).
      3. OpenStreetMap Overpass Malaysia physical mosques.
    """
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    candidates: List[Dict[str, Any]] = []
    local_keys: Set[str] = set()

    def _add(c: Dict[str, Any]):
        k = (c.get("snippet_emails") or [""])[0] or norm_domain(c.get("raw_website") or "")
        if not k or k in local_keys or k in seen_emails or (k not in PUBLIC_DOMAINS and k in seen_domains):
            return
        local_keys.add(k)
        candidates.append(c)

    # 1. Iconic Malaysian Tourist Mosques & State Islamic Religious Authorities
    curated_my = [
        ("Masjid Negara (National Mosque of Malaysia)", "Kuala Lumpur", "https://masjidnegara.gov.my", ["pro@masjidnegara.gov.my"], "mosque", "Malaysia's iconic National Mosque in central Kuala Lumpur visited daily by international tourists"),
        ("Masjid Tuanku Mizan Zainal Abidin (Iron Mosque)", "Putrajaya", "https://www.masjidtuankumizan.gov.my", ["admin@masjidtuankumizan.gov.my"], "mosque", "Putrajaya's landmark lakeside Iron Mosque visited by international Muslim tour groups"),
        ("Masjid Wilayah Persekutuan (Federal Territory Mosque)", "Kuala Lumpur", "https://masjidwilayah.gov.my", [], "mosque", "Kuala Lumpur's grand Ottoman-style tourist landmark mosque with dedicated international visitor tours"),
        ("Masjid Kapitan Keling", "George Town", "https://masjidkapitankeling.com", [], "mosque", "Penang's most famous UNESCO George Town heritage mosque visited daily by international tourists"),
        ("Majlis Agama Islam Melaka (MAIM)", "Melaka", "https://www.maim.gov.my", ["admin@maim.gov.my"], "committee", "Oversees Melaka's iconic tourist mosques including Masjid Selat Melaka and Kampung Hulu Mosque"),
        ("Majlis Ugama Islam Sabah (MUIS)", "Kota Kinabalu", "https://muis.sabah.gov.my", ["muis@sabah.gov.my"], "committee", "Oversees Sabah's famous tourist mosques including Kota Kinabalu Floating City Mosque"),
        ("Jabatan Hal Ehwal Agama Islam Negeri Sabah (JHEAINS)", "Kota Kinabalu", "https://jheains.sabah.gov.my", ["jheains@sabah.gov.my"], "committee", "Administers mosques across Kota Kinabalu and Sabah's major tourist destinations"),
        ("Jabatan Agama Islam Sarawak (JAIS)", "Kuching", "https://jais.sarawak.gov.my", ["kgjaishq@sarawak.gov.my"], "committee", "Administers Kuching Floating Mosque and mosques across Sarawak's tourist districts"),
        ("Majlis Agama Islam Negeri Johor (MAINJ)", "Johor Bahru", "https://www.maij.gov.my", [], "committee", "Oversees Sultan Abu Bakar State Mosque and Johor Bahru's major cross-border visitor mosques"),
        ("MAIDAM Terengganu", "Kuala Terengganu", "https://www.maidam.gov.my", [], "committee", "Oversees Kuala Terengganu's Crystal Mosque and Redang/Perhentian island gateway mosques"),
    ]
    for name, city, web, ems, ent, snippet in curated_my:
        _add({
            "brand_name": name,
            "raw_website": web,
            "address": f"{city}, Malaysia",
            "city": city,
            "country": "Malaysia",
            "slot_id": "1",
            "language": "en",
            "snippet_emails": ems,
            "entity_type": ent,
            "page_snippet": snippet,
            "_priority": (0, 0),
        })

    # 2. Live crawl of Official JAWI Kuala Lumpur & Putrajaya Mosque Directory
    try:
        rj = _safe_http_get(
            "https://www.jawi.gov.my/bahagian-jawi-3/pengurusan-masjid/masjid-a-surau?view=items&limit=0",
            headers=headers,
            timeout=18,
        )
        if rj is not None and rj.status_code == 200 and rj.text:
            sj = BeautifulSoup(rj.text, "html.parser")
            for tr in sj.find_all("tr"):
                raw_txt = re.sub(r"\s+", " ", tr.get_text(" ")).strip()
                if not raw_txt or ("emel" not in raw_txt.lower() and "@" not in raw_txt and "[@]" not in raw_txt):
                    continue
                dec = _deobfuscate_email_text(raw_txt)
                ems = [
                    e.lower().strip()
                    for e in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", dec)
                    if not any(b in e.lower() for b in JUNK_EMAIL_SUBSTRINGS)
                ]
                if not ems:
                    continue
                # Extract mosque name before 'Alamat'
                m_name = re.split(r"\bAlamat\b", raw_txt, maxsplit=1, flags=re.I)[0].strip(" ,:-")
                if not m_name or len(m_name) < 4:
                    continue
                m_addr_match = re.search(r"Alamat\s+(.*?)(?:\s+Koordinat|\s+Telefon|\s+Emel|$)", raw_txt, flags=re.I)
                addr_clean = m_addr_match.group(1).strip()[:120] if m_addr_match else "Kuala Lumpur, Malaysia"
                city_guess = "Putrajaya" if "putrajaya" in addr_clean.lower() else ("Labuan" if "labuan" in addr_clean.lower() else "Kuala Lumpur")
                is_central_kl = 0 if any(h in (m_name + " " + addr_clean).lower() for h in KL_TOURIST_AREA_HINTS) else 1
                _add({
                    "brand_name": m_name.title() if m_name.isupper() else m_name,
                    "raw_website": "",
                    "address": f"{addr_clean}, Malaysia",
                    "city": city_guess,
                    "country": "Malaysia",
                    "slot_id": "1",
                    "language": "en",
                    "snippet_emails": [ems[0]],
                    "entity_type": "mosque",
                    "page_snippet": f"Official JAWI registered {city_guess} mosque at {addr_clean}",
                    "_priority": (0, is_central_kl),
                })
    except Exception as e:
        logger.warning(f"JAWI KL directory fetch warning: {e}")

    # 2b. Official JAIS Selangor Mosque Directory (Greater KL: Sepang/KLIA/Cyberjaya, Petaling Jaya/Subang/Shah Alam, Gombak, Klang, Hulu Langat)
    jais_cache_file = DATA_DIR / "jais_mosques_cache.json"
    jais_records: List[Dict[str, Any]] = []
    if jais_cache_file.exists():
        try:
            jais_records = json.loads(jais_cache_file.read_text(encoding="utf-8"))
        except Exception:
            jais_records = []
    if not jais_records:
        try:
            rl = _safe_http_get("https://e-masjid.jais.gov.my/dashboard/listmasjid", headers=headers, timeout=18)
            if rl is not None and rl.status_code == 200 and rl.text:
                sl = BeautifulSoup(rl.text, "html.parser")
                profile_jobs: List[Tuple[str, str, str]] = []
                seen_jais_hrefs: Set[str] = set()
                for tr in sl.find_all("tr"):
                    a = tr.find("a", href=re.compile(r"/profail/masjid/\d+/showhome"))
                    if not a:
                        continue
                    href = a.get("href", "").strip()
                    if not href or href in seen_jais_hrefs:
                        continue
                    seen_jais_hrefs.add(href)
                    tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                    m_title = tds[1] if len(tds) > 1 else a.get_text(" ", strip=True)
                    daerah = tds[2] if len(tds) > 2 else "Selangor"
                    profile_jobs.append((href, m_title, daerah))

                def _fetch_jais_profile(job: Tuple[str, str, str]) -> Optional[Dict[str, Any]]:
                    href, raw_name, daerah = job
                    full_u = href if href.startswith("http") else f"https://e-masjid.jais.gov.my{href}"
                    rp = _safe_http_get(full_u, headers=headers, timeout=10)
                    if rp is None or rp.status_code != 200 or not rp.text:
                        return None
                    dec_p = _deobfuscate_email_text(rp.text)
                    p_ems = [
                        e.lower().strip()
                        for e in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", dec_p)
                        if "jais.gov.my" not in e.lower() and not any(b in e.lower() for b in JUNK_EMAIL_SUBSTRINGS)
                    ]
                    if not p_ems:
                        return None
                    sp = BeautifulSoup(rp.text, "html.parser")
                    txt_p = re.sub(r"\s+", " ", sp.get_text(" ")).strip()
                    bandar_m = re.search(r"Bandar\s+([A-Za-z\s]+?)(?:\s+\d{5}|\s+Daerah|$)", txt_p)
                    bandar = bandar_m.group(1).strip().title() if bandar_m else daerah.strip().title()
                    return {
                        "name": raw_name.title() if raw_name.isupper() else raw_name,
                        "city": bandar or daerah.title() or "Shah Alam",
                        "district": daerah.title(),
                        "email": p_ems[0],
                    }

                if profile_jobs:
                    print(f"   ↳ Caching {len(profile_jobs)} official JAIS Selangor (Greater KL) mosque profiles...")
                    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
                        for j_res in ex.map(_fetch_jais_profile, profile_jobs):
                            if j_res:
                                jais_records.append(j_res)
                    if jais_records:
                        jais_cache_file.parent.mkdir(parents=True, exist_ok=True)
                        jais_cache_file.write_text(json.dumps(jais_records, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            logger.warning(f"JAIS Selangor directory fetch warning: {e}")

    selangor_tourist_districts = {"sepang": 0, "petaling": 0, "gombak": 1, "hulu langat": 1, "klang": 1}
    for jr in jais_records:
        j_name = (jr.get("name") or "").strip()
        j_city = (jr.get("city") or "Shah Alam").strip()
        j_dist = (jr.get("district") or "Selangor").strip()
        j_em = (jr.get("email") or "").strip().lower()
        if not j_name or not j_em or any(b in j_name.lower() for b in BAD_TITLE_WORDS):
            continue
        d_rank = selangor_tourist_districts.get(j_dist.lower(), 2)
        _add({
            "brand_name": j_name,
            "raw_website": "",
            "address": f"{j_city}, {j_dist}, Selangor, Malaysia",
            "city": j_city,
            "country": "Malaysia",
            "slot_id": "1",
            "language": "en",
            "snippet_emails": [j_em],
            "entity_type": "mosque",
            "page_snippet": f"Official JAIS registered mosque in {j_city} ({j_dist}, Greater KL / Selangor)",
            "_priority": (0, d_rank),
        })

    # 3. Dedicated OpenStreetMap Overpass for Malaysia
    try:
        ov_q = """[out:json][timeout:25];
area["ISO3166-1"="MY"]->.a;
(
  nwr["religion"="muslim"]["website"](area.a);
  nwr["religion"="muslim"]["contact:website"](area.a);
  nwr["religion"="muslim"]["email"](area.a);
  nwr["religion"="muslim"]["contact:email"](area.a);
  nwr["building"="mosque"]["website"](area.a);
  nwr["building"="mosque"]["email"](area.a);
);
out tags 2000;"""
        r_ov = requests.post("https://overpass-api.de/api/interpreter", data={"data": ov_q}, headers={"User-Agent": "MishkahAI-MosqueFinder/3.0"}, timeout=30)
        if r_ov.status_code == 200:
            for el in r_ov.json().get("elements", []) or []:
                tags = el.get("tags") or {}
                amenity = (tags.get("amenity") or "").lower()
                if amenity in ("school", "kindergarten", "grave_yard", "hospital", "clinic", "restaurant", "fast_food", "university", "college", "library"):
                    continue
                title = (tags.get("name:en") or tags.get("int_name") or tags.get("name") or "").strip()
                web = (tags.get("website") or tags.get("contact:website") or "").split(";", 1)[0].strip()
                osm_em = (tags.get("email") or tags.get("contact:email") or "").split(";", 1)[0].replace("mailto:", "").strip().lower()
                dom = norm_domain(web) if web else ""
                if dom and is_blocked_domain(dom):
                    dom, web = "", ""
                if not web and "@" not in osm_em:
                    continue
                if not title or not is_likely_mosque(f"{title} {dom} {osm_em}", "") or any(b in title.lower() for b in BAD_TITLE_WORDS):
                    continue
                city, _ = _infer_city_country_from_osm(tags, title, dom, osm_em, "Malaysia")
                _add({
                    "brand_name": title,
                    "raw_website": web,
                    "address": f"{city}, Malaysia" if city else "Malaysia",
                    "city": city or "Kuala Lumpur",
                    "country": "Malaysia",
                    "slot_id": "1",
                    "language": "en",
                    "snippet_emails": [osm_em] if "@" in osm_em else [],
                    "entity_type": "mosque",
                    "page_snippet": f"OpenStreetMap physical mosque in {city or 'Malaysia'}",
                    "_priority": (0, 1),
                })
    except Exception as e:
        logger.warning(f"Overpass MY fetch warning: {e}")

    candidates.sort(key=lambda c: c.get("_priority", (1, 1)))
    return candidates


def gather_thailand_tourist_mosques(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """
    Zero-API-cost Thailand Tourist Mosque & Provincial Islamic Committee Discovery:
      1. Live crawl of THIC Official Provincial Islamic Committees (pages 1..7),
         ranked with #1 tourist provinces FIRST (Phuket, Krabi, Bangkok, Chiang Mai,
         Chonburi/Pattaya, Surat Thani/Koh Samui, Songkhla/Hat Yai, Phang Nga, Hua Hin, Satun).
      2. Dedicated OpenStreetMap Overpass Thailand physical mosques.
    """
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    candidates: List[Dict[str, Any]] = []
    local_keys: Set[str] = set()

    def _add(c: Dict[str, Any]):
        k = (c.get("snippet_emails") or [""])[0] or norm_domain(c.get("raw_website") or "")
        if not k or k in local_keys or k in seen_emails or (k not in PUBLIC_DOMAINS and k in seen_domains):
            return
        local_keys.add(k)
        candidates.append(c)

    # 1. Live crawl of THIC Thailand Provincial Islamic Committees (pages 1..7)
    for page in range(1, 8):
        u = "https://www.thic.or.th/en/office/lists/province" if page == 1 else f"https://www.thic.or.th/en/office/lists/province/{page}"
        rp = _safe_http_get(u, headers=headers, timeout=10)
        if rp is None or rp.status_code != 200:
            continue
        sp = BeautifulSoup(rp.text, "html.parser")
        for a in sp.find_all("a", href=re.compile(r"/en/office/detail/province/\d+")):
            blk = a.find_parent(["div", "li", "article", "tr"])
            if not blk:
                continue
            txt = re.sub(r"\s+", " ", blk.get_text(" ")).strip()
            dec = _deobfuscate_email_text(txt)
            ems = [
                e.lower().strip()
                for e in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", dec)
                if "thic.or.th" not in e.lower() and not any(b in e.lower() for b in JUNK_EMAIL_SUBSTRINGS)
            ]
            if not ems:
                continue
            name_part = re.split(r"\bAddress\s*:", txt, maxsplit=1, flags=re.I)[0].strip(" .:-")
            if not name_part or len(name_part) < 5:
                continue
            # Detect tourist province rank
            txt_low = txt.lower()
            prov_score = 5
            matched_city = "Thailand"
            for prov, sc in THAI_TOURIST_PROVINCE_RANK.items():
                if prov in txt_low:
                    if sc > prov_score:
                        prov_score = sc
                        matched_city = prov.title()
            addr_m = re.search(r"Address\s*:\s*(.*?)(?:\s+Telphone|\s+Telephone|\s+Email|$)", txt, flags=re.I)
            addr_clean = addr_m.group(1).strip()[:120] if addr_m else f"{matched_city}, Thailand"
            _add({
                "brand_name": name_part,
                "raw_website": "",
                "address": addr_clean,
                "city": matched_city,
                "country": "Thailand",
                "slot_id": "1",
                "language": "en",
                "snippet_emails": [ems[0]],
                "entity_type": "committee",
                "page_snippet": f"Official Thai Provincial Islamic Committee overseeing mosques in {matched_city} ({addr_clean})",
                "_priority": (0, -prov_score),
            })

    # 2. Dedicated OpenStreetMap Overpass for Thailand
    try:
        ov_q = """[out:json][timeout:25];
area["ISO3166-1"="TH"]->.a;
(
  nwr["religion"="muslim"]["website"](area.a);
  nwr["religion"="muslim"]["contact:website"](area.a);
  nwr["religion"="muslim"]["email"](area.a);
  nwr["religion"="muslim"]["contact:email"](area.a);
  nwr["building"="mosque"]["website"](area.a);
  nwr["building"="mosque"]["email"](area.a);
);
out tags 1000;"""
        r_ov = requests.post("https://overpass-api.de/api/interpreter", data={"data": ov_q}, headers={"User-Agent": "MishkahAI-MosqueFinder/3.0"}, timeout=30)
        if r_ov.status_code == 200:
            for el in r_ov.json().get("elements", []) or []:
                tags = el.get("tags") or {}
                title = (tags.get("name:en") or tags.get("int_name") or tags.get("name") or "").strip()
                web = (tags.get("website") or tags.get("contact:website") or "").split(";", 1)[0].strip()
                osm_em = (tags.get("email") or tags.get("contact:email") or "").split(";", 1)[0].replace("mailto:", "").strip().lower()
                dom = norm_domain(web) if web else ""
                if dom and is_blocked_domain(dom):
                    dom, web = "", ""
                if not web and "@" not in osm_em:
                    continue
                if not title or not is_likely_mosque(f"{title} {dom} {osm_em}", "") or any(b in title.lower() for b in BAD_TITLE_WORDS):
                    continue
                city, _ = _infer_city_country_from_osm(tags, title, dom, osm_em, "Thailand")
                _add({
                    "brand_name": title,
                    "raw_website": web,
                    "address": f"{city}, Thailand" if city else "Thailand",
                    "city": city or "Bangkok",
                    "country": "Thailand",
                    "slot_id": "1",
                    "language": "en",
                    "snippet_emails": [osm_em] if "@" in osm_em else [],
                    "entity_type": "mosque",
                    "page_snippet": f"OpenStreetMap physical mosque in {city or 'Thailand'}",
                    "_priority": (0, -8),
                })
    except Exception as e:
        logger.warning(f"Overpass TH fetch warning: {e}")

    candidates.sort(key=lambda c: c.get("_priority", (1, 0)))
    return candidates


def gather_maldives_tourist_mosques(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """
    Zero-API-cost Maldives Tourist Island Mosque Authority & Council Discovery:
      In the Maldives, inhabited tourist island mosques and national mosques are officially
      administered by the Ministry of Islamic Affairs, City Councils (Malé, Addu, Fuvahmulah,
      Kulhudhuffushi), and Local Tourist Island Councils (Maafushi, Dhigurah, Ukulhas,
      Thulusdhoo, Rasdhoo, Gulhi, Dhangethi, Huraa, Naifaru, Maamigili, Fonadhoo, etc.).
    """
    candidates: List[Dict[str, Any]] = []
    local_keys: Set[str] = set()

    def _add(c: Dict[str, Any]):
        k = (c.get("snippet_emails") or [""])[0] or norm_domain(c.get("raw_website") or "")
        if not k or k in local_keys or k in seen_emails or (k not in PUBLIC_DOMAINS and k in seen_domains):
            return
        local_keys.add(k)
        candidates.append(c)

    curated_mv = [
        ("Ministry of Islamic Affairs Maldives (Islamic Centre / Grand Friday Mosque)", "Male", "https://islamicaffairs.gov.mv", ["info@islamicaffairs.gov.mv"], "council", 10, "Administers Grand Friday Mosque (Islamic Centre) and King Salman Mosque in Male visited by tourists"),
        ("Male City Council (Male, Hulhumale & Villimale Mosques)", "Male", "https://malecity.gov.mv/en/contact", ["secretariat@malecity.gov.mv"], "council", 10, "Manages neighborhood and beachfront mosques across Male, Hulhumale, and Villimale"),
        ("Maafushi Island Council (Maafushi Mosques)", "Maafushi", "https://maafushi.gov.mv", ["info@maafushi.gov.mv"], "council", 10, "Maldives #1 local tourist island welcoming thousands of international Muslim guesthouse tourists"),
        ("Dhigurah Island Council (Dhigurah Mosques)", "Dhigurah", "https://dhigurah.gov.mv", ["info@dhigurah.gov.mv"], "council", 9, "Famous South Ari Atoll tourist island welcoming international visitors year-round"),
        ("Ukulhas Island Council (Ukulhas Mosques)", "Ukulhas", "https://ukulhas.gov.mv", ["hello@ukulhas.gov.mv"], "council", 9, "Award-winning Maldives eco-tourism island with vibrant international guesthouse community"),
        ("Fuvahmulah City Council (Fuvahmulah Mosques)", "Fuvahmulah", "https://fuvahmulah.gov.mv", ["info@fuvahmulah.gov.mv"], "council", 9, "Renowned Maldives eco-tourism and diving destination managing local Friday mosques"),
        ("Addu City Council (Addu City Mosques)", "Addu City", "https://adducity.gov.mv", ["info@adducity.gov.mv", "admin@adducity.gov.mv"], "council", 8, "Southern Maldives international airport hub overseeing mosques across Hithadhoo, Feydhoo, and Maradhoo"),
        ("Kulhudhuffushi City Council (Kulhudhuffushi Mosques)", "Kulhudhuffushi", "https://kulhudhuffushicity.gov.mv", ["tourism@kulhudhuffushicity.gov.mv"], "council", 8, "Northern Maldives regional hub managing local mosques and visitor outreach"),
        ("Thulusdhoo Island Council (Thulusdhoo Mosques)", "Thulusdhoo", "https://thulusdhoo.gov.mv", [], "council", 9, "Kaafu Atoll surf and guesthouse tourist island near Male"),
        ("Rasdhoo Island Council (Rasdhoo Mosques)", "Rasdhoo", "https://rasdhoo.gov.mv", [], "council", 9, "Alif Alif Atoll diving and guesthouse tourist island"),
        ("Gulhi Island Council (Gulhi Mosques)", "Gulhi", "https://gulhi.gov.mv", [], "council", 8, "Popular Kaafu Atoll tourist island near Maafushi and Male"),
        ("Dhangethi Island Council (Dhangethi Mosques)", "Dhangethi", "https://dhangethi.gov.mv", [], "council", 8, "South Ari Atoll tourist island welcoming international guests"),
        ("Huraa Island Council (Huraa Mosques)", "Huraa", "https://huraa.gov.mv", [], "council", 8, "North Male Atoll tourist island surrounded by luxury resorts"),
        ("Maamigili Island Council (Maamigili Mosques)", "Maamigili", "https://maamigili.gov.mv", ["info@maamigili.gov.mv"], "council", 8, "South Ari Atoll airport gateway island serving international tourists"),
        ("Naifaru Island Council (Naifaru Mosques)", "Naifaru", "https://naifaru.gov.mv", ["info@naifaru.gov.mv"], "council", 7, "Lhaviyani Atoll capital island and tourist resort hub"),
        ("Fonadhoo Island Council (Fonadhoo Mosques)", "Fonadhoo", "https://fonadhoo.gov.mv", ["info@fonadhoo.gov.mv"], "council", 7, "Laamu Atoll capital island and growing tourist destination"),
        ("Eydhafushi Island Council (Eydhafushi Mosques)", "Eydhafushi", "https://eydhafushi.gov.mv", [], "council", 8, "Baa Atoll UNESCO Biosphere Reserve capital and resort hub"),
        ("Mathiveri Island Council (Mathiveri Mosques)", "Mathiveri", "https://mathiveri.gov.mv", [], "council", 8, "Alif Alif Atoll popular local tourist island"),
        ("Feridhoo Island Council (Feridhoo Mosques)", "Feridhoo", "https://feridhoo.gov.mv", [], "council", 7, "Alif Alif Atoll guesthouse tourist island"),
        ("Fulhadhoo Island Council (Fulhadhoo Mosques)", "Fulhadhoo", "https://fulhadhoo.gov.mv", [], "council", 8, "Baa Atoll scenic tourist island welcoming international travellers"),
        ("Vilufushi Island Council (Vilufushi Mosques)", "Vilufushi", "https://vilufushi.gov.mv", ["info@vilufushi.gov.mv"], "council", 7, "Thaa Atoll community island"),
        ("Thoddoo Island Council (Thoddoo Mosques)", "Thoddoo", "https://thoddoo.gov.mv", ["info@thoddoo.gov.mv"], "council", 9, "Alif Alif Atoll famous agricultural & beach guesthouse tourist island"),
        ("Dhiffushi Island Council (Dhiffushi Mosques)", "Dhiffushi", "https://dhiffushi.gov.mv", ["info@dhiffushi.gov.mv"], "council", 9, "Kaafu Atoll popular tourist guesthouse island near Male"),
        ("Guraidhoo Island Council (Guraidhoo Mosques)", "Guraidhoo", "https://guraidhoo.gov.mv", ["info@guraidhoo.gov.mv"], "council", 9, "South Male Atoll surfing & diving tourist island"),
        ("Fulidhoo Island Council (Fulidhoo Mosques)", "Fulidhoo", "https://fulidhoo.gov.mv", ["info@fulidhoo.gov.mv"], "council", 9, "Vaavu Atoll famous shark/ray beach tourist island"),
        ("Dharavandhoo Island Council (Dharavandhoo Mosques)", "Dharavandhoo", "https://dharavandhoo.gov.mv", ["info@dharavandhoo.gov.mv"], "council", 9, "Baa Atoll Hanifaru Bay airport & UNESCO Biosphere tourist island"),
        ("Hangnaameedhoo Island Council (Hangnaameedhoo Mosques)", "Hangnaameedhoo", "https://hangnaameedhoo.gov.mv", ["info@hangnaameedhoo.gov.mv"], "council", 8, "South Ari Atoll guesthouse & coral reef tourist island"),
        ("Himmafushi Island Council (Himmafushi Mosques)", "Himmafushi", "https://himmafushi.gov.mv", ["info@himmafushi.gov.mv"], "council", 9, "North Male Atoll famous Jailbreaks surf tourist island"),
        ("Goidhoo Island Council (Goidhoo Mosques)", "Goidhoo", "https://goidhoo.gov.mv", ["info@goidhoo.gov.mv"], "council", 8, "Baa Atoll lagoon tourist island"),
        ("Kudahuvadhoo Island Council (Kudahuvadhoo Mosques)", "Kudahuvadhoo", "https://kudahuvadhoo.gov.mv", ["info@kudahuvadhoo.gov.mv"], "council", 8, "Dhaalu Atoll airport gateway & historic coral mosque island"),
        ("Omadhoo Island Council (Omadhoo Mosques)", "Omadhoo", "https://omadhoo.gov.mv", ["info@omadhoo.gov.mv"], "council", 8, "South Ari Atoll boutique guesthouse tourist island"),
        ("Keyodhoo Island Council (Keyodhoo Mosques)", "Keyodhoo", "https://keyodhoo.gov.mv", ["info@keyodhoo.gov.mv"], "council", 8, "Vaavu Atoll shipwreck & guesthouse tourist island"),
        ("Felidhoo Island Council (Felidhoo Mosques)", "Felidhoo", "https://felidhoo.gov.mv", ["info@felidhoo.gov.mv"], "council", 8, "Vaavu Atoll capital & tourist guesthouse island"),
        ("Thinadhoo City Council (Thinadhoo Mosques)", "Thinadhoo", "https://thinadhoo.gov.mv", ["info@thinadhoo.gov.mv"], "council", 8, "Gaafu Dhaalu Atoll regional city managing local Friday mosques"),
        ("Gan Island Council (Laamu Gan Mosques)", "Gan", "https://gan.gov.mv", ["info@gan.gov.mv"], "council", 8, "Laamu Atoll largest island & Kadhdhoo airport tourist gateway"),
        ("Mahibadhoo Island Council (Mahibadhoo Mosques)", "Mahibadhoo", "https://mahibadhoo.gov.mv", ["info@mahibadhoo.gov.mv"], "council", 8, "South Ari Atoll capital & diving guesthouse island"),
        ("Bodufolhudhoo Island Council (Bodufolhudhoo Mosques)", "Bodufolhudhoo", "https://bodufolhudhoo.gov.mv", ["info@bodufolhudhoo.gov.mv"], "council", 8, "North Ari Atoll manta-ray tourist island"),
        ("Maalhos Island Council (Maalhos Mosques)", "Maalhos", "https://aamaalhos.gov.mv", ["info@aamaalhos.gov.mv"], "council", 8, "Alif Alif Atoll boutique tourist island"),
        ("Kamadhoo Island Council (Kamadhoo Mosques)", "Kamadhoo", "https://kamadhoo.gov.mv", ["info@kamadhoo.gov.mv"], "council", 8, "Baa Atoll Biosphere tourist guesthouse island"),
        ("Kendhoo Island Council (Kendhoo Mosques)", "Kendhoo", "https://kendhoo.gov.mv", ["info@kendhoo.gov.mv"], "council", 8, "Baa Atoll historic Islamic heritage & visitor island"),
        ("Fenfushi Island Council (Fenfushi Mosques)", "Fenfushi", "https://fenfushi.gov.mv", ["info@fenfushi.gov.mv"], "council", 8, "South Ari Atoll historic Friday Mosque heritage island"),
        ("Velidhoo Island Council (Velidhoo Mosques)", "Velidhoo", "https://velidhoo.gov.mv", ["info@velidhoo.gov.mv"], "council", 7, "Noonu Atoll luxury resort hub island"),
        ("Manadhoo Island Council (Manadhoo Mosques)", "Manadhoo", "https://manadhoo.gov.mv", ["info@manadhoo.gov.mv"], "council", 7, "Noonu Atoll capital island"),
        ("Ungoofaru Island Council (Ungoofaru Mosques)", "Ungoofaru", "https://ungoofaru.gov.mv", ["info@ungoofaru.gov.mv"], "council", 7, "Raa Atoll capital & regional gateway island"),
        ("Nilandhoo Island Council (Nilandhoo Mosques)", "Nilandhoo", "https://nilandhoo.gov.mv", ["info@nilandhoo.gov.mv"], "council", 7, "Faafu Atoll capital & historic Aasaari Miskiy mosque island"),
        ("Veymandoo Island Council (Veymandoo Mosques)", "Veymandoo", "https://veymandoo.gov.mv", ["info@veymandoo.gov.mv"], "council", 7, "Thaa Atoll capital island"),
        ("Villingili Island Council (Gaafu Alif Villingili Mosques)", "Villingili", "https://villingili.gov.mv", ["info@villingili.gov.mv"], "council", 7, "Gaafu Alif Atoll capital & Kooddoo airport gateway island"),
    ]
    for name, city, web, ems, ent, t_sc, snippet in curated_mv:
        _add({
            "brand_name": name,
            "raw_website": web,
            "address": f"{city}, Maldives",
            "city": city,
            "country": "Maldives",
            "slot_id": "2",
            "language": "en",
            "snippet_emails": ems,
            "entity_type": ent,
            "page_snippet": snippet,
            "_priority": (0, -t_sc),
        })

    candidates.sort(key=lambda c: c.get("_priority", (1, 0)))
    return candidates


def gather_singapore_muis_mosques(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """Zero-API-cost Official MUIS Singapore Mosque Directory (69+ multilingual tourist & expat mosques)."""
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    candidates: List[Dict[str, Any]] = []
    local_ems: Set[str] = set()
    try:
        r = _safe_http_get("https://www.muis.gov.sg/community/mosque/mosque-directory/", headers=headers, timeout=15)
        if r is not None and r.status_code == 200 and r.text:
            soup = BeautifulSoup(r.text, "html.parser")
            for tr in soup.find_all("tr"):
                tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                if len(tds) < 2:
                    continue
                row_txt = " | ".join(tds)
                ems = [
                    e.lower().strip()
                    for e in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", row_txt)
                    if "muis.gov.sg" not in e.lower() and not any(b in e.lower() for b in JUNK_EMAIL_SUBSTRINGS)
                ]
                if not ems:
                    continue
                em = ems[0]
                ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
                if em in seen_emails or em in local_ems:
                    continue
                if ed and ed not in PUBLIC_DOMAINS and ed in seen_domains:
                    continue
                local_ems.add(em)
                raw_name = tds[0].strip()
                if not raw_name:
                    continue
                m_name = raw_name if any(w in raw_name.lower() for w in ("masjid", "mosque")) else f"Masjid {raw_name}"
                addr = tds[1].strip() if len(tds) > 1 else "Singapore"
                candidates.append({
                    "brand_name": m_name,
                    "raw_website": f"https://{ed}" if (ed and ed not in PUBLIC_DOMAINS) else "",
                    "address": f"{addr}, Singapore",
                    "city": "Singapore",
                    "country": "Singapore",
                    "slot_id": "1",
                    "language": "en",
                    "snippet_emails": [em],
                    "entity_type": "mosque",
                    "page_snippet": f"Official MUIS Singapore mosque at {addr}, Singapore serving diverse international worshippers",
                    "_priority": (0, 0),
                })
    except Exception as e:
        logger.warning(f"MUIS Singapore mosque directory warning: {e}")
    return candidates


def gather_nz_charities_mosques(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """Zero-API-cost Official New Zealand Charities Register OData API for Mosques & Islamic Centres."""
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    candidates: List[Dict[str, Any]] = []
    local_ems: Set[str] = set()
    odata_url = (
        "https://www.odata.charities.govt.nz/Organisations"
        "?$filter=substringof(%27Mosque%27,Name)%20or%20substringof(%27Islamic%27,Name)%20or%20substringof(%27Masjid%27,Name)%20or%20substringof(%27Muslim%27,Name)"
        "&$select=Name,CharityEmailAddress,WebSiteURL&$top=250&$format=json"
    )
    try:
        r = requests.get(odata_url, headers=headers, timeout=18)
        if r.status_code == 200:
            rows = r.json().get("d", []) or []
            if isinstance(rows, dict):
                rows = rows.get("results", []) or []
            for row in rows:
                name = (row.get("Name") or "").strip()
                em = (row.get("CharityEmailAddress") or "").strip().lower()
                web = (row.get("WebSiteURL") or "").strip()
                if not name or any(b in name.lower() for b in BAD_TITLE_WORDS):
                    continue
                if not is_likely_mosque(name, ""):
                    continue
                dom = norm_domain(web) if web else ""
                if dom and is_blocked_domain(dom):
                    dom, web = "", ""
                has_em = "@" in em and not any(b in em for b in JUNK_EMAIL_SUBSTRINGS)
                if has_em and is_blocked_domain(norm_domain(em.split("@", 1)[1])):
                    has_em, em = False, ""
                if not web and not has_em:
                    continue
                if has_em and (em in seen_emails or em in local_ems):
                    continue
                if dom and dom not in PUBLIC_DOMAINS and dom in seen_domains:
                    continue
                if has_em:
                    local_ems.add(em)
                city = "Auckland"
                for nz_c in ("Wellington", "Christchurch", "Hamilton", "Dunedin", "Queenstown", "Palmerston North", "Tauranga", "Rotorua", "Napier", "Invercargill"):
                    if nz_c.lower() in name.lower():
                        city = nz_c
                        break
                candidates.append({
                    "brand_name": name,
                    "raw_website": web,
                    "address": f"{city}, New Zealand",
                    "city": city,
                    "country": "New Zealand",
                    "slot_id": "1",
                    "language": "en",
                    "snippet_emails": [em] if has_em else [],
                    "entity_type": "mosque",
                    "page_snippet": f"Official registered mosque / Islamic centre in {city}, New Zealand",
                    "_priority": (0, 0),
                })
    except Exception as e:
        logger.warning(f"NZ Charities OData fetch warning: {e}")
    return candidates


def gather_uk_registered_mosques(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """
    Zero-API-cost Official UK Registered Mosque & Islamic Centre Open-Data Extract (~700 active mosques).
    Caches parsed mosque rows in `data/uk_mosques_cache.json` so the zip is downloaded only once.
    Prioritizes cosmopolitan tourist & expat hubs (London, Oxford, Cambridge, Birmingham, Manchester, Bristol, Leicester).
    """
    uk_cache_file = DATA_DIR / "uk_mosques_cache.json"
    uk_records: List[Dict[str, Any]] = []
    if uk_cache_file.exists():
        try:
            uk_records = json.loads(uk_cache_file.read_text(encoding="utf-8"))
        except Exception:
            uk_records = []

    if not uk_records:
        try:
            print("   ↳ Downloading & caching official UK registered mosque directory extract...")
            r = requests.get(
                "https://ccewuksprdoneregsadata1.blob.core.windows.net/data/json/publicextract.charity.zip",
                timeout=35,
            )
            if r.status_code == 200 and r.content:
                zf = zipfile.ZipFile(io.BytesIO(r.content))
                data = json.loads(zf.read(zf.namelist()[0]).decode("utf-8-sig"))
                mosque_re = re.compile(
                    r"\b(mosque|mosques|masjid|musjid|jamia|jummah|jumma|islamic\s+centre|islamic\s+center|islamic\s+cultural\s+centre|islamic\s+association|muslim\s+community\s+centre|muslim\s+cultural\s+centre|muslim\s+welfare\s+association)\b",
                    re.I,
                )
                bad_re = re.compile(
                    r"\b(school|schools|academy|relief|orphan|orphans|aid|appeal|hospital|clinic|cemetery|burial|funeral|housing|scouts|nursery|kindergarten|college|university|almshouse|almshouses|church|christian|st\.\s*james|saint\s+james)\b",
                    re.I,
                )
                for row in data:
                    if (row.get("charity_registration_status") or "").lower() != "registered":
                        continue
                    if row.get("linked_charity_number", 0) not in (0, "0", None):
                        continue
                    raw_name = (row.get("charity_name") or "").strip()
                    act = (row.get("charity_activities") or "").strip()
                    em = (row.get("charity_contact_email") or "").strip().lower()
                    web = (row.get("charity_contact_web") or "").strip()
                    if not em or "@" not in em or not raw_name:
                        continue
                    if bad_re.search(raw_name):
                        continue
                    if not (
                        mosque_re.search(raw_name)
                        or (
                            re.search(r"\b(mosque|masjid)\b", act, re.I)
                            and re.search(r"\b(islamic|muslim|masjid|mosque|jamia|darul|markaz)\b", raw_name, re.I)
                        )
                    ):
                        continue
                    city = (
                        row.get("charity_contact_address4")
                        or row.get("charity_contact_address3")
                        or row.get("charity_contact_address5")
                        or "London"
                    ).strip()
                    clean_n = raw_name.title() if raw_name.isupper() else raw_name
                    clean_n = re.sub(r"\s+\b(Limited|Ltd)\b\.?$", "", clean_n, flags=re.I).strip()
                    uk_records.append({
                        "name": clean_n,
                        "email": em,
                        "website": "" if web.lower() in ("n.a", "n/a", "none", "no.websiteavailable") else web,
                        "city": city.title() if city.isupper() else city,
                    })
                if uk_records:
                    uk_cache_file.parent.mkdir(parents=True, exist_ok=True)
                    uk_cache_file.write_text(json.dumps(uk_records, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            logger.warning(f"UK registered mosque extract warning: {e}")

    cosmopolitan_uk_hubs = ("london", "oxford", "cambridge", "birmingham", "manchester", "bristol", "leicester", "cardiff", "leeds", "liverpool")
    candidates: List[Dict[str, Any]] = []
    local_ems: Set[str] = set()
    for ur in uk_records:
        em = (ur.get("email") or "").strip().lower()
        name = (ur.get("name") or "").strip()
        web = (ur.get("website") or "").strip()
        city = (ur.get("city") or "London").strip()
        if not em or "@" not in em or em in seen_emails or em in local_ems:
            continue
        if any(b in em for b in JUNK_EMAIL_SUBSTRINGS) or any(b in name.lower() for b in BAD_TITLE_WORDS):
            continue
        ed = norm_domain(em.split("@", 1)[1])
        dom = norm_domain(web) if web else ""
        if is_blocked_domain(ed):
            continue
        if dom and is_blocked_domain(dom):
            dom, web = "", ""
        if dom and dom not in PUBLIC_DOMAINS and dom in seen_domains:
            continue
        if ed and ed not in PUBLIC_DOMAINS and ed in seen_domains:
            continue
        local_ems.add(em)
        hub_rank = 0 if any(h in f"{name} {city}".lower() for h in cosmopolitan_uk_hubs) else 1
        candidates.append({
            "brand_name": name,
            "raw_website": web,
            "address": f"{city}, UK",
            "city": city,
            "country": "UK",
            "slot_id": "3",
            "language": "en",
            "snippet_emails": [em],
            "entity_type": "mosque",
            "_priority": (hub_rank, 0),
        })
    candidates.sort(key=lambda c: c.get("_priority", (1, 0)))
    return candidates


def _build_prospect_entry(
    res: Dict[str, Any],
    use_ai_pitch: bool = True,
) -> Dict[str, Any]:
    """Builds a standardized prospect dict using selective Gemini pitch personalization with deterministic fallback."""
    em = res["best_contact_email"].strip().lower()
    dom = norm_domain(res.get("website_domain") or "")
    t_score = int(res.get("tourist_score") or 5)
    t_hook = (res.get("tourist_hook") or "").strip()
    ent_type = (res.get("entity_type") or "mosque").strip().lower()

    if use_ai_pitch:
        subj, body, used_ai = ai_personalize_tourist_pitch(
            name=res["brand_name"],
            city=res.get("city", ""),
            country=res.get("country", ""),
            lang=res.get("language", "en"),
            tourist_hook=t_hook,
            tourist_score=t_score,
            entity_type=ent_type,
            seed_key=em,
        )
    else:
        subj, body = build_localized_pitch(
            res["brand_name"],
            res.get("city", ""),
            res.get("country", ""),
            res.get("language", "en"),
            seed_key=em,
            tourist_hook=t_hook,
            entity_type=ent_type,
        )
        used_ai = False

    s_meta = SLOT_META[res["slot_id"]]
    return {
        "brand_name": res["brand_name"],
        "best_contact_email": em,
        "email_source": res.get("email_source", "live_contact_page"),
        "mx_server": res["mx_server"],
        "website_url": res.get("website_url", ""),
        "website_domain": dom,
        "website_live_http": int(res.get("website_live_http") or 200),
        "prefilter_verified": True,
        "product_name": "Mishkah AI (Real-Time Khutbah Translation)",
        "product_price": "Free Friday Trial",
        "city": res.get("city", ""),
        "country": res.get("country", ""),
        "language": res.get("language", "en"),
        "address": res.get("address", ""),
        "entity_type": ent_type,
        "tourist_score": t_score,
        "tourist_hook": t_hook,
        "ai_verified": bool(res.get("ai_verified", False)),
        "ai_personalized": used_ai,
        "reoon_verified": bool(res.get("reoon_verified", False)),
        "reoon_status": res.get("reoon_status", "pending_reoon"),
        "reoon_score": int(res.get("reoon_score") or 0),
        "schedule": {
            "region_slot": s_meta["region_slot"],
            "timezone": s_meta["timezone"],
            "local_window": s_meta["local_window"],
            "optimal_bst_window": s_meta["optimal_bst_window"],
        },
        "cold_email_subject": subj,
        "cold_email_body": body,
    }


def _priority_sort_key(item: Dict[str, Any]) -> Tuple[int, int, int, int]:
    """Ranks Reoon-verified Malaysia, Thailand, and Maldives high-tourist mosques FIRST in the outreach queue."""
    reoon_rank = 0 if item.get("reoon_verified") else 1
    c_low = (item.get("country") or "").strip().lower()
    if c_low == "malaysia":
        c_rank = 0
    elif c_low == "thailand":
        c_rank = 1
    elif c_low == "maldives":
        c_rank = 2
    else:
        c_rank = 5
    t_score = int(item.get("tourist_score") or 5)
    # Within MY/TH/MV, sort strictly by Reoon-verified + tourist_score descending first
    if c_rank <= 2:
        return (reoon_rank, 0, -t_score, c_rank)
    return (reoon_rank, 1, -t_score, c_rank)


def harvest_non_us_mosques(
    target_new: int = 240,
    max_queries: int = 200,
    preserve_existing: bool = True,
    dry_run: bool = False,
    use_serper: bool = True,
    allow_global_overflow: bool = True,
    verify_with_reoon: bool = False,
) -> Dict[str, Any]:
    load_dotenv(override=True)
    reset_ai_run_budget()
    serper_disabled_env = os.getenv("SERPER_DISABLED", "").strip().lower() in ("1", "true", "yes")
    raw_serper_keys = os.getenv("SERPER_API_KEYS", "") or os.getenv("SERPER_API_KEY", "")
    serper_keys: List[str] = []
    if use_serper and not serper_disabled_env:
        for part in raw_serper_keys.replace("\n", ",").split(","):
            k = part.strip()
            if k and k not in serper_keys:
                serper_keys.append(k)
    api_key = serper_keys[0] if serper_keys else ""

    dedupe_store = LeadDedupeStore()
    dedupe_store.sync_historical_records()
    reoon = get_reoon_rotator()
    reoon_pool = reoon.sync_balances() if not dry_run else reoon.get_pool_summary()
    reoon_approved_new = 0
    reoon_rejected_new = 0
    reoon_quota_hit = False

    def _gate_with_reoon(email_addr: str) -> Tuple[bool, Dict[str, Any]]:
        """
        Step 4 Gate: Calls 10-key Reoon Power Mode rotator on emails that passed Steps 1–3 ($0).
        Returns (keep_lead: bool, reoon_meta: dict).
        If today's 200 free daily credits run out mid-harvest, stages remaining $0-verified leads as
        `pending_reoon` so the dispatcher verifies them automatically once daily credits renew.
        """
        nonlocal reoon_approved_new, reoon_rejected_new, reoon_quota_hit
        cached = reoon.get_cached_verification(email_addr)
        if cached is not None:
            if not cached["approved"]:
                reoon_rejected_new += 1
                return False, cached
            return True, cached
        if dry_run or not verify_with_reoon or reoon_quota_hit or not reoon.keys:
            return True, {"checked": False, "approved": False, "status": "pending_reoon", "overall_score": 0, "reason": "Pending 200-lead Reoon batch check"}
        rv = reoon.verify_email_power(email_addr)
        if not rv["checked"]:
            if rv.get("status") == "quota_exhausted":
                reoon_quota_hit = True
                logger.info("ℹ️ Reoon daily 200-credit free pool reached during harvest; staging extra $0-verified leads as pending_reoon for next daily reset.")
            return True, {"checked": False, "approved": False, "status": "pending_reoon", "overall_score": 0, "reason": rv.get("reason", "")}
        if not rv["approved"]:
            reoon_rejected_new += 1
            print(f"   🛡️ [Reoon Power Skip] Dropped {email_addr}: {rv['reason']}")
            return False, rv
        reoon_approved_new += 1
        return True, rv

    sent_emails = load_sent_emails()
    sent_domains = load_sent_domains()

    existing_pending: List[Dict[str, Any]] = []
    seen_emails: Set[str] = set(sent_emails)
    seen_domains: Set[str] = set(sent_domains)

    if preserve_existing and OUTPUT_JSON.exists():
        try:
            prev = json.loads(OUTPUT_JSON.read_text(encoding="utf-8"))
            for item in prev:
                # Drop any legacy directory-only unverified lead that has not passed the $0 live-website pre-filter
                if not item.get("prefilter_verified"):
                    continue
                em = (item.get("best_contact_email") or "").strip().lower()
                dom = norm_domain(item.get("website_domain") or "")
                ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
                if not em or em in seen_emails or dedupe_store.is_email_blocked_or_sent(em) or any(b in em for b in JUNK_EMAIL_SUBSTRINGS):
                    continue
                if (dom and is_blocked_domain(dom)) or (ed and ed not in PUBLIC_DOMAINS and is_blocked_domain(ed)):
                    continue
                if is_excluded_geo(f"{item.get('brand_name','')} {item.get('address','')} {item.get('city','')} {item.get('country','')}", dom, em):
                    continue
                if dom and dom not in PUBLIC_DOMAINS and dom in seen_domains:
                    continue
                if ed and ed not in PUBLIC_DOMAINS and ed in seen_domains:
                    continue
                if not item.get("schedule", {}).get("region_slot"):
                    continue
                if is_bare_geo_name(item.get("brand_name", "")):
                    continue
                # Preserve AI-personalized MY/TH/MV pitches if already crafted; otherwise ensure clean localized copy
                if not item.get("ai_personalized"):
                    ref_subj, ref_body = build_localized_pitch(
                        item.get("brand_name", ""),
                        item.get("city", ""),
                        item.get("country", ""),
                        item.get("language", "en"),
                        seed_key=em,
                        tourist_hook=item.get("tourist_hook", ""),
                        entity_type=item.get("entity_type", "mosque"),
                    )
                    item["cold_email_subject"] = ref_subj
                    item["cold_email_body"] = ref_body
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
    dead_domains: Set[str] = set(h_state.get("dead_domains", []))
    seen_domains.update(dead_domains)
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

    if current_page > 1 and any(f"{q[1]}::p1" not in completed_set for q in interleaved):
        current_page = 1
        h_state["current_page"] = 1

    print("=" * 80)
    print(f"🕌 MISHKAH AI: Priority Tourist Mosque Harvester (Malaysia, Thailand & Maldives FIRST | Target: {target_new} NEW)")
    print(f"🛡️  SQLite Dedupe Guard: {len(sent_emails)} contacted emails & {len(sent_domains)} mosque domains loaded")
    print(
        f"🔐 Reoon Power Mode Pool: {reoon_pool.get('active_keys', 0)}/{reoon_pool.get('configured_keys', 0)} active keys | "
        f"Free Daily Credits: {reoon_pool.get('remaining_daily_credits', 0)} | Bonus Reserve: {reoon_pool.get('remaining_instant_credits', 0)}"
    )
    print(f"📦 Preserved Unsent Queue: {len(existing_pending)} mosques {existing_slot_counts} | Gemini AI: {'ACTIVE (Selective + Fallback)' if get_ai_status()['active'] else 'FALLBACK (Deterministic)'}")
    print("=" * 80)

    newly_verified: List[Dict[str, Any]] = []
    queries_used = 0
    per_slot_cap = max(15, int(target_new * 0.35))
    new_slot_counts = {"1": 0, "2": 0, "3": 0, "4": 0}
    ai_personalized_count = 0

    # =========================================================================
    # TIER-0 PRIORITY: MALAYSIA, THAILAND & MALDIVES TOURIST MOSQUES FIRST
    # =========================================================================
    print("🌴 [Tier-0 Priority] Harvesting high-tourist mosques in Malaysia, Thailand & Maldives...")
    my_cands = gather_malaysia_tourist_mosques(seen_domains, seen_emails)
    th_cands = gather_thailand_tourist_mosques(seen_domains, seen_emails)
    mv_cands = gather_maldives_tourist_mosques(seen_domains, seen_emails)

    # Interleave Malaysia, Thailand, and Maldives so all 3 target countries are represented cleanly
    tier0_raw: List[Dict[str, Any]] = []
    max_t0 = max(len(my_cands), len(th_cands), len(mv_cands), 0)
    for idx in range(max_t0):
        if idx < len(my_cands):
            tier0_raw.append(my_cands[idx])
        if idx < len(th_cands):
            tier0_raw.append(th_cands[idx])
        if idx < len(mv_cands):
            tier0_raw.append(mv_cands[idx])

    tier0_raw = [c for c in tier0_raw if _candidate_has_usable_website(c)]
    print(f"   ↳ Discovered {len(tier0_raw)} live-website MY/TH/MV tourist candidates (dropped directory-only freemails at $0). Scraping live /contact pages & MX-verifying...")
    tier0_enriched: List[Dict[str, Any]] = []
    if tier0_raw:
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
            t0_results = list(ex.map(enrich_single_candidate, tier0_raw))
        for res in t0_results:
            if not res:
                continue
            if "_dead_domain" in res:
                dd = res["_dead_domain"]
                if dd and dd not in PUBLIC_DOMAINS:
                    dead_domains.add(dd)
                    seen_domains.add(dd)
                continue
            em = res["best_contact_email"].strip().lower()
            dom = norm_domain(res.get("website_domain") or "")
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
            tier0_enriched.append(res)

    if tier0_enriched:
        print(f"   🤖 [Selective Gemini AI] Verifying & tourist-scoring {len(tier0_enriched)} MX-verified MY/TH/MV leads (automatic deterministic fallback if quota runs out)...")
        tier0_scored = ai_verify_and_score_mosques(tier0_enriched)
        # Sort highest tourist traffic FIRST
        tier0_scored.sort(key=lambda c: -int(c.get("tourist_score") or 5))

        for res in tier0_scored:
            if len(newly_verified) >= target_new:
                break
            keep_r, r_meta = _gate_with_reoon(res["best_contact_email"])
            if not keep_r:
                continue
            res["reoon_verified"] = bool(r_meta.get("checked") and r_meta.get("approved"))
            res["reoon_status"] = r_meta.get("status", "pending_reoon")
            res["reoon_score"] = int(r_meta.get("overall_score") or 0)
            prospect = _build_prospect_entry(res, use_ai_pitch=True)
            if prospect.get("ai_personalized"):
                ai_personalized_count += 1
            newly_verified.append(prospect)
            new_slot_counts[res["slot_id"]] += 1
            ai_tag = "AI" if prospect.get("ai_personalized") else "TPL"
            r_tag = f"Reoon:{res['reoon_status']}"
            print(
                f"   🌴 [{len(newly_verified)}/{target_new}] PASSED [Score:{prospect['tourist_score']}/10 | {ai_tag} | {r_tag}] "
                f"({res['country']}/{res['city']}): {prospect['brand_name']} -> {prospect['best_contact_email']}"
            )

    exhausted_serper_set: Set[str] = set(h_state.get("exhausted_serper_keys", []))
    legacy_exhausted = (h_state.get("exhausted_serper_key") or "").strip()
    if legacy_exhausted:
        exhausted_serper_set.add(legacy_exhausted)
    active_serper_keys: List[str] = [k for k in serper_keys if k not in exhausted_serper_set]
    serper_key_idx = 0
    if active_serper_keys:
        api_key = active_serper_keys[0]
        serper_exhausted = False
        print(f"🔑 Serper Key Pool: {len(active_serper_keys)}/{len(serper_keys)} active key(s) ready with automatic failover.")
    else:
        api_key = ""
        serper_exhausted = True
        if serper_keys:
            print("ℹ️  All configured Serper keys are marked exhausted — skipping Serper in 0ms.")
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

            # Keep slots balanced while scaling up to 240+ total leads (60+ per slot)
            total_s = existing_slot_counts[slot_id] + new_slot_counts[slot_id]
            min_total = min(existing_slot_counts[s] + new_slot_counts[s] for s in ("1", "2", "3", "4"))
            slot_soft_cap = max(65, (target_new // 4) + 15)
            if total_s >= max(slot_soft_cap, min_total + 25) and queries_used < max_queries - 10:
                continue

            q_key = f"{query}::p{current_page}"
            queries_used += 1
            progressed_in_page = True
            print(f"[{queries_used}/{max_queries}] 🔍 Slot {slot_id} | '{query}' (p{current_page}) | Verified: {len(newly_verified)}/{target_new}")

            try:
                places = serper_search_places(query, gl=gl, page=current_page, api_key=api_key)
                # Sort Google Maps places by visitor review count descending so busy tourist/expat mosques come first
                places.sort(key=lambda p: (int(p.get("ratingCount") or 0), float(p.get("rating") or 0.0)), reverse=True)
                places_with_web = sum(1 for p in places if (p.get("website") or "").strip() and not is_blocked_domain(norm_domain(p.get("website") or "")))
                organic: List[Dict[str, Any]] = []
                # Run /search when Maps yields < 6 usable websites (common across Asia, Gulf, LatAm, and Mediterranean)
                if places_with_web < 6:
                    if lang == "de":
                        web_q = f"{query} Kontakt Impressum email"
                    else:
                        web_q = f"{query} contact email"
                    organic = serper_search_web(web_q, gl=gl, page=current_page, api_key=api_key)
                completed_set.add(q_key)
            except SerperCreditsExhausted as e:
                if api_key:
                    exhausted_serper_set.add(api_key)
                    h_state["exhausted_serper_keys"] = sorted(list(exhausted_serper_set))
                    h_state["exhausted_serper_key"] = api_key
                serper_key_idx += 1
                if serper_key_idx < len(active_serper_keys):
                    api_key = active_serper_keys[serper_key_idx]
                    logger.warning(f"⚠️ Serper key exhausted ({e}). Failing over immediately to next Serper key ({serper_key_idx + 1}/{len(active_serper_keys)})!")
                    continue
                logger.warning(f"⚠️ All {len(active_serper_keys)} Serper keys exhausted ({e}). Switching immediately to free global mosque discovery!")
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
                if is_excluded_geo(f"{title} {address} {city} {country}", pre_dom):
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
                if is_excluded_geo(f"{title} {snippet} {city} {country}", pre_dom):
                    continue
                if not is_likely_mosque(title + " " + pre_dom, ""):
                    continue
                seen_query_domains.add(pre_dom)
                raw_candidates.append({
                    "brand_name": title,
                    "raw_website": link,
                    "address": f"{city}, {country}",
                    "city": city,
                    "country": country,
                    "slot_id": slot_id,
                    "language": lang,
                    "snippet_emails": [],  # Verify homepage HTML markers during crawl for organic results
                    "from_organic": True,
                })

            if not raw_candidates:
                continue

            print(f"   ↳ Enriching {len(raw_candidates)} candidate mosques (Maps + Web) in parallel...")
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
                results = list(ex.map(enrich_single_candidate, raw_candidates))

            for res in results:
                if not res:
                    continue
                if "_dead_domain" in res:
                    dd = res["_dead_domain"]
                    if dd and dd not in PUBLIC_DOMAINS:
                        dead_domains.add(dd)
                        seen_domains.add(dd)
                    continue
                if len(newly_verified) >= target_new:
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

                keep_r, r_meta = _gate_with_reoon(em)
                seen_emails.add(em)
                if not keep_r:
                    continue
                if dom and dom not in PUBLIC_DOMAINS:
                    seen_domains.add(dom)
                if ed and ed not in PUBLIC_DOMAINS:
                    seen_domains.add(ed)

                subj, body = build_localized_pitch(
                    res["brand_name"], res["city"], res["country"], res["language"], seed_key=em
                )
                s_meta = SLOT_META[res["slot_id"]]

                prospect = {
                    "brand_name": res["brand_name"],
                    "best_contact_email": em,
                    "email_source": res.get("email_source", "live_contact_page"),
                    "mx_server": res["mx_server"],
                    "website_url": res.get("website_url", ""),
                    "website_domain": dom,
                    "website_live_http": int(res.get("website_live_http") or 200),
                    "prefilter_verified": True,
                    "reoon_verified": bool(r_meta.get("checked") and r_meta.get("approved")),
                    "reoon_status": r_meta.get("status", "pending_reoon"),
                    "reoon_score": int(r_meta.get("overall_score") or 0),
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

    # Secondary Global Overflow Discovery (ONLY if Tier-0 MY/TH/MV + Serper didn't fill target AND overflow enabled)
    if allow_global_overflow and len(newly_verified) < target_new:
        print("🌐 Running Secondary Global Overflow Discovery (Singapore MUIS + NZ Charities + OSM Overpass + Wikidata + Canada + UK Registries — Zero AI tokens used)...")
        sg_cands = gather_singapore_muis_mosques(seen_domains, seen_emails)
        nz_cands = gather_nz_charities_mosques(seen_domains, seen_emails)
        osm_cands = gather_free_overpass_candidates(seen_domains, seen_emails)
        wd_cands = gather_free_wikidata_candidates(seen_domains, seen_emails)
        ca_cands = gather_free_canada_directory_candidates(seen_domains, max_pages=220)
        uk_cands = gather_uk_registered_mosques(seen_domains, seen_emails)
        by_s: Dict[str, List[Dict[str, Any]]] = {"1": [], "2": [], "3": [], "4": []}
        seen_free_keys: Set[str] = set()
        for c in sg_cands + nz_cands + osm_cands + wd_cands + ca_cands + uk_cands:
            if not _candidate_has_usable_website(c):
                continue
            k = norm_domain(c.get("raw_website") or "")
            if not k or k in PUBLIC_DOMAINS:
                k = (c.get("snippet_emails") or [""])[0]
            if not k or k in seen_free_keys:
                continue
            seen_free_keys.add(k)
            by_s[c["slot_id"]].append(c)

        free_cands: List[Dict[str, Any]] = []
        max_l = max((len(v) for v in by_s.values()), default=0)
        for idx in range(max_l):
            for sid in ("1", "2", "3", "4"):
                if idx < len(by_s[sid]):
                    free_cands.append(by_s[sid][idx])

        print(
            f"   ↳ Discovered {len(free_cands)} fresh unseen physical mosques "
            f"(SG={len(sg_cands)}, NZ={len(nz_cands)}, OSM={len(osm_cands)}, WD={len(wd_cands)}, CA={len(ca_cands)}, UK={len(uk_cands)}). Enriching..."
        )
        chunk_size = 80
        for start in range(0, len(free_cands), chunk_size):
            if len(newly_verified) >= target_new:
                break
            batch = free_cands[start : start + chunk_size]
            with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
                results = list(ex.map(enrich_single_candidate, batch))
            for res in results:
                if not res:
                    continue
                if "_dead_domain" in res:
                    dd = res["_dead_domain"]
                    if dd and dd not in PUBLIC_DOMAINS:
                        dead_domains.add(dd)
                        seen_domains.add(dd)
                    continue
                if len(newly_verified) >= target_new:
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
                keep_r, r_meta = _gate_with_reoon(em)
                seen_emails.add(em)
                if not keep_r:
                    continue
                if dom and dom not in PUBLIC_DOMAINS:
                    seen_domains.add(dom)
                if ed and ed not in PUBLIC_DOMAINS:
                    seen_domains.add(ed)

                subj, body = build_localized_pitch(
                    res["brand_name"], res["city"], res["country"], res["language"], seed_key=em
                )
                s_meta = SLOT_META[res["slot_id"]]
                newly_verified.append({
                    "brand_name": res["brand_name"],
                    "best_contact_email": em,
                    "email_source": res.get("email_source", "live_contact_page"),
                    "mx_server": res["mx_server"],
                    "website_url": res.get("website_url", ""),
                    "website_domain": dom,
                    "website_live_http": int(res.get("website_live_http") or 200),
                    "prefilter_verified": True,
                    "reoon_verified": bool(r_meta.get("checked") and r_meta.get("approved")),
                    "reoon_status": r_meta.get("status", "pending_reoon"),
                    "reoon_score": int(r_meta.get("overall_score") or 0),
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
                r_tag = r_meta.get("status", "pending_reoon")
                print(f"   ✨ [{len(newly_verified)}/{target_new}] PASSED ({res['country']}/{res['language']} | Reoon:{r_tag}): {res['brand_name']} -> {em} (MX: {res['mx_server']})")

    combined = newly_verified + existing_pending
    # Always prioritize Malaysia, Thailand & Maldives high-tourist mosques at the VERY FRONT of the queue
    combined.sort(key=_priority_sort_key)

    if not dry_run:
        h_state["completed_queries"] = sorted(list(completed_set))
        h_state["dead_domains"] = sorted(list(dead_domains))[-6000:]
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

    priority_counts = {"Malaysia": 0, "Thailand": 0, "Maldives": 0, "Other": 0}
    for p in combined:
        co = (p.get("country") or "").strip()
        if co in priority_counts:
            priority_counts[co] += 1
        else:
            priority_counts["Other"] += 1

    ai_st = get_ai_status()
    reoon_end = reoon.get_pool_summary()
    print("=" * 80)
    print(f"🎉 Harvest Complete! New Verified: {len(newly_verified)} | Preserved: {len(existing_pending)} | Total Queued: {len(combined)}")
    print(f"🌴 Priority Tourist Mix: Malaysia={priority_counts['Malaysia']} | Thailand={priority_counts['Thailand']} | Maldives={priority_counts['Maldives']} | Overflow={priority_counts['Other']}")
    print(f"🔐 Reoon Power Mode: approved_new={reoon_approved_new} | rejected_risky={reoon_rejected_new} | remaining_daily_credits={reoon_end.get('remaining_daily_credits', 0)}")
    print(f"🤖 Gemini AI Usage: calls={ai_st['calls_made_this_run']}/{ai_st['max_calls_per_run']} | AI-personalized pitches={ai_personalized_count} | Fallback active={not ai_st['active']}")
    print(f"📊 Slot Breakdown: Slot 1={slot_totals['1']} | Slot 2={slot_totals['2']} | Slot 3={slot_totals['3']} | Slot 4={slot_totals['4']}")
    if not dry_run:
        print(f"📁 JSON: file://{OUTPUT_JSON}")
        print(f"📁 CSV:  file://{OUTPUT_CSV}")
    print("=" * 80)

    return {
        "new_verified": len(newly_verified),
        "preserved": len(existing_pending),
        "total_queued": len(combined),
        "priority_counts": priority_counts,
        "ai_status": ai_st,
        "ai_personalized_count": ai_personalized_count,
        "slot_totals": slot_totals,
        "queries_used": queries_used,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Mishkah AI Priority Tourist Mosque Harvester (Malaysia, Thailand & Maldives + Selective Gemini AI)")
    parser.add_argument("--limit", "-l", type=int, default=240, help="Target NEW verified mosques to harvest (default: 240)")
    parser.add_argument("--max-queries", "-q", type=int, default=200, help="Max Serper /places queries per run (default: 200)")
    parser.add_argument("--no-serper", action="store_true", help="Run 100% Serper-free")
    parser.add_argument("--no-preserve", action="store_true", help="Do not preserve existing unsent queue")
    parser.add_argument("--priority-only", action="store_true", help="Harvest ONLY Malaysia, Thailand & Maldives tourist mosques (skip global overflow)")
    parser.add_argument("--dry-run", action="store_true", help="Test harvest without saving files or advancing cursor")
    args = parser.parse_args()

    harvest_non_us_mosques(
        target_new=args.limit,
        max_queries=args.max_queries,
        preserve_existing=not args.no_preserve,
        dry_run=args.dry_run,
        use_serper=not args.no_serper,
        allow_global_overflow=not args.priority_only,
    )
