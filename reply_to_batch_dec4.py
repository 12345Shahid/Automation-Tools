#!/usr/bin/env python3
"""
reply_to_batch_dec4.py

Replies to the 3 inbound emails from Dec 3-4:
1. Azuna -> direct to cfrancis@azunafresh.com (NO CC to support auto-responder) via shahidhasanpollob@gmail.com
2. Auna Beauty -> support@aunabeauty.com via pshahidhasan@gmail.com
3. LiveSimply -> contact@livesimply.store via s.hasan.p.369@gmail.com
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
logger = logging.getLogger("inbound_replier_dec4")

TRACKING_SHEET = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
PORTFOLIO_URL = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link"

REPLIES = [
    {
        "brand_name": "Azuna",
        "match_keys": ["azuna", "azunafresh"],
        "to_email": "cfrancis@azunafresh.com",
        "cc_email": None,
        "sender_email": "shahidhasanpollob@gmail.com",
        "subject": "Re: Quick video idea for Azuna - UGC Media Kit & Sample Concepts",
        "body": f"""Hi Cassandra,

Your customer support team directed me to connect with you directly regarding creator collaborations and UGC ad creatives for Azuna (reaching out 1-on-1 here without the support inbox CC'd so it stays tidy!).

I produce direct-response UGC video ads engineered to lower CPA on Meta and TikTok for clean home and wellness brands.

📁 Portfolio & Sample Formats:
👉 {PORTFOLIO_URL}

Here are 2 rapid hook concepts we'd love to produce for Azuna's Whole-Home Odor Eliminator Gel:
1. "Why Candles & Sprays Only Hide The Smell": A fast-paced comparison showing typical chemical sprays masking odors for 10 minutes vs. Azuna’s Australian tea tree oil gel actively neutralizing musty rooms, closets, and pet spaces 24/7.
2. "The 30-Second Kitchen & Trash Reset": A relatable everyday home tour showing effortless, long-lasting freshness without synthetic fragrance headaches.

We would love to build 1 custom test video for Azuna completely free—$0 upfront and zero commitment. If your marketing team loves the final cut and wants to test it in paid social, you can license it; if not, you keep the concept with no obligation.

Would you be open to me sending over a free test concept for your Whole-Home Starter Kit?

Best regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Sent clean 1-on-1 follow-up directly to Cassandra Francis (cfrancis@azunafresh.com) without triggering support auto-responder."
    },
    {
        "brand_name": "Auna Beauty",
        "match_keys": ["auna", "aunabeauty"],
        "to_email": "support@aunabeauty.com",
        "cc_email": None,
        "sender_email": "pshahidhasan@gmail.com",
        "subject": "Re: Quick video idea for Auna Beauty - Proposed Product & Video Outline",
        "body": f"""Hi Sophie,

Thank you so much for being transparent and considerate—I really appreciate you looking out for my time so we wait for a confirmed product direction before filming!

If you happen to know the direct email address (e.g. a PR, marketing, or partnerships inbox) for your brand/marketing team, I would be grateful if you could share it. If customer care doesn't have an external marketing email to share, no worries at all—I won't take up any more of your support queue.

Thank you again for all your help, Sophie!

Warm regards,

Shahid Hasan
AI UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Thanked Sophie gracefully and asked if a PR/marketing inbox is available to share."
    },
    {
        "brand_name": "LiveSimply",
        "match_keys": ["livesimply"],
        "to_email": "contact@livesimply.store",
        "cc_email": None,
        "sender_email": "s.hasan.p.369@gmail.com",
        "subject": "Re: Quick video idea for LiveSimply",
        "body": f"""Hi Lucy,

Honestly, I completely agree with you—95% of raw, one-click AI avatar videos (including unedited Higgsfield generations) look plastic, robotic, and fall straight into "AI slop." Customers scroll past those immediately.

That’s actually why we don't rely on generic talking-head AI avatars for brands like LiveSimply. For luxury-inspired Extrait de Parfum, ads convert on sensory storytelling, pacing, and sharp direct-response hooks (like "Why I stopped paying $300 for designer bottles that fade by lunch") paired with clean visual B-roll, mist/bottle shots, and natural voiceover—so viewers focus on the scent experience and value rather than spotting AI artifacts.

Since seeing beats debating: let me produce 1 custom test ad specifically for one of your signature LiveSimply Extrait de Parfums completely free ($0 upfront, zero obligation).

Look at the actual finished video for your own brand—and if it still feels like "AI slop" to you, tell me honestly and we walk away, no hard feelings. If it looks sharp enough to beat your current CPM/CPA in a $20 Meta test, then we can talk.

Which LiveSimply fragrance is your #1 seller right now if I build a free sample concept for you?

Best,

Shahid Hasan
Performance UGC Video Creator
Portfolio: {PORTFOLIO_URL}
""",
        "notes": "Lucy W pushed back saying Higgsfield/AI looks like AI slop. Validated her point, pivoted to bespoke B-roll/hook storytelling for Extrait de Parfum, offered 1 free custom test video as proof."
    }
]


def update_master_tracking_sheet(sent_items):
    if not TRACKING_SHEET.exists():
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
                    if item["brand_name"] == "LiveSimply":
                        r["Deal Closed"] = "Objection Handled"
                    else:
                        r["Deal Closed"] = "In Negotiation"
                    r["Notes"] = item["notes"]
            rows.append(r)

    with open(TRACKING_SHEET, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"✅ Tracking sheet updated at {TRACKING_SHEET}")


def main():
    email_sender = EmailSender()
    sent_success = []
    for item in REPLIES:
        print(f"📤 Sending to {item['brand_name']} ({item['to_email']}) via {item['sender_email']}...")
        res = email_sender.send_email(
            to_email=item["to_email"],
            subject=item["subject"],
            body_text=item["body"],
            force=True,
            preferred_sender=item["sender_email"],
            cc=item["cc_email"]
        )
        if res.get("success"):
            print(f"   ✅ SENT to {item['to_email']}")
            sent_success.append(item)
        else:
            print(f"   ❌ FAILED: {res.get('error')}")

    update_master_tracking_sheet(sent_success)


if __name__ == "__main__":
    main()
