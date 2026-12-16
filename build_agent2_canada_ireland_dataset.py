import csv
import json
from datetime import datetime
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

mosques = [
    # Slot 1: Ireland & Scotland (7 mosques) -> 15:30 BST (09:30 AM GMT)
    ("Islamic Cultural Centre of Ireland (Clonskeagh)", "info@islamireland.ie", "islamireland.ie", "Dublin", "Ireland", "one of Ireland's premier Islamic centres serving a highly international, multilingual congregation", "1"),
    ("Dublin Mosque (Islamic Foundation of Ireland)", "info@islamicfoundation.ie", "islamicfoundation.ie", "Dublin", "Ireland", "historic community mosque serving Irish Muslims, students, and international families across Dublin", "1"),
    ("Cork Muslim Society", "info@corkmosque.org", "corkmosque.org", "Cork", "Ireland", "vibrant community hub uniting worshippers and university students from dozens of language backgrounds", "1"),
    ("Belfast Islamic Centre", "info@belfastislamiccentre.org.uk", "belfastislamiccentre.org.uk", "Belfast", "Northern Ireland", "leading community institution serving Belfast's diverse multi-ethnic congregation", "1"),
    ("Glasgow Central Mosque", "office@centralmosque.co.uk", "centralmosque.co.uk", "Glasgow", "Scotland", "Scotland's largest purpose-built mosque serving thousands of multi-generational worshippers and students", "1"),
    ("Edinburgh Central Mosque", "office@edmosque.org", "edmosque.org", "Edinburgh", "Scotland", "iconic centre welcoming international university scholars, reverts, and local Scottish families", "1"),
    ("Aberdeen Mosque & Islamic Centre", "info@aberdeenmosque.org", "aberdeenmosque.org", "Aberdeen", "Scotland", "active North East Scotland mosque serving a diverse international professional and student congregation", "1"),

    # Slot 2: Greater Toronto Area & Mississauga (9 mosques) -> 20:00 BST (09:00 AM EST)
    ("Islamic Foundation of Toronto (IFT)", "info@islamicfoundation.ca", "islamicfoundation.ca", "Toronto", "Canada", "one of Canada's largest Islamic centres serving thousands of families and youth across the GTA", "2"),
    ("ISNA Canada (Islamic Centre of Canada)", "info@isnacanada.com", "isnacanada.com", "Mississauga", "Canada", "major national Islamic centre welcoming highly diverse, multilingual congregations every Friday", "2"),
    ("Toronto & Region Islamic Congregation (TARIC)", "info@taric.org", "taric.org", "Toronto", "Canada", "prominent Toronto mosque serving an active, multi-generational community", "2"),
    ("Masjid Toronto (Adelaide)", "info@masjidtoronto.com", "masjidtoronto.com", "Toronto", "Canada", "downtown Toronto hub serving thousands of professionals, university students, and diverse residents", "2"),
    ("Muslim Association of Canada (MAC)", "info@macnet.ca", "macnet.ca", "Mississauga", "Canada", "leading Canadian community organization fostering strong youth and family engagement across multiple centres", "2"),
    ("Islamic Community Centre of Ontario (ICCO)", "info@icco.ca", "icco.ca", "Mississauga", "Canada", "vibrant Mississauga centre uniting worshippers from South Asian, Arab, Somali, and Canadian backgrounds", "2"),
    ("Abu Bakr Siddique Mosque", "info@abubakr.ca", "abubakr.ca", "Scarborough", "Canada", "long-standing Scarborough congregation serving multi-ethnic families and youth", "2"),
    ("Islamic Society of Markham (ISM)", "info@ismonline.org", "ismonline.org", "Markham", "Canada", "growing Markham community hub supporting multi-generational families and reverts", "2"),
    ("Al-Falah Islamic Centre", "info@alfalah.ca", "alfalah.ca", "Oakville", "Canada", "active Oakville masjid welcoming diverse local families and youth", "2"),

    # Slot 3: Ottawa, Montreal & Southwestern Ontario (11 mosques) -> 21:30 BST (10:30 AM EST)
    ("London Muslim Mosque", "info@londonmosque.ca", "londonmosque.ca", "London", "Canada", "one of Canada's oldest and most vibrant mosques serving a large, diverse community", "3"),
    ("Ottawa Muslim Association (Ottawa Mosque)", "info@ottawamosque.ca", "ottawamosque.ca", "Ottawa", "Canada", "historic capital-city mosque welcoming multilingual worshippers in English, Arabic, French, and Urdu", "3"),
    ("South Nepean Muslim Community (SNMC)", "info@snmc.ca", "snmc.ca", "Ottawa", "Canada", "thriving Ottawa mosque known for dynamic youth programs and diverse family attendance", "3"),
    ("Kanata Muslim Association", "info@kanatamuslims.ca", "kanatamuslims.ca", "Ottawa", "Canada", "active West Ottawa congregation serving tech professionals, families, and youth", "3"),
    ("Assalam Mosque Ottawa", "info@assalammosque.com", "assalammosque.com", "Ottawa", "Canada", "welcoming Ottawa masjid serving a bilingual and multi-ethnic congregation", "3"),
    ("Waterloo Masjid (Muslim Society of Waterloo)", "info@waterloomasjid.com", "waterloomasjid.com", "Waterloo", "Canada", "prominent Waterloo region centre serving local families and international university students", "3"),
    ("Hamilton Mountain Mosque", "info@hamiltonmosque.com", "hamiltonmosque.com", "Hamilton", "Canada", "leading Hamilton masjid serving diverse multi-generational worshippers", "3"),
    ("Windsor Mosque", "info@windsormosque.ca", "windsormosque.ca", "Windsor", "Canada", "established Southwestern Ontario centre serving a vibrant, multicultural community", "3"),
    ("Islamic Centre of Quebec (ICQ)", "info@icqmontreal.com", "icqmontreal.com", "Montreal", "Canada", "Montreal's pioneering Islamic centre serving worshippers across French, English, and Arabic backgrounds", "3"),
    ("Al-Rawdah Mosque Montreal", "info@alrawdah.ca", "alrawdah.ca", "Montreal", "Canada", "active Montreal mosque welcoming diverse French, English, and Arabic-speaking congregants", "3"),
    ("Masjid Bilal Montreal", "info@masjidbilal.ca", "masjidbilal.ca", "Montreal", "Canada", "vibrant Montreal community centre serving diverse local families and youth", "3"),

    # Slot 4: Western & Atlantic Canada (8 mosques) -> 23:00 BST (09:00-11:00 AM Local)
    ("Akram Jomaa Islamic Centre", "info@akramjomaa.com", "akramjomaa.com", "Calgary", "Canada", "flagship Calgary Islamic centre serving thousands of diverse worshippers across Southern Alberta", "4"),
    ("Al-Rashid Mosque", "info@alrashidmosque.ca", "alrashidmosque.ca", "Edmonton", "Canada", "historic first mosque in Canada serving a thriving, multicultural Edmonton congregation", "4"),
    ("Edmonton Islamic Academy / Masjid", "info@eia.ca", "eia.ca", "Edmonton", "Canada", "major educational and prayer hub supporting families and youth across Edmonton", "4"),
    ("BC Muslim Association (BCMA)", "info@thebcma.com", "thebcma.com", "Vancouver / Richmond", "Canada", "British Columbia's largest Islamic organization serving multi-ethnic congregations across the Lower Mainland", "4"),
    ("Masjid Al-Hidayah", "info@alhidayah.ca", "alhidayah.ca", "Port Coquitlam", "Canada", "active Tri-Cities BC mosque supporting diverse local families and youth", "4"),
    ("Masjid Al-Salaam", "info@masjidalsalaam.ca", "masjidalsalaam.ca", "Burnaby", "Canada", "welcoming Burnaby congregation serving multicultural worshippers across Metro Vancouver", "4"),
    ("Manitoba Islamic Association (Grand Mosque)", "info@miaonline.org", "miaonline.org", "Winnipeg", "Canada", "Manitoba's central mosque serving Winnipeg's growing, linguistically diverse Muslim community", "4"),
    ("Ummah Masjid & Community Centre", "info@ummahmasjid.ca", "ummahmasjid.ca", "Halifax", "Canada", "Atlantic Canada's vibrant mosque welcoming international students, reverts, and local families", "4"),
]

slots = {
    "1": {
        "region_slot": "Slot 1: Ireland & Scotland Mosques (GMT)",
        "timezone": "Europe/Dublin & Europe/London (GMT)",
        "local_window": "09:30 AM GMT",
        "optimal_bst_window": "03:30 PM BST (UTC+6)"
    },
    "2": {
        "region_slot": "Slot 2: Greater Toronto Area & Mississauga Mosques (EST)",
        "timezone": "America/Toronto (EST)",
        "local_window": "09:00 AM EST",
        "optimal_bst_window": "08:00 PM BST (UTC+6)"
    },
    "3": {
        "region_slot": "Slot 3: Ottawa, Montreal & SW Ontario Mosques (EST)",
        "timezone": "America/Toronto (EST)",
        "local_window": "10:30 AM EST",
        "optimal_bst_window": "09:30 PM BST (UTC+6)"
    },
    "4": {
        "region_slot": "Slot 4: Western & Atlantic Canada Mosques (MST/PST/AST)",
        "timezone": "Canada Western/Atlantic",
        "local_window": "09:00 AM – 11:00 AM Local",
        "optimal_bst_window": "11:00 PM BST (UTC+6)"
    }
}

prospects = []
for idx, (name, raw_email, domain, city, country, community_note, slot_num) in enumerate(mosques):
    ok, reason, cleaned_email = verify_email(raw_email)
    if not ok or "A-record fallback" in reason:
        print(f"⚠️ Skipping {name} ({raw_email}): {reason}")
        continue

    slot_info = slots[slot_num]
    lang_list = "English, French, Somali, Turkish, Bengali, Urdu, and Arabic" if city in ("Montreal", "Ottawa") else "English, Somali, Turkish, Bengali, Urdu, French, and Arabic"
    target_langs = "English, French, Somali, Turkish, and more" if city in ("Montreal", "Ottawa") else "English, Somali, Turkish, French, and more"

    subject = f"Live Khutbah translation for {name}'s congregation (Free Friday trial)"
    body = (
        f"Assalamu Alaikum wa Rahmatullah,\n\n"
        f"Respected Imams & Trustees of {name},\n\n"
        f"I hope this email finds you in the best of health and iman.\n\n"
        f"With {name} {community_note}, your congregation gathers worshippers from many diverse linguistic backgrounds—including locally raised youth, reverts, and brothers and sisters who speak {lang_list}.\n\n"
        f"To ensure every single congregant fully absorbs the wisdom of the Khutbah without language barriers, we built Mishkah AI (https://mishkah.ai) — a real-time speech translation system designed specifically for masajid:\n\n"
        f"1. 📺 Front Screen Subtitles: Connects directly to your prayer hall's TV displays or projectors, streaming clear line-by-line translated subtitles in real time as the Imam speaks.\n"
        f"2. 📱 Silent Mobile Audio via QR Code: Congregants can simply scan a discreet QR code at the entrance with their smartphone and listen to high-clarity translated audio in their chosen language directly through their earbuds (no app download or account needed).\n"
        f"3. 🌍 10+ Languages Supported: Seamlessly translates Khutbahs delivered in Arabic, Urdu, Bengali, or English into {target_langs}.\n\n"
        f"Mishkah AI has already been proven in major international congregations, including Kowloon Mosque (serving 1,000+ worshippers every Friday), where it has significantly increased youth and revert engagement.\n\n"
        f"We would be honored to set up a completely free pilot trial for an upcoming Friday Jumu'ah at {name}, or give the Imam and Board of Trustees a quick 10-minute live demonstration.\n\n"
        f"Would you be open to exploring this for your congregation?\n\n"
        f"JazakAllahu Khairan,\n\n"
        f"Shahid Hasan\n"
        f"Mishkah AI Team\n"
        f"Email: s.hasan.p.369@gmail.com\n"
        f"Demo & Details: https://mishkah.ai"
    )

    prospects.append({
        "brand_name": name,
        "best_contact_email": cleaned_email,
        "mx_server": reason.replace("Verified MX: ", ""),
        "website_domain": domain,
        "product_name": "Mishkah AI Real-Time Khutbah Translation",
        "ad_id": f"INTL-MOSQ-{idx+1:03d}",
        "media_type": "KOWLOON_PILOT_CASE_STUDY",
        "country": country,
        "city": city,
        "schedule": {
            "region_slot": slot_info["region_slot"],
            "slot_id": f"SLOT_{slot_num}",
            "timezone": slot_info["timezone"],
            "local_window": slot_info["local_window"],
            "optimal_bst_window": slot_info["optimal_bst_window"],
            "sort_order": int(slot_num)
        },
        "cold_email_subject": subject,
        "cold_email_body": body,
        "verified_at": datetime.now().strftime("%Y-%m-%d %H:%M")
    })

json_path = DATA_DIR / "ugc_prospects_agent2.json"
with open(json_path, "w", encoding="utf-8") as f:
    json.dump(prospects, f, indent=2)

csv_path = DATA_DIR / "ugc_prospects_agent2.csv"
fieldnames = ["brand_name", "best_contact_email", "mx_server", "website_domain", "product_name", "country", "city", "region_slot", "cold_email_subject", "verified_at"]
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for p in prospects:
        writer.writerow({
            "brand_name": p["brand_name"],
            "best_contact_email": p["best_contact_email"],
            "mx_server": p["mx_server"],
            "website_domain": p["website_domain"],
            "product_name": p["product_name"],
            "country": p["country"],
            "city": p["city"],
            "region_slot": p["schedule"]["region_slot"],
            "cold_email_subject": p["cold_email_subject"],
            "verified_at": p["verified_at"]
        })

print(f"\n✅ Built {len(prospects)} genuine MX-verified non-US mosque prospects for Agent 2.")
counts = {}
for p in prospects:
    s = p["schedule"]["region_slot"]
    counts[s] = counts.get(s, 0) + 1
for k, v in counts.items():
    print(f"  ↳ {k}: {v} mosques")
