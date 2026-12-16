#!/usr/bin/env python3
"""
Agent 2 (Mishkah AI) Day 5 International Mosque Dataset Builder.
Targets fresh, non-US mosques across UK, Canada, Singapore, Malaysia, Australia, NZ, South Africa, and Continental Europe.
Verifies live DNS MX records and skips any previously contacted emails/domains.
Schedules into Slot 3 (16:00 BST) and Slot 4 (20:00 BST) so all dispatch today.
"""

import csv
import json
from datetime import datetime
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

# Load already contacted emails & domains to guarantee 0 repeats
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
    # --- Slot 3 (16:00 BST): UK, Europe, Singapore, Malaysia, Australia, NZ, South Africa ---
    ("Jamia Ghousia Masjid (Slough Islamic Trust)", "info@sloughislamictrust.org.uk", "sloughislamictrust.org.uk", "Slough", "UK", "a large Slough congregation serving multi-generational families and working professionals", "3"),
    ("Central Oxford Mosque Society", "info@coms.org.uk", "coms.org.uk", "Oxford", "UK", "Oxford's historic central mosque uniting university students, academics, and local families", "3"),
    ("Masjid Zeenatul Islam Coventry", "info@masjidzeenatulislam.org.uk", "masjidzeenatulislam.org.uk", "Coventry", "UK", "an active Coventry masjid serving diverse South Asian, Arab, and UK-born worshippers", "3"),
    ("Shah Jalal Mosque Coventry", "info@shahjalalmosque.org.uk", "shahjalalmosque.org.uk", "Coventry", "UK", "a welcoming Coventry mosque serving Bengali, English, and multilingual families", "3"),
    ("Indian Muslim Welfare Society (IMWS West Yorkshire)", "info@imws.org.uk", "imws.org.uk", "Batley / Bradford", "UK", "a major West Yorkshire Islamic welfare network closely serving mosques and communities", "3"),
    ("Unity Educational Trust & Madrassah Blackburn", "info@unityeducationaltrust.org.uk", "unityeducationaltrust.org.uk", "Blackburn", "UK", "a prominent Blackburn Islamic educational institution serving youth and families", "3"),
    ("Masjid Sultan Singapore", "info@sultanmosque.org.sg", "sultanmosque.org.sg", "Singapore", "Singapore", "Singapore's iconic national mosque welcoming thousands of local and international worshippers every Friday", "3"),
    ("Masjid Darul Aman Singapore", "info@darulaman.mosque.sg", "darulaman.mosque.sg", "Singapore", "Singapore", "a vibrant Singapore masjid serving Malay, English, Tamil, and international congregants", "3"),
    ("Masjid Al-Iman Singapore", "aliman@aliman.mosque.sg", "aliman.mosque.sg", "Singapore", "Singapore", "a major Bukit Panjang mosque uniting multi-ethnic Singaporean families and youth", "3"),
    ("Masjid Hasanah Singapore", "info@hasanah.mosque.sg", "hasanah.mosque.sg", "Singapore", "Singapore", "an active Jurong East mosque serving diverse families, students, and international professionals", "3"),
    ("Masjid Maarof Singapore", "info@maarof.mosque.sg", "maarof.mosque.sg", "Singapore", "Singapore", "a modern Jurong West mosque serving thousands of young families and multilingual worshippers", "3"),
    ("Masjid Al-Falah Singapore", "info@alfalah.sg", "alfalah.sg", "Singapore", "Singapore", "Orchard Road's central mosque welcoming working professionals, tourists, and local congregants", "3"),
    ("Masjid Wilayah Persekutuan Kuala Lumpur", "masjidwp@jawi.gov.my", "jawi.gov.my", "Kuala Lumpur", "Malaysia", "Kuala Lumpur's landmark Federal Territory Mosque serving international visitors, diplomats, and local families", "3"),
    ("Perth Mosque", "info@perthmosque.com", "perthmosque.com", "Perth", "Australia", "Western Australia's historic central mosque serving a deeply diverse multicultural congregation", "3"),
    ("Virgin Mary Mosque (Hoppers Crossing)", "info@vmm.org.au", "vmm.org.au", "Melbourne", "Australia", "one of Melbourne's largest Islamic centres serving thousands of diverse families every week", "3"),
    ("Broadmeadows Mosque", "info@broadmeadowsmosque.org.au", "broadmeadowsmosque.org.au", "Melbourne", "Australia", "a prominent Northern Melbourne mosque uniting Turkish, Arab, Somali, and Australian-born Muslims", "3"),
    ("Claremont Main Road Mosque", "info@cmrm.co.za", "cmrm.co.za", "Cape Town", "South Africa", "a historic Cape Town masjid known for engaged youth, academics, and diverse congregants", "3"),
    ("Nizamiye Mosque Midrand", "info@nizamiye.org.za", "nizamiye.org.za", "Johannesburg", "South Africa", "South Africa's iconic Turkish-inspired mosque complex welcoming visitors from every background", "3"),
    ("Islamisches Zentrum Al-Nour Hamburg", "info@al-nour.de", "al-nour.de", "Hamburg", "Germany", "one of Hamburg's largest mosques serving German, Arabic, Turkish, and international worshippers", "3"),
    ("Al Muhajirin Moschee Hamburg", "info@muhajirin.de", "muhajirin.de", "Hamburg", "Germany", "an active Hamburg Islamic centre uniting multi-generational families and students", "3"),
    ("Centre Islamique Culturel Al Amal Brussels", "info@al-amal.be", "al-amal.be", "Brussels", "Belgium", "a major Brussels Islamic centre serving Francophone, Dutch, Arabic, and international congregants", "3"),
    ("Imam Ali Mosque Copenhagen", "info@imamalimoskeen.dk", "imamalimoskeen.dk", "Copenhagen", "Denmark", "Denmark's landmark Copenhagen mosque serving Danish, Arabic, Urdu, and international worshippers", "3"),

    # --- Slot 4 (20:00 BST): Canada & Additional International ---
    ("Muslim Neighbour Nexus (MNN Mosque)", "info@mnnexus.ca", "mnnexus.ca", "Mississauga", "Canada", "an active Mississauga Islamic community hub serving diverse GTA families and youth", "4"),
    ("Peace and Harmony Center (Huttonville Mosque)", "info@wphc.ca", "wphc.ca", "Brampton", "Canada", "a vibrant Brampton mosque uniting South Asian, Arab, Somali, and Canadian-born congregants", "4"),
    ("Peel Islamic Cultural Center (Masjid Ibrahim)", "donate@masjidibrahim.ca", "masjidibrahim.ca", "Brampton", "Canada", "a growing Peel Region Islamic centre serving thousands of multilingual families", "4"),
    ("The Straight Path Islamic Center", "info@thestraightpath.ca", "thestraightpath.ca", "Brampton", "Canada", "an engaged Greater Toronto Area centre focused on youth and English/Arabic/Urdu outreach", "4"),
    ("Ummah Society Halifax", "info@ummahsociety.ca", "ummahsociety.ca", "Halifax", "Canada", "a cornerstone Atlantic Canada mosque serving university students, newcomers, and local families", "4"),
    ("Islamic Cultural Centre Belgium (Brussels)", "info@centreislamique.be", "centreislamique.be", "Brussels", "Belgium", "a historic Brussels Islamic institution welcoming international diplomats and local communities", "4"),
    ("Islamic Cultural Foundation Geneva", "info@fondation-islamique.ch", "fondation-islamique.ch", "Geneva", "Switzerland", "Geneva's main Grand Mosque serving an international diplomatic and multilingual congregation", "4"),
    ("Al-Mobarak Mosque The Hague", "info@almobarak.nl", "almobarak.nl", "The Hague", "Netherlands", "a prominent Dutch mosque serving multi-generational families in The Hague", "4"),
    ("Armadale Masjid & Islamic Center", "info@armadalemasjid.org.au", "armadalemasjid.org.au", "Perth", "Australia", "a growing Perth Islamic centre serving diverse Australian families and youth", "4"),
    ("Masjid Al Falah Wattle Grove", "info@masjidalfalah.org.au", "masjidalfalah.org.au", "Perth", "Australia", "an active Western Australian mosque uniting multilingual families and newcomers", "4"),
    ("Cranbourne Masjid (IEACA)", "info@ieaca.org.au", "ieaca.org.au", "Melbourne", "Australia", "a vibrant South-East Melbourne Islamic centre serving thousands of diverse worshippers", "4"),
    ("Masjid Taqwa Brisbane", "info@masjidtaqwa.org.au", "masjidtaqwa.org.au", "Brisbane", "Australia", "a welcoming Brisbane congregation uniting multi-ethnic families and students", "4"),
    ("Al Madinah Masjid Leppington", "info@almadinahmasjid.org.au", "almadinahmasjid.org.au", "Sydney", "Australia", "a thriving South-West Sydney masjid serving growing multilingual communities", "4"),
    ("Masjid Al Farooq Otahuhu", "info@masjidalfarooq.co.nz", "masjidalfarooq.co.nz", "Auckland", "New Zealand", "a prominent South Auckland mosque serving Pacific, South Asian, Arab, and Kiwi Muslims", "4"),
    ("Masjid Ayesha Manurewa", "info@masjidayesha.co.nz", "masjidayesha.co.nz", "Auckland", "New Zealand", "an active Auckland Islamic centre welcoming families, youth, and reverts", "4"),
    ("Papatoetoe Islamic Centre (Masjid Muhammad)", "info@masjidmuhammad.co.nz", "masjidmuhammad.co.nz", "Auckland", "New Zealand", "a cornerstone Auckland masjid serving a diverse multilingual congregation", "4"),
    ("Almanar Trust Masjid Mt Roskill", "admin@almanar.co.nz", "almanar.co.nz", "Auckland", "New Zealand", "a well-established Mt Roskill Islamic centre serving diverse Auckland worshippers", "4"),
    ("Manukau Islamic Youth Centre", "support@miyc.co.nz", "miyc.co.nz", "Auckland", "New Zealand", "a youth-focused Auckland Islamic centre serving second-generation Kiwi Muslims", "4"),
    ("Fourways Islamic Centre", "info@fourwaysislamiccentre.co.za", "fourwaysislamiccentre.co.za", "Johannesburg", "South Africa", "a prominent Northern Johannesburg Islamic centre serving diverse professionals and families", "4"),
    ("Buccleuch Musjid Sandton", "info@buccleuchmasjid.co.za", "buccleuchmasjid.co.za", "Johannesburg", "South Africa", "a central Sandton masjid serving corporate professionals, families, and visitors", "4"),
    ("Maitland Masjid Cape Town", "secretary@maitlandmasjid.co.za", "maitlandmasjid.co.za", "Cape Town", "South Africa", "a historic Cape Town masjid uniting diverse local and international worshippers", "4"),
]

slots = {
    "3": {
        "region_slot": "Slot 3: UK, Europe & Asia-Pacific Mosques",
        "timezone": "GMT / CET / SGT",
        "local_window": "11:00 AM – 04:00 PM Local",
        "optimal_bst_window": "04:00 PM BST (UTC+6)"
    },
    "4": {
        "region_slot": "Slot 4: Canada & International Reserve Window",
        "timezone": "EST / CET",
        "local_window": "09:00 AM – 03:00 PM Local",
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
    if country in ("France", "Belgium", "Switzerland"):
        lang_list = "French, Arabic, English, Turkish, and Urdu"
        target_langs = "French, English, Arabic, Turkish, and more"
    elif country in ("Germany",):
        lang_list = "German, Turkish, Arabic, English, and Urdu"
        target_langs = "German, English, Turkish, Arabic, and more"
    elif country in ("Netherlands",):
        lang_list = "Dutch, Arabic, Turkish, English, and Somali"
        target_langs = "Dutch, English, Turkish, Arabic, and more"
    elif country in ("Denmark",):
        lang_list = "Danish, Arabic, Somali, Turkish, Urdu, and English"
        target_langs = "Danish, English, Arabic, Turkish, and more"
    elif country in ("Singapore", "Malaysia"):
        lang_list = "English, Bahasa Melayu, Mandarin, Tamil, Bengali, and Arabic"
        target_langs = "English, Bahasa, Mandarin, Tamil, and more"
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

print(f"\n✅ Verified Agent 2 Day 5 Prospects: {len(prospects)} mosques")
if skipped:
    print(f"⚠️ Skipped {len(skipped)} candidates:")
    for n, e, r in skipped:
        print(f"   - {n} ({e}): {r}")

slot3_cnt = sum(1 for p in prospects if "Slot 3" in p["schedule"]["region_slot"])
slot4_cnt = sum(1 for p in prospects if "Slot 4" in p["schedule"]["region_slot"])
print(f"📊 Slot Breakdown -> Slot 3 (16:00 BST): {slot3_cnt} | Slot 4 (20:00 BST): {slot4_cnt}")
