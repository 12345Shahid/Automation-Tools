import json
import csv
from pathlib import Path
from src.email_verifier import verify_email

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

mosques_data = [
    {
        "name": "East London Mosque & London Muslim Centre",
        "email": "info@eastlondonmosque.org.uk",
        "domain": "eastlondonmosque.org.uk",
        "borough": "Tower Hamlets / Whitechapel",
        "details": "one of the largest and most diverse congregations in Europe"
    },
    {
        "name": "London Central Mosque (Regent's Park Mosque)",
        "email": "info@iccuk.org",
        "domain": "iccuk.org",
        "borough": "Regent's Park / Westminster",
        "details": "serving international diplomats, students, and multicultural worshippers across London"
    },
    {
        "name": "Al-Manaar Muslim Cultural Heritage Centre",
        "email": "info@mchc.org",
        "domain": "mchc.org",
        "borough": "North Kensington",
        "details": "serving a highly vibrant, multilingual West London community"
    },
    {
        "name": "Finsbury Park Mosque",
        "email": "info@finsburyparkmosque.org",
        "domain": "finsburyparkmosque.org",
        "borough": "Islington",
        "details": "supporting a broad, diverse North London congregation"
    },
    {
        "name": "Harrow Central Mosque",
        "email": "info@harrowmosque.org",
        "domain": "harrowmosque.org",
        "borough": "Harrow",
        "details": "serving thousands of multi-generational families and youth in Northwest London"
    },
    {
        "name": "West London Islamic Centre",
        "email": "info@wliconline.org",
        "domain": "wliconline.org",
        "borough": "Ealing",
        "details": "one of West London's leading community centres with dynamic youth engagement"
    },
    {
        "name": "Lewisham Islamic Centre",
        "email": "info@lewishamislamiccentre.com",
        "domain": "lewishamislamiccentre.com",
        "borough": "Lewisham",
        "details": "active South London community with a diverse congregation"
    },
    {
        "name": "Greenwich Islamic Centre",
        "email": "info@gicuk.org",
        "domain": "gicuk.org",
        "borough": "Plumstead / Greenwich",
        "details": "one of South East London's largest and most active congregations"
    },
    {
        "name": "Balham Mosque & Tooting Islamic Centre",
        "email": "admin@balhammosque.org",
        "domain": "balhammosque.org",
        "borough": "Balham / Wandsworth",
        "details": "serving a close-knit multi-ethnic community in South London"
    },
    {
        "name": "Tooting Islamic Centre",
        "email": "info@tootingislamiccentre.org",
        "domain": "tootingislamiccentre.org",
        "borough": "Tooting",
        "details": "supporting local youth and multi-generational worshippers in Tooting"
    },
    {
        "name": "WFIA Jamia Masjid Ghousia",
        "email": "info@wfia.org.uk",
        "domain": "wfia.org.uk",
        "borough": "Walthamstow",
        "details": "historic East London mosque with wide community outreach"
    },
    {
        "name": "Kingston Mosque (Kingston Muslim Association)",
        "email": "info@kingstonmosque.org",
        "domain": "kingstonmosque.org",
        "borough": "Kingston upon Thames",
        "details": "serving Kingston's growing student and family congregation"
    },
    {
        "name": "Croydon Islamic Community Trust (Croydon ICT)",
        "email": "info@croydonict.com",
        "domain": "croydonict.com",
        "borough": "Croydon",
        "details": "prominent South London centre with diverse language backgrounds"
    },
    {
        "name": "Wimbledon Mosque",
        "email": "info@wimbledonmosque.org",
        "domain": "wimbledonmosque.org",
        "borough": "Wimbledon",
        "details": "established community centre in South West London"
    },
    {
        "name": "Acton Mosque (An-Noor Cultural Centre)",
        "email": "info@actonmosque.org",
        "domain": "actonmosque.org",
        "borough": "Acton",
        "details": "multilingual congregation in West London"
    },
    {
        "name": "Deptford Islamic Centre",
        "email": "info@deptfordislamiccentre.com",
        "domain": "deptfordislamiccentre.com",
        "borough": "Deptford",
        "details": "serving local families and youth across South East London"
    },
    {
        "name": "Palmers Green Mosque (MCEC)",
        "email": "enquiries@mcec.org.uk",
        "domain": "mcec.org.uk",
        "borough": "Palmers Green / Enfield",
        "details": "thriving community hub with extensive educational and youth programs"
    },
    {
        "name": "Edmonton Islamic Centre (EIC Al-Masjid)",
        "email": "contact@eicalmasjid.org.uk",
        "domain": "eicalmasjid.org.uk",
        "borough": "Edmonton",
        "details": "supporting a diverse, multilingual North London congregation"
    },
    {
        "name": "Brixton Mosque & Islamic Cultural Centre",
        "email": "info@brixtonmasjid.co.uk",
        "domain": "brixtonmasjid.co.uk",
        "borough": "Brixton / Lambeth",
        "details": "renowned for welcoming new Muslims, reverts, and diverse worshippers"
    },
    {
        "name": "Hayes Muslim Centre",
        "email": "info@hayesmuslimcentre.org.uk",
        "domain": "hayesmuslimcentre.org.uk",
        "borough": "Hayes / Hillingdon",
        "details": "serving a large West London congregation with multi-language backgrounds"
    },
    {
        "name": "Hounslow Jamia Masjid & Islamic Centre",
        "email": "admin@hounslowmasjid.co.uk",
        "domain": "hounslowmasjid.co.uk",
        "borough": "Hounslow",
        "details": "one of West London's largest Islamic community centres"
    },
    {
        "name": "Ilford Islamic Centre (Albert Road Mosque)",
        "email": "info@ilfordmosque.com",
        "domain": "ilfordmosque.com",
        "borough": "Ilford / Redbridge",
        "details": "historic East London congregation serving thousands of worshippers"
    },
    {
        "name": "South London Islamic Centre (Streatham)",
        "email": "info@slicmosque.org",
        "domain": "slicmosque.org",
        "borough": "Streatham",
        "details": "supporting the Streatham and South London community"
    },
    {
        "name": "Brick Lane Jamme Masjid",
        "email": "info@bricklanejammemasjid.org.uk",
        "domain": "bricklanejammemasjid.org.uk",
        "borough": "Tower Hamlets / Brick Lane",
        "details": "historic landmark East London mosque with rich heritage"
    },
    {
        "name": "Al-Ansar Islamic Education Centre",
        "email": "info@masjidansar.com",
        "domain": "masjidansar.com",
        "borough": "Goodmayes / Ilford",
        "details": "focusing on educational enrichment and community prayer services"
    },
    {
        "name": "Sutton Islamic Centre",
        "email": "info@suttonislamiccentre.co.uk",
        "domain": "suttonislamiccentre.co.uk",
        "borough": "Sutton",
        "details": "active suburban London centre fostering unity and youth learning"
    },
    {
        "name": "Old Kent Road Mosque (MAN UK)",
        "email": "secretariat@manuk.org",
        "domain": "manuk.org",
        "borough": "Southwark / Old Kent Road",
        "details": "historic Muslim Association of Nigeria UK community centre"
    },
    {
        "name": "Battersea Mosque (ICEC)",
        "email": "info@icecbattersea.org.uk",
        "domain": "icecbattersea.org.uk",
        "borough": "Battersea / Wandsworth",
        "details": "serving local residents and students in South West London"
    }
]

print(f"Loaded {len(mosques_data)} London mosque candidates. Verifying live DNS MX...")
verified = []
for m in mosques_data:
    ok, reason, cleaned = verify_email(m["email"])
    if ok:
        m["email"] = cleaned
        verified.append(m)
        print(f"  ✅ {m['name']} -> {cleaned}")
    else:
        print(f"  ❌ FAILED: {m['name']} ({m['email']}): {reason}")

print(f"\nTotal verified: {len(verified)} / {len(mosques_data)}")
