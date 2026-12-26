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
from urllib.parse import urlparse, unquote as urllib_unquote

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
    "fondazione.groupmaire.com", "viator.com", "getyourguide.com", "klook.com",
    "expedia.com", "expedia.co.kr", "expedia.co.uk", "booking.com", "agoda.com",
    "airbnb.com", "pbase.com", "flickr.com", "shutterstock.com", "istockphoto.com",
    "alamy.com", "exemple.com", "example.com", "example.org", "example.net",
    "shiashopping.net", "transport-prive.fr", "canal212.ma", "visitqatar.com",
    "visitdubai.com", "islamic-relief.org", "islamic-relief.org.uk", "muslimaid.org",
    "pennyappeal.org", "10mag.com", "ilmify.app", "rentechdigital.com",
    "halalbiz.ca", "ontariobusinesslist.com", "nationaltrust.com.au", "themuslimvibe.com",
    "prayersconnect.com", "istanbulmosques.com", "advantour.com", "erbimelektronik.com",
    "exploregranada.org",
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
        "region_slot": "Slot 1: Asia-Pacific Tourism & Multi-Lingual Hubs (MY, SG, JP, KR, TH, TW, ID, AU, NZ)",
        "timezone": "MYT / SGT / JST / KST / ICT / AEST",
        "local_window": "01:30 PM – 06:30 PM Local",
        "optimal_bst_window": "12:30 PM BST (UTC+6)",
    },
    "2": {
        "region_slot": "Slot 2: Gulf Expat Hubs, South Asia Tourism & Indian Ocean (UAE, QA, BH, OM, KW, NP, MV, LK, MU, KE)",
        "timezone": "GST / AST / NPT / MVT / EAT",
        "local_window": "11:30 AM – 02:15 PM Local",
        "optimal_bst_window": "02:30 PM BST (UTC+6)",
    },
    "3": {
        "region_slot": "Slot 3: Eurasian/Med Tourism Crossroads & Cosmopolitan Capitals (TR, Balkans, ES, IT, PT, GR, ZA, EU/UK Hubs)",
        "timezone": "TRT / EET / CET / GMT / SAST",
        "local_window": "10:00 AM – 01:00 PM Local",
        "optimal_bst_window": "04:00 PM BST (UTC+6)",
    },
    "4": {
        "region_slot": "Slot 4: Latin America, Caribbean & Cosmopolitan Americas Gateways (BR, MX, PA, CO, AR, TT, CA Hubs)",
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
    if dom.endswith(".hk") or dom.endswith(".us") or dom.endswith(".gov") or ".gov." in dom:
        return True
    if dom in BLOCKED_SITE_DOMAINS or any(dom.endswith("." + b) for b in BLOCKED_SITE_DOMAINS):
        return True
    # Block city municipal portals, embassies, tour operators, news/press, and non-Islamic places of worship
    if dom.startswith("mairie"):
        return True
    if any(k in dom for k in (
        "church", "embassy", "presscouncil", "lonelyplanet", "tripadvisor", "visitoslo",
        "viator", "getyourguide", "expedia", "booking.", "agoda", "klook", "exemple.",
        "example.", "transport-", "wedding", "hotel", "tourism", "visitqatar", "visitdubai",
        "islamic-relief", "islamicrelief", "muslimaid", "pennyappeal", "humanappeal",
        "muslimhands", "islamicreporting",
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


def crawl_mosque_website_emails(base_url: str, expected_domain: str, require_mosque_html: bool = False) -> List[str]:
    """
    Fast-fail mosque crawler: fetches homepage (timeout=3.5s), immediately bails if
    unreachable, optionally verifies worship/mosque HTML markers for organic search links,
    discovers real internal contact/impressum links from homepage HTML,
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
            if require_mosque_html and not _html_looks_like_real_mosque(home_html):
                return []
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

    # English (tailored to high-diversity expat, tourist & multi-lingual hubs)
    c_low = (country or "").strip().lower()
    if c_low in ("uae", "united arab emirates", "qatar", "bahrain", "oman", "kuwait", "saudi arabia"):
        context_line = (
            f"I am reaching out because {name} welcomes a wonderfully diverse Jumu'ah congregation in {city}—"
            f"including local worshippers, expat professionals, and international visitors. When the Friday Khutbah is "
            f"delivered in Arabic while many worshippers speak English, Urdu, Malayalam, Bengali, Bahasa, Tagalog, or Turkish, "
            f"helping every row understand the Khutbah in real time makes a huge impact."
        )
        target_langs = "English, Urdu, Malayalam, Bengali, Bahasa, Tagalog, Turkish, French, and more"
    elif c_low in ("malaysia", "singapore", "brunei", "indonesia"):
        context_line = (
            f"I am reaching out because {name} welcomes both local worshippers and many international Muslim travellers, "
            f"university students, and expat residents in {city}. With congregants speaking Bahasa, English, Arabic, "
            f"Tamil, Bengali, Urdu, and Mandarin, helping visitors and non-local speakers understand every Friday Khutbah "
            f"deepens the entire congregation's connection."
        )
        target_langs = "English, Arabic, Bahasa, Mandarin, Tamil, Urdu, Bengali, and more"
    elif c_low in ("japan", "south korea", "korea", "thailand", "taiwan", "philippines"):
        context_line = (
            f"I am reaching out because {name} is a vital spiritual home in {city} for local Muslims alongside "
            f"international Muslim tourists, students, and expat families from across the world. When one congregation "
            f"brings together local speakers with Bahasa, English, Arabic, Urdu, Bengali, and Turkish speakers, no single "
            f"language can reach every worshipper during Jumu'ah."
        )
        target_langs = "Japanese, Korean, Thai, English, Bahasa, Arabic, Urdu, Turkish, Mandarin, and more"
    elif c_low in ("nepal", "maldives", "sri lanka", "mauritius"):
        context_line = (
            f"I am reaching out because {name} serves both the local Muslim community and many international Muslim "
            f"travellers and residents visiting {city}. Bridging local languages with English, Arabic, Urdu, Bahasa, "
            f"and French during the Friday Khutbah makes visitors and younger congregants feel immediately included."
        )
        target_langs = "English, Arabic, Urdu, Bahasa, Bengali, French, Turkish, and more"
    elif c_low in ("turkey", "türkiye", "bosnia", "albania", "azerbaijan", "georgia", "cyprus"):
        context_line = (
            f"I am reaching out because {name} welcomes not only local worshippers in {city}, but also many international "
            f"Muslim travellers, students, and expat families speaking Arabic, English, Bahasa, Urdu, Russian, French, and German "
            f"who would love to follow the Friday Khutbah in real time."
        )
        target_langs = "English, Arabic, Bahasa, Urdu, Russian, French, German, and more"
    elif c_low in ("brazil", "mexico", "panama", "colombia", "argentina", "chile", "peru", "spain", "portugal"):
        context_line = (
            f"I am reaching out because {name} brings together local Spanish/Portuguese-speaking Muslims, converts, "
            f"diplomats, and international Muslim travellers in {city} speaking Arabic, English, Urdu, and French."
        )
        target_langs = "Spanish, Portuguese, English, Arabic, French, Urdu, and more"
    elif c_low == "italy" or c_low == "greece" or c_low == "malta":
        context_line = (
            f"I am reaching out because {name} serves a diverse community of residents, families, and international "
            f"Muslim visitors in {city} speaking local languages, Arabic, English, Bengali, Urdu, and French."
        )
        target_langs = "Italian, Greek, English, Arabic, Bengali, French, Urdu, and more"
    elif c_low == "canada":
        context_line = (
            f"I am reaching out because {name} serves a multicultural community of families, youth, newcomers, and "
            f"visitors in {city} speaking English, French, Arabic, Urdu, Somali, Turkish, and Bengali."
        )
        target_langs = "English, French, Arabic, Urdu, Somali, Turkish, and more"
    else:
        context_line = (
            f"I am reaching out because {name} serves a diverse community of families, youth, residents, and international "
            f"visitors in {city} speaking English, Arabic, Urdu, Bahasa, Turkish, Somali, and French—making it a constant "
            f"challenge for everyone to follow the Friday Khutbah in one language."
        )
        target_langs = "English, Arabic, Urdu, Bahasa, Turkish, French, Somali, and more"

    subject = f"Live Khutbah translation for {name}'s congregation (Free Friday trial)"
    body = f"""As-salamu alaykum {name} team,

I hope this message finds you and your congregation in {city} in the best of health and iman.

{context_line}

We built Mishkah AI specifically for mosques to solve this—delivering accurate, real-time AI Khutbah translation (with Islamic terminology accuracy) directly to congregants' phones or mosque screens in 30+ languages ({target_langs}).

Congregants and visitors simply scan a QR code at the entrance to read or listen to the live translation on their phone—zero hardware installation and zero disruption to the Khatib.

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
    "CW": "Curacao", "CA": "Canada",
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
}


def _infer_country_from_osm(tags: Dict[str, Any], dom: str, email: str, fallback_country: str) -> str:
    raw_c = (tags.get("addr:country") or tags.get("ISO3166-1") or "").strip().upper()
    if raw_c in ISO_COUNTRY_NAMES:
        return ISO_COUNTRY_NAMES[raw_c]
    for host in (dom, email.split("@", 1)[1] if "@" in email else ""):
        if "." in host:
            tld = host.rsplit(".", 1)[-1].lower()
            if tld in TLD_TO_COUNTRY:
                return TLD_TO_COUNTRY[tld]
    return fallback_country


def gather_free_overpass_candidates(seen_domains: Set[str], seen_emails: Set[str]) -> List[Dict[str, Any]]:
    """
    Zero-API-cost global physical mosque & Islamic center discovery via OpenStreetMap Overpass API.
    Strictly excludes US and Hong Kong, prioritizes high-language-diversity & tourism hubs first.
    """
    overpass_batches = [
        ("1", 0, "Malaysia", "MY|SG|JP|KR|TH|TW|ID|BN|PH|VN|KH|AU|NZ"),
        ("2", 0, "UAE", "AE|QA|BH|OM|KW|SA|JO|NP|MV|LK|MU|SC|KE|TZ|UG|RW|ET"),
        ("3", 0, "Turkey", "TR|ES|IT|PT|GR|CY|MT|BA|AL|XK|MK|ME|AZ|GE|ZA|NG|GH|MA|TN|EG|CH|LU"),
        ("4", 0, "Brazil", "BR|MX|PA|CR|CO|AR|CL|PE|EC|UY|PY|TT|GY|SR|BB|JM|BS|CW"),
        ("3", 1, "Europe", "NL|BE|AT|SE|NO|DK|FI|IE|PL|CZ|HU|RO|BG|HR|SI|GB|FR|DE"),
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

            # Reject schools/cemeteries/shops tagged religion=muslim unless also mosque/islamic center
            amenity = (tags.get("amenity") or "").lower()
            if amenity in ("school", "kindergarten", "grave_yard", "hospital", "clinic", "restaurant", "fast_food"):
                continue
            if not title:
                title = "Islamic Center"
            if any(b in title.lower() for b in BAD_TITLE_WORDS):
                continue

            dom = norm_domain(website) if website else ""
            if dom and is_blocked_domain(dom):
                dom = ""
                website = ""

            has_valid_osm_em = "@" in osm_em and not any(b in osm_em for b in JUNK_EMAIL_SUBSTRINGS)
            if not website and not has_valid_osm_em:
                continue

            city = (tags.get("addr:city") or tags.get("addr:suburb") or tags.get("addr:town") or "").strip()
            country = _infer_country_from_osm(tags, dom, osm_em, default_country)
            if not city:
                city = country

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

            candidates.append({
                "brand_name": title,
                "raw_website": website,
                "address": f"{city}, {country}",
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
        """
        SELECT ?itemLabel ?countryLabel ?website ?email WHERE {
          VALUES ?type { wd:Q32815 wd:Q1327579 }
          ?item wdt:P31 ?type .
          ?item wdt:P17 ?country .
          FILTER(?country != wd:Q30 && ?country != wd:Q8646)
          { ?item wdt:P856 ?website . } UNION { ?item wdt:P968 ?email . }
          SERVICE wikibase:label { bd:serviceParam wikibase:language "en,de,fr,es,pt,tr,ms". }
        }
        LIMIT 3000
        """,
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
    ]
    candidates: List[Dict[str, Any]] = []
    local_doms: Set[str] = set()
    local_ems: Set[str] = set()
    for sparql in queries:
        try:
            r = requests.get(
                "https://query.wikidata.org/sparql",
                params={"query": sparql, "format": "json"},
                headers={"User-Agent": "MishkahAI-MosqueFinder/2.2 (https://github.com/12345Shahid)"},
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
                if not is_likely_mosque(title, "Mosque"):
                    continue
                if any(b in title.lower() for b in BAD_TITLE_WORDS):
                    continue
                dom = norm_domain(website) if website else ""
                if dom and is_blocked_domain(dom):
                    dom = ""
                    website = ""
                has_em = "@" in wd_email and not any(b in wd_email for b in JUNK_EMAIL_SUBSTRINGS)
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
    """Resolves URL, checks direct OSM/Wikidata/snippet emails or fast-crawls site, runs live DNS MX verification."""
    raw_web = (cand.get("raw_website") or "").strip()
    resolved_url = resolve_website_url(raw_web) if raw_web else ""
    dom = norm_domain(resolved_url) if resolved_url else ""
    if dom and is_blocked_domain(dom):
        dom = ""
        resolved_url = ""

    geo_blob = f"{cand.get('brand_name', '')} {cand.get('address', '')} {cand.get('city', '')} {cand.get('country', '')}"
    if is_excluded_geo(geo_blob, dom):
        return None

    candidate_emails: List[str] = []
    # Check pre-extracted direct/snippet emails first (e.g. OpenStreetMap email/contact:email or Wikidata P968)
    for sem in cand.get("snippet_emails", []):
        sem_low = urllib_unquote(sem).strip().lower() if "%" in sem else sem.strip().lower()
        if any(b in sem_low for b in JUNK_EMAIL_SUBSTRINGS) or is_hong_kong_target("", dom, sem_low):
            continue
        sed = norm_domain(sem_low.split("@", 1)[1]) if "@" in sem_low else ""
        if not sed or is_blocked_domain(sed):
            continue
        if not dom or sed == dom or sed.endswith("." + dom) or sed in PUBLIC_DOMAINS or not cand.get("from_organic"):
            candidate_emails.append(sem_low)

    if not candidate_emails and resolved_url and dom:
        candidate_emails = crawl_mosque_website_emails(
            resolved_url, dom, require_mosque_html=bool(cand.get("from_organic"))
        )
    if not candidate_emails and dom:
        candidate_emails = _hunter_domain_lookup(dom)
    if not candidate_emails:
        return {"_dead_domain": dom} if dom else None

    for raw_em in candidate_emails:
        if any(w in raw_em.lower() for w in ("church", "bible", "temple", "synagogue", "baptist", "parish", "catholic", "anglican", "lutheran", "methodist")):
            continue
        ok, mx_reason, clean_em = verify_email(raw_em)
        if ok:
            em_dom = norm_domain(clean_em.split("@", 1)[1]) if "@" in clean_em else ""
            effective_dom = dom if (dom and dom not in PUBLIC_DOMAINS) else (em_dom if em_dom not in PUBLIC_DOMAINS else "")
            return {
                **cand,
                "brand_name": clean_mosque_title(cand["brand_name"], effective_dom or "mosque"),
                "website_url": resolved_url,
                "website_domain": effective_dom,
                "best_contact_email": clean_em,
                "mx_server": mx_reason,
            }
    return {"_dead_domain": dom} if dom else None


def harvest_non_us_mosques(
    target_new: int = 240,
    max_queries: int = 200,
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
                if is_blocked_domain(dom) or (ed and ed not in PUBLIC_DOMAINS and is_blocked_domain(ed)):
                    continue
                if is_excluded_geo(f"{item.get('brand_name','')} {item.get('address','')} {item.get('city','')} {item.get('country','')}", dom, em):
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

    # Free Zero-API-Credit Global Mosque Discovery (OpenStreetMap Overpass Physical Mosques + Wikidata SPARQL)
    if len(newly_verified) < target_new:
        print("🌐 Running Zero-API-Cost Global Mosque Discovery (OpenStreetMap Overpass + Wikidata — Diversity Hubs First)...")
        osm_cands = gather_free_overpass_candidates(seen_domains, seen_emails)
        wd_cands = gather_free_wikidata_candidates(seen_domains, seen_emails)
        by_s: Dict[str, List[Dict[str, Any]]] = {"1": [], "2": [], "3": [], "4": []}
        seen_free_keys: Set[str] = set()
        for c in osm_cands + wd_cands:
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

        print(f"   ↳ Discovered {len(free_cands)} fresh unseen physical mosques (OSM={len(osm_cands)}, WD={len(wd_cands)}). Enriching...")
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
    parser.add_argument("--limit", "-l", type=int, default=240, help="Target NEW verified mosques to harvest (default: 240)")
    parser.add_argument("--max-queries", "-q", type=int, default=200, help="Max Serper /places queries per run (default: 200)")
    parser.add_argument("--no-preserve", action="store_true", help="Do not preserve existing unsent queue")
    parser.add_argument("--dry-run", action="store_true", help="Test harvest without saving files or advancing cursor")
    args = parser.parse_args()

    harvest_non_us_mosques(
        target_new=args.limit,
        max_queries=args.max_queries,
        preserve_existing=not args.no_preserve,
        dry_run=args.dry_run,
    )
