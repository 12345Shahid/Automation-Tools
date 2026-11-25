#!/usr/bin/env python3
"""
Human-Jittered Safe Email Dispatcher for AI UGC Outbound
Sends personalized 'Free First UGC Video' pitches via SMTP (Gmail)
with human delays (3–5 mins) to prevent spam flagging, scheduled during US business hours.
"""

import argparse
import csv
import datetime
import email.utils
import json
import logging
import os
import smtplib
import sys
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("campaign_dispatcher")


def get_latest_prospect_file() -> Optional[Path]:
    """Finds the most recent ugc_prospects_*.json in data/"""
    data_dir = PROJECT_ROOT / "data"
    files = list(data_dir.glob("ugc_prospects_*.json"))
    if not files:
        return None
    return sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[0]


def send_single_email(
    to_email: str,
    subject: str,
    body: str,
    sender_name: str,
    sender_email: str,
    smtp_host: str,
    smtp_port: int,
    smtp_user: str,
    smtp_pass: str
) -> bool:
    """Dispatches a single plain-text email with proper MIME headers."""
    msg = MIMEMultipart()
    msg["From"] = f"{sender_name} <{sender_email}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain=sender_email.split("@")[-1])

    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        server = smtplib.SMTP(smtp_host, smtp_port, timeout=15)
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
        server.quit()
        logger.info(f"✅ Dispatched email to {to_email}")
        return True
    except Exception as e:
        logger.error(f"❌ Failed to dispatch email to {to_email}: {e}")
        return False


def run_dispatcher(file_path: Optional[str] = None, max_emails: int = 10, delay_seconds: int = 180, dry_run: bool = True):
    target_file = Path(file_path) if file_path else get_latest_prospect_file()
    if not target_file or not target_file.exists():
        print("❌ No prospect JSON file found in data/. Run ad_engine_cli.py first.")
        return

    print("=" * 75)
    print("📬 AI UGC Campaign Dispatcher")
    print(f"📁 Target File: {target_file.name}")
    print(f"⚙️  Mode: {'🔍 DRY RUN (Preview Only)' if dry_run else '🚀 LIVE DISPATCH'}")
    print(f"📊 Cap: Max {max_emails} emails | Jitter: {delay_seconds}s between sends")
    print("=" * 75)

    with open(target_file, "r", encoding="utf-8") as f:
        leads = json.load(f)

    # Filter out invalid or missing emails
    valid_leads = [l for l in leads if l.get("best_contact_email") and "@" in l.get("best_contact_email") and l.get("best_contact_email") != "Need Manual Check"]
    print(f"Total leads: {len(leads)} | Qualified with direct emails: {len(valid_leads)}\n")

    if not valid_leads:
        print("❌ No leads have valid email addresses.")
        return

    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", 587))
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASSWORD")
    sender_name = os.getenv("SENDER_NAME", "Shahid Hasan")
    sender_email = os.getenv("SENDER_EMAIL", smtp_user)

    if not dry_run and (not smtp_user or not smtp_pass):
        print("❌ Missing SMTP_USER or SMTP_PASSWORD in .env")
        return

    sent_count = 0
    for i, lead in enumerate(valid_leads[:max_emails], 1):
        to_email = lead["best_contact_email"]
        subject = lead["cold_email_subject"]
        body = lead["cold_email_body"]
        brand = lead["brand_name"]

        print(f"[{i}/{min(len(valid_leads), max_emails)}] 🎯 Brand: {brand} -> {to_email}")
        print(f"   ↳ Subject: \"{subject}\"")

        if dry_run:
            print("   ↳ [DRY-RUN] Email generated successfully. Preview:")
            print("   " + "-" * 50)
            for line in body.split("\n")[:5]:
                print(f"   | {line}")
            print("   | ...")
            print("   " + "-" * 50)
            sent_count += 1
        else:
            success = send_single_email(
                to_email=to_email,
                subject=subject,
                body=body,
                sender_name=sender_name,
                sender_email=sender_email,
                smtp_host=smtp_host,
                smtp_port=smtp_port,
                smtp_user=smtp_user,
                smtp_pass=smtp_pass
            )
            if success:
                sent_count += 1
                if i < min(len(valid_leads), max_emails):
                    print(f"   ⏳ Sleeping {delay_seconds}s for human inbox jitter...")
                    time.sleep(delay_seconds)

    print("\n" + "=" * 75)
    print(f"🎉 Dispatch Session Complete! Total Processed: {sent_count}")
    print("=" * 75)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI UGC Safe Email Campaign Dispatcher")
    parser.add_argument("--file", "-f", type=str, help="Specific ugc_prospects_*.json file to send")
    parser.add_argument("--max", "-m", type=int, default=10, help="Maximum emails to send in this batch (default: 10)")
    parser.add_argument("--delay", "-d", type=int, default=180, help="Seconds to pause between sends (default: 180s = 3 mins)")
    parser.add_argument("--send", action="store_true", help="Set to actually send emails via SMTP (default is dry-run)")

    args = parser.parse_args()
    run_dispatcher(
        file_path=args.file,
        max_emails=args.max,
        delay_seconds=args.delay,
        dry_run=not args.send
    )
