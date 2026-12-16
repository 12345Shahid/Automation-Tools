from src.email_verifier import verify_email

more = [
    ("Edinburgh Central Mosque", "info@edinburghcentralmosque.org"),
    ("Edinburgh Central Mosque", "office@edinburghcentralmosque.org"),
    ("Leicester Central Mosque", "info@islamic-centre.org"),
    ("Leicester Central Mosque", "info@leicestercentralmosque.co.uk"),
    ("Masjid Umar Leicester", "info@masjidumar.co.uk"),
    ("Bristol Central Mosque", "info@bristolcentralmosque.co.uk"),
    ("Bristol Jamia Mosque", "info@bristoljamiamosque.co.uk"),
    ("Oxford Central Mosque", "info@oxfordcentralmosque.co.uk"),
    ("Reading Central Mosque", "info@readingcentralmosque.net"),
    ("Slough Jamia Masjid", "info@sloughjamiamosque.com"),
    ("Milton Keynes Muslim Association", "info@mkma.org"),
    ("Luton Central Mosque", "info@lutoncentralmosque.org"),
    ("Middlesbrough Central Mosque", "info@jamiamasjid.org.uk"),
    ("Sunderland Central Mosque", "info@sunderlandcentralmosque.org"),
    ("Blackburn Central Mosque", "info@jaameblackburn.org"),
    ("Preston Central Mosque", "info@quwwatulislam.org.uk"),
    ("Stoke-on-Trent Central Mosque", "info@stokemosque.com"),
]

for name, email in more:
    ok, reason, cleaned = verify_email(email)
    if ok:
        print(f"  ✨ VALID: [{name}] -> {cleaned} ({reason})")
