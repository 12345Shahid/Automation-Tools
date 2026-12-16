#!/usr/bin/env python3
"""
Agent 2 (Mishkah AI) Day 6 International Mosque Dataset Builder.
Targets fresh, non-US mosques across Australia, New Zealand, Singapore, Malaysia, UK, and Canada.
Verifies live DNS MX records and skips any previously contacted emails/domains.
Uses top-level cold_email_subject and cold_email_body expected by send_campaign_agent2.py.
"""

import csv
import json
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
    # --- Slot 1 (12:30 BST): Australia, New Zealand, Singapore & Malaysia ---
    ("Gungahlin Mosque", "info@gungahlinmosque.org.au", "gungahlinmosque.org.au", "Canberra", "Australia", "a vibrant North Canberra masjid uniting diverse international families and public sector professionals", "1"),
    ("Australia Bangladesh Islamic Council (Huntingdale Mosque)", "Contact@abicmelbourne.com.au", "abicmelbourne.com.au", "Melbourne", "Australia", "an active Melbourne Islamic centre serving Bengali, English, and multilingual congregants", "1"),
    ("Australian National Imams Council (ANIC)", "info@anic.org.au", "anic.org.au", "Sydney", "Australia", "Australia's national council of imams supporting mosques and diverse congregations nationwide", "1"),
    ("Masjid At-Taqwa (At Taqwa Trust)", "info@taqwa.nz", "taqwa.nz", "Auckland", "New Zealand", "a prominent South Auckland Islamic centre serving Pacific, South Asian, Arab, and Kiwi Muslims", "1"),
    ("Al-Ameen Islamic Development", "info@alameen.org.nz", "alameen.org.nz", "Wellington", "New Zealand", "an active Wellington Islamic centre serving local families, youth, and university students", "1"),
    ("Islamic Ahlul Bayt Foundation of NZ", "info@islam.org.nz", "islam.org.nz", "Auckland", "New Zealand", "a well-established East Auckland Islamic centre welcoming multilingual worshippers", "1"),
    ("Abdul Aleem Siddique Mosque", "mosque@aleemsiddique.org.sg", "aleemsiddique.org.sg", "Singapore", "Singapore", "a historic Singapore masjid serving English, Malay, Arabic, and Tamil-speaking congregants", "1"),
    ("Abdul Gafoor Mosque", "salam@masjidabdulgafoor.sg", "masjidabdulgafoor.sg", "Singapore", "Singapore", "a landmark Little India heritage mosque welcoming local families, tourists, and international workers", "1"),
    ("Masjid Al-Ansar Singapore", "mail@alansar.mosque.sg", "alansar.mosque.sg", "Singapore", "Singapore", "one of Bedok's largest mosques serving thousands of families in English, Malay, Tamil, and Arabic", "1"),
    ("Masjid Al-Mawaddah Singapore", "info@almawaddah.mosque.sg", "almawaddah.mosque.sg", "Singapore", "Singapore", "a modern Sengkang family-friendly mosque serving young parents, youth, and multilingual worshippers", "1"),
    ("Masjid Al-Islah Singapore", "info@islah.mosque.sg", "islah.mosque.sg", "Singapore", "Singapore", "a major Punggol mosque serving thousands of young families and professionals", "1"),
    ("Masjid Sultan Salahuddin Abdul Aziz Shah (Selangor)", "mssaas@jais.gov.my", "jais.gov.my", "Shah Alam", "Malaysia", "Malaysia's iconic State Mosque of Selangor welcoming thousands of local and international worshippers every Friday", "1"),
    ("Masjid Al-Falah Singapore", "alfalah@alfalah.mosque.org.sg", "alfalah.mosque.org.sg", "Singapore", "Singapore", "Orchard Road's central mosque serving professionals, visitors, and local congregants", "1"),
    ("Masjid Al-Firdaus Singapore", "alfirdaus@alfirdaus.mosque.org.sg", "alfirdaus.mosque.org.sg", "Singapore", "Singapore", "an active Choa Chu Kang mosque serving diverse families and youth", "1"),
    ("Masjid Al-Istighfar Singapore", "alistighfar@alistighfar.mosque.org.sg", "alistighfar.mosque.org.sg", "Singapore", "Singapore", "Pasir Ris's central masjid serving thousands of East Singapore families", "1"),
    ("Masjid Bencoolen Singapore", "masjid@bencoolen.mosque.org.sg", "bencoolen.mosque.org.sg", "Singapore", "Singapore", "a central city mosque serving university students, office workers, and international visitors", "1"),
    ("Masjid Yusof Ishak Singapore", "contact@yusofishak.mosque.sg", "yusofishak.mosque.sg", "Singapore", "Singapore", "a landmark Woodlands mosque uniting diverse families, youth, and cross-border worshippers", "1"),

    # --- Slot 2 (14:30 BST) & Slot 3 (16:00 BST): UK & Europe ---
    ("Masjid Isa Ibn Maryam (Stratford Islamic Cultural Centre)", "info@isaibnmaryam.co.uk", "isaibnmaryam.co.uk", "London", "UK", "an active East London Islamic centre serving diverse English, Arabic, Bengali, and Somali worshippers", "2"),
    ("Masjid Al-Hikmah London", "info@masjidalhikmah.co.uk", "masjidalhikmah.co.uk", "London", "UK", "a welcoming London mosque serving multi-generational families and local youth", "2"),
    ("Jami Mosque & Islamic Centre (Small Heath)", "enquiries@jamimosque.org.uk", "jamimosque.org.uk", "Birmingham", "UK", "one of Birmingham's prominent mosques uniting diverse South Asian, Arab, and UK-born congregants", "2"),
    ("Birmingham Jame Masjid", "enquiries@birminghamjamemasjid.org.uk", "birminghamjamemasjid.org.uk", "Birmingham", "UK", "a major Birmingham congregation serving thousands of multilingual families", "2"),
    ("Masjid Umar Leicester", "info@masjid-umar.org", "masjid-umar.org", "Leicester", "UK", "a cornerstone Leicester masjid known for youth engagement and community outreach", "2"),
    ("Beaumont Leys Masjid (BLM)", "info@blmuslims.org", "blmuslims.org", "Leicester", "UK", "an active North Leicester Islamic centre welcoming diverse families and newcomers", "2"),
    ("Bradford Grand Mosque (Al-Jamia Suffa-Tul-Islam)", "info@bradfordgrandmosque.co.uk", "bradfordgrandmosque.co.uk", "Bradford", "UK", "Bradford's landmark grand mosque serving thousands of worshippers every Jumu'ah", "3"),
    ("Masjid At-Taqwa Bradford", "info@masjidat-taqwa.co.uk", "masjidat-taqwa.co.uk", "Bradford", "UK", "an active Bradford mosque serving multi-generational families and students", "3"),
    ("Madinat Al Zahra Grand Mosque Bradford", "info@madinatalzahra.org", "madinatalzahra.org", "Bradford", "UK", "a major Bradford Islamic centre welcoming diverse communities across West Yorkshire", "3"),
    ("Council for Mosques Bradford", "admin@councilformosques.co.uk", "councilformosques.co.uk", "Bradford", "UK", "Bradford's umbrella body representing and supporting dozens of local mosques", "3"),
    ("Lakefield Masjid Benoni", "masjid@lakefieldmj.co.za", "lakefieldmj.co.za", "Johannesburg", "South Africa", "a prominent East Rand mosque serving diverse South African families and professionals", "3"),
    ("Beacon Bay Masjid East London", "imam@beaconbaymasjid.co.za", "beaconbaymasjid.co.za", "East London", "South Africa", "a welcoming Eastern Cape masjid uniting local families and university students", "3"),

    # --- Slot 4 (20:00 BST): Canada ---
    ("Hamza Masjid (PIEC) Toronto", "info@hamzamasjid.com", "hamzamasjid.com", "Toronto", "Canada", "a central Queen West Toronto mosque serving diverse urban professionals, students, and families", "4"),
    ("Masjid-ut-Taqwa Toronto", "info@taqwamasjid.ca", "taqwamasjid.ca", "Toronto", "Canada", "an active East Toronto masjid uniting multi-ethnic families and youth", "4"),
    ("Toronto Fatih Mosque", "ucmafatihmosque@gmail.com", "torontofatih.ca", "Toronto", "Canada", "a welcoming Toronto mosque serving Turkish, Arab, South Asian, and Canadian-born Muslims", "4"),
    ("Khalid Bin Al-Walid Mosque Toronto", "admin@khalidmosque.com", "khalidmosque.com", "Toronto", "Canada", "one of Etobicoke's largest mosques serving thousands of Somali, Arab, South Asian, and Canadian families", "4"),
    ("Jamia Riyadhul Jannah Mississauga", "info@jamiariyadhuljannah.com", "jamiariyadhuljannah.com", "Mississauga", "Canada", "a major Mississauga Islamic centre serving thousands of multilingual families", "4"),
    ("Mississauga Muslim Community Center (Jame Al Mustafa)", "info@mmcc-canada.org", "mmcc-canada.org", "Mississauga", "Canada", "a cornerstone Peel Region mosque serving diverse GTA families and youth", "4"),
    ("Masjid ar-Rahmah Ottawa (Assunnah Muslims Association)", "info@mymasjid.ca", "mymasjid.ca", "Ottawa", "Canada", "one of Ottawa's largest mosques welcoming thousands of Arabic, English, French, and Somali speakers", "4"),
    ("Muslim Council of Calgary (MCC)", "info@muslimscalgary.ca", "muslimscalgary.ca", "Calgary", "Canada", "Calgary's Islamic council supporting mosques and diverse congregations across Southern Alberta", "4"),
    ("Al-Salam Centre (MAC Calgary)", "info@alsalamcentre.ca", "alsalamcentre.ca", "Calgary", "Canada", "a major Calgary Islamic centre serving diverse families, youth, and newcomers", "4"),
    ("Al Madinah Calgary Islamic Assembly", "info@amcia.org", "amcia.org", "Calgary", "Canada", "a prominent NE Calgary masjid serving thousands of multilingual worshippers", "4"),
]

slots = {
    "1": {
        "region_slot": "Slot 1: Australia, NZ, Singapore & Malaysia Mosques",
        "timezone": "AEST/NZDT/SGT",
        "local_window": "02:30 PM – 05:30 PM Local",
        "optimal_bst_window": "12:30 PM BST (UTC+6)"
    },
    "2": {
        "region_slot": "Slot 2: UK & Europe Mosques (Afternoon)",
        "timezone": "Europe/London (GMT)",
        "local_window": "08:30 AM – 10:30 AM GMT",
        "optimal_bst_window": "02:30 PM BST (UTC+6)"
    },
    "3": {
        "region_slot": "Slot 3: UK & South Africa Mosques",
        "timezone": "GMT / SAST",
        "local_window": "10:00 AM – 12:00 PM Local",
        "optimal_bst_window": "04:00 PM BST (UTC+6)"
    },
    "4": {
        "region_slot": "Slot 4: Canada Mosques",
        "timezone": "America/Toronto (EST)",
        "local_window": "09:00 AM – 11:00 AM EST",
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
    if country in ("Singapore", "Malaysia"):
        lang_list = "English, Bahasa Melayu, Mandarin, Tamil, Bengali, and Arabic"
        target_langs = "English, Bahasa, Mandarin, Tamil, and more"
    elif country in ("Canada",):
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

print(f"\n✅ Verified Agent 2 Day 6 Prospects: {len(prospects)} mosques")
if skipped:
    print(f"⚠️ Skipped {len(skipped)} candidates:")
    for n, e, r in skipped:
        print(f"   - {n} ({e}): {r}")

for s in ["Slot 1", "Slot 2", "Slot 3", "Slot 4"]:
    cnt = sum(1 for p in prospects if s in p["schedule"]["region_slot"])
    print(f"   {s}: {cnt} mosques")
