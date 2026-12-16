import dns.resolver
from src.email_verifier import verify_email

test_emails = [
    # Birmingham
    ("Birmingham Central Mosque", "enquiries@birminghamcentralmosque.org"),
    ("Birmingham Central Mosque", "info@birminghamcentralmosque.org"),
    ("Birmingham Central Mosque", "info@centralmosque.org.uk"),
    ("Jamia Masjid Ghamkol Sharif", "info@ghamkolsharif.co.uk"),
    ("Jamia Masjid Ghamkol Sharif", "info@ghamkolsharif.org.uk"),
    ("Jamia Masjid Ghamkol Sharif", "info@ghamkol.org"),
    ("Stechford Mosque", "info@stechfordmosque.co.uk"),
    ("Aston Mosque", "info@astonmosque.org.uk"),
    ("Aston Mosque", "info@astonmosque.org"),
    ("Smethwick Jamia Masjid", "info@smethwickmasjid.co.uk"),
    ("Coventry Central Mosque", "info@coventrycentralmosque.org.uk"),
    ("Coventry Central Mosque", "info@coventrycentralmosque.org"),
    ("Wolverhampton Central Mosque", "info@wolverhamptoncentralmosque.co.uk"),
    # Manchester
    ("North Manchester Jamia Mosque", "info@nmjm.co.uk"),
    ("North Manchester Jamia Mosque", "info@nmjm.org"),
    ("Al-Furqan Islamic Centre Manchester", "info@alfurqan.co.uk"),
    ("Al-Furqan Islamic Centre Manchester", "info@alfurqan.org.uk"),
    ("Oldham Central Mosque", "info@jamiamasjidoldham.org.uk"),
    ("Rochdale Central Mosque", "info@centraljamiamasjid.org.uk"),
    ("Stockport Islamic Centre", "info@stockportmosque.co.uk"),
    ("Stockport Islamic Centre", "info@stockportmosque.org.uk"),
    # West Yorkshire / North
    ("Bradford Central Mosque", "info@jamiahanfia.co.uk"),
    ("Bradford Central Mosque", "info@jamiahanfia.org.uk"),
    ("Sheffield Central Mosque", "info@sheffieldcentralmosque.org.uk"),
    ("Sheffield Central Mosque", "info@sheffieldgrandmosque.org"),
    ("Glasgow Central Mosque", "info@glasgowcentralmosque.com"),
    ("Glasgow Central Mosque", "info@glasgowcentralmosque.co.uk"),
    ("Edinburgh Central Mosque", "info@edinburghmosque.org"),
    ("Edinburgh Central Mosque", "info@edinburghmosque.com"),
    # Additional major UK cities
    ("Luton Central Mosque", "info@lutoncentralmosque.org.uk"),
    ("Luton Central Mosque", "info@lutoncentralmosque.com"),
    ("Luton Islamic Centre", "info@lutonislamiccentre.com"),
    ("Leicester Central Mosque", "info@leicestercentralmosque.org"),
    ("Leicester Central Mosque", "info@islamic-centre.org"),
    ("Masjid Umar Leicester", "info@masjidumar.co.uk"),
    ("Nottingham Islamic Centre", "info@islamiccentre.org.uk"),
    ("Nottingham Central Mosque", "info@nottinghamcentralmosque.co.uk"),
    ("Derby Jamia Mosque", "info@derbyjamiamosque.co.uk"),
    ("Cardiff Central Mosque", "info@cardiffcentralmosque.com"),
    ("Cardiff Islamic Centre", "info@almanar.org.uk"),
    ("Swansea Mosque", "info@swanseamosque.org"),
    ("Bristol Jamia Mosque", "info@bristoljamiamosque.org"),
    ("Bristol Central Mosque", "info@bristolcentralmosque.com"),
    ("Easton Jamia Masjid Bristol", "info@eastonjamiamosque.co.uk"),
    ("Southampton Mosque", "info@southamptonmosque.co.uk"),
    ("Southampton Medina Mosque", "info@medinamosque.org.uk"),
    ("Oxford Central Mosque", "info@oxfordcentralmosque.org.uk"),
    ("Oxford Central Mosque", "info@oxfordcentralmosque.com"),
    ("Madina Mosque Oxford", "info@madinamosqueoxford.co.uk"),
    ("Milton Keynes Islamic Centre", "info@mkic.org.uk"),
    ("Reading Central Mosque", "info@readingcentralmosque.org.uk"),
    ("Slough Jamia Masjid", "info@sloughjamiamosque.co.uk"),
    ("Cambridge Central Mosque", "info@cambridgecentralmosque.org"),
    ("Peterborough Central Mosque", "info@faizanemadina.co.uk"),
    ("Newcastle Central Mosque", "info@newcastlecentralmosque.com"),
    ("Sunderland Central Mosque", "info@sunderlandcentralmosque.com"),
    ("Middlesbrough Central Mosque", "info@jamiamasjid.org.uk"),
]

print("Testing candidate addresses...")
for name, email in test_emails:
    ok, reason, cleaned = verify_email(email)
    if ok:
        print(f"  ✨ FOUND VALID: [{name}] -> {cleaned} ({reason})")
