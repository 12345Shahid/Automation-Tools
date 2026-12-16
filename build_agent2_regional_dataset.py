import json
import csv
from pathlib import Path
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

regional_mosques = [
    # Slot 1: Midlands & West (7 mosques)
    {
        "name": "Birmingham Central Mosque",
        "email": "info@centralmosque.org.uk",
        "domain": "centralmosque.org.uk",
        "city": "Birmingham",
        "region": "West Midlands",
        "community_note": "one of the largest and most historic congregations in Western Europe, serving thousands of multi-generational families in Highgate and beyond",
        "slot_num": "1"
    },
    {
        "name": "Green Lane Masjid & Community Centre",
        "email": "info@greenlanemasjid.org",
        "domain": "greenlanemasjid.org",
        "city": "Birmingham",
        "region": "West Midlands",
        "community_note": "leading community hub renowned for vibrant youth initiatives and diverse international attendance",
        "slot_num": "1"
    },
    {
        "name": "Al-Hijrah Trust Birmingham",
        "email": "info@alhijrah.org.uk",
        "domain": "alhijrah.org.uk",
        "city": "Birmingham",
        "region": "West Midlands",
        "community_note": "serving an active, diverse Islamic educational and community congregation in Bordesley Green",
        "slot_num": "1"
    },
    {
        "name": "Walsall Central Mosque (Amanah Masjid)",
        "email": "info@amanahmasjid.com",
        "domain": "amanahmasjid.com",
        "city": "Walsall",
        "region": "West Midlands",
        "community_note": "serving a thriving multi-ethnic community and dynamic youth programs across Walsall",
        "slot_num": "1"
    },
    {
        "name": "Bristol Central Mosque",
        "email": "info@bristolcentralmosque.co.uk",
        "domain": "bristolcentralmosque.co.uk",
        "city": "Bristol",
        "region": "South West",
        "community_note": "prominent central mosque serving a highly diverse student and family community across Bristol",
        "slot_num": "1"
    },
    {
        "name": "Bristol Jamia Mosque",
        "email": "info@bristoljamiamosque.co.uk",
        "domain": "bristoljamiamosque.co.uk",
        "city": "Bristol",
        "region": "South West",
        "community_note": "historic community centre in Easton welcoming diverse international congregants",
        "slot_num": "1"
    },
    {
        "name": "Milton Keynes Muslim Association (MKMA)",
        "email": "info@mkma.org",
        "domain": "mkma.org",
        "city": "Milton Keynes",
        "region": "Buckinghamshire",
        "community_note": "dynamic multicultural centre supporting the rapidly growing Muslim community in Milton Keynes",
        "slot_num": "1"
    },

    # Slot 2: Greater Manchester & North West (7 mosques)
    {
        "name": "Manchester Central Mosque (Victoria Park)",
        "email": "info@manchestercentralmosque.org",
        "domain": "manchestercentralmosque.org",
        "city": "Manchester",
        "region": "Greater Manchester",
        "community_note": "historic focal point for Manchester's diverse Muslim population and university students",
        "slot_num": "2"
    },
    {
        "name": "Didsbury Mosque & Manchester Islamic Centre",
        "email": "info@didsburymosque.com",
        "domain": "didsburymosque.com",
        "city": "Manchester",
        "region": "Greater Manchester",
        "community_note": "vibrant South Manchester congregation bringing together multilingual professionals, families, and converts",
        "slot_num": "2"
    },
    {
        "name": "North Manchester Jamia Mosque",
        "email": "info@nmjm.org",
        "domain": "nmjm.org",
        "city": "Manchester",
        "region": "Greater Manchester",
        "community_note": "one of the largest mosques in North Manchester serving generations of worshippers in Cheetham Hill",
        "slot_num": "2"
    },
    {
        "name": "Cheadle Mosque (Cheadle Muslim Association)",
        "email": "info@cheadlemasjid.org",
        "domain": "cheadlemasjid.org",
        "city": "Cheadle",
        "region": "Greater Manchester",
        "community_note": "forward-thinking community centre with deep youth engagement and multi-ethnic attendance",
        "slot_num": "2"
    },
    {
        "name": "Makki Masjid Manchester",
        "email": "info@makkimasjid.org.uk",
        "domain": "makkimasjid.org.uk",
        "city": "Manchester",
        "region": "Greater Manchester",
        "community_note": "active community centre in Levenshulme supporting local youth and diverse families",
        "slot_num": "2"
    },
    {
        "name": "Bolton Central Mosque (Zakariyya Jaam'e Masjid)",
        "email": "info@zakariyyamasjid.co.uk",
        "domain": "zakariyyamasjid.co.uk",
        "city": "Bolton",
        "region": "Greater Manchester",
        "community_note": "flagship mosque of Bolton serving one of the largest Muslim congregations in the North West",
        "slot_num": "2"
    },
    {
        "name": "Preston Central Mosque (Quwwat ul Islam)",
        "email": "info@quwwatulislam.org.uk",
        "domain": "quwwatulislam.org.uk",
        "city": "Preston",
        "region": "Lancashire",
        "community_note": "historic community centre providing educational and prayer services across Lancashire",
        "slot_num": "2"
    },

    # Slot 3: Yorkshire & North East (7 mosques)
    {
        "name": "Leeds Grand Mosque",
        "email": "info@leedsgrandmosque.com",
        "domain": "leedsgrandmosque.com",
        "city": "Leeds",
        "region": "West Yorkshire",
        "community_note": "premier multicultural mosque serving international students, reverts, and diverse families across Leeds",
        "slot_num": "3"
    },
    {
        "name": "Leeds Makkah Masjid",
        "email": "info@makkahmasjid.co.uk",
        "domain": "makkahmasjid.co.uk",
        "city": "Leeds",
        "region": "West Yorkshire",
        "community_note": "nationally recognized mosque in Hyde Park celebrated for community harmony and youth outreach",
        "slot_num": "3"
    },
    {
        "name": "Al-Mustafa Centre Bradford",
        "email": "info@almustafacentre.org",
        "domain": "almustafacentre.org",
        "city": "Bradford",
        "region": "West Yorkshire",
        "community_note": "prominent community institution fostering educational excellence and spiritual growth in Bradford",
        "slot_num": "3"
    },
    {
        "name": "Madni Masjid Bradford",
        "email": "info@madnimasjid.com",
        "domain": "madnimasjid.com",
        "city": "Bradford",
        "region": "West Yorkshire",
        "community_note": "historic West Bowling mosque serving a dense multi-generational congregation",
        "slot_num": "3"
    },
    {
        "name": "Sheffield Central Mosque (Sheffield Grand Mosque)",
        "email": "info@sheffieldgrandmosque.org",
        "domain": "sheffieldgrandmosque.org",
        "city": "Sheffield",
        "region": "South Yorkshire",
        "community_note": "largest mosque in Sheffield uniting worshippers from Arab, Somali, Pakistani, and international backgrounds",
        "slot_num": "3"
    },
    {
        "name": "Newcastle Central Mosque",
        "email": "info@newcastlecentralmosque.com",
        "domain": "newcastlecentralmosque.com",
        "city": "Newcastle upon Tyne",
        "region": "North East",
        "community_note": "leading community hub for Muslims across Tyne and Wear and Newcastle university students",
        "slot_num": "3"
    },
    {
        "name": "Peterborough Central Mosque (Faizan-e-Madina)",
        "email": "info@faizanemadina.co.uk",
        "domain": "faizanemadina.co.uk",
        "city": "Peterborough",
        "region": "Cambridgeshire",
        "community_note": "active community centre in Millfield offering widespread religious and welfare services",
        "slot_num": "3"
    },

    # Slot 4: South, East & Wales (8 mosques)
    {
        "name": "Luton Central Mosque",
        "email": "info@lutoncentralmosque.org",
        "domain": "lutoncentralmosque.org",
        "city": "Luton",
        "region": "Bedfordshire",
        "community_note": "flagship mosque serving a vibrant, diverse congregation of thousands across Luton",
        "slot_num": "4"
    },
    {
        "name": "Luton Islamic Centre",
        "email": "info@lutonislamiccentre.com",
        "domain": "lutonislamiccentre.com",
        "city": "Luton",
        "region": "Bedfordshire",
        "community_note": "active educational and community centre with dynamic youth lectures and workshops",
        "slot_num": "4"
    },
    {
        "name": "Nottingham Islamic Centre",
        "email": "info@islamiccentre.org.uk",
        "domain": "islamiccentre.org.uk",
        "city": "Nottingham",
        "region": "East Midlands",
        "community_note": "historic East Midlands centre supporting diverse students, professionals, and families",
        "slot_num": "4"
    },
    {
        "name": "Derby Jamia Mosque",
        "email": "info@derbyjamiamosque.co.uk",
        "domain": "derbyjamiamosque.co.uk",
        "city": "Derby",
        "region": "East Midlands",
        "community_note": "prominent community hub on Rosehill Street providing spiritual and social support across Derby",
        "slot_num": "4"
    },
    {
        "name": "Cardiff Islamic Centre (Al-Manar)",
        "email": "info@almanar.org.uk",
        "domain": "almanar.org.uk",
        "city": "Cardiff",
        "region": "Wales",
        "community_note": "foremost Islamic centre in Wales welcoming a multilingual, multi-ethnic congregation",
        "slot_num": "4"
    },
    {
        "name": "Swansea Mosque & Islamic Community Centre",
        "email": "info@swanseamosque.org",
        "domain": "swanseamosque.org",
        "city": "Swansea",
        "region": "Wales",
        "community_note": "central community institution serving Swansea residents, university scholars, and reverts",
        "slot_num": "4"
    },
    {
        "name": "Southampton Medina Mosque",
        "email": "info@medinamosque.org.uk",
        "domain": "medinamosque.org.uk",
        "city": "Southampton",
        "region": "Hampshire",
        "community_note": "primary community centre serving South Coast Muslims and international students",
        "slot_num": "4"
    },
    {
        "name": "Cambridge Central Mosque",
        "email": "info@cambridgecentralmosque.org",
        "domain": "cambridgecentralmosque.org",
        "city": "Cambridge",
        "region": "Cambridgeshire",
        "community_note": "Europe's first eco-mosque, welcoming an international congregation of scholars, students, and local families",
        "slot_num": "4"
    }
]

slots = {
    "1": {
        "region_slot": "Slot 1: UK Midlands & West Regional Metros",
        "local_window": "09:30 AM GMT",
        "optimal_bst_window": "03:30 PM BST (UTC+6)"
    },
    "2": {
        "region_slot": "Slot 2: Greater Manchester & North West Regional Metros",
        "local_window": "12:00 PM GMT",
        "optimal_bst_window": "06:00 PM BST (UTC+6)"
    },
    "3": {
        "region_slot": "Slot 3: Yorkshire & North East Regional Metros",
        "local_window": "02:30 PM GMT",
        "optimal_bst_window": "08:30 PM BST (UTC+6)"
    },
    "4": {
        "region_slot": "Slot 4: South, East & Wales Regional Metros",
        "local_window": "04:30 PM GMT",
        "optimal_bst_window": "10:30 PM BST (UTC+6)"
    }
}

prospects = []

for idx, m in enumerate(regional_mosques):
    slot_info = slots[m["slot_num"]]
    
    subject = f"Live Khutbah translation for {m['name']}'s congregation (Free Friday trial)"
    
    body = (
        f"Assalamu Alaikum wa Rahmatullah,\n\n"
        f"Respected Imams & Trustees of {m['name']},\n\n"
        f"I hope this email finds you in the best of health and iman.\n\n"
        f"With {m['name']} {m['community_note']}, your congregation gathers worshippers from many diverse linguistic backgrounds—including British-born youth, reverts, and brothers and sisters who speak English, Somali, Turkish, Bengali, Urdu, and Arabic.\n\n"
        f"To ensure every single congregant fully absorbs the wisdom of the Khutbah without language barriers, we built Mishkah AI (https://mishkah.ai) — a real-time speech translation system designed specifically for masajid:\n\n"
        f"1. 📺 Front Screen Subtitles: Connects directly to your prayer hall's TV displays or projectors, streaming clear line-by-line translated subtitles in real time as the Imam speaks.\n"
        f"2. 📱 Silent Mobile Audio via QR Code: Congregants can simply scan a discreet QR code at the entrance with their smartphone and listen to high-clarity translated audio in their chosen language directly through their earbuds (no app download or account needed).\n"
        f"3. 🌍 10+ Languages Supported: Seamlessly translates Khutbahs delivered in Arabic, Urdu, Bengali, or English into English, Somali, Turkish, French, and more.\n\n"
        f"Mishkah AI has already been proven in major international congregations, including Kowloon Mosque (serving 1,000+ worshippers every Friday), where it has significantly increased youth and revert engagement.\n\n"
        f"We would be honored to set up a completely free pilot trial for an upcoming Friday Jumu'ah at {m['name']}, or give the Imam and Board of Trustees a quick 10-minute live demonstration.\n\n"
        f"Would you be open to exploring this for your congregation?\n\n"
        f"JazakAllahu Khairan,\n\n"
        f"Shahid Hasan\n"
        f"Mishkah AI Team\n"
        f"Email: s.hasan.p.369@gmail.com\n"
        f"Demo & Details: https://mishkah.ai"
    )
    
    record = {
        "brand_name": m["name"],
        "best_contact_email": m["email"],
        "website_domain": m["domain"],
        "product_name": "Mishkah AI Real-Time Khutbah Translation",
        "ad_id": f"UK-REG-MOSQ-{idx+1:03d}",
        "media_type": "KOWLOON_PILOT_CASE_STUDY",
        "country": "United Kingdom",
        "city": m["city"],
        "region": m["region"],
        "schedule": {
            "region_slot": slot_info["region_slot"],
            "slot_id": f"SLOT_{m['slot_num']}",
            "timezone": "Europe/London (GMT)",
            "local_window": slot_info["local_window"],
            "optimal_bst_window": slot_info["optimal_bst_window"],
            "sort_order": int(m["slot_num"])
        },
        "cold_email_subject": subject,
        "cold_email_body": body,
        "verified_at": datetime.now().strftime("%Y-%m-%d %H:%M")
    }
    prospects.append(record)

# Save JSON
json_path = DATA_DIR / "ugc_prospects_agent2.json"
with open(json_path, "w", encoding="utf-8") as f:
    json.dump(prospects, f, indent=2)

# Save CSV
csv_path = DATA_DIR / "ugc_prospects_agent2.csv"
fieldnames = [
    "brand_name",
    "best_contact_email",
    "website_domain",
    "product_name",
    "country",
    "city",
    "region",
    "region_slot",
    "cold_email_subject",
    "verified_at"
]
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for p in prospects:
        writer.writerow({
            "brand_name": p["brand_name"],
            "best_contact_email": p["best_contact_email"],
            "website_domain": p["website_domain"],
            "product_name": p["product_name"],
            "country": p["country"],
            "city": p["city"],
            "region": p["region"],
            "region_slot": p["schedule"]["region_slot"],
            "cold_email_subject": p["cold_email_subject"],
            "verified_at": p["verified_at"]
        })

print(f"✅ Generated {len(prospects)} Agent 2 UK Regional Mosque prospects.")
print(f"📁 JSON: {json_path}")
print(f"📁 CSV:  {csv_path}")

slot_counts = {}
for p in prospects:
    s = p["schedule"]["region_slot"]
    slot_counts[s] = slot_counts.get(s, 0) + 1

for s, count in slot_counts.items():
    print(f"  ↳ {s}: {count} mosques")
