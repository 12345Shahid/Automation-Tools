#!/usr/bin/env python3
"""
Agent 2 (Mishkah AI) Day 10 International Mosque Dataset Builder.
Targets fresh, non-US mosques across UK, Canada, Australia, Malaysia, Germany, France, Netherlands, Belgium, and Spain.
Strict email + domain deduplication and live DNS MX verification.
Schedules in Slot 3 (16:00 BST) and Slot 4 (20:00 BST) so all dispatch today.
"""

import csv
import json
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

PUBLIC_DOMAINS = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "live.co.uk", "hotmail.co.uk", "protonmail.com"}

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
    # --- Slot 3 (16:00 BST): UK, Europe, Australia & Malaysia ---
    ("Wycombe Islamic Mission & Mosque Trust", "info@wycombemosque.com", "wycombemosque.com", "High Wycombe", "UK", "High Wycombe's flagship mosque serving thousands of multi-generational worshippers", "3"),
    ("Watford Mosque Association", "info@watfordmosque.org.uk", "watfordmosque.org.uk", "Watford", "UK", "Watford's central mosque uniting diverse South Asian, Arab, and UK-born families", "3"),
    ("Ilford Muslim Society (Balfour Road Mosque)", "collections@ilfordmuslimsociety.org", "ilfordmuslimsociety.org", "Ilford", "UK", "a historic East London mosque serving thousands of families every Friday", "3"),
    ("Dar-ul-Uloom Qadria Jilania Walthamstow", "info@dqj.org.uk", "dqj.org.uk", "London", "UK", "an active Walthamstow Islamic centre serving local families and youth", "3"),
    ("Masjid-e-Umer Trust Walthamstow", "info@masjideumer.org.uk", "masjideumer.org.uk", "London", "UK", "one of Walthamstow's largest mosques serving diverse East London communities", "3"),
    ("Croydon Mosque & Islamic Centre", "enquiries@croydonmosque.com", "croydonmosque.com", "Croydon", "UK", "one of South London's largest Islamic centres serving thousands of multilingual families", "3"),
    ("Abubakr Mosque Southall", "info@abubakrmosque-southall.org.uk", "abubakrmosque-southall.org.uk", "Southall", "UK", "a prominent West London mosque uniting diverse families and newcomers", "3"),
    ("Melbourne Grand Mosque (MGM)", "contact@mgm.org.au", "mgm.org.au", "Melbourne", "Australia", "one of Australia's largest mosques serving thousands of families in Western Melbourne", "3"),
    ("Slacks Creek Mosque Brisbane", "secretaryslackscreekmosque@gmail.com", "slackscreekmosque.org.au", "Brisbane", "Australia", "a vibrant South Brisbane mosque uniting Pacific, South Asian, Arab, and Australian Muslims", "3"),
    ("Masjid An-Nur Temasya Glenmarie", "masjidtemasyaglenmarie@gmail.com", "matg.org.my", "Shah Alam", "Malaysia", "an active Klang Valley mosque serving professionals, families, and international visitors", "3"),
    ("JAKIM National Mosques Directorate", "webmaster@islam.gov.my", "islam.gov.my", "Putrajaya", "Malaysia", "Malaysia's federal Islamic body supporting major national mosques like Masjid Putra", "3"),
    ("Alahibba Mosque Munich", "kontakt@alahibba.de", "alahibba.de", "Munich", "Germany", "an active Munich mosque uniting German, Arabic, Turkish, and international worshippers", "3"),
    ("Union des Mosquées de France (UMF)", "umf.secretariat@gmail.com", "umfrance.fr", "Paris", "France", "France's national union representing hundreds of French-speaking mosques", "3"),
    ("Mezquita Central de Madrid (UCIDE)", "ucide@ucide.es", "ucide.es", "Madrid", "Spain", "Spain's central Islamic union supporting Madrid's Abu Bakr Mosque and Spanish congregations", "3"),

    # --- Slot 4 (20:00 BST): Canada ---
    ("Masjid Anwar-e-Madina Surrey", "admin@anwaremadina.ca", "anwaremadina.ca", "Surrey", "Canada", "an active Surrey mosque serving diverse Metro Vancouver families and youth", "4"),
    ("Surrey Muslim Association", "surreymuslimassociation@gmail.com", "surreymuslims.org", "Surrey", "Canada", "a vibrant Surrey Islamic community centre uniting multilingual families", "4"),
    ("Baitul Mukarram Islamic Society Burnaby", "info@bmismosque.com", "bmismosque.com", "Burnaby", "Canada", "a welcoming Burnaby mosque serving Bengali, English, and multilingual families", "4"),
    ("Centre For Islamic Development (CID Masjid)", "cidonline.halifax@gmail.com", "cidonline.ca", "Halifax", "Canada", "an active Halifax Islamic centre serving university students and local families", "4"),
    ("Fredericton Islamic Association (FIA Mosque)", "frederictonislamicassociation@gmail.com", "frederictonislamicassociation.com", "Fredericton", "Canada", "Fredericton's central mosque uniting UNB students, newcomers, and local families", "4"),
    ("Moncton Masjid (Moncton Muslim Association)", "info@monctonmuslimassociation.com", "monctonmuslimassociation.com", "Moncton", "Canada", "Moncton's main mosque serving diverse French, English, and Arabic-speaking families", "4"),
    ("Masjid Yusuf Moncton", "info@masjidyusuf.ca", "masjidyusuf.ca", "Moncton", "Canada", "a growing Moncton masjid welcoming newcomers, students, and local families", "4"),
    ("Islamic Centre of Waterloo (ICW)", "info@waterloomasjid.com", "waterloomasjid.com", "Waterloo", "Canada", "Waterloo's central mosque serving University of Waterloo students and diverse families", "4"),
    ("Saskatoon Dawah & Community Center (SDCC)", "admin@dawahcenter.ca", "dawahcenter.ca", "Saskatoon", "Canada", "an active Saskatoon community centre serving youth and multilingual families", "4"),
    ("Jamia Riyadhul Jannah Saskatoon", "info@jrjsk.ca", "jrjsk.ca", "Saskatoon", "Canada", "a welcoming Saskatoon masjid serving multi-generational families", "4"),
]

slots = {
    "3": {
        "region_slot": "Slot 3: UK, Europe, Australia & Malaysia Mosques",
        "timezone": "GMT / CET / MYT",
        "local_window": "11:00 AM – 04:00 PM Local",
        "optimal_bst_window": "04:00 PM BST (UTC+6)"
    },
    "4": {
        "region_slot": "Slot 4: Canada Mosques",
        "timezone": "EST / AST / PST",
        "local_window": "09:00 AM – 12:00 PM Local",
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
    if country == "Malaysia":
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
    elif country == "Spain":
        lang_list = "Spanish, Arabic, English, French, and Urdu"
        target_langs = "Spanish, English, Arabic, French, and more"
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

print(f"\n✅ Verified Agent 2 Day 10 Prospects: {len(prospects)} mosques")
if skipped:
    print(f"⚠️ Skipped {len(skipped)} candidates:")
    for n, e, r in skipped:
        print(f"   - {n} ({e}): {r}")

for s in ["Slot 3", "Slot 4"]:
    cnt = sum(1 for p in prospects if s in p["schedule"]["region_slot"])
    print(f"   {s}: {cnt} mosques")
