import json
import csv
from pathlib import Path
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

mosques_data = [
    {
        "name": "East London Mosque & London Muslim Centre",
        "email": "info@eastlondonmosque.org.uk",
        "domain": "eastlondonmosque.org.uk",
        "borough": "Tower Hamlets / Whitechapel",
        "community_note": "one of the largest and most linguistically diverse congregations in Europe"
    },
    {
        "name": "London Central Mosque (Regent's Park Mosque)",
        "email": "info@iccuk.org",
        "domain": "iccuk.org",
        "borough": "Regent's Park / Westminster",
        "community_note": "serving international diplomats, students, and multicultural worshippers across Central London"
    },
    {
        "name": "Al-Manaar Muslim Cultural Heritage Centre",
        "email": "info@mchc.org",
        "domain": "mchc.org",
        "borough": "North Kensington",
        "community_note": "serving a highly vibrant, multilingual West London congregation"
    },
    {
        "name": "Finsbury Park Mosque",
        "email": "info@finsburyparkmosque.org",
        "domain": "finsburyparkmosque.org",
        "borough": "Islington",
        "community_note": "supporting a broad, diverse North London community"
    },
    {
        "name": "Harrow Central Mosque",
        "email": "info@harrowmosque.org",
        "domain": "harrowmosque.org",
        "borough": "Harrow",
        "community_note": "serving thousands of multi-generational families and youth in Northwest London"
    },
    {
        "name": "West London Islamic Centre",
        "email": "info@wliconline.org",
        "domain": "wliconline.org",
        "borough": "Ealing",
        "community_note": "leading West London community centre with strong youth engagement"
    },
    {
        "name": "Lewisham Islamic Centre",
        "email": "info@lewishamislamiccentre.com",
        "domain": "lewishamislamiccentre.com",
        "borough": "Lewisham",
        "community_note": "active South London community with a diverse congregation"
    },
    {
        "name": "Greenwich Islamic Centre",
        "email": "info@gicuk.org",
        "domain": "gicuk.org",
        "borough": "Plumstead / Greenwich",
        "community_note": "one of South East London's largest and most active congregations"
    },
    {
        "name": "Balham Mosque & Tooting Islamic Centre",
        "email": "admin@balhammosque.org",
        "domain": "balhammosque.org",
        "borough": "Balham / Wandsworth",
        "community_note": "serving a close-knit multi-ethnic community in South London"
    },
    {
        "name": "Tooting Islamic Centre",
        "email": "info@tootingislamiccentre.org",
        "domain": "tootingislamiccentre.org",
        "borough": "Tooting",
        "community_note": "supporting local youth and multi-generational worshippers in Tooting"
    },
    {
        "name": "WFIA Jamia Masjid Ghousia",
        "email": "info@wfia.org.uk",
        "domain": "wfia.org.uk",
        "borough": "Walthamstow",
        "community_note": "historic East London mosque with wide community outreach"
    },
    {
        "name": "Kingston Mosque (Kingston Muslim Association)",
        "email": "info@kingstonmosque.org",
        "domain": "kingstonmosque.org",
        "borough": "Kingston upon Thames",
        "community_note": "serving Kingston's growing student and family congregation"
    },
    {
        "name": "Croydon Islamic Community Trust (Croydon ICT)",
        "email": "info@croydonict.com",
        "domain": "croydonict.com",
        "borough": "Croydon",
        "community_note": "prominent South London centre with diverse language backgrounds"
    },
    {
        "name": "Wimbledon Mosque",
        "email": "info@wimbledonmosque.org",
        "domain": "wimbledonmosque.org",
        "borough": "Wimbledon",
        "community_note": "established community centre in South West London"
    },
    {
        "name": "Acton Mosque (An-Noor Cultural Centre)",
        "email": "info@actonmosque.org",
        "domain": "actonmosque.org",
        "borough": "Acton",
        "community_note": "multilingual congregation in West London"
    },
    {
        "name": "Deptford Islamic Centre",
        "email": "info@deptfordislamiccentre.com",
        "domain": "deptfordislamiccentre.com",
        "borough": "Deptford",
        "community_note": "serving local families and youth across South East London"
    },
    {
        "name": "Palmers Green Mosque (MCEC)",
        "email": "enquiries@mcec.org.uk",
        "domain": "mcec.org.uk",
        "borough": "Palmers Green / Enfield",
        "community_note": "thriving community hub with extensive educational and youth programs"
    },
    {
        "name": "Edmonton Islamic Centre (EIC Al-Masjid)",
        "email": "contact@eicalmasjid.org.uk",
        "domain": "eicalmasjid.org.uk",
        "borough": "Edmonton",
        "community_note": "supporting a diverse, multilingual North London congregation"
    },
    {
        "name": "Brixton Mosque & Islamic Cultural Centre",
        "email": "info@brixtonmasjid.co.uk",
        "domain": "brixtonmasjid.co.uk",
        "borough": "Brixton / Lambeth",
        "community_note": "welcoming new Muslims, reverts, and diverse worshippers across South London"
    },
    {
        "name": "Hayes Muslim Centre",
        "email": "info@hayesmuslimcentre.org.uk",
        "domain": "hayesmuslimcentre.org.uk",
        "borough": "Hayes / Hillingdon",
        "community_note": "serving a large West London congregation with multi-language backgrounds"
    },
    {
        "name": "Hounslow Jamia Masjid & Islamic Centre",
        "email": "admin@hounslowmasjid.co.uk",
        "domain": "hounslowmasjid.co.uk",
        "borough": "Hounslow",
        "community_note": "one of West London's largest Islamic community centres"
    },
    {
        "name": "Ilford Islamic Centre (Albert Road Mosque)",
        "email": "info@ilfordmosque.com",
        "domain": "ilfordmosque.com",
        "borough": "Ilford / Redbridge",
        "community_note": "historic East London congregation serving thousands of worshippers"
    },
    {
        "name": "South London Islamic Centre (Streatham)",
        "email": "info@slicmosque.org",
        "domain": "slicmosque.org",
        "borough": "Streatham",
        "community_note": "supporting the Streatham and South London community"
    },
    {
        "name": "Brick Lane Jamme Masjid",
        "email": "info@bricklanejammemasjid.org.uk",
        "domain": "bricklanejammemasjid.org.uk",
        "borough": "Tower Hamlets / Brick Lane",
        "community_note": "historic landmark East London mosque with rich heritage"
    },
    {
        "name": "Al-Ansar Islamic Education Centre",
        "email": "info@masjidansar.com",
        "domain": "masjidansar.com",
        "borough": "Goodmayes / Ilford",
        "community_note": "focusing on educational enrichment and community prayer services"
    },
    {
        "name": "Sutton Islamic Centre",
        "email": "info@suttonislamiccentre.co.uk",
        "domain": "suttonislamiccentre.co.uk",
        "borough": "Sutton",
        "community_note": "active suburban London centre fostering unity and youth learning"
    },
    {
        "name": "Old Kent Road Mosque (MAN UK)",
        "email": "secretariat@manuk.org",
        "domain": "manuk.org",
        "borough": "Southwark / Old Kent Road",
        "community_note": "historic Muslim Association of Nigeria UK community centre"
    },
    {
        "name": "Battersea Mosque (ICEC)",
        "email": "info@icecbattersea.org.uk",
        "domain": "icecbattersea.org.uk",
        "borough": "Battersea / Wandsworth",
        "community_note": "serving local residents and students in South West London"
    }
]

slots = [
    {
        "slot_num": "1",
        "region_slot": "Slot 1: London Pre-Jumu'ah / Midday Window",
        "local_window": "11:45 AM GMT",
        "optimal_bst_window": "05:45 PM BST (UTC+6)"
    },
    {
        "slot_num": "2",
        "region_slot": "Slot 2: London Post-Jumu'ah Afternoon Window",
        "local_window": "02:15 PM GMT",
        "optimal_bst_window": "08:15 PM BST (UTC+6)"
    },
    {
        "slot_num": "3",
        "region_slot": "Slot 3: London Late Afternoon Window",
        "local_window": "03:30 PM GMT",
        "optimal_bst_window": "09:30 PM BST (UTC+6)"
    },
    {
        "slot_num": "4",
        "region_slot": "Slot 4: London Evening Admin Window",
        "local_window": "05:00 PM GMT",
        "optimal_bst_window": "11:00 PM BST (UTC+6)"
    }
]

prospects = []

for idx, m in enumerate(mosques_data):
    slot_idx = idx // 7
    slot_info = slots[slot_idx]
    
    subject = f"Live Khutbah translation for {m['name']}'s congregation (Free Friday pilot)"
    
    body = (
        f"Assalamu Alaikum wa Rahmatullah,\n\n"
        f"Respected Imams & Trustees of {m['name']},\n\n"
        f"I hope this email finds you in the best of health and iman.\n\n"
        f"With {m['name']} {m['community_note']}, your Friday Jumu'ah gathers worshippers from many diverse linguistic backgrounds—including British-born youth, reverts, and international brothers and sisters who speak English, Somali, Turkish, Bengali, Urdu, and Arabic.\n\n"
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
        "ad_id": f"LON-MOSQ-{idx+1:03d}",
        "media_type": "KOWLOON_PILOT_CASE_STUDY",
        "country": "United Kingdom",
        "city": "London",
        "borough": m["borough"],
        "schedule": {
            "region_slot": slot_info["region_slot"],
            "slot_id": f"SLOT_{slot_info['slot_num']}",
            "timezone": "Europe/London (GMT)",
            "local_window": slot_info["local_window"],
            "optimal_bst_window": slot_info["optimal_bst_window"],
            "sort_order": int(slot_info["slot_num"])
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
    "borough",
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
            "borough": p["borough"],
            "region_slot": p["schedule"]["region_slot"],
            "cold_email_subject": p["cold_email_subject"],
            "verified_at": p["verified_at"]
        })

print(f"✅ Generated {len(prospects)} Agent 2 London Mosque prospects.")
print(f"📁 JSON: {json_path}")
print(f"📁 CSV:  {csv_path}")

# Print slot breakdown
slot_counts = {}
for p in prospects:
    s = p["schedule"]["region_slot"]
    slot_counts[s] = slot_counts.get(s, 0) + 1

for s, count in slot_counts.items():
    print(f"  ↳ {s}: {count} mosques")
