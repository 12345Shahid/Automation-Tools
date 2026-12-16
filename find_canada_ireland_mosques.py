import csv
import json
from pathlib import Path
from src.email_verifier import verify_email

# Load previously contacted Agent 2 emails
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
    # Greater Toronto Area & Ontario (Canada - EST)
    ("Islamic Foundation of Toronto (IFT)", "info@islamicfoundation.ca", "Toronto, ON", "islamicfoundation.ca", "1"),
    ("ISNA Canada (Islamic Centre of Canada)", "info@isnacanada.com", "Mississauga, ON", "isnacanada.com", "1"),
    ("Toronto & Region Islamic Congregation (TARIC)", "info@taric.org", "Toronto, ON", "taric.org", "1"),
    ("Islamic Society of Toronto (Masjid Dar-us-Salaam)", "info@islamicsocietyoftoronto.com", "Toronto, ON", "islamicsocietyoftoronto.com", "1"),
    ("Masjid Toronto (Adelaide)", "info@masjidtoronto.com", "Toronto, ON", "masjidtoronto.com", "1"),
    ("Muslim Association of Canada (MAC)", "info@macnet.ca", "Mississauga, ON", "macnet.ca", "1"),
    ("Islamic Society of North America (Jami Mosque Toronto)", "info@jamimosque.com", "Toronto, ON", "jamimosque.com", "1"),
    ("Islamic Community Centre of Ontario (ICCO)", "info@icco.ca", "Mississauga, ON", "icco.ca", "1"),
    ("Sayeda Khadija Centre", "info@sayedakhadijacentre.com", "Mississauga, ON", "sayedakhadijacentre.com", "1"),
    ("DawaNet / MuslimFest Community", "info@dawanet.ca", "Mississauga, ON", "dawanet.ca", "1"),
    ("Markham Masjid (Islamic Society of Markham)", "info@islamicmarkham.org", "Markham, ON", "islamicmarkham.org", "1"),
    ("Islamic Society of Markham (ISM)", "info@ismonline.org", "Markham, ON", "ismonline.org", "1"),
    ("Al-Falah Islamic Centre", "info@alfalah.ca", "Oakville, ON", "alfalah.ca", "1"),
    ("Halton Islamic Association", "info@haltonmosque.com", "Burlington, ON", "haltonmosque.com", "1"),
    ("Jame Masjid Brampton", "info@jamemasjidbrampton.com", "Brampton, ON", "jamemasjidbrampton.com", "1"),
    ("London Muslim Mosque", "info@londonmosque.ca", "London, ON", "londonmosque.ca", "2"),
    ("Ottawa Muslim Association (Ottawa Mosque)", "info@ottawamosque.ca", "Ottawa, ON", "ottawamosque.ca", "2"),
    ("South Nepean Muslim Community (SNMC)", "info@snmc.ca", "Ottawa, ON", "snmc.ca", "2"),
    ("Kanata Muslim Association", "info@kanatamuslims.ca", "Ottawa, ON", "kanatamuslims.ca", "2"),
    ("Assalam Mosque Ottawa", "info@assalammosque.com", "Ottawa, ON", "assalammosque.com", "2"),
    ("Waterloo Masjid (Muslim Society of Waterloo)", "info@waterloomasjid.com", "Waterloo, ON", "waterloomasjid.com", "2"),
    ("Hamilton Mountain Mosque", "info@hamiltonmosque.com", "Hamilton, ON", "hamiltonmosque.com", "2"),
    ("Windsor Mosque", "info@windsormosque.ca", "Windsor, ON", "windsormosque.ca", "2"),
    ("Windsor Islamic Association", "info@windsorislamicassociation.com", "Windsor, ON", "windsorislamicassociation.com", "2"),
    # Quebec (Montreal - EST, bilingual French/English/Arabic)
    ("Islamic Centre of Quebec (ICQ)", "info@icqmontreal.com", "Montreal, QC", "icqmontreal.com", "2"),
    ("Al-Rawdah Mosque Montreal", "info@alrawdah.ca", "Montreal, QC", "alrawdah.ca", "2"),
    ("Masjid Al-Omah Al-Islamiah", "info@alomah.ca", "Montreal, QC", "alomah.ca", "2"),
    ("Centre Islamique Badr", "info@centrebadr.com", "Montreal, QC", "centrebadr.com", "2"),
    ("Canadian Islamic Centre (Al-Iman)", "info@aliman.ca", "Montreal, QC", "aliman.ca", "2"),
    # Western & Atlantic Canada (MST/PST/AST)
    ("Calgary Islamic Centre (Akram Jomaa)", "info@islamiccentrecalgary.com", "Calgary, AB", "islamiccentrecalgary.com", "3"),
    ("Muslim Council of Calgary", "info@muslimcouncilofcalgary.com", "Calgary, AB", "muslimcouncilofcalgary.com", "3"),
    ("Al-Rashid Mosque (Edmonton)", "info@alrashidmosque.ca", "Edmonton, AB", "alrashidmosque.ca", "3"),
    ("Canadian Islamic Centre (Al-Rashid)", "office@alrashidmosque.ca", "Edmonton, AB", "alrashidmosque.ca", "3"),
    ("BC Muslim Association (BCMA)", "info@thebcma.com", "Vancouver / Richmond, BC", "thebcma.com", "3"),
    ("Masjid Al-Hidayah (Port Coquitlam)", "info@alhidayah.ca", "Vancouver, BC", "alhidayah.ca", "3"),
    ("Masjid Al-Salaam Burnaby", "info@masjidalsalaam.ca", "Burnaby, BC", "masjidalsalaam.ca", "3"),
    ("Manitoba Islamic Association (Grand Mosque)", "info@miaonline.org", "Winnipeg, MB", "miaonline.org", "3"),
    ("Islamic Association of Saskatchewan", "info@iasask.com", "Saskatoon, SK", "iasask.com", "3"),
    ("Maritime Muslim Academy / Ummah Masjid", "info@ummahmasjid.ca", "Halifax, NS", "ummahmasjid.ca", "3"),
    # Ireland & Scotland/Remaining UK (GMT)
    ("Islamic Cultural Centre of Ireland (Clonskeagh)", "info@islamireland.ie", "Dublin, Ireland", "islamireland.ie", "4"),
    ("Dublin Mosque (Islamic Foundation of Ireland)", "info@islamicfoundation.ie", "Dublin, Ireland", "islamicfoundation.ie", "4"),
    ("Cork Muslim Society", "info@corkmosque.org", "Cork, Ireland", "corkmosque.org", "4"),
    ("Belfast Islamic Centre", "info@belfastislamiccentre.org.uk", "Belfast, Northern Ireland", "belfastislamiccentre.org.uk", "4"),
    ("Glasgow Central Mosque", "office@centralmosque.co.uk", "Glasgow, Scotland", "centralmosque.co.uk", "4"),
    ("Edinburgh Central Mosque", "office@edmosque.org", "Edinburgh, Scotland", "edmosque.org", "4"),
    ("Aberdeen Mosque & Islamic Centre", "info@aberdeenmosque.org", "Aberdeen, Scotland", "aberdeenmosque.org", "4"),
    ("Dundee Central Mosque", "info@dundeecentralmosque.com", "Dundee, Scotland", "dundeecentralmosque.com", "4"),
]

passed = []
for name, email, loc, dom, slot in candidates:
    if email.lower() in sent:
        continue
    ok, reason, cleaned = verify_email(email)
    if ok:
        print(f"  ✅ PASSED: [{name}] ({loc}) -> {cleaned} ({reason})")
        passed.append((name, cleaned, loc, dom, slot, reason))
    else:
        print(f"  ❌ FAILED: [{name}] -> {email} ({reason})")

print(f"\nTotal Passed: {len(passed)}")
