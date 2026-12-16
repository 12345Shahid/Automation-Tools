#!/usr/bin/env python3
"""
Agent 2 (Mishkah AI) Day 8 International Mosque Dataset Builder.
Targets fresh, non-US mosques across Singapore, UK, France, Germany, Netherlands, and Canada.
Strict email + domain deduplication and live DNS MX verification.
"""

import csv
import json
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

PUBLIC_DOMAINS = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com"}

def norm_dom(d: str) -> str:
    d = (d or "").strip().lower()
    return d[4:] if d.startswith("www.") else d

sent_emails = set()
sent_domains = set()
if (DATA_DIR / "ugc_tracking_sheet_agent2.csv").exists():
    with open(DATA_DIR / "ugc_tracking_sheet_agent2.csv", "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            em = (r.get("Brand Email") or "").strip().lower()
            dom = norm_dom(r.get("Website Domain") or "")
            if em:
                sent_emails.add(em)
                if "@" in em:
                    ed = norm_dom(em.split("@", 1)[1])
                    if ed and ed not in PUBLIC_DOMAINS:
                        sent_domains.add(ed)
            if dom and dom not in PUBLIC_DOMAINS:
                sent_domains.add(dom)

if (DATA_DIR / "email_sent_history_agent2.json").exists():
    with open(DATA_DIR / "email_sent_history_agent2.json", "r", encoding="utf-8") as f:
        for h in json.load(f):
            em = (h.get("to") or "").strip().lower()
            if em:
                sent_emails.add(em)
                if "@" in em:
                    ed = norm_dom(em.split("@", 1)[1])
                    if ed and ed not in PUBLIC_DOMAINS:
                        sent_domains.add(ed)

candidates = [
    # --- Slot 1 (12:30 BST): Singapore ---
    ("Ba'alwie Mosque Singapore", "baalwiemosque@gmail.com", "baalwiemosque.sg", "Singapore", "Singapore", "a historic Singapore masjid renowned for interfaith dialogue and diverse international worshippers", "1"),
    ("Masjid Al-Taqua Singapore", "info@altaqua.mosque.org.sg", "altaqua.mosque.org.sg", "Singapore", "Singapore", "an active Bedok mosque uniting multi-generational Singaporean families and youth", "1"),
    ("Masjid En-Naeem Singapore", "info@ennaeem.mosque.sg", "ennaeem.mosque.sg", "Singapore", "Singapore", "a vibrant Tampines Road mosque serving diverse English, Malay, and Tamil-speaking congregants", "1"),
    ("Masjid Khalid Singapore", "admin@masjidkhalid.org", "masjidkhalid.org", "Singapore", "Singapore", "a landmark Joo Chiat Road masjid serving local families, youth, and professionals", "1"),
    ("Masjid Kampung Siglap Singapore", "info@mks.org.sg", "mks.org.sg", "Singapore", "Singapore", "a prominent Marine Parade mosque welcoming diverse families and East Coast residents", "1"),
    ("Masjid Petempatan Melayu Sembawang", "admin@mpms.sg", "mpms.sg", "Singapore", "Singapore", "a historic Sembawang masjid serving North Singapore families and community members", "1"),

    # --- Slot 2 (14:30 BST): UK (Blackburn, Bolton, Oldham, Preston, Peterborough) ---
    ("Masjid e Tauheedul Islam Blackburn", "info@tauheedul.org", "tauheedul.org", "Blackburn", "UK", "one of Blackburn's leading mosques serving thousands of families and students", "2"),
    ("Masjid al-Momineen Blackburn", "info@al-momineen.org", "al-momineen.org", "Blackburn", "UK", "an active Blackburn masjid uniting multi-generational families and local youth", "2"),
    ("Dar Ul Madinah Blackburn", "info@darulmadinah.co.uk", "darulmadinah.co.uk", "Blackburn", "UK", "a prominent Blackburn Islamic centre focused on education and community outreach", "2"),
    ("Al Masjid Al Aqsa Bolton", "aqsaeducation@gmail.com", "almasjidalaqsa.org.uk", "Bolton", "UK", "an engaged Bolton mosque serving diverse families and youth", "2"),
    ("Bolton Council of Mosques", "admin@thebcom.org", "thebcom.org", "Bolton", "UK", "Bolton's umbrella body representing and supporting mosques across Greater Manchester", "2"),
    ("Oldham Central Masjid & Islamic Centre", "info@ocmic.org.uk", "ocmic.org.uk", "Oldham", "UK", "a central Oldham mosque serving thousands of multi-generational worshippers", "2"),
    ("Madina Masjid & Islamic Centre Oldham", "info@mmic.org.uk", "mmic.org.uk", "Oldham", "UK", "an active Oldham Islamic centre uniting diverse families and youth", "2"),
    ("Greengate Jamia Masjid Oldham", "info@greengatejamiamasjid.co.uk", "greengatejamiamasjid.co.uk", "Oldham", "UK", "a well-established Oldham masjid serving local communities", "2"),
    ("UKIM Oldham Mosques", "info@ukimoldham.org.uk", "ukimoldham.org.uk", "Oldham", "UK", "a prominent Oldham Islamic network serving diverse families and students", "2"),
    ("Masjid e Salaam Preston", "admin@masjidesalaam.org.uk", "masjidesalaam.org.uk", "Preston", "UK", "an active Preston masjid welcoming diverse local families and university students", "2"),
    ("Zakariyya Masjid Preston", "info@zakariyyamasjid.org.uk", "zakariyyamasjid.org.uk", "Preston", "UK", "a major Preston mosque serving multi-generational communities", "2"),

    # --- Slot 3 (16:00 BST): UK (Reading, MK, Peterborough) & Continental Europe (France, Germany, Netherlands) ---
    ("Masjid Khadijah (UKIM Peterborough)", "info@ukimpeterborough.org.uk", "ukimpeterborough.org.uk", "Peterborough", "UK", "a central Peterborough mosque serving diverse South Asian, Arab, and UK-born worshippers", "3"),
    ("Masjid Darassalaam Peterborough", "admin@darassalaam.org.uk", "darassalaam.org.uk", "Peterborough", "UK", "an active Peterborough Islamic centre uniting multilingual families", "3"),
    ("Husaini Islamic Centre Peterborough", "secretariat@mksipeterborough.org", "mksipeterborough.org", "Peterborough", "UK", "a well-established Peterborough community centre serving diverse families", "3"),
    ("Masjid Ghousia Peterborough", "admin@masjidghousia.org", "masjidghousia.org", "Peterborough", "UK", "a prominent Peterborough masjid serving multi-generational worshippers", "3"),
    ("Jamme Masjid Reading", "contact@readingmosque.org.uk", "readingmosque.org.uk", "Reading", "UK", "Reading's historic central mosque serving professionals, university students, and families", "3"),
    ("Abu Bakr Masjid & Islamic Centre Reading", "info@abmreading.org", "abmreading.org", "Reading", "UK", "a major Reading mosque uniting diverse international worshippers", "3"),
    ("Milton Keynes Muslim Association", "info@mkmuslims.org", "mkmuslims.org", "Milton Keynes", "UK", "Milton Keynes's flagship Islamic centre serving diverse families and professionals", "3"),
    ("Hazrath Shahjalal Jamie Masjid MK", "info@hsjm.co.uk", "hsjm.co.uk", "Milton Keynes", "UK", "an active Bletchley mosque serving Bengali, English, and multilingual families", "3"),
    ("Grande Mosquée de Stains (CCIS)", "contact@ccistains.com", "ccistains.com", "Paris / Stains", "France", "a major Greater Paris mosque serving Francophone, Arabic, and international congregants", "3"),
    ("Osmanbey Moschee Hamburg", "kontakt@osmanbey-moschee.de", "osmanbey-moschee.de", "Hamburg", "Germany", "an active Hamburg mosque uniting Turkish, German, Arabic, and international worshippers", "3"),
    ("Mevlana Moschee Berlin", "info@mevlana-moschee.de", "mevlana-moschee.de", "Berlin", "Germany", "a prominent Kreuzberg mosque serving diverse multi-generational families", "3"),
    ("Al-Muhajirin Moschee Bonn", "info@almuhajirin.de", "almuhajirin.de", "Bonn", "Germany", "a well-established Bonn Islamic centre serving students, diplomats, and local families", "3"),
    ("Islamisches Zentrum Essen Alfaruq", "info@alfaruq.de", "alfaruq.de", "Essen", "Germany", "a major Ruhr-region Islamic centre welcoming diverse Arabic, German, and Turkish speakers", "3"),
    ("Moskee Al Fajr Amsterdam", "info@moskee-alfajr.nl", "moskee-alfajr.nl", "Amsterdam", "Netherlands", "an active Amsterdam Southeast mosque uniting Dutch, Surinamese, Moroccan, and international Muslims", "3"),
    ("Moskee Al Mouahidin Ede", "info@almouahidin.nl", "almouahidin.nl", "Ede", "Netherlands", "a prominent Gelderland mosque serving diverse Dutch and Arabic-speaking families", "3"),

    # --- Slot 4 (20:00 BST): Canada ---
    ("Muslim Circle of Canada Masjid (MCC)", "info@mccmasjid.ca", "mccmasjid.ca", "Scarborough", "Canada", "a prominent Scarborough masjid serving diverse Greater Toronto Area families", "4"),
    ("Scarborough Muslim Association (Jame Abu Bakr)", "info@smacanada.ca", "smacanada.ca", "Scarborough", "Canada", "one of Scarborough's largest mosques uniting thousands of multi-ethnic worshippers", "4"),
    ("Islamic Society of Ajax (Masjid Quba)", "info@ajaxmasjid.ca", "ajaxmasjid.ca", "Ajax", "Canada", "Ajax's central mosque serving growing Durham Region families and youth", "4"),
    ("Subhan Islamic Association (Masjid Subhan)", "service@subhanislamicassociation.org", "subhanislamicassociation.org", "Ajax", "Canada", "an active Durham Region Islamic centre serving diverse families", "4"),
    ("Pickering Islamic Centre", "info@masjid.ca", "masjid.ca", "Pickering", "Canada", "Pickering's flagship mosque serving thousands of diverse GTA families", "4"),
    ("World Islamic Mission Canada (Masjid Noor-ul-Haram)", "wim@wimcanada.com", "wimcanada.com", "Oakville", "Canada", "a major Oakville Islamic centre uniting diverse Halton Region worshippers", "4"),
    ("Madina Institute Canada Oakville", "info@madinainstitute.ca", "madinainstitute.ca", "Oakville", "Canada", "an active Oakville Islamic centre known for youth and English-medium outreach", "4"),
    ("Halton Islamic Community Centre (HICC)", "info@miltonmasjid.com", "miltonmasjid.com", "Oakville / Milton", "Canada", "a growing Halton Region mosque serving thousands of families and professionals", "4"),
    ("Regina City Jamia Masjid", "info@citymasjid.ca", "citymasjid.ca", "Regina", "Canada", "Regina's central mosque serving diverse newcomers, university students, and local families", "4"),
    ("Islamic Society of Regina (ISR)", "Isr@isrregina.com", "isrregina.com", "Regina", "Canada", "an active Regina Islamic centre uniting multilingual families", "4"),
    ("Islamic Association of Saskatchewan (Saskatoon)", "info@islamiccenter.sk.ca", "islamiccenter.sk.ca", "Saskatoon", "Canada", "Saskatoon's landmark mosque serving university students and diverse families", "4"),
    ("Prairie Muslim Association (Saskatoon Mosque)", "contact@saskatoonmosque.com", "saskatoonmosque.com", "Saskatoon", "Canada", "a prominent Saskatoon Islamic centre uniting diverse Canadian and international worshippers", "4"),
    ("Markaz Maryam Community Centre", "info@mccsaskatoon.com", "mccsaskatoon.com", "Saskatoon", "Canada", "a growing Saskatoon Islamic centre serving families and youth", "4"),
]

slots = {
    "1": {
        "region_slot": "Slot 1: Singapore Mosques",
        "timezone": "Asia/Singapore (SGT)",
        "local_window": "02:30 PM – 04:30 PM SGT",
        "optimal_bst_window": "12:30 PM BST (UTC+6)"
    },
    "2": {
        "region_slot": "Slot 2: UK Mosques (Lancashire & Greater Manchester)",
        "timezone": "Europe/London (GMT)",
        "local_window": "08:30 AM – 10:30 AM GMT",
        "optimal_bst_window": "02:30 PM BST (UTC+6)"
    },
    "3": {
        "region_slot": "Slot 3: UK & Continental Europe Mosques",
        "timezone": "GMT / CET",
        "local_window": "10:00 AM – 12:00 PM Local",
        "optimal_bst_window": "04:00 PM BST (UTC+6)"
    },
    "4": {
        "region_slot": "Slot 4: Canada Mosques",
        "timezone": "EST / CST",
        "local_window": "09:00 AM – 11:00 AM Local",
        "optimal_bst_window": "08:00 PM BST (UTC+6)"
    }
}

prospects = []
skipped = []
seen_batch_emails = set()
seen_batch_domains = set()

for name, raw_email, domain, city, country, community_note, slot_num in candidates:
    em_low = raw_email.strip().lower()
    dom_norm = norm_dom(domain)
    em_dom = norm_dom(em_low.split("@", 1)[1]) if "@" in em_low else ""

    if (
        em_low in sent_emails
        or em_low in seen_batch_emails
        or (dom_norm not in PUBLIC_DOMAINS and (dom_norm in sent_domains or dom_norm in seen_batch_domains))
        or (em_dom and em_dom not in PUBLIC_DOMAINS and (em_dom in sent_domains or em_dom in seen_batch_domains))
    ):
        skipped.append((name, raw_email, "Duplicate email or domain"))
        continue

    ok, reason, cleaned_email = verify_email(raw_email)
    if not ok:
        skipped.append((name, raw_email, reason))
        continue

    seen_batch_emails.add(cleaned_email.lower())
    if dom_norm not in PUBLIC_DOMAINS:
        seen_batch_domains.add(dom_norm)
    if em_dom and em_dom not in PUBLIC_DOMAINS:
        seen_batch_domains.add(em_dom)

    slot_info = slots[slot_num]
    if country == "Singapore":
        lang_list = "English, Bahasa Melayu, Mandarin, Tamil, Bengali, and Arabic"
        target_langs = "English, Bahasa, Mandarin, Tamil, and more"
    elif country == "Canada":
        lang_list = "English, French, Arabic, Urdu, Somali, and Bengali"
        target_langs = "English, French, Arabic, Urdu, Somali, and more"
    elif country == "France":
        lang_list = "French, Arabic, English, Turkish, and Urdu"
        target_langs = "French, English, Arabic, Turkish, and more"
    elif country == "Germany":
        lang_list = "German, Turkish, Arabic, English, and Urdu"
        target_langs = "German, English, Turkish, Arabic, and more"
    elif country == "Netherlands":
        lang_list = "Dutch, Arabic, Turkish, English, and Somali"
        target_langs = "Dutch, English, Turkish, Arabic, and more"
    else:
        lang_list = "English, Arabic, Urdu, Somali, Turkish, Bahasa, and Bengali"
        target_langs = "English, Arabic, Somali, Turkish, Bahasa, and more"

    subject = f"Live Khutbah translation for {name}'s congregation (Free Friday trial)"
    body = f"""As-salamu alaykum {name} team,

I hope this message finds you and your congregation in {city} in the best of health and iman.

I am reaching out because {name} is {community_note}. With worshippers speaking {lang_list}, ensuring younger generations, newcomers, and non-Arabic speakers stay deeply connected to the Friday Khutbah is a constant challenge.

We built Mishkah AI specifically for mosques to solve this—delivering accurate, real-time AI Khutbah translation (with Islamic terminology accuracy) directly to congregants' phones or mosque screens in 30+ languages ({target_langs}).

Congregants simply scan a QR code at the entrance to read or listen to the live translation on their phone—zero hardware installation and zero disruption to the Khatib.

We would love to offer {name} a completely free trial for an upcoming Jumu'ah so your board and congregation can experience it firsthand.

Would you be open to a quick 10-minute chat or a free Jumu'ah demo this Friday?

JazakAllahu Khayran,

Shahid Hasan
Co-Founder, Mishkah AI"""

    prospects.append({
        "brand_name": name,
        "best_contact_email": cleaned_email,
        "mx_server": reason,
        "website_domain": domain,
        "product_name": "Mishkah AI (Real-Time Khutbah Translation)",
        "city": city,
        "country": country,
        "schedule": slot_info,
        "cold_email_subject": subject,
        "cold_email_body": body
    })

out_json = DATA_DIR / "ugc_prospects_agent2.json"
out_csv = DATA_DIR / "ugc_prospects_agent2.csv"

with open(out_json, "w", encoding="utf-8") as f:
    json.dump(prospects, f, indent=2)

fieldnames = [
    "Brand Name", "Best Contact Email", "MX Mail Server", "Website Domain",
    "City", "Country", "Scheduling Slot", "Optimal BST Window",
    "Cold Email Subject", "Cold Email Body"
]
with open(out_csv, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for p in prospects:
        writer.writerow({
            "Brand Name": p["brand_name"],
            "Best Contact Email": p["best_contact_email"],
            "MX Mail Server": p["mx_server"],
            "Website Domain": p["website_domain"],
            "City": p["city"],
            "Country": p["country"],
            "Scheduling Slot": p["schedule"]["region_slot"],
            "Optimal BST Window": p["schedule"]["optimal_bst_window"],
            "Cold Email Subject": p["cold_email_subject"],
            "Cold Email Body": p["cold_email_body"]
        })

print(f"\n✅ Verified Agent 2 Day 8 Prospects: {len(prospects)} mosques")
if skipped:
    print(f"⚠️ Skipped {len(skipped)} candidates:")
    for n, e, r in skipped:
        print(f"   - {n} ({e}): {r}")

for s in ["Slot 1", "Slot 2", "Slot 3", "Slot 4"]:
    cnt = sum(1 for p in prospects if s in p["schedule"]["region_slot"])
    print(f"   {s}: {cnt} mosques")
