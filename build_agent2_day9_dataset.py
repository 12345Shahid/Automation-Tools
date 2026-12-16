#!/usr/bin/env python3
"""
Agent 2 (Mishkah AI) Day 9 International Mosque Dataset Builder.
Targets fresh, non-US mosques across Singapore, UK, Ireland, Scotland, and Canada.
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
    # --- Slot 3 (16:00 BST): UK, Ireland, Scotland & Singapore ---
    ("Masjid Assyakirin Singapore", "admin@assyakirin.mosque.org.sg", "assyakirin.mosque.org.sg", "Singapore", "Singapore", "a major Jurong West mosque uniting diverse Singaporean families and youth", "3"),
    ("Masjid Darul Makmur Singapore", "corporate@darulmakmur.mosque.sg", "darulmakmur.mosque.sg", "Singapore", "Singapore", "Yishun's flagship mosque serving thousands of multi-ethnic families every week", "3"),
    ("Masjid Hang Jebat Singapore", "admin@hangjebat.mosque.org.sg", "hangjebat.mosque.org.sg", "Singapore", "Singapore", "a historic Queenstown mosque welcoming diverse local and international worshippers", "3"),
    ("Central Mosque Rochdale", "info@centralmosquerochdale.com", "centralmosquerochdale.com", "Rochdale", "UK", "one of Rochdale's largest mosques serving multi-generational families and youth", "3"),
    ("Golden Mosque Rochdale", "info@goldenmosque.org", "goldenmosque.org", "Rochdale", "UK", "a landmark Rochdale masjid welcoming diverse communities across Greater Manchester", "3"),
    ("Rochdale Council of Mosques", "info@rcom.org.uk", "rcom.org.uk", "Rochdale", "UK", "Rochdale's representative body supporting mosques and congregations town-wide", "3"),
    ("Jamia Khizra Mosque Bury", "info@khizramosquebury.com", "khizramosquebury.com", "Bury", "UK", "an active Bury Islamic centre uniting South Asian, Arab, and UK-born worshippers", "3"),
    ("Noor-ul-Islam Mosque Bury", "letterbox@noorulislam.org", "noorulislam.org", "Bury", "UK", "a prominent Bury masjid serving diverse families and students", "3"),
    ("Jamia Masjid Noor Huddersfield", "info@jamiamasjidnoor.co.uk", "jamiamasjidnoor.co.uk", "Huddersfield", "UK", "a central Huddersfield mosque serving thousands of multi-generational worshippers", "3"),
    ("Masjid Omar Huddersfield", "info@masjidomar.org.uk", "masjidomar.org.uk", "Huddersfield", "UK", "an active Huddersfield masjid focused on youth and English-medium outreach", "3"),
    ("Markazi Jamia Masjid Riza Huddersfield", "info@Masjidriza.com", "masjidriza.com", "Huddersfield", "UK", "a prominent Huddersfield Islamic centre serving diverse local families", "3"),
    ("Huddersfield Council of Mosques", "info@hcom.org.uk", "hcom.org.uk", "Huddersfield", "UK", "Huddersfield's umbrella council supporting mosques across Kirklees", "3"),
    ("Madni Jamia Masjid Dewsbury", "info@madnimasjid.org.uk", "madnimasjid.org.uk", "Dewsbury", "UK", "a major Dewsbury masjid serving multi-generational families and youth", "3"),
    ("Ghausia Masjid Dewsbury", "info@ghausiamasjid.co.uk", "ghausiamasjid.co.uk", "Dewsbury", "UK", "a welcoming Dewsbury mosque uniting diverse local communities", "3"),
    ("Masjid Al Hidayah Dewsbury", "admin@masjidalhidayah.co.uk", "masjidalhidayah.co.uk", "Dewsbury", "UK", "an active Dewsbury Islamic centre serving families and students", "3"),
    ("Markazi Jamia Mosque Wakefield", "info@markazijamiamosquewakefield.org.uk", "markazijamiamosquewakefield.org.uk", "Wakefield", "UK", "Wakefield's central mosque welcoming diverse worshippers across West Yorkshire", "3"),
    ("Masjid Zakariya Wakefield", "info@masjidzakariya.co.uk", "masjidzakariya.co.uk", "Wakefield", "UK", "a growing Wakefield masjid serving local families and youth", "3"),
    ("Shah Jalal Jame Masjid Walsall", "info@shahjalal.org", "shahjalal.org", "Walsall", "UK", "an active Walsall mosque serving Bengali, English, and multilingual families", "3"),
    ("Aisha Mosque & Islamic Centre Walsall", "info@aishamosque.org", "aishamosque.org", "Walsall", "UK", "a prominent Walsall Islamic centre serving diverse West Midlands families", "3"),
    ("Jalalia Sunni Jami Masjid Walsall", "info@jalaliasunnimasjid.org", "jalaliasunnimasjid.org", "Walsall", "UK", "a welcoming Walsall masjid uniting multi-generational worshippers", "3"),
    ("Al-Mustafa Islamic Centre Ireland (Dublin)", "info@islamiccentre.ie", "islamiccentre.ie", "Dublin", "Ireland", "one of Dublin's key Islamic centres serving diverse international families and professionals", "3"),
    ("Muslim Association of Ireland (Tallaght Mosque)", "mai.ireland@gmail.com", "mai-ireland.ie", "Dublin", "Ireland", "an active South Dublin mosque welcoming multilingual families and students", "3"),
    ("Masjid Alhikmah & Community Centre Aberdeen", "info@masjidalhikmah.org.uk", "masjidalhikmah.org.uk", "Aberdeen", "UK", "an active Aberdeen Islamic centre uniting international students, energy professionals, and local families", "3"),

    # --- Slot 4 (20:00 BST): Canada ---
    ("Kitchener Masjid (MAC)", "info@kitchenermasjid.com", "kitchenermasjid.com", "Kitchener", "Canada", "a major Kitchener-Waterloo mosque serving thousands of diverse families and university students", "4"),
    ("Hamilton Mountain Mosque (MAH)", "contactus@hamiltonmosque.com", "hamiltonmosque.com", "Hamilton", "Canada", "Hamilton's largest mosque uniting diverse Arab, South Asian, Somali, and Canadian families", "4"),
    ("Hamilton Downtown Mosque", "contact@downtownmosque.com", "downtownmosque.com", "Hamilton", "Canada", "a central Hamilton masjid welcoming McMaster students, newcomers, and local families", "4"),
    ("Jame Masjid Guelph (Muslim Society of Guelph)", "info@msofg.org", "msofg.org", "Guelph", "Canada", "Guelph's main mosque serving University of Guelph students and diverse families", "4"),
    ("Masjid Abu Bakr As-Siddique Guelph", "info.isofg@gmail.com", "isofg.ca", "Guelph", "Canada", "an active Guelph Islamic centre uniting multilingual worshippers", "4"),
    ("Brampton Islamic Centre (BSIA)", "info@bsia.ca", "bsia.ca", "Brampton", "Canada", "a major Brampton mosque serving thousands of multi-generational GTA families", "4"),
    ("Jamiat Al Ansar Masjid Brampton", "jamiatulansar@protonmail.com", "jamiatalansar.ca", "Brampton", "Canada", "an active Brampton masjid welcoming diverse families and youth", "4"),
    ("Islamic Centre of Oshawa (Oshawa Mosque)", "info@oshawamosque.com", "oshawamosque.com", "Oshawa", "Canada", "Oshawa's flagship mosque serving growing Durham Region families and university students", "4"),
]

slots = {
    "3": {
        "region_slot": "Slot 3: UK, Ireland & Singapore Mosques",
        "timezone": "GMT / SGT",
        "local_window": "11:00 AM – 04:00 PM Local",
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

print(f"\n✅ Verified Agent 2 Day 9 Prospects: {len(prospects)} mosques")
if skipped:
    print(f"⚠️ Skipped {len(skipped)} candidates:")
    for n, e, r in skipped:
        print(f"   - {n} ({e}): {r}")

for s in ["Slot 3", "Slot 4"]:
    cnt = sum(1 for p in prospects if s in p["schedule"]["region_slot"])
    print(f"   {s}: {cnt} mosques")
