import csv
import json
from pathlib import Path
from src.email_verifier import verify_email

sent = set()
if Path("data/ugc_tracking_sheet_agent2.csv").exists():
    with open("data/ugc_tracking_sheet_agent2.csv", "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("Brand Email"):
                sent.add(r["Brand Email"].strip().lower())
if Path("data/email_sent_history_agent2.json").exists():
    with open("data/email_sent_history_agent2.json", "r", encoding="utf-8") as f:
        for h in json.load(f):
            if h.get("to"):
                sent.add(h["to"].strip().lower())

print(f"Previously contacted Agent 2 emails: {len(sent)}")

candidates = [
    # Australia & New Zealand
    ("Lakemba Mosque (Lebanese Muslim Association)", "info@lma.org.au", "lma.org.au", "Sydney", "Australia", "1"),
    ("Auburn Gallipoli Mosque", "info@gallipolimosque.org.au", "gallipolimosque.org.au", "Sydney", "Australia", "1"),
    ("Rooty Hill Mosque (Masjid Baitul Huda)", "info@ifam.org.au", "ifam.org.au", "Sydney", "Australia", "1"),
    ("Parramatta Mosque", "info@parramattamosque.org.au", "parramattamosque.org.au", "Sydney", "Australia", "1"),
    ("Islamic Council of Victoria (ICV)", "office@icv.org.au", "icv.org.au", "Melbourne", "Australia", "1"),
    ("Preston Mosque (Islamic Society of Victoria)", "info@isv.org.au", "isv.org.au", "Melbourne", "Australia", "1"),
    ("Virgin Mary Mosque (Hoppers Crossing)", "info@vmm.org.au", "vmm.org.au", "Melbourne", "Australia", "1"),
    ("Broadmeadows Mosque", "info@broadmeadowsmosque.org.au", "broadmeadowsmosque.org.au", "Melbourne", "Australia", "1"),
    ("Newport Mosque (Australian Islamic Centre)", "info@australianislamiccentre.org", "australianislamiccentre.org", "Melbourne", "Australia", "1"),
    ("Kuraby Mosque", "info@kurabymosque.org.au", "kurabymosque.org.au", "Brisbane", "Australia", "1"),
    ("Holland Park Mosque", "info@hollandparkmosque.org.au", "hollandparkmosque.org.au", "Brisbane", "Australia", "1"),
    ("Perth Mosque", "info@perthmosque.com", "perthmosque.com", "Perth", "Australia", "1"),
    ("Mirrabooka Mosque (Al-Taqwa)", "info@altaqwa.org.au", "altaqwa.org.au", "Perth", "Australia", "1"),
    ("Adelaide City Mosque", "info@islamicsocietysa.org.au", "islamicsocietysa.org.au", "Adelaide", "Australia", "1"),
    ("Canberra Mosque (Islamic Society of ACT)", "info@isact.org.au", "isact.org.au", "Canberra", "Australia", "1"),
    ("Federation of Islamic Associations of NZ (FIANZ)", "info@fianz.com", "fianz.com", "Wellington", "New Zealand", "1"),
    ("Al-Noor Mosque Christchurch", "info@mac.org.nz", "mac.org.nz", "Christchurch", "New Zealand", "1"),
    ("Ponsonby Mosque (NZ Muslim Association)", "info@nzma.kiwi.nz", "nzma.kiwi.nz", "Auckland", "New Zealand", "1"),
    ("Mt Roskill Islamic Centre (Al-Rahman)", "info@alrahman.co.nz", "alrahman.co.nz", "Auckland", "New Zealand", "1"),

    # Singapore & Malaysia
    ("Majlis Ugama Islam Singapura (MUIS)", "info@muis.gov.sg", "muis.gov.sg", "Singapore", "Singapore", "2"),
    ("Masjid Sultan Singapore", "info@sultanmosque.org.sg", "sultanmosque.org.sg", "Singapore", "Singapore", "2"),
    ("Masjid Al-Falah Singapore", "info@alfalah.mosque.org.sg", "alfalah.mosque.org.sg", "Singapore", "Singapore", "2"),
    ("Masjid Assyafaah Singapore", "info@assyafaah.mosque.org.sg", "assyafaah.mosque.org.sg", "Singapore", "Singapore", "2"),
    ("Masjid An-Nahdhah Singapore", "info@annahdhah.mosque.org.sg", "annahdhah.mosque.org.sg", "Singapore", "Singapore", "2"),
    ("Masjid Darul Ghufran Singapore", "info@darulghufran.org", "darulghufran.org", "Singapore", "Singapore", "2"),
    ("Masjid Al-Istiqamah Singapore", "info@alistiqamah.mosque.org.sg", "alistiqamah.mosque.org.sg", "Singapore", "Singapore", "2"),
    ("Masjid Wilayah Persekutuan Kuala Lumpur", "info@masjidwilayah.gov.my", "masjidwilayah.gov.my", "Kuala Lumpur", "Malaysia", "2"),

    # South Africa
    ("Muslim Judicial Council (MJC) Cape Town", "info@mjc.org.za", "mjc.org.za", "Cape Town", "South Africa", "2"),
    ("Claremont Main Road Mosque", "info@cmrm.co.za", "cmrm.co.za", "Cape Town", "South Africa", "2"),
    ("Jamiatul Ulama South Africa", "info@jamiatsa.org", "jamiatsa.org", "Johannesburg", "South Africa", "2"),
    ("Houghton Mosque (West Street Masjid)", "info@houghtonmosque.co.za", "houghtonmosque.co.za", "Johannesburg", "South Africa", "2"),
    ("Nizamiye Mosque Midrand", "info@nizamiye.org.za", "nizamiye.org.za", "Johannesburg", "South Africa", "2"),
    ("Grey Street Mosque (Juma Masjid Durban)", "info@jumamasjid.co.za", "jumamasjid.co.za", "Durban", "South Africa", "2"),

    # Continental Europe
    ("Grand Mosque of Paris (Grande Mosquée de Paris)", "contact@mosqueedeparis.net", "mosqueedeparis.net", "Paris", "France", "3"),
    ("Mosquée de Lyon (Grande Mosquée de Lyon)", "contact@mosquee-lyon.org", "mosquee-lyon.org", "Lyon", "France", "3"),
    ("Essalam Mosque Rotterdam", "info@essalammoskee.com", "essalammoskee.com", "Rotterdam", "Netherlands", "3"),
    ("Westermoskee Amsterdam", "info@westermoskee.nl", "westermoskee.nl", "Amsterdam", "Netherlands", "3"),
    ("Blauwe Moskee Amsterdam", "info@blauwemoskee.nl", "blauwemoskee.nl", "Amsterdam", "Netherlands", "3"),
    ("Al-Mobarak Mosque The Hague", "info@almobarak.nl", "almobarak.nl", "The Hague", "Netherlands", "3"),
    ("Islamic Centre Munich (Islamisches Zentrum München)", "info@islamisches-zentrum-muenchen.de", "islamisches-zentrum-muenchen.de", "Munich", "Germany", "3"),
    ("Cologne Central Mosque (DITIB)", "info@ditib.de", "ditib.de", "Cologne", "Germany", "3"),
    ("Sehitlik Mosque Berlin", "info@sehitlik-camii.de", "sehitlik-camii.de", "Berlin", "Germany", "3"),
    ("Islamic Cultural Centre Belgium (Brussels)", "info@centreislamique.be", "centreislamique.be", "Brussels", "Belgium", "3"),
    ("Stockholm Mosque (Stockholms Moské)", "info@stockholmsmoske.se", "stockholmsmoske.se", "Stockholm", "Sweden", "3"),
    ("Islamic Cultural Centre Norway (Oslo)", "post@islamic.no", "islamic.no", "Oslo", "Norway", "3"),
    ("Rabita Mosque Oslo (Det Islamske Forbundet)", "post@rabita.no", "rabita.no", "Oslo", "Norway", "3"),
    ("Islamic Faith Community Austria (IGGÖ Vienna)", "office@derislam.at", "derislam.at", "Vienna", "Austria", "3"),
    ("Islamic Cultural Foundation Geneva (Grand Mosque)", "info@fondation-islamique.ch", "fondation-islamique.ch", "Geneva", "Switzerland", "3"),
    ("Great Mosque of Rome (Centro Islamico Culturale)", "info@centroislamico.it", "centroislamico.it", "Rome", "Italy", "3"),
    ("Islamic Cultural Centre Madrid (M30 Mosque)", "info@centro-islamico.com", "centro-islamico.com", "Madrid", "Spain", "3"),
]

passed = []
for name, email, dom, city, country, slot in candidates:
    if email.lower() in sent:
        continue
    ok, reason, cleaned = verify_email(email)
    if ok:
        print(f"  ✅ PASSED: [{name}] ({city}, {country}) -> {cleaned} ({reason})")
        passed.append((name, cleaned, dom, city, country, slot, reason))
    else:
        print(f"  ❌ FAILED: [{name}] -> {email} ({reason})")

print(f"\nTotal Passed: {len(passed)}")
