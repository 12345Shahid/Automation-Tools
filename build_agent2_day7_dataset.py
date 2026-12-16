#!/usr/bin/env python3
"""
Agent 2 (Mishkah AI) Day 7 International Mosque Dataset Builder.
Targets fresh, non-US mosques across Singapore, Australia, UK, and Canada.
Verifies live DNS MX records and skips any previously contacted emails/domains.
"""

import csv
import json
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

sent_emails = set()
sent_domains = set()
if (DATA_DIR / "ugc_tracking_sheet_agent2.csv").exists():
    with open(DATA_DIR / "ugc_tracking_sheet_agent2.csv", "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            em = (r.get("Brand Email") or "").strip().lower()
            dom = (r.get("Website Domain") or "").strip().lower()
            if em:
                sent_emails.add(em)
            if dom:
                sent_domains.add(dom)
if (DATA_DIR / "email_sent_history_agent2.json").exists():
    with open(DATA_DIR / "email_sent_history_agent2.json", "r", encoding="utf-8") as f:
        for h in json.load(f):
            em = (h.get("to") or "").strip().lower()
            if em:
                sent_emails.add(em)

candidates = [
    # --- Slot 1 (12:30 BST): Singapore & Australia ---
    ("Masjid Alkaff Upper Serangoon", "info@alkaffus.sg", "alkaffus.sg", "Singapore", "Singapore", "a historic Upper Serangoon masjid uniting multi-generational Singaporean families", "1"),
    ("Masjid Alkaff Kampung Melayu", "inbox@alkaffkm.mosque.sg", "alkaffkm.mosque.sg", "Singapore", "Singapore", "a vibrant Bedok North mosque serving diverse English, Malay, and Tamil-speaking worshippers", "1"),
    ("Masjid Mujahidin Singapore", "info@mujahidin.mosque.org.sg", "mujahidin.mosque.org.sg", "Singapore", "Singapore", "a central Queenstown mosque serving students, professionals, and international residents", "1"),
    ("Masjid Muhajirin Singapore", "info@muhajirin.mosque.org.sg", "muhajirin.mosque.org.sg", "Singapore", "Singapore", "an active Toa Payoh mosque serving thousands of families and youth", "1"),
    ("Masjid Darussalam Singapore", "feedback@darussalam.mosque.org.sg", "darussalam.mosque.org.sg", "Singapore", "Singapore", "Clementi's landmark mosque welcoming university students from NUS and diverse local families", "1"),
    ("Masjid Khadijah Singapore", "admin@khadijahmosque.org", "khadijahmosque.org", "Singapore", "Singapore", "a prominent Geylang mosque known for community outreach and multilingual programs", "1"),
    ("Masjid Kassim Singapore", "kassim@kassim.mosque.org.sg", "kassim.mosque.org.sg", "Singapore", "Singapore", "a well-established Changi Road mosque serving diverse Eastern Singapore worshippers", "1"),
    ("Masjid Isa Ibn Maryam Sydney", "info@masjidisa.org.au", "masjidisa.org.au", "Sydney", "Australia", "an active Sydney Islamic centre welcoming diverse multicultural families and youth", "1"),
    ("Adelaide City Mosque (ISSA City Branch)", "admin@adelaidecitymosque.org.au", "adelaidecitymosque.org.au", "Adelaide", "Australia", "Adelaide's historic city-centre mosque serving university students, professionals, and families", "1"),
    ("Imam Ali Mosque & Islamic Centre of SA", "info@imamalimosque.org.au", "imamalimosque.org.au", "Adelaide", "Australia", "a prominent Northern Adelaide Islamic centre uniting multilingual families", "1"),
    ("Islamic Practice & Dawah Circle (IPDC)", "info@ipdc.org.au", "ipdc.org.au", "Sydney", "Australia", "an Australia-wide Islamic network operating centres across Sydney, Melbourne, Brisbane, and Perth", "1"),

    # --- Slot 2 (14:30 BST) & Slot 3 (16:00 BST): UK ---
    ("Khizra Mosque Manchester", "info@khizramosque.org", "khizramosque.org", "Manchester", "UK", "a prominent Cheetham Hill mosque uniting diverse South Asian, Arab, and UK-born worshippers", "2"),
    ("Shahjalal Mosque & Islamic Centre Manchester", "info@shahjalalmosque.org", "shahjalalmosque.org", "Manchester", "UK", "an active Rusholme mosque serving Bengali, English, and multilingual families", "2"),
    ("Madina Masjid (Sheffield Islamic Centre)", "admin@madinamasjid.org.uk", "madinamasjid.org.uk", "Sheffield", "UK", "a major Sheffield masjid serving thousands of families and university students", "2"),
    ("Jamia Masjid & Usmania Education Centre", "masjid@jamiamasjiduec.org.uk", "jamiamasjiduec.org.uk", "Sheffield", "UK", "an active Sheffield mosque focused on youth education and community welfare", "2"),
    ("Wybourn Islamic Centre Sheffield", "info@wybournislamiccentre.org", "wybournislamiccentre.org", "Sheffield", "UK", "a welcoming Sheffield Islamic centre serving multi-generational local families", "2"),
    ("Masjid Ibraheem (Muslim Association of Leeds)", "info@masjidibraheemleeds.com", "masjidibraheemleeds.com", "Leeds", "UK", "a growing Leeds masjid serving diverse students, professionals, and families", "2"),
    ("Al-Rahma Mosque (Liverpool Muslim Society)", "info@liverpoolmuslimsociety.org.uk", "liverpoolmuslimsociety.org.uk", "Liverpool", "UK", "Liverpool's main central mosque serving one of Britain's oldest and most diverse Muslim communities", "3"),
    ("Abdullah Quilliam Mosque Liverpool", "contact@abdullahquilliam.org", "abdullahquilliam.org", "Liverpool", "UK", "Britain's historic first mosque and heritage centre welcoming diverse worshippers and reverts", "3"),
    ("Liverpool Region Mosque Network", "info@lrmnet.org.uk", "lrmnet.org.uk", "Liverpool", "UK", "Liverpool's regional mosque network supporting congregations across Merseyside", "3"),
    ("Nottingham Council of Mosques", "info@nottinghammosques.org.uk", "nottinghammosques.org.uk", "Nottingham", "UK", "Nottingham's representative council supporting mosques across the East Midlands", "3"),
    ("Islamic Centre Nottingham", "info@islamiccentrenottingham.org", "islamiccentrenottingham.org", "Nottingham", "UK", "a central Nottingham mosque uniting university students, academics, and local families", "3"),
    ("South Wales Islamic Centre (SWIC)", "info@theswic.org.uk", "theswic.org.uk", "Cardiff", "UK", "Cardiff's historic Islamic centre serving Welsh, Yemeni, Somali, Arab, and South Asian Muslims", "3"),
    ("Dar Ul-Isra Muslim Centre Cardiff", "info@darulisra.org.uk", "darulisra.org.uk", "Cardiff", "UK", "an active Cardiff mosque known for university student engagement and English-medium outreach", "3"),
    ("Al-Farooq Education & Community Centre", "info@afecc.org", "afecc.org", "Glasgow", "UK", "a prominent Glasgow Islamic centre serving diverse Scottish families and youth", "3"),
    ("Jamia Islamia Glasgow", "info@jamiaislamiaglasgow.org.uk", "jamiaislamiaglasgow.org.uk", "Glasgow", "UK", "a well-established Glasgow masjid serving multi-generational worshippers", "3"),
    ("Masjid Noor Glasgow", "info@masjidnoor.org.uk", "masjidnoor.org.uk", "Glasgow", "UK", "a welcoming Glasgow mosque uniting diverse communities across South Glasgow", "3"),

    # --- Slot 4 (20:00 BST): Canada ---
    ("Masjid As-Salam Montreal", "info@assalam.info", "assalam.info", "Montreal", "Canada", "an active Montreal mosque serving Francophone, Arabic, and English-speaking worshippers", "4"),
    ("Muslim Community of Quebec (MCQ)", "Info@MuslimCommunityOfQuebec.ca", "muslimcommunityofquebec.ca", "Montreal", "Canada", "a major West Island Montreal Islamic centre serving thousands of diverse families", "4"),
    ("Khadijah Islamic Center Montreal", "contact@khadijahmtl.org", "khadijahmtl.org", "Montreal", "Canada", "a vibrant Montreal Islamic centre uniting French, Arabic, and English communities", "4"),
    ("Aisha Islamic Center Montreal", "admin@aishaic.org", "aishaic.org", "Montreal", "Canada", "an engaged Montreal masjid serving local families and university students", "4"),
    ("Edmonton Islamic Centre (Al-Omari Masjid)", "info@alomarimasjid.ca", "alomarimasjid.ca", "Edmonton", "Canada", "a prominent Edmonton mosque uniting diverse Arab, Somali, South Asian, and Canadian families", "4"),
    ("Al-Ameen Masjid Edmonton", "ussalam@alameenmasjid.ca", "alameenmasjid.ca", "Edmonton", "Canada", "an active Edmonton Islamic centre serving multi-generational families and youth", "4"),
    ("Sahaba Mosque Edmonton", "info@sahabamosque.com", "sahabamosque.com", "Edmonton", "Canada", "a welcoming Edmonton masjid serving diverse communities across North Edmonton", "4"),
    ("MCE Mosque Edmonton", "mce@mcemosque.com", "mcemosque.com", "Edmonton", "Canada", "a growing Edmonton mosque serving families, newcomers, and youth", "4"),
    ("North Vancouver Islamic Association (Masjid ar-Rahman)", "info@northvanmasjid.ca", "northvanmasjid.ca", "Vancouver", "Canada", "North Vancouver's central mosque serving Persian, Arab, South Asian, and Canadian Muslims", "4"),
    ("Ajyal Islamic Society Vancouver", "info@ajyal.ca", "ajyal.ca", "Vancouver", "Canada", "a youth-focused Metro Vancouver Islamic centre serving multilingual families", "4"),
    ("Winnipeg Central Mosque (WCM)", "operations@winnipegmosque.org", "winnipegmosque.org", "Winnipeg", "Canada", "Winnipeg's central mosque welcoming diverse families, newcomers, and university students", "4"),
    ("Islamic Society of Markham (Jame Masjid Markham)", "info@markhammasjid.ca", "markhammasjid.ca", "Markham", "Canada", "Markham's flagship mosque serving thousands of diverse GTA families", "4"),
    ("Markham Muslim Association (MMA)", "info@themma.ca", "themma.ca", "Markham", "Canada", "an active Markham Islamic centre serving multi-ethnic families and youth", "4"),
    ("Masjid Vaughan", "contact@masjidvaughan.ca", "masjidvaughan.ca", "Vaughan", "Canada", "a vibrant Vaughan masjid serving diverse York Region families", "4"),
    ("Islamic Society of Vaughan (Masjid AlBarakah)", "info@islamicsocietyvaughan.com", "islamicsocietyvaughan.com", "Vaughan", "Canada", "a growing Vaughan Islamic centre uniting multilingual worshippers", "4"),
]

slots = {
    "1": {
        "region_slot": "Slot 1: Singapore & Australia Mosques",
        "timezone": "SGT / AEST",
        "local_window": "02:30 PM – 05:30 PM Local",
        "optimal_bst_window": "12:30 PM BST (UTC+6)"
    },
    "2": {
        "region_slot": "Slot 2: UK Mosques (North West & Yorkshire)",
        "timezone": "Europe/London (GMT)",
        "local_window": "08:30 AM – 10:30 AM GMT",
        "optimal_bst_window": "02:30 PM BST (UTC+6)"
    },
    "3": {
        "region_slot": "Slot 3: UK Mosques (Liverpool, Midlands, Wales & Scotland)",
        "timezone": "Europe/London (GMT)",
        "local_window": "10:00 AM – 12:00 PM GMT",
        "optimal_bst_window": "04:00 PM BST (UTC+6)"
    },
    "4": {
        "region_slot": "Slot 4: Canada Mosques",
        "timezone": "EST / MST / PST",
        "local_window": "09:00 AM – 12:00 PM Local",
        "optimal_bst_window": "08:00 PM BST (UTC+6)"
    }
}

prospects = []
skipped = []
for name, raw_email, domain, city, country, community_note, slot_num in candidates:
    if raw_email.strip().lower() in sent_emails or domain.strip().lower() in sent_domains:
        skipped.append((name, raw_email, "Already contacted previously"))
        continue

    ok, reason, cleaned_email = verify_email(raw_email)
    if not ok:
        skipped.append((name, raw_email, reason))
        continue

    slot_info = slots[slot_num]
    if country == "Singapore":
        lang_list = "English, Bahasa Melayu, Mandarin, Tamil, Bengali, and Arabic"
        target_langs = "English, Bahasa, Mandarin, Tamil, and more"
    elif country == "Canada":
        lang_list = "English, French, Arabic, Urdu, Somali, and Bengali"
        target_langs = "English, French, Arabic, Urdu, Somali, and more"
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

print(f"\n✅ Verified Agent 2 Day 7 Prospects: {len(prospects)} mosques")
if skipped:
    print(f"⚠️ Skipped {len(skipped)} candidates:")
    for n, e, r in skipped:
        print(f"   - {n} ({e}): {r}")

for s in ["Slot 1", "Slot 2", "Slot 3", "Slot 4"]:
    cnt = sum(1 for p in prospects if s in p["schedule"]["region_slot"])
    print(f"   {s}: {cnt} mosques")
