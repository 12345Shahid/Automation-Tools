#!/usr/bin/env python3
"""
reply_to_batch_dec11.py

Sends tailored replies from sh8309774@gmail.com to the 4 inbound UGC leads:
  1. Muacha (info@muacha.com) — detailed answers on process, revisions, usage rights, AI disclosure
  2. Le Saman Skincare (hello@lesaman.com) — confirms starting their requested custom test video from IG
  3. AMIRO Beauty (collaboration@amirobeauty.com, CC: marketing@amirobeauty.com) — direct collab pitch
  4. Botanique Paris (jessica.eelon@gmail.com) — direct marketing pitch referred by Jackie
"""

import csv
import datetime
import logging
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_sender import EmailSender

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s]: %(message)s")
logger = logging.getLogger("inbound_replier_dec11")

TRACKING_SHEET = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
PORTFOLIO_URL = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link"
SENDER_INBOX = "sh8309774@gmail.com"

REPLIES = [
    {
        "brand_name": "Muacha",
        "match_keys": ["muacha"],
        "to_email": "info@muacha.com",
        "cc_email": None,
        "sender_email": SENDER_INBOX,
        "subject": "Re: Quick video idea for Muacha",
        "body": f"""Hi Muacha Team,

No worries at all about the delay—platform migrations can be a headache, and I really appreciate you circling back!

Here is a clear breakdown of everything you asked about so your team has full clarity:

1. Production Process (48–72 Hour Turnaround)
   - You share the hero product you'd like to feature (plus any key talking points or brand do's/don'ts), or I can propose 2–3 direct-response ad hooks for you.
   - I script and produce a ready-to-run vertical (9:16) UGC ad (15–35 seconds: scroll-stopping hook, product benefit/demo, social-proof angle, and clear CTA) and deliver clean MP4 files via Google Drive ready for Meta/TikTok Ads Manager.

2. Revision Policy
   - Every approved video includes 2 rounds of free revisions (caption/hook tweaks, pacing, voiceover tone, or CTA adjustments) delivered within 24–48 hours so everything aligns with Muacha's brand guidelines.

3. Usage Rights
   - Once you approve and license a video, Muacha receives 100% perpetual commercial and paid-ad usage rights across Meta, TikTok, YouTube Shorts, organic social, and your website—no recurring licensing fees, no whitelisting fees, and no expiration.
   - For our initial free test video, there is $0 upfront and zero obligation: if it isn't a fit, you don't pay anything and simply don't run it.

4. AI Disclosure & Platform Compliance
   - We follow Meta and TikTok's synthetic-media guidelines closely: we never use real people's likenesses without consent and avoid prohibited health/cosmetic claims.
   - Files are delivered clean (no third-party watermarks), giving Muacha full control to toggle Meta/TikTok's native AI-disclosure label in Ads Manager or add a subtle on-screen note if preferred by your brand policy.

Portfolio & Sample Work:
{PORTFOLIO_URL}

If everything sounds good, just let me know which Muacha product you'd like me to feature first (and any notes you want included), and I'll put together your free test video!

Best regards,

Shahid Hasan
Performance UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Replied to Muacha with full breakdown of production process, 2 free revisions, perpetual usage rights, and AI disclosure compliance + offered free test video.",
    },
    {
        "brand_name": "Le Saman Skincare",
        "match_keys": ["lesaman", "le saman"],
        "to_email": "hello@lesaman.com",
        "cc_email": None,
        "sender_email": SENDER_INBOX,
        "subject": "Re: Quick video idea for Le Saman Skincare",
        "body": f"""Hi Le Saman Team,

Awesome—thank you for the green light!

I'm pulling your product visuals directly from your Le Saman Skincare Instagram profile and getting started on a custom vertical (9:16) UGC video ad sample for you right now. I'll send the finished test video straight to this thread within the next 48 hours so your team can review it firsthand (completely free, $0 upfront).

Quick question before I lock the final cut: is there one specific hero product or skin concern you'd like me to spotlight first? If not, I'll pick your strongest visual bestseller from Instagram and build around that.

Talk soon!

Best regards,

Shahid Hasan
Performance UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "HOT LEAD: Le Saman requested a custom test video using IG product images! Confirmed starting now (48h delivery) and asked if they prefer a specific hero SKU.",
    },
    {
        "brand_name": "AMIRO Beauty",
        "match_keys": ["amiro", "amirobeauty"],
        "to_email": "collaboration@amirobeauty.com",
        "cc_email": "marketing@amirobeauty.com",
        "sender_email": SENDER_INBOX,
        "subject": "Quick UGC video ad idea for AMIRO Beauty (Referred by AMIRO Support)",
        "body": f"""Hi AMIRO Partnerships & Marketing Team,

Your support team pointed me to you regarding creative collaborations for AMIRO Beauty.

To keep it super clear: rather than traditional influencer posting, I produce direct-response AI UGC video ads engineered specifically for paid social (Meta & TikTok) to lower CPA and scale creative testing—meaning zero product shipping delays and fast 48–72 hour turnaround.

Portfolio & Sample Formats:
{PORTFOLIO_URL}

Here are 2 quick ad angles we'd love to build for AMIRO's facial beauty devices:
1. "Clinic-Grade Results at Home": Fast-paced hook contrasting $300/session med-spa visits with a 5-minute daily AMIRO at-home routine.
2. "The 14-Day Skin Firming Check-In": Authentic direct-to-camera storytelling focused on visible contour/glow benefits with clean product visuals and tight paid-social pacing.

I'd love to produce 1 custom test video for AMIRO completely free ($0 upfront, zero commitment). You review the finished cut—if your media buyers love it and want to run it, we can discuss licensing/ongoing creatives; if not, no obligation at all.

Which AMIRO hero device are you pushing hardest on paid social right now?

Best regards,

Shahid Hasan
Performance UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Sent direct UGC ad pitch to collaboration@amirobeauty.com (CC marketing@amirobeauty.com) per AMIRO Support referral.",
    },
    {
        "brand_name": "Botanique Paris",
        "match_keys": ["botanique", "skin report"],
        "to_email": "jessica.eelon@gmail.com",
        "cc_email": None,
        "sender_email": SENDER_INBOX,
        "subject": "Quick UGC video ad idea for Botanique Paris (Referred by Jackie)",
        "body": f"""Hi Jessica,

Jackie from the Botanique Paris team shared your email with me regarding marketing and creative collaborations.

Just to be clear upfront: rather than traditional influencer posts, I produce direct-response AI UGC video ads designed specifically for Meta and TikTok paid-social campaigns (fast 48–72 hour turnaround, zero product shipping needed, full commercial ad rights).

Portfolio & Sample Work:
{PORTFOLIO_URL}

I'd love to create 1 custom test video ad for Botanique Paris completely free ($0 upfront, zero obligation) so you can judge the quality firsthand. If you love the finished cut and want to test it in your ads, we can talk next steps; if not, no hard feelings at all.

Which Botanique Paris product would you most like to see tested in a fresh UGC ad angle?

Best regards,

Shahid Hasan
Performance UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Sent direct UGC ad pitch to Jessica (jessica.eelon@gmail.com) per Botanique Paris support referral.",
    },
]


def update_master_tracking_sheet(sent_items):
    if not TRACKING_SHEET.exists():
        return
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    with open(TRACKING_SHEET, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    for item in sent_items:
        matched = False
        for row in rows:
            hay = f"{row.get('Brand Name', '')} {row.get('Brand Email', '')} {row.get('Website Domain', '')}".lower()
            if any(k in hay for k in item["match_keys"]):
                row["Reply Received"] = "Yes"
                row["Reply Date"] = today_str
                existing = (row.get("Notes") or "").strip()
                row["Notes"] = f"{existing} | {item['notes']}".strip(" |")
                matched = True
        if not matched and fieldnames:
            new_row = {fn: "" for fn in fieldnames}
            new_row["Brand Name"] = item["brand_name"]
            new_row["Brand Email"] = item["to_email"]
            new_row["Outreach Sent"] = "Yes"
            new_row["Date Sent"] = today_str
            new_row["Sender Account"] = item["sender_email"]
            new_row["Reply Received"] = "Yes"
            new_row["Reply Date"] = today_str
            new_row["Notes"] = item["notes"]
            rows.append(new_row)

    with open(TRACKING_SHEET, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def main():
    sender = EmailSender()
    sent_items = []
    for i, item in enumerate(REPLIES, 1):
        logger.info(f"[{i}/{len(REPLIES)}] Sending to {item['brand_name']} -> {item['to_email']} (CC: {item['cc_email']}) from {item['sender_email']}")
        res = sender.send_email(
            to_email=item["to_email"],
            subject=item["subject"],
            body_text=item["body"],
            force=True,
            preferred_sender=item["sender_email"],
            cc=item["cc_email"],
            strict_sender=True,
            failover=False,
            email_type="inbound_reply",
        )
        if res.get("success"):
            logger.info(f"   ✅ Sent cleanly! Message-ID: {res.get('message_id')}")
            sent_items.append(item)
        else:
            logger.error(f"   ❌ Failed: {res.get('error')}")
        if i < len(REPLIES):
            time.sleep(6)

    if sent_items:
        update_master_tracking_sheet(sent_items)
        logger.info(f"📊 Updated {TRACKING_SHEET.name} for {len(sent_items)}/{len(REPLIES)} leads.")


if __name__ == "__main__":
    main()
