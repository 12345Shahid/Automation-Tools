import csv
import datetime
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_sender import EmailSender

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s]: %(message)s")
logger = logging.getLogger("inbound_replier")

TRACKING_SHEET = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
PORTFOLIO_URL = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link"

REPLIES = [
    {
        "brand_name": "OSEA Malibu",
        "to_email": "support@oseamalibu.com",
        "sender_email": "shahidhasanpollob@gmail.com",
        "subject": "Re: Quick video idea for OSEA Malibu",
        "body": f"""Hi Janou & OSEA Partnerships Team,

Thank you so much for the warm reply and for pointing me to the partnerships portal! I am submitting our details through https://oseamalibu.com/pages/partnerships as well.

I love that the Dream Lip Mask with Bio-Retinol is your favorite product—it's actually the perfect hero item for short-form video ads. Its rich, plush texture and clean bio-retinol smoothing benefits make for incredible scroll-stopping visuals.

I specialize in high-converting, realistic AI UGC video ads specifically engineered for clean beauty & skincare brands. 

📁 Here is my media kit & portfolio of sample UGC formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC creative angles tailored specifically for the Dream Lip Mask:
1. "The Overnight Barrier Hook": Close-up texture application demonstrating the thick, cocooning hydration layer, highlighting how bio-retinol smooths fine lip lines overnight without any irritation.
2. "Why Traditional Balms Fail": A relatable hook contrasting ordinary waxy balms with OSEA's deep seaweed-infused bio-retinol formula, ending with a radiant natural plumping finish.

We would love to create one custom AI UGC test video for OSEA completely free. If your marketing team loves the finished creative and wants to test it on Meta or TikTok, you can license it—if not, you keep the concept with zero obligation.

Would you be open to letting us produce this free test video for the Dream Lip Mask?

Looking forward to collaborating!

Warm regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Janou replied mentioning Dream Lip Mask. Sent custom Lip Mask angles + media kit + free test video offer."
    },
    {
        "brand_name": "Tubby Todd Bath Co.",
        "to_email": "marketing@tubbytodd.com",
        "sender_email": "sh8309774@gmail.com",
        "subject": "RE: Quick video idea for Tubby Todd Bath Co.",
        "body": f"""Hi Tubby Todd Team,

Thanks so much for getting back to me and sharing your creator community links! I am connecting through the portal as well.

I saw the note that you aren't currently accepting paid partnerships—and that’s completely fine! Our collaboration offer is 100% free with zero upfront cost or commitment.

We specialize in realistic, high-converting AI UGC video ads designed to stop the scroll and drive direct response ad performance for family, baby, and sensitive skincare brands.

📁 Here is our portfolio & media kit with sample video formats:
👉 {PORTFOLIO_URL}

We would love to produce one custom AI UGC test video for Tubby Todd completely free. Your marketing team can test it natively on TikTok Shop, Instagram Reels, or Meta ads with zero upfront budget. If it converts and brings great results, we can discuss future creative packages—if not, you keep the video with zero obligation.

Here are 2 quick angles tailored for Tubby Todd:
1. "Texture Melt Demo (All Over Ointment)": A candid, soothing demonstration highlighting how easily the thick cream melts into dry/eczema-prone baby skin, giving instant barrier relief.
2. "Toddler Bath-Time Routine": A fun, relatable parent hook showcasing tear-free, clean suds and the gentle ingredients parents trust.

Would you be open to testing a free custom UGC video for your All Over Ointment or bath collection?

Looking forward to hearing your thoughts!

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Marketing team replied with creator links. Dispatched media kit + free test video clarification (0 upfront cost) + 2 concepts."
    }
]

email_sender = EmailSender()

print("=" * 80)
print("🚀 DISPATCHING INBOUND REPLIES TO OSEA MALIBU & TUBBY TODD")
print("=" * 80)

sent_success = []

for item in REPLIES:
    brand = item["brand_name"]
    to_addr = item["to_email"]
    from_addr = item["sender_email"]
    subj = item["subject"]
    content = item["body"]
    
    print(f"\n📤 Sending reply to {brand} ({to_addr})...")
    print(f"   ↳ Sender Account: {from_addr}")
    print(f"   ↳ Subject: {subj}")
    
    res = email_sender.send_email(
        to_email=to_addr,
        subject=subj,
        body_text=content,
        force=True,
        preferred_sender=from_addr
    )
    
    if res.get("success"):
        print(f"   ✅ Successfully sent to {to_addr} via {from_addr}!")
        sent_success.append(item)
    else:
        print(f"   ❌ FAILED to send to {to_addr}: {res.get('error')}")

# Update Tracking Sheet
if TRACKING_SHEET.exists():
    rows = []
    with open(TRACKING_SHEET, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        for r in reader:
            for item in sent_success:
                to_em = item["to_email"].lower()
                r_em = (r.get("Brand Email") or "").strip().lower()
                if to_em == r_em or item["brand_name"].lower() in (r.get("Brand Name") or "").lower():
                    r["Reply Received"] = "Yes"
                    r["Reply Date"] = "2026-11-28"
                    r["Sample Video Sent"] = "Yes (Portfolio & Concepts)"
                    r["Deal Closed"] = "In Negotiation"
                    r["Notes"] = item["notes"]
            rows.append(r)
            
    with open(TRACKING_SHEET, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n📝 Master tracking sheet updated locally at {TRACKING_SHEET}")

print("=" * 80)
