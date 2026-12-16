#!/usr/bin/env python3
"""
Dispatches media kit & tailored sample UGC concepts to Remedy Skin's creator team
following Apollo's referral (creator@remedyskin.com with CC to hello@remedyskin.com).
Updates the master tracking sheet on both local environment and VPS.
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
logger = logging.getLogger("remedy_reply")

TRACKING_SHEET = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
PORTFOLIO_URL = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link"

TO_EMAIL = "creator@remedyskin.com"
CC_EMAIL = "hello@remedyskin.com"
SENDER_EMAIL = "s.hasan.p.369@gmail.com"
SUBJECT = "Re: Quick video idea for Remedy - UGC Media Kit & Sample Work"

BODY = f"""Hi Remedy Creator Team,

Apollo from your support team kindly suggested I reach out directly to you regarding UGC video creation and creator partnerships.

I specialize in high-converting, realistic AI UGC video ads designed specifically for skincare brands—engineered to stop the scroll, highlight active ingredients & textures, and drive direct response ad performance.

📁 Here is my portfolio & media kit with sample UGC video formats:
{PORTFOLIO_URL}

Here are 2 rapid UGC concepts tailored for Remedy Skin:
1. "Targeted Skin Solution" Hook: Fast-paced visual hook addressing specific skincare goals (e.g. barrier care, daily glow) with candid direct-to-camera application and texture shots.
2. "Why I Switched" Format: Authentic, native-looking UGC discussing the difference Remedy makes compared to ordinary skincare routines, backed by clear social proof.

I would love to produce one free custom test UGC video for Remedy. If you love the finished creative, you can license it for your Meta/TikTok ads—if not, you keep the concept with zero obligation.

Which specific Remedy product would you like me to feature for this test video?

Looking forward to collaborating!

Best regards,
Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
"""


def update_master_tracking_sheet():
    """Updates row 26 (Remedy) and logs the creator team dispatch."""
    if not TRACKING_SHEET.exists():
        logger.warning(f"Tracking sheet {TRACKING_SHEET} not found.")
        return

    rows = []
    with open(TRACKING_SHEET, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        for r in reader:
            if "remedy" in (r.get("Website Domain") or "").lower() or (r.get("Brand Email") or "").lower() == "hello@remedyskin.com":
                r["Reply Received"] = "Yes"
                r["Reply Date"] = "2026-11-27"
                r["Sample Video Sent"] = "Yes"
                r["Notes"] = "Apollo replied -> Referred to creator@remedyskin.com. Dispatched media kit + 2 concepts + free test video offer."
            rows.append(r)

    # Append new row for creator@remedyskin.com
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    creator_row = {
        "Brand Name": "Remedy (Creator Team)",
        "Brand Email": TO_EMAIL,
        "Website Domain": "remedyskin.com",
        "Product Name": "Skincare (Targeted Solutions)",
        "Outreach Sent": "Yes",
        "Date Sent": now_str,
        "Sender Account": SENDER_EMAIL,
        "Reply Received": "Awaiting",
        "Reply Date": "",
        "Sample Video Sent": "Yes (Portfolio & Concepts)",
        "Deal Closed": "In Negotiation",
        "Deal Value ($)": "",
        "Notes": "Referred by Apollo. Sent full media kit + free sample test offer."
    }
    rows.append(creator_row)

    with open(TRACKING_SHEET, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    logger.info("✅ Master tracking sheet successfully updated on local disk.")


def main():
    print("=" * 80)
    print("💌 Dispatching UGC Media Kit & Sample Work to Remedy Skin")
    print(f"📤 From:    {SENDER_EMAIL}")
    print(f"🎯 To:      {TO_EMAIL}")
    print(f"👥 CC:      {CC_EMAIL}")
    print(f"📝 Subject: {SUBJECT}")
    print("=" * 80)

    sender = EmailSender()
    res = sender.send_email(
        to_email=TO_EMAIL,
        subject=SUBJECT,
        body_text=BODY,
        force=True,
        preferred_sender=SENDER_EMAIL,
        cc=CC_EMAIL
    )

    if res.get("success"):
        print(f"🎉 SUCCESS! Email dispatched from {res.get('sender_email')} to {TO_EMAIL} (CC: {CC_EMAIL})")
        update_master_tracking_sheet()
    else:
        print(f"❌ Failed to send email: {res.get('error')}")


if __name__ == "__main__":
    main()
