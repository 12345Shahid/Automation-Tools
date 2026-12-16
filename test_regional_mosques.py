import dns.resolver
from src.email_verifier import verify_email

candidates = [
    {"name": "Birmingham Central Mosque", "email": "enquiries@birminghamcentralmosque.org.uk", "city": "Birmingham", "domain": "birminghamcentralmosque.org.uk"},
    {"name": "Green Lane Masjid & Community Centre", "email": "info@greenlanemasjid.org", "city": "Birmingham", "domain": "greenlanemasjid.org"},
    {"name": "Jamia Masjid Ghamkol Sharif", "email": "info@ghamkolsharif.org", "city": "Birmingham", "domain": "ghamkolsharif.org"},
    {"name": "Jami Mosque & Islamic Centre Birmingham", "email": "info@thejamimosque.co.uk", "city": "Birmingham", "domain": "thejamimosque.co.uk"},
    {"name": "Sparkbrook Islamic Centre", "email": "info@sparkbrookislamiccentre.com", "city": "Birmingham", "domain": "sparkbrookislamiccentre.com"},
    {"name": "Stechford Mosque & Muslim Community Centre", "email": "info@stechfordmosque.org", "city": "Birmingham", "domain": "stechfordmosque.org"},
    {"name": "Al-Hijrah Trust Birmingham", "email": "info@alhijrah.org.uk", "city": "Birmingham", "domain": "alhijrah.org.uk"},
    {"name": "Aston Mosque & Islamic Centre", "email": "info@astonmosque.com", "city": "Birmingham", "domain": "astonmosque.com"},
    {"name": "Coventry Central Mosque", "email": "info@coventrycentralmosque.co.uk", "city": "Coventry", "domain": "coventrycentralmosque.co.uk"},
    {"name": "Walsall Central Mosque (Amanah Masjid)", "email": "info@amanahmasjid.com", "city": "Walsall", "domain": "amanahmasjid.com"},
    {"name": "Wolverhampton Central Mosque", "email": "info@wolverhamptonmosque.com", "city": "Wolverhampton", "domain": "wolverhamptonmosque.com"},
    {"name": "Smethwick Jamia Masjid", "email": "info@smethwickmasjid.com", "city": "Smethwick", "domain": "smethwickmasjid.com"},
    {"name": "Manchester Central Mosque (Victoria Park)", "email": "info@manchestercentralmosque.org", "city": "Manchester", "domain": "manchestercentralmosque.org"},
    {"name": "Didsbury Mosque & Manchester Islamic Centre", "email": "info@didsburymosque.com", "city": "Manchester", "domain": "didsburymosque.com"},
    {"name": "North Manchester Jamia Mosque", "email": "info@nmjm.org.uk", "city": "Manchester", "domain": "nmjm.org.uk"},
    {"name": "Cheadle Mosque (Cheadle Muslim Association)", "email": "info@cheadlemasjid.org", "city": "Cheadle / Manchester", "domain": "cheadlemasjid.org"},
    {"name": "Al-Furqan Islamic Centre Manchester", "email": "info@alfurqanmosque.org", "city": "Manchester", "domain": "alfurqanmosque.org"},
    {"name": "Makki Masjid Manchester", "email": "info@makkimasjid.org.uk", "city": "Manchester", "domain": "makkimasjid.org.uk"},
    {"name": "Bolton Central Mosque (Zakariyya Jaam'e Masjid)", "email": "info@zakariyyamasjid.co.uk", "city": "Bolton", "domain": "zakariyyamasjid.co.uk"},
    {"name": "Oldham Central Mosque", "email": "info@jamiamasjidoldham.com", "city": "Oldham", "domain": "jamiamasjidoldham.com"},
    {"name": "Rochdale Central Mosque", "email": "info@centraljamiamasjid.co.uk", "city": "Rochdale", "domain": "centraljamiamasjid.co.uk"},
    {"name": "Stockport Islamic Centre", "email": "info@stockportmuslimcentre.org", "city": "Stockport", "domain": "stockportmuslimcentre.org"},
    {"name": "Leeds Grand Mosque", "email": "info@leedsgrandmosque.com", "city": "Leeds", "domain": "leedsgrandmosque.com"},
    {"name": "Leeds Makkah Masjid", "email": "info@makkahmasjid.co.uk", "city": "Leeds", "domain": "makkahmasjid.co.uk"},
    {"name": "Bradford Central Mosque (Jamia Hanfia)", "email": "info@hanfiamasjid.co.uk", "city": "Bradford", "domain": "hanfiamasjid.co.uk"},
    {"name": "Al-Mustafa Centre Bradford", "email": "info@almustafacentre.org", "city": "Bradford", "domain": "almustafacentre.org"},
    {"name": "Madni Masjid Bradford", "email": "info@madnimasjid.com", "city": "Bradford", "domain": "madnimasjid.com"},
    {"name": "Sheffield Central Mosque", "email": "info@sheffieldcentralmosque.com", "city": "Sheffield", "domain": "sheffieldcentralmosque.com"},
    {"name": "Glasgow Central Mosque", "email": "info@glasgowcentralmosque.org", "city": "Glasgow", "domain": "glasgowcentralmosque.org"},
    {"name": "Edinburgh Central Mosque", "email": "info@edinburghcentralmosque.org.uk", "city": "Edinburgh", "domain": "edinburghcentralmosque.org.uk"}
]

print(f"Testing {len(candidates)} regional mosque candidates...")
passed = []
failed = []
for c in candidates:
    ok, reason, cleaned = verify_email(c["email"])
    if ok:
        c["email"] = cleaned
        c["mx"] = reason
        passed.append(c)
        print(f"  ✅ PASSED: {c['name']} -> {cleaned} ({reason})")
    else:
        failed.append((c, reason))
        print(f"  ❌ FAILED: {c['name']} -> {c['email']} ({reason})")

print(f"\nSummary: {len(passed)} passed, {len(failed)} failed")
