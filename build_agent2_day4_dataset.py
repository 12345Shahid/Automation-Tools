import csv
import json
from datetime import datetime
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

mosques = [
    # Slot 1: Australia, New Zealand & Singapore -> 12:30 BST (Afternoon Local)
    ("Lakemba Mosque (Lebanese Muslim Association)", "info@lma.org.au", "lma.org.au", "Sydney", "Australia", "Australia's most iconic Islamic centre serving thousands of multi-generational and multicultural worshippers every Friday", "1"),
    ("Auburn Gallipoli Mosque", "info@gallipolimosque.org.au", "gallipolimosque.org.au", "Sydney", "Australia", "renowned Sydney masjid uniting Turkish, Arab, South Asian, and Australian-born congregants", "1"),
    ("Rooty Hill Mosque (Masjid Baitul Huda)", "info@ifam.org.au", "ifam.org.au", "Sydney", "Australia", "active Western Sydney congregation welcoming diverse multilingual families and youth", "1"),
    ("Parramatta Mosque", "info@parramattamosque.org.au", "parramattamosque.org.au", "Sydney", "Australia", "historic Greater Western Sydney mosque serving a vibrant multicultural community", "1"),
    ("Islamic Council of Victoria (ICV)", "office@icv.org.au", "icv.org.au", "Melbourne", "Australia", "Victoria's peak Islamic institution serving an exceptionally diverse congregation in central Melbourne", "1"),
    ("Preston Mosque (Islamic Society of Victoria)", "info@isv.org.au", "isv.org.au", "Melbourne", "Australia", "one of Melbourne's largest and longest-serving mosques uniting worshippers across many languages", "1"),
    ("Newport Mosque (Australian Islamic Centre)", "info@australianislamiccentre.org", "australianislamiccentre.org", "Melbourne", "Australia", "architecturally acclaimed community landmark with thriving youth and convert engagement", "1"),
    ("Kuraby Mosque", "info@kurabymosque.org.au", "kurabymosque.org.au", "Brisbane", "Australia", "major South Brisbane centre welcoming diverse international families and university students", "1"),
    ("Holland Park Mosque", "info@hollandparkmosque.org.au", "hollandparkmosque.org.au", "Brisbane", "Australia", "Queensland's historic mosque serving generations of Brisbane Muslims and reverts", "1"),
    ("Mirrabooka Mosque (Al-Taqwa)", "info@altaqwa.org.au", "altaqwa.org.au", "Perth", "Australia", "vibrant Perth congregation bringing together diverse ethnic and linguistic communities", "1"),
    ("Adelaide City Mosque", "info@islamicsocietysa.org.au", "islamicsocietysa.org.au", "Adelaide", "Australia", "Australia's oldest surviving mosque serving Adelaide's multicultural Muslims and students", "1"),
    ("Canberra Mosque (Islamic Society of ACT)", "info@isact.org.au", "isact.org.au", "Canberra", "Australia", "national capital mosque serving diplomats, public servants, students, and local families", "1"),
    ("Federation of Islamic Associations of NZ (FIANZ)", "info@fianz.com", "fianz.com", "Wellington", "New Zealand", "New Zealand's national Muslim body serving multilingual congregations across Aotearoa", "1"),
    ("Ponsonby Mosque (NZ Muslim Association)", "info@nzma.kiwi.nz", "nzma.kiwi.nz", "Auckland", "New Zealand", "New Zealand's first mosque serving a deeply diverse Auckland community", "1"),
    ("Al-Noor Mosque Christchurch", "info@mac.org.nz", "mac.org.nz", "Christchurch", "New Zealand", "central South Island mosque serving diverse international worshippers and local families", "1"),
    ("Majlis Ugama Islam Singapura (MUIS)", "info@muis.gov.sg", "muis.gov.sg", "Singapore", "Singapore", "Singapore's central Islamic authority supporting mosques serving Malay, English, Tamil, Arabic, and international congregants", "1"),
    ("Masjid Darul Ghufran Singapore", "info@darulghufran.org", "darulghufran.org", "Singapore", "Singapore", "one of Singapore's largest mosques serving thousands of Tampines families, youth, and international professionals", "1"),

    # Slot 2: South Africa, France & Netherlands -> 14:30 BST (10:30 AM SAST / 09:30 AM CET)
    ("Muslim Judicial Council (MJC) Cape Town", "info@mjc.org.za", "mjc.org.za", "Cape Town", "South Africa", "Cape Town's foremost Islamic council serving diverse English, Afrikaans, Arabic, Somali, and international communities", "2"),
    ("Jamiatul Ulama South Africa", "info@jamiatsa.org", "jamiatsa.org", "Johannesburg", "South Africa", "prominent South African Islamic institution serving multilingual congregations across Gauteng", "2"),
    ("Grand Mosque of Paris (Grande Mosquée de Paris)", "contact@mosqueedeparis.net", "mosqueedeparis.net", "Paris", "France", "France's historic flagship mosque uniting French, Arabic, and international worshippers", "2"),
    ("Mosquée de Lyon (Grande Mosquée de Lyon)", "contact@mosquee-lyon.org", "mosquee-lyon.org", "Lyon", "France", "major French Islamic cultural centre serving a diverse Francophone and Arabic-speaking congregation", "2"),
    ("Essalam Mosque Rotterdam", "info@essalammoskee.com", "essalammoskee.com", "Rotterdam", "Netherlands", "one of Europe's largest mosques welcoming thousands of Dutch, Moroccan, Turkish, and international worshippers", "2"),
    ("Westermoskee Amsterdam", "info@westermoskee.nl", "westermoskee.nl", "Amsterdam", "Netherlands", "prominent Amsterdam mosque serving multi-generational Dutch, Turkish, and international communities", "2"),
    ("Blauwe Moskee Amsterdam", "info@blauwemoskee.nl", "blauwemoskee.nl", "Amsterdam", "Netherlands", "modern Amsterdam Islamic centre renowned for youth programs, converts, and Dutch/English/Arabic outreach", "2"),

    # Slot 3: Germany, Nordics, Austria, Italy & Spain -> 16:00 BST (11:00 AM CET)
    ("Islamic Centre Munich (Islamisches Zentrum München)", "info@islamisches-zentrum-muenchen.de", "islamisches-zentrum-muenchen.de", "Munich", "Germany", "major Southern German mosque uniting German, Arabic, Turkish, and international worshippers", "3"),
    ("Cologne Central Mosque (DITIB)", "info@ditib.de", "ditib.de", "Cologne", "Germany", "Europe's landmark central mosque serving thousands of Turkish, German, Arabic, and international congregants", "3"),
    ("Sehitlik Mosque Berlin", "info@sehitlik-camii.de", "sehitlik-camii.de", "Berlin", "Germany", "one of Berlin's largest mosques serving diverse multi-generational families and visitors", "3"),
    ("Stockholm Mosque (Stockholms Moské)", "info@stockholmsmoske.se", "stockholmsmoske.se", "Stockholm", "Sweden", "Sweden's main central mosque serving worshippers across Swedish, Arabic, Somali, Turkish, and English", "3"),
    ("Islamic Cultural Centre Norway (Oslo)", "post@islamic.no", "islamic.no", "Oslo", "Norway", "Norway's largest mosque uniting Pakistani, Somali, Arab, and Norwegian-speaking Muslims", "3"),
    ("Rabita Mosque Oslo (Det Islamske Forbundet)", "post@rabita.no", "rabita.no", "Oslo", "Norway", "vibrant central Oslo mosque known for youth, student, and multilingual community services", "3"),
    ("Islamic Faith Community Austria (IGGÖ Vienna)", "office@derislam.at", "derislam.at", "Vienna", "Austria", "Austria's official Islamic community body serving mosques across German, Turkish, Arabic, and Bosnian", "3"),
    ("Great Mosque of Rome (Centro Islamico Culturale)", "info@centroislamico.it", "centroislamico.it", "Rome", "Italy", "the largest mosque in Europe outside Turkey, serving an international diplomatic and multilingual congregation", "3"),
    ("Islamic Cultural Centre Madrid (M30 Mosque)", "info@centro-islamico.com", "centro-islamico.com", "Madrid", "Spain", "Spain's premier Islamic cultural centre welcoming worshippers across Spanish, Arabic, English, and Urdu", "3"),
]

slots = {
    "1": {
        "region_slot": "Slot 1: Australia, New Zealand & Singapore Mosques",
        "timezone": "AEST/NZDT/SGT",
        "local_window": "02:30 PM – 05:30 PM Local",
        "optimal_bst_window": "12:30 PM BST (UTC+6)"
    },
    "2": {
        "region_slot": "Slot 2: South Africa, France & Netherlands Mosques",
        "timezone": "SAST / CET",
        "local_window": "09:30 AM – 10:30 AM Local",
        "optimal_bst_window": "02:30 PM BST (UTC+6)"
    },
    "3": {
        "region_slot": "Slot 3: Germany, Nordics, Austria, Italy & Spain Mosques",
        "timezone": "Europe/Berlin (CET)",
        "local_window": "11:00 AM CET",
        "optimal_bst_window": "04:00 PM BST (UTC+6)"
    }
}

prospects = []
for idx, (name, raw_email, domain, city, country, community_note, slot_num) in enumerate(mosques):
    ok, reason, cleaned_email = verify_email(raw_email)
    if not ok:
        print(f"⚠️ Skipping {name} ({raw_email}): {reason}")
        continue

    slot_info = slots[slot_num]
    if country in ("France",):
        lang_list = "French, Arabic, English, Turkish, Somali, and Urdu"
        target_langs = "French, English, Somali, Turkish, and more"
    elif country in ("Germany", "Austria"):
        lang_list = "German, Turkish, Arabic, English, Bosnian, and Urdu"
        target_langs = "German, English, Turkish, Arabic, and more"
    elif country in ("Netherlands",):
        lang_list = "Dutch, Arabic, Turkish, English, Somali, and Urdu"
        target_langs = "Dutch, English, Turkish, Arabic, and more"
    elif country in ("Sweden", "Norway"):
        lang_list = "local Nordic languages, Arabic, Somali, Turkish, Urdu, and English"
        target_langs = "English, Arabic, Somali, Turkish, and local languages"
    elif country in ("Italy", "Spain"):
        lang_list = "Italian/Spanish, Arabic, English, French, and Urdu"
        target_langs = "English, Arabic, local languages, and more"
    elif country in ("Singapore",):
        lang_list = "English, Malay (Bahasa), Mandarin, Tamil, Bengali, and Arabic"
        target_langs = "English, Bahasa, Mandarin, Tamil, and more"
    else:
        lang_list = "English, Arabic, Urdu, Somali, Turkish, Bahasa, and Bengali"
        target_langs = "English, Arabic, Somali, Turkish, Bahasa, and more"

    subject = f"Live Khutbah translation for {name}'s congregation (Free Friday trial)"
    body = (
        f"Assalamu Alaikum wa Rahmatullah,\n\n"
        f"Respected Imams & Trustees of {name},\n\n"
        f"I hope this email finds you in the best of health and iman.\n\n"
        f"With {name} {community_note}, your congregation gathers worshippers from many diverse linguistic backgrounds—including locally raised youth, reverts, and brothers and sisters who speak {lang_list}.\n\n"
        f"To ensure every single congregant fully absorbs the wisdom of the Khutbah without language barriers, we built Mishkah AI (https://mishkah.ai) — a real-time speech translation system designed specifically for masajid:\n\n"
        f"1. 📺 Front Screen Subtitles: Connects directly to your prayer hall's TV displays or projectors, streaming clear line-by-line translated subtitles in real time as the Imam speaks.\n"
        f"2. 📱 Silent Mobile Audio via QR Code: Congregants can simply scan a discreet QR code at the entrance with their smartphone and listen to high-clarity translated audio in their chosen language directly through their earbuds (no app download or account needed).\n"
        f"3. 🌍 10+ Languages Supported: Seamlessly translates Khutbahs into {target_langs}.\n\n"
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
        "ad_id": f"INTL-D4-MOSQ-{idx+1:03d}",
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

print(f"\n✅ Built {len(prospects)} genuine MX-verified international mosque prospects for Agent 2.")
counts = {}
for p in prospects:
    s = p["schedule"]["region_slot"]
    counts[s] = counts.get(s, 0) + 1
for k, v in counts.items():
    print(f"  ↳ {k}: {v} mosques")
