import requests
from src.email_verifier import verify_email

extra = [
    ("Jami Mosque Toronto", "info@jamimosquetoronto.com"),
    ("Salahuddin Islamic Centre (Scarborough)", "info@salahuddin.ca"),
    ("Abu Bakr Siddique Mosque (Scarborough)", "info@abubakr.ca"),
    ("Markham Masjid (ISM)", "info@ismonline.org"),
    ("Islamic Centre of Southwest Ontario (London)", "info@icso.ca"),
    ("Masjid Al-Noor (Calgary)", "info@islamiccalgary.ca"),
    ("Akram Jomaa Islamic Centre (Calgary)", "info@akramjomaa.com"),
    ("Edmonton Islamic Academy / Masjid", "info@eia.ca"),
    ("Masjid Bilal (Montreal)", "info@masjidbilal.ca"),
    ("Centre Islamique du Québec", "info@icq-ciq.org"),
    ("Dar Al-Iman Mosque (Montreal)", "info@daraliman.ca"),
    ("Muslim Community of Quebec (MCQ)", "info@mcqmontreal.com"),
    ("Blanchardstown Mosque (Dublin)", "info@blanchardstownmosque.ie"),
    ("Tallaght Mosque (Dublin)", "info@tallaghtmosque.ie"),
    ("Galway Mosque (Maryam Mosque)", "info@galwaymosque.com"),
    ("Finsbury / East / Wait - Al-Jamiyat (Blackburn)", "info@jaame.org.uk"),
    ("Masjid-e-Sajedeen (Blackburn)", "info@masjidesajedeen.org.uk"),
    ("Coventry Central Mosque", "info@coventrymosque.com"),
    ("Leicester Central Mosque", "info@leicestermosque.org"),
]

for name, em in extra:
    ok, reason, cleaned = verify_email(em)
    if ok and "A-record fallback" not in reason:
        print(f"  ✅ REAL MX: [{name}] -> {cleaned} ({reason})")
    elif ok:
        print(f"  ⚠️ A-REC:   [{name}] -> {cleaned} ({reason})")

print("\nChecking HTTP reachability of the 4 A-record fallback domains:")
for dom in ["sayedakhadijacentre.com", "haltonmosque.com", "windsorislamicassociation.com", "aliman.ca", "islamicsocietyoftoronto.com"]:
    try:
        r = requests.get(f"https://{dom}", timeout=5, allow_redirects=True)
        print(f"  🌐 https://{dom} -> {r.status_code} ({r.url})")
    except Exception as e:
        print(f"  ❌ https://{dom} -> Error: {e}")
