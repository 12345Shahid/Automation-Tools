#!/usr/bin/env python3
"""
Agent 2 (Mishkah AI) Day 11 International Mosque Dataset Builder.
Targets fresh, non-US mosques across Australia, New Zealand, Singapore, UK, and Canada.
Preserves any unsent prospects from yesterday's batch, enforces strict email + domain
deduplication and live DNS MX verification, and schedules across Slots 1-4 today.
"""

import csv
import json
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

PUBLIC_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com",
    "live.com", "yahoo.com", "live.co.uk", "hotmail.co.uk", "protonmail.com"
}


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
    # --- Slot 1 (12:30 BST): Australia, New Zealand & Singapore ---
    ("Islamic Society of South Australia (ISSA)", "info@islamicsocietysa.org.au", "islamicsocietysa.org.au", "Adelaide", "Australia", "Adelaide's flagship Islamic society serving thousands of multi-generational families", "1"),
    ("Masjid Al Falah Wattle Grove", "info@masjidalfalah.org.au", "masjidalfalah.org.au", "Wattle Grove", "Australia", "an active Perth-area mosque uniting diverse Australian and international Muslims", "1"),
    ("Islamic Society of ACT (Canberra Mosque)", "secretary@isact.org.au", "isact.org.au", "Canberra", "Australia", "Canberra's central mosque serving diplomats, students, and local families", "1"),
    ("Islamic Society of New South Wales", "admin@islamicsocietynsw.org.au", "islamicsocietynsw.org.au", "Sydney", "Australia", "a prominent Sydney Islamic society serving diverse multilingual congregations", "1"),
    ("Islamic Society of Algester", "info@isoa.com.au", "isoa.com.au", "Brisbane", "Australia", "one of Brisbane's largest mosques uniting multi-ethnic Muslim families", "1"),
    ("Porirua Islamic Centre (IMAN)", "info@iman.org.nz", "iman.org.nz", "Wellington", "New Zealand", "an active Wellington-region mosque serving diverse Kiwi and newcomer families", "1"),
    ("At-Taqwa Trust Manukau", "dawah@taqwa.nz", "taqwa.nz", "Auckland", "New Zealand", "a vibrant South Auckland Islamic centre serving youth and local families", "1"),
    ("Otago Muslim Association (Masjid Al-Huda)", "shura.otago@gmail.com", "otagomuslim.co.nz", "Dunedin", "New Zealand", "Dunedin's central mosque serving university students and diverse families", "1"),
    ("Masjid Al-Falah Singapore", "info@alfalah.sg", "alfalah.sg", "Singapore", "Singapore", "a well-known Orchard-area mosque serving professionals, families, and international visitors", "1"),
    ("Masjid Darul Aman Singapore", "info@darulaman.mosque.org.sg", "darulaman.sg", "Singapore", "Singapore", "an active Eunos mosque uniting Malay, English, and multilingual congregants", "1"),
    ("Masjid Al-Taqua Singapore", "info@altaqua.mosque.org.sg", "altaquamosque.sg", "Singapore", "Singapore", "a welcoming Bedok mosque serving multi-generational families and youth", "1"),
    ("Muhammadiyah Islamic College Singapore", "mic@muhammadiyah.org.sg", "muhammadiyah.org.sg", "Singapore", "Singapore", "an active Geylang Islamic institution serving students and local families", "1"),

    # --- Slot 2 (14:30 BST): UK Mosques ---
    ("Masjid Maryam UK", "info@masjidmaryam.co.uk", "masjidmaryam.co.uk", "London", "UK", "an active UK mosque serving local families, youth, and diverse worshippers", "2"),
    ("Molesey Islamic Cultural Centre (MICC)", "info@micc.uk", "micc.uk", "East Molesey", "UK", "Surrey's active Islamic cultural centre uniting diverse local families", "2"),
    ("Stockport Islamic Centre", "info@stockportislamiccentre.co.uk", "stockportislamiccentre.co.uk", "Stockport", "UK", "Stockport's central Islamic centre serving multi-generational families", "2"),
    ("Ghausia Rizvia Jamia Masjid Accrington", "info@grjmasjid.co.uk", "grjmasjid.co.uk", "Accrington", "UK", "an active Lancashire mosque serving South Asian and UK-born families", "2"),
    ("Islamic Centre Leicester", "info@islamiccentre.org", "islamiccentre.org", "Leicester", "UK", "Leicester's historic Islamic centre serving thousands of worshippers every Friday", "2"),
    ("Bilal Masjid Greenford", "info@bilalmasjid.co.uk", "bilalmasjid.co.uk", "Greenford", "UK", "a prominent West London mosque uniting diverse families and youth", "2"),
    ("Jame Masjid Leicester", "info@jamemasjid.co.uk", "jamemasjid.co.uk", "Leicester", "UK", "one of Leicester's largest mosques serving multi-generational communities", "2"),
    ("Zakariyya Jaame Masjid Bolton", "info@zakariyyamasjid.co.uk", "zakariyyamasjid.co.uk", "Bolton", "UK", "a major Bolton mosque serving thousands of families and students", "2"),
    ("Hockwell Ring Masjid Luton", "office@hockwellringmasjid.org.uk", "hockwellringmasjid.org.uk", "Luton", "UK", "an active Luton mosque serving diverse local families and youth", "2"),
    ("St Albans Islamic Centre", "stalbansic@hotmail.com", "icsta.org.uk", "St Albans", "UK", "St Albans' central Islamic centre serving families and professionals", "2"),
    ("Masjid At-Taqwa Bradford", "info@masjidat-taqwa.co.uk", "masjidat-taqwa.co.uk", "Bradford", "UK", "an active Bradford mosque uniting multi-generational communities", "2"),
    ("Masjid e Salaam Preston", "admin@masjidesalaam.org.uk", "masjidesalaam.org.uk", "Preston", "UK", "a welcoming Preston mosque serving local families and youth", "2"),

    # --- Slot 4 (20:00 BST): Canada Mosques ---
    ("Muslim Association of Canada (MAC) National", "mac@macnet.ca", "macnet.ca", "Mississauga", "Canada", "Canada's largest grassroots Muslim organization supporting mosques nationwide", "4"),
    ("MAC Calgary (Al-Salam Centre)", "info@maccalgary.ca", "maccalgary.ca", "Calgary", "Canada", "one of Calgary's flagship Islamic centres serving thousands of families", "4"),
    ("MAC Rahma Mosque Edmonton", "office@rahmamosque.com", "rahmamosque.com", "Edmonton", "Canada", "an active Edmonton mosque uniting diverse Arabic, English, and multilingual families", "4"),
    ("Assunnah Muslims Association (Masjid ar-Rahmah)", "info@mymasjid.ca", "mymasjid.ca", "Ottawa", "Canada", "one of Ottawa's largest mosques serving thousands of families every Friday", "4"),
    ("MCC Masjid Scarborough", "info@mccsmasjid.org", "mccsmasjid.org", "Scarborough", "Canada", "a vibrant Scarborough masjid serving diverse Greater Toronto families", "4"),
    ("Islamic Centre of Southwest Ontario", "info@islamiccentre.ca", "islamiccentre.ca", "London", "Canada", "Southwestern Ontario's central mosque serving students and local families", "4"),
    ("Pickering Islamic Centre", "info@masjid.ca", "masjid.ca", "Pickering", "Canada", "Durham Region's flagship Islamic centre serving thousands of families", "4"),
    ("Shalimar Islamic Centre", "info@shalimarislamiccentre.ca", "shalimarislamiccentre.ca", "Mississauga", "Canada", "an active Mississauga Islamic centre serving youth and local families", "4"),
    ("Baitul Jannah Islamic Center", "info@baituljannah.ca", "baituljannah.ca", "Scarborough", "Canada", "a welcoming Scarborough masjid serving Bengali, English, and multilingual families", "4"),
    ("Brampton Islamic Centre", "info@bsia.ca", "bsia.ca", "Brampton", "Canada", "one of Brampton's largest mosques serving multi-generational families", "4"),
    ("Abdullah Ibn Abbas Islamic Centre", "info@aiacentre.ca", "aiacentre.ca", "Toronto", "Canada", "an active East York Islamic centre serving local families and youth", "4"),
    ("Regina City Jamia Masjid", "info@citymasjid.ca", "citymasjid.ca", "Regina", "Canada", "Regina's central mosque uniting newcomers, students, and local families", "4"),
    ("Winnipeg Islamic Centre (Masjid Bilal)", "wislamicentre@gmail.com", "bilalcentre.ca", "Winnipeg", "Canada", "an active Winnipeg mosque serving diverse Manitoba families", "4"),
]

slots = {
    "1": {
        "region_slot": "Slot 1: Australia, New Zealand & Singapore Mosques",
        "timezone": "AEST / NZST / SGT",
        "local_window": "06:30 PM – 09:30 PM Local",
        "optimal_bst_window": "12:30 PM BST (UTC+6)",
    },
    "2": {
        "region_slot": "Slot 2: UK Mosques (Morning)",
        "timezone": "GMT / BST",
        "local_window": "08:30 AM – 10:30 AM Local",
        "optimal_bst_window": "02:30 PM BST (UTC+6)",
    },
    "3": {
        "region_slot": "Slot 3: UK, Europe, Australia & Malaysia Mosques",
        "timezone": "GMT / CET / MYT",
        "local_window": "11:00 AM – 04:00 PM Local",
        "optimal_bst_window": "04:00 PM BST (UTC+6)",
    },
    "4": {
        "region_slot": "Slot 4: Canada Mosques",
        "timezone": "EST / AST / PST",
        "local_window": "09:00 AM – 12:00 PM Local",
        "optimal_bst_window": "08:00 PM BST (UTC+6)",
    },
}

prospects = []
skipped = []
seen_batch_emails = set()
seen_batch_domains = set()

# First preserve any unsent prospects from yesterday's batch that are still pending
if (DATA_DIR / "ugc_prospects_agent2.json").exists():
    try:
        prev = json.loads((DATA_DIR / "ugc_prospects_agent2.json").read_text(encoding="utf-8"))
        for item in prev:
            if not item.get("schedule"):
                continue
            em_low = (item.get("best_contact_email") or "").strip().lower()
            dom_norm = norm_dom(item.get("website_domain") or "")
            em_dom = norm_dom(em_low.split("@", 1)[1]) if "@" in em_low else ""
            if not em_low or em_low in sent_emails or em_low in seen_batch_emails:
                continue
            if (dom_norm and dom_norm not in PUBLIC_DOMAINS and dom_norm in sent_domains) or (
                em_dom and em_dom not in PUBLIC_DOMAINS and em_dom in sent_domains
            ):
                continue
            seen_batch_emails.add(em_low)
            if dom_norm and dom_norm not in PUBLIC_DOMAINS:
                seen_batch_domains.add(dom_norm)
            if em_dom and em_dom not in PUBLIC_DOMAINS:
                seen_batch_domains.add(em_dom)
            prospects.append(item)
    except Exception:
        pass

preserved_count = len(prospects)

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
        lang_list = "English, Bahasa Melayu, Mandarin, Tamil, and Arabic"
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
        "product_price": "Free Friday Trial",
        "city": city,
        "country": country,
        "schedule": {
            "region_slot": slot_info["region_slot"],
            "timezone": slot_info["timezone"],
            "local_window": slot_info["local_window"],
            "optimal_bst_window": slot_info["optimal_bst_window"],
        },
        "cold_email_subject": subject,
        "cold_email_body": body,
    })

json_path = DATA_DIR / "ugc_prospects_agent2.json"
csv_path = DATA_DIR / "ugc_prospects_agent2.csv"

json_path.write_text(json.dumps(prospects, indent=2, ensure_ascii=False), encoding="utf-8")

fieldnames = [
    "brand_name", "best_contact_email", "mx_server", "website_domain",
    "product_name", "product_price", "city", "country",
    "region_slot", "timezone", "local_window", "optimal_bst_window",
    "cold_email_subject", "cold_email_body",
]
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=fieldnames)
    w.writeheader()
    for p in prospects:
        sched = p.get("schedule", {})
        row = {k: p.get(k, "") for k in fieldnames}
        row["region_slot"] = sched.get("region_slot", p.get("region_slot", ""))
        row["timezone"] = sched.get("timezone", p.get("timezone", ""))
        row["local_window"] = sched.get("local_window", p.get("local_window", ""))
        row["optimal_bst_window"] = sched.get("optimal_bst_window", p.get("optimal_bst_window", ""))
        w.writerow(row)

print(f"✅ Agent 2 Day 11 Total Scheduled Mosques: {len(prospects)} (Preserved pending: {preserved_count}, Fresh verified: {len(prospects) - preserved_count})")
if skipped:
    print(f"⚠️ Skipped {len(skipped)} candidates:")
    for n, e, r in skipped:
        print(f"   - {n} ({e}): {r}")
slot_counts = {}
for p in prospects:
    rs = p.get("schedule", {}).get("region_slot", "Unknown")
    slot_counts[rs] = slot_counts.get(rs, 0) + 1
for k in sorted(slot_counts):
    print(f"   {k}: {slot_counts[k]} mosques")
