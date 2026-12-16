#!/usr/bin/env python3
"""
reply_to_batch_10_leads.py

Handles the 10 inbound responses:
1. Azuna -> cfrancis@azunafresh.com (CC: contact@azunafresh.com) via shahidhasanpollob@gmail.com
2. Merman -> hello@themermanco.com (CC: hello@themerman.com) via shahidhasanpollob@gmail.com
3. Auna Beauty -> support@aunabeauty.com via pshahidhasan@gmail.com (Specific product + video outline)
4. Callie -> gary@callie.com (CC: support@callie.com) via pshahidhasan@gmail.com
5. ohora -> help_us@ohora.com via pshahidhasan@gmail.com
6. Nothora -> creators@nothora.com (CC: support@nothora.com) via sh8309774@gmail.com
7. Koriderm -> collabs@koriderm.com (CC: info@koriderm.com) via sh8309774@gmail.com
8. OneSkin -> partners@oneskin.co (CC: support@oneskin.co) via s.hasan.p.369@gmail.com
(Naked Armor = auto-acknowledgment, Kincadence = opted out of support inbox; both logged in CSV without sending.)
"""

import csv
import datetime
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_sender import EmailSender

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s]: %(message)s")
logger = logging.getLogger("inbound_replier_batch")

TRACKING_SHEET = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
PORTFOLIO_URL = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link"

REPLIES = [
    {
        "brand_name": "Azuna",
        "match_keys": ["azuna", "azunafresh"],
        "to_email": "cfrancis@azunafresh.com",
        "cc_email": "contact@azunafresh.com",
        "sender_email": "shahidhasanpollob@gmail.com",
        "subject": "Re: Quick video idea for Azuna - UGC Media Kit & Sample Concepts",
        "body": f"""Hi Azuna Team,

Thank you so much to your customer support team for pointing me to cfrancis@azunafresh.com!

I specialize in high-converting, realistic AI UGC video ads engineered to stop the scroll on Meta and TikTok and drive direct-response ROAS for clean home & wellness brands.

📁 Here is my portfolio & media kit with sample UGC formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC creative angles tailored specifically for Azuna's Whole-Home Odor Eliminator Gel:
1. "Stop Masking Smells With Toxic Sprays": A relatable hook showing someone tossing out chemical aerosol air fresheners, introducing Azuna’s plant-powered Australian tea tree oil gel that actually neutralizes odors in the air rather than covering them up.
2. "The 30-Second Kitchen / Gym Bag Refresh": A snappy, real-life home tour demonstrating how effortless it is to drop an Azuna pod in musty closets, bathrooms, and pet areas for continuous 60-90 day freshness.

We would love to produce one custom AI UGC test video for Azuna completely free with zero upfront cost or commitment. If your marketing team loves the finished creative and wants to run it as an ad, you can license it—if not, you keep the concept with zero obligation.

Would you be open to letting us create this free test video for your Whole-Home Odor Eliminator?

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Support referred to cfrancis@azunafresh.com. Sent Odor Eliminator UGC angles + media kit + free test video offer."
    },
    {
        "brand_name": "Merman",
        "match_keys": ["merman", "themerman"],
        "to_email": "hello@themermanco.com",
        "cc_email": "hello@themerman.com",
        "sender_email": "shahidhasanpollob@gmail.com",
        "subject": "Re: Quick video idea for alex.salcedooo with The Merman",
        "body": f"""Hi Merman Team,

Thank you so much for getting back to me! I am submitting our details through your Creator Program portal (https://themerman.com/pages/creator-program) as well.

I specialize in high-converting, realistic AI UGC video ads designed specifically for beauty and hair-tool brands—built to stop the scroll and demonstrate real styling transformations on TikTok and Meta.

📁 Here is my portfolio & media kit with sample UGC video formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC angles tailored for Merman:
1. "The 5-Minute Effortless Beach Wave": Fast-paced hook contrasting frizzy, flat morning hair with instant glossy waves—highlighting ease of use and zero heat-damage feel.
2. "Why I Ditched My Old Curling Iron": Authentic creator story hook demonstrating how fast Merman locks in volume that lasts all day.

We would love to produce one custom AI UGC test video for Merman completely free with zero upfront cost. If your team loves it, you can test it in your paid social; if not, you keep it with zero obligation.

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Referred to Creator Program portal. Confirmed submission + sent hair-tool concepts + media kit + free test offer."
    },
    {
        "brand_name": "Auna Beauty",
        "match_keys": ["auna", "aunabeauty"],
        "to_email": "support@aunabeauty.com",
        "cc_email": None,
        "sender_email": "pshahidhasan@gmail.com",
        "subject": "Re: Quick video idea for Auna Beauty - Proposed Product & Video Outline",
        "body": f"""Hi Sophie,

Thank you so much for taking a look at my samples and for the helpful feedback! I’d love to make this super specific for your team.

Here is the exact hero product and 30-second video outline I propose producing for Auna Beauty completely free (zero upfront cost, zero obligation):

🎯 Proposed Hero Product: Auna Beauty Time Reverse Neck Cream (or Auna Targeted Fine Line Primer — happy to do whichever is your top priority right now!)

🎬 30-Second Direct-Response Video Outline ("The Forgotten Area Hook"):
- 0:00–0:04 (Scroll-Stopping Hook): Close-up, natural lighting shot of a relatable creator (40s) pointing to her jawline/neck: "Everyone spends hundreds on face serums, but forgets the #1 spot that actually gives away your age..."
- 0:04–0:12 (The Problem + Transition): Quick visual of crepey skin / horizontal neck lines with makeup or standard moisturizers sitting on top. Creator introduces Auna Beauty Time Reverse Neck Cream.
- 0:12–0:22 (Texture & Application Demo): Macro shot of the rich, silky cream melting smoothly into the neck and décolleté with upward strokes. On-screen callouts: "Triple Peptide Complex • Gentle Retinoids • Zero Peeling or Irritation."
- 0:22–0:30 (Payoff & Soft CTA): Healthy, firmer, hydrated glow on the neck/jawline. Creator wraps up: "If your face routine stops at your chin, you need to try this."

📁 Portfolio & Sample Formats:
👉 {PORTFOLIO_URL}

If you're happy to pass this specific outline to your marketing/brand team, please let me know if they prefer the Time Reverse Neck Cream or the Fine Line Primer, and I’ll get started on the free test video right away!

Warm regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Sophie asked for specific product + video outline. Sent 30s Time Reverse Neck Cream script outline + Fine Line Primer option."
    },
    {
        "brand_name": "Callie",
        "match_keys": ["callie"],
        "to_email": "gary@callie.com",
        "cc_email": "support@callie.com",
        "sender_email": "pshahidhasan@gmail.com",
        "subject": "Re: Quick video idea for Callie Moment - Collaboration Proposal & Media Kit",
        "body": f"""Hi Gary & Callie Collaboration Team,

Your customer service team kindly connected me with you regarding creator collaborations and UGC video ads for Callie.

I specialize in high-converting, realistic AI UGC video ads engineered to drive emotional connection and direct-response sales on Meta and TikTok—especially for personalized gift and keepsake brands.

📁 Here is my portfolio & media kit with sample UGC video formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC angles tailored for Callie:
1. "The Gift That Actually Made Them Cry": Emotional unboxing hook highlighting custom engraving/photo personalization, capturing the genuine reaction that stops scrollers during gifting seasons.
2. "Stop Buying Generic Gift Cards": Fast-paced comparison contrasting forgettable last-minute gifts with a thoughtful, custom-made Callie piece tailored specifically to a loved one.

We would love to produce one custom AI UGC test video for Callie completely free with zero upfront cost or commitment. If your team loves the finished video and wants to run it in your ads, you can license it—if not, you keep it with zero obligation.

Which best-selling Callie product category would you like us to feature for this free test creative?

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Support referred to gary@callie.com. Sent personalized gifting UGC concepts + media kit + free test video offer."
    },
    {
        "brand_name": "ohora",
        "match_keys": ["ohora"],
        "to_email": "help_us@ohora.com",
        "cc_email": None,
        "sender_email": "pshahidhasan@gmail.com",
        "subject": "[ohora] Re: Quick video idea for Jacy Lee with ohora.usa",
        "body": f"""Hi Cindy,

Thank you so much for the kind reply and for sharing both inquiry links! I am submitting our collaboration details through your Influencer Inquiry Form and Business Inquiry Form as well.

I specialize in high-converting, realistic AI UGC video ads engineered for beauty & nail brands on TikTok and Meta.

📁 Here is my portfolio & media kit with sample UGC formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC angles tailored for ohora Semi-Cured Gel Nails:
1. "Why I Stopped Paying \$80 at the Salon": Satisfying ASMR-style peel, press, and UV-cure transformation taking under 10 minutes at home with salon-grade shine.
2. "The 2-Week Chip Test": Real-world durability check showing ohora gel strips holding up flawlessly through typing, dishes, and daily life.

We would love to produce one free custom AI UGC test video for ohora with zero upfront cost or obligation. Looking forward to connecting with your partnerships team!

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Cindy shared Business & Influencer inquiry forms. Confirmed form submission + sent gel nail concepts + media kit."
    },
    {
        "brand_name": "Nothora",
        "match_keys": ["nothora"],
        "to_email": "creators@nothora.com",
        "cc_email": "support@nothora.com",
        "sender_email": "sh8309774@gmail.com",
        "subject": "Re: Quick video idea for Laurie Bloom with Nothora - UGC Proposal",
        "body": f"""Hi Nothora Creator Team (and thanks Julia for the referral!),

Julia from your support team kindly directed me to connect with you here regarding UGC video creation and creator collaborations.

I specialize in high-converting, realistic AI UGC video ads designed specifically for viral skincare & beauty brands—engineered to stop the scroll and drive direct-response ROAS on Meta and TikTok.

📁 Here is my portfolio & media kit with sample UGC formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC angles tailored specifically for Nothora's Pure Collagen Wand:
1. "My 10-Second Needle-Free Routine": Scroll-stopping close-up showing the Pure Collagen Wand gliding effortlessly around smile lines and under-eyes, delivering an instant dewy, plumped glow without harsh treatments.
2. "What's Actually Inside This Collagen Stick?": Authentic ingredient breakdown spotlighting collagen peptides, jojoba oil, and avocado butter—showing how cleanly it layers under morning makeup or night skincare.

We would love to produce one custom AI UGC test video for Nothora completely free with zero upfront cost or commitment. If your growth team loves the finished video, you can license it for your ads—if not, you keep the concept with zero obligation.

Would you be open to letting us create this free test video for the Pure Collagen Wand?

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Julia referred to creators@nothora.com. Sent Pure Collagen Wand concepts + media kit + free test video offer."
    },
    {
        "brand_name": "Koriderm",
        "match_keys": ["koriderm"],
        "to_email": "collabs@koriderm.com",
        "cc_email": "info@koriderm.com",
        "sender_email": "sh8309774@gmail.com",
        "subject": "Re: Quick video idea for Koriderm - UGC Portfolio & Free Test Video Proposal",
        "body": f"""Hi Koriderm Partnerships Team,

Thank you to your support team for forwarding me to collabs@koriderm.com!

I specialize in high-converting, realistic AI UGC video ads tailored specifically for Korean skin-science and anti-aging brands—designed to showcase rapid absorption, clinical actives, and simplified routines on Meta and TikTok.

📁 Here is my portfolio & media kit with sample UGC formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC angles tailored specifically for Koriderm:
1. "Why I Replaced My 5-Step Routine With This One Cream": Relatable morning skincare hook showcasing Koriderm's Time Reverse All-In-One Cream with Centella Asiatica and peptides melting into the skin barrier without heaviness.
2. "The Overnight Glass-Skin Barrier Reset": Satisfying visual demonstration featuring the PDRN Deep Mask or Time Reverse Neck Cream, highlighting deep cellular hydration and morning firmness.

We would love to produce one custom AI UGC test video for Koriderm completely free with zero upfront cost or commitment. Your team can test it natively on Meta or TikTok—if it performs, we can discuss ongoing creative packages; if not, you keep the video with zero obligation.

Which Koriderm hero product would your team like us to feature for this free test creative?

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Support referred to collabs@koriderm.com. Sent Time Reverse Cream & PDRN Mask concepts + media kit + free test offer."
    },
    {
        "brand_name": "OneSkin",
        "match_keys": ["oneskin"],
        "to_email": "partners@oneskin.co",
        "cc_email": "support@oneskin.co",
        "sender_email": "s.hasan.p.369@gmail.com",
        "subject": "Re: Quick video idea for Carejohnston with OneSkin - UGC Media Kit & Concepts",
        "body": f"""Hi OneSkin Partners Team (and thanks Xavier for connecting us!),

Xavier from your customer support team kindly suggested I reach out directly to partners@oneskin.co regarding UGC video creation.

I specialize in high-converting, realistic AI UGC video ads engineered specifically for science-backed longevity & clinical skincare brands—translating complex biotech into scroll-stopping Meta and TikTok creatives.

📁 Here is my portfolio & media kit with sample UGC formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC angles tailored specifically for OneSkin's OS-01 Peptide Line:
1. "Skincare That Targets Cellular Aging (Not Just Surface Hydration)": Authority-driven hook contrasting standard moisturizers that only mask dryness with OneSkin's proprietary OS-01 peptide targeting senescent skin cells at the biological level.
2. "Why I Simplified To OS-01 FACE + EYE": Clean, credible daily routine demonstrating effortless absorption and visible skin-barrier resilience over time.

We would love to produce one custom AI UGC test video for OneSkin completely free with zero upfront cost or commitment. If your growth team loves the creative, you can test it on Meta/TikTok—if not, you keep the concept with zero obligation.

Would you like us to produce this free test creative for OS-01 FACE or OS-01 BODY?

In good health,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Xavier referred to partners@oneskin.co. Sent OS-01 peptide longevity concepts + media kit + free test video offer."
    }
]


def update_master_tracking_sheet(sent_items):
    """Updates tracking sheet for sent replies plus Naked Armor & Kincadence statuses."""
    if not TRACKING_SHEET.exists():
        logger.warning(f"Tracking sheet {TRACKING_SHEET} not found.")
        return

    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    rows = []
    with open(TRACKING_SHEET, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        for r in reader:
            r_name = (r.get("Brand Name") or "").lower()
            r_email = (r.get("Brand Email") or "").lower()
            r_domain = (r.get("Website Domain") or "").lower()
            haystack = f"{r_name} {r_email} {r_domain}"

            for item in sent_items:
                if any(k in haystack for k in item["match_keys"]):
                    r["Reply Received"] = "Yes"
                    r["Reply Date"] = today_str
                    r["Sample Video Sent"] = "Yes (Portfolio & Concepts)"
                    r["Deal Closed"] = "In Negotiation"
                    r["Notes"] = item["notes"]

            if "nakedarmor" in haystack or "naked armor" in haystack:
                r["Reply Received"] = "Auto-Ack"
                r["Reply Date"] = today_str
                r["Notes"] = "Received automated ticket confirmation; awaiting human team reply."
            elif "kincadence" in haystack:
                r["Reply Received"] = "Yes (Declined Support Inbox)"
                r["Reply Date"] = today_str
                r["Deal Closed"] = "No"
                r["Notes"] = "care@kincadence.com asked not to send marketing proposals to support inbox."

            rows.append(r)

    with open(TRACKING_SHEET, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"✅ Master tracking sheet updated at {TRACKING_SHEET}")


def main():
    print("=" * 80)
    print("🚀 DISPATCHING INBOUND REPLIES TO 8 ACTIONABLE LEADS")
    print("=" * 80)

    email_sender = EmailSender()
    sent_success = []

    for item in REPLIES:
        brand = item["brand_name"]
        to_addr = item["to_email"]
        cc_addr = item["cc_email"]
        from_addr = item["sender_email"]
        subj = item["subject"]
        body = item["body"]

        print(f"\n📤 Sending reply to {brand} ({to_addr})...")
        print(f"   ↳ Sender Account: {from_addr}")
        if cc_addr:
            print(f"   ↳ CC:             {cc_addr}")
        print(f"   ↳ Subject:        {subj}")

        res = email_sender.send_email(
            to_email=to_addr,
            subject=subj,
            body_text=body,
            force=True,
            preferred_sender=from_addr,
            cc=cc_addr
        )

        if res.get("success"):
            print(f"   ✅ SUCCESS! Sent to {to_addr} (via {from_addr})")
            sent_success.append(item)
        else:
            print(f"   ❌ FAILED to send to {to_addr}: {res.get('error')}")

    print("\n" + "=" * 80)
    print(f"📊 SUMMARY: {len(sent_success)} / {len(REPLIES)} emails successfully dispatched.")
    print("=" * 80)

    update_master_tracking_sheet(sent_success)


if __name__ == "__main__":
    main()
