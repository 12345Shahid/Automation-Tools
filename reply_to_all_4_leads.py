#!/usr/bin/env python3
"""
reply_to_all_4_leads.py

Dispatches customized inbound replies to 4 responding leads:
1. Bambu Earth -> influencers@bambuearth.com (CC: hello@bambuearth.com) via shahidhasanpollob@gmail.com
2. Truvani -> support@truvani.com via pshahidhasan@gmail.com
3. Smooche -> collab@smooche.com (CC: shaina@supportsmooche.intercom-mail.com) via sh8309774@gmail.com
4. Remedy Skin -> creator@remedyskin.com (CC: hello@remedyskin.com) via s.hasan.p.369@gmail.com

Updates local tracking sheet (data/ugc_tracking_sheet.csv).
"""

import csv
import datetime
import json
import logging
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_sender import EmailSender

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s]: %(message)s")
logger = logging.getLogger("inbound_replier_4")

TRACKING_SHEET = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
PORTFOLIO_URL = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link"

LEAD_REPLIES = [
    {
        "brand_name": "Bambu Earth",
        "to_email": "influencers@bambuearth.com",
        "cc_email": "hello@bambuearth.com",
        "sender_email": "shahidhasanpollob@gmail.com",
        "subject": "Re: Quick video idea for Bambu Earth - UGC Media Kit & Sample Concepts",
        "body": f"""Hi Bambu Earth Influencer Team,

Thank you so much to your customer care team for connecting us here!

I specialize in high-converting, realistic AI UGC video ads tailored specifically for holistic, whole-plant skincare brands. We design video creatives engineered to stop the scroll, showcase authentic textures, and drive direct response ad performance on Meta and TikTok.

📁 Here is my media kit & portfolio of sample UGC formats:
👉 {PORTFOLIO_URL}

We love Bambu Earth’s commitment to raw, unrefined plant oils and genuine skin barrier restoration without synthetic fillers. Here are 2 rapid UGC video angles tailored specifically for Bambu Earth:

1. "The Synthetic vs. Whole-Plant Barrier Purge": A high-impact hook demonstrating how ordinary water-based, chemically emulsified creams strip the acid mantle, contrasting with Bambu Earth’s concentrated, unrefined plant nourishment repairing the barrier.
2. "Texture Melt & Redness Relief Demo": Ultra-clean, candid macro texture application highlighting the rich absorption of your Petitgrain Moisturizer or Cactus Concentrate, calming redness with zero greasy residue.

We would love to produce one custom AI UGC test video for Bambu Earth completely free. If your marketing and influencer team loves the finished creative and wants to test it on Meta or TikTok, you can license it—if not, you keep the concept with zero obligation.

Which hero product would your team prefer we highlight for this free test creative?

Looking forward to collaborating!

Warm regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Support CC'd influencer team. Dispatched whole-plant barrier concepts + media kit + 1 free test video offer."
    },
    {
        "brand_name": "Truvani",
        "to_email": "support@truvani.com",
        "cc_email": None,
        "sender_email": "pshahidhasan@gmail.com",
        "subject": "Re: Quick video idea for Lauren Lives Clean with Truvani",
        "body": f"""Hi Carolina & Truvani Customer Happiness Team,

Thank you so much for getting back to me and for pointing me to the creator connect portal! I am submitting our collaboration details through https://community.truvani.com/connect as well.

I specialize in high-converting, realistic AI UGC video ads designed specifically for clean, organic wellness and real-food brands.

📁 Here is my media kit & portfolio of sample UGC video formats:
👉 {PORTFOLIO_URL}

We love Truvani's unwavering transparency and real-food formulas. Here are 2 rapid UGC creative angles tailored specifically for Truvani:

1. "The 5-Ingredient Chalk Test": A relatable, scroll-stopping hook: "Most vegan protein powders taste like dirt and chemical chalk... let's test Truvani." Close-up smooth shake blending, showcasing only real USDA organic food ingredients on screen.
2. "Read The Label With Me": A candid grocery shopper angle contrasting typical chemical-heavy supplement labels (artificial sweeteners, gums, thickeners) with Truvani’s clean, 5-ingredient list (pea protein, chia seeds, pumpkin seeds, real vanilla, monk fruit).

We would love to produce one custom AI UGC test video for Truvani completely free. Your marketing team can test it natively on TikTok, Instagram Reels, or Meta ads with zero upfront budget or commitment. If it performs and drives great ROAS, we can discuss ongoing creative packages—if not, you keep the creative with zero obligation.

Would you be open to letting us produce this free test video for your Organic Plant Protein or Daily Turmeric?

Looking forward to hearing from you!

Warmly,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Carolina replied with community connect link. Confirmed portal submission + sent real-food protein concepts + media kit + free test offer."
    },
    {
        "brand_name": "Smooche",
        "to_email": "collab@smooche.com",
        "cc_email": "shaina@supportsmooche.intercom-mail.com",
        "sender_email": "sh8309774@gmail.com",
        "subject": "Re: Quick video idea for Smooche - Content Proposal & Media Kit",
        "body": f"""Hi Smooche Marketing Team (and thanks Shaina for the referral!),

Thank you so much for the warm note! Shaina kindly suggested I reach out directly to your marketing department regarding creator partnerships and video proposals.

I specialize in high-converting, realistic AI UGC video ads designed specifically for beauty, lip, and skincare brands—engineered to stop the scroll, highlight textures and finishes, and drive direct response ad performance on TikTok and Meta.

📁 Here is my portfolio & media kit with sample UGC video formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC concepts tailored for Smooche:
1. "The 60-Second Glass Lip Glow": A fast-paced, high-energy TikTok-native hook showing dry, chapped lips instantly transforming into a hydrated, plump, ultra-glossy finish with satisfying macro texture.
2. "Everyday Pocket Essential Hook": A candid, relatable handbag/pocket check demonstrating Smooche as the non-sticky, go-to lip essential for effortless daily touch-ups.

We would love to produce one custom AI UGC test video for Smooche completely free with zero upfront cost or commitment. Your team can run it in your paid social or organic channels—if it drives amazing engagement and conversions, we can discuss future creative packages; if not, you keep the video with zero obligation.

Which shade or hero product would you love to see featured in this free test creative?

Looking forward to creating something amazing together!

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Shaina from support referred to collab@smooche.com. Sent lip glow concepts + media kit + free test video offer."
    },
    {
        "brand_name": "Remedy Skin",
        "to_email": "creator@remedyskin.com",
        "cc_email": "hello@remedyskin.com",
        "sender_email": "s.hasan.p.369@gmail.com",
        "subject": "Re: Quick video idea for Remedy - UGC Media Kit & Sample Work",
        "body": f"""Hi Remedy Creator Team (and thanks Apollo for the introduction!),

Apollo from your support team kindly suggested I connect directly with you regarding UGC video creation and creator partnerships.

I specialize in high-converting, realistic AI UGC video ads tailored specifically for derm-formulated and targeted clinical skincare brands. We design video creatives engineered to stop the scroll, break down active ingredients, and drive direct response ad performance on Meta and TikTok.

📁 Here is my media kit & portfolio of sample UGC video formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid UGC concepts tailored specifically for Remedy Skin:
1. "The Derm-Formulated Targeted Solution": A candid direct-response hook addressing stubborn dark spots or body texture, highlighting targeted actives and setting realistic before/after expectations.
2. "Why Multi-Step Routines Fail This Concern": An authentic creator breakdown explaining why a 5-step routine often fails where Remedy’s concentrated, derm-developed formula delivers visible results.

We would love to produce one custom AI UGC test video for Remedy completely free. Your growth team can test it natively on Meta or TikTok ads with zero upfront budget or commitment. If it performs and lowers your CAC, we can discuss ongoing creative packages—if not, you keep the concept with zero obligation.

Which specific Remedy product (e.g. Remedy for Dark Spots or Body Bumps) would you like us to feature for this test video?

Looking forward to collaborating!

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Referred by Apollo. Dispatched media kit + targeted derm concepts + free test video offer to creator team."
    }
]


def update_master_tracking_sheet(sent_items):
    """Updates the master tracking sheet for the sent replies."""
    if not TRACKING_SHEET.exists():
        logger.warning(f"Tracking sheet {TRACKING_SHEET} not found.")
        return

    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    rows = []
    with open(TRACKING_SHEET, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        for r in reader:
            for item in sent_items:
                b_name = item["brand_name"].lower()
                b_to = item["to_email"].lower()
                r_name = (r.get("Brand Name") or "").lower()
                r_email = (r.get("Brand Email") or "").lower()
                r_domain = (r.get("Website Domain") or "").lower()

                # Match by email or brand name
                match = (
                    b_to == r_email
                    or b_name in r_name
                    or ("bambu" in b_name and "bambu" in r_name)
                    or ("truvani" in b_name and ("truvani" in r_name or "truvani" in r_domain))
                    or ("smooche" in b_name and ("smooche" in r_name or "smooche" in r_domain))
                    or ("remedy" in b_name and ("remedy" in r_name or "remedy" in r_domain))
                )
                if match:
                    r["Reply Received"] = "Yes"
                    r["Reply Date"] = today_str
                    r["Sample Video Sent"] = "Yes (Portfolio & Concepts)"
                    r["Deal Closed"] = "In Negotiation"
                    r["Notes"] = item["notes"]
            rows.append(r)

    # Check if any new recipient row should be appended (e.g., creator team specific address)
    existing_emails = {r.get("Brand Email", "").strip().lower() for r in rows}
    now_full_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    
    for item in sent_items:
        if item["to_email"].lower() not in existing_emails:
            new_row = {
                "Brand Name": f"{item['brand_name']} (Direct Team)",
                "Brand Email": item["to_email"],
                "Website Domain": item["to_email"].split("@")[-1],
                "Product Name": "Skincare / Beauty Products",
                "Outreach Sent": "Yes",
                "Date Sent": now_full_str,
                "Sender Account": item["sender_email"],
                "Reply Received": "Awaiting",
                "Reply Date": "",
                "Sample Video Sent": "Yes (Portfolio & Concepts)",
                "Deal Closed": "In Negotiation",
                "Deal Value ($)": "",
                "Notes": item["notes"]
            }
            rows.append(new_row)
            existing_emails.add(item["to_email"].lower())

    with open(TRACKING_SHEET, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"✅ Master tracking sheet successfully updated at {TRACKING_SHEET}")


def main():
    print("=" * 80)
    print("🚀 DISPATCHING INBOUND REPLIES TO 4 LEADS")
    print("=" * 80)

    email_sender = EmailSender()
    sent_success = []

    for item in LEAD_REPLIES:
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
    print(f"📊 SUMMARY: {len(sent_success)} / {len(LEAD_REPLIES)} emails successfully dispatched.")
    print("=" * 80)

    if sent_success:
        update_master_tracking_sheet(sent_success)


if __name__ == "__main__":
    main()
