#!/usr/bin/env python3
"""
Automated Campaign Reply Tracker & Dashboard
Reads data/ugc_tracking_sheet.csv and checks Gmail inbox for incoming brand replies.
Automatically updates Reply Received status, reply dates, and revenue metrics.
"""

import argparse
import csv
import datetime
import email
from email.header import decode_header
import imaplib
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("track_replies")

TRACKING_SHEET_PATH = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
SENDERS_FILE_PATH = PROJECT_ROOT / "data" / "smtp_senders.json"


def get_inbox_accounts() -> List[Dict[str, str]]:
    """Loads active email accounts for IMAP inbox reply checking."""
    if SENDERS_FILE_PATH.exists():
        try:
            with open(SENDERS_FILE_PATH, "r", encoding="utf-8") as f:
                senders = json.load(f)
                if isinstance(senders, list) and len(senders) > 0:
                    return [s for s in senders if s.get("active", True)]
        except Exception:
            pass

    user = os.getenv("SMTP_USER")
    password = (os.getenv("SMTP_PASSWORD") or "").replace(" ", "")
    if user and password:
        return [{
            "email": user,
            "password": password,
            "imap_host": os.getenv("IMAP_HOST", "imap.gmail.com"),
            "imap_port": int(os.getenv("IMAP_PORT", 993))
        }]
    return []


def decode_str(val: Optional[str]) -> str:
    if not val:
        return ""
    try:
        parts = decode_header(val)
        res = []
        for p, enc in parts:
            if isinstance(p, bytes):
                res.append(p.decode(enc or "utf-8", errors="replace"))
            else:
                res.append(str(p))
        return "".join(res)
    except Exception:
        return str(val)


def check_inbox_replies(tracked_emails: List[str]) -> Dict[str, Dict[str, str]]:
    """Checks all active Gmail inboxes for incoming messages from contacted brands."""
    accounts = get_inbox_accounts()
    if not accounts:
        logger.warning("No email accounts configured for IMAP inbox checking.")
        return {}

    replies = {}

    for acc in accounts:
        user = acc.get("email")
        password = acc.get("password", "").replace(" ", "")
        host = acc.get("imap_host") or os.getenv("IMAP_HOST", "imap.gmail.com")
        port = int(acc.get("imap_port") or os.getenv("IMAP_PORT", 993))

        if not user or not password:
            continue

        try:
            mail = imaplib.IMAP4_SSL(host, port, timeout=15)
            mail.login(user, password)
            mail.select("INBOX")

            for target_email in tracked_emails:
                target_lower = target_email.lower().strip()
                if target_lower in replies:
                    continue

                domain = target_email.split("@")[-1].lower() if "@" in target_email else ""
                typ, data = mail.search(None, f'(FROM "{target_email}")')
                if not data or not data[0]:
                    if domain:
                        typ, data = mail.search(None, f'(FROM "@{domain}")')

                if data and data[0]:
                    msg_ids = data[0].split()
                    latest_id = msg_ids[-1]
                    t, msg_data = mail.fetch(latest_id, "(RFC822)")
                    for response_part in msg_data:
                        if isinstance(response_part, tuple):
                            msg = email.message_from_bytes(response_part[1])
                            subject = decode_str(msg.get("Subject"))
                            from_addr = decode_str(msg.get("From"))
                            date_str = msg.get("Date", "")
                            
                            body_snippet = ""
                            if msg.is_multipart():
                                for part in msg.walk():
                                    if part.get_content_type() == "text/plain":
                                        body_snippet = part.get_payload(decode=True).decode(errors="replace")[:120]
                                        break
                            else:
                                body_snippet = msg.get_payload(decode=True).decode(errors="replace")[:120]

                            clean_snippet = body_snippet.replace("\n", " ").strip()
                            replies[target_lower] = {
                                "date": date_str[:16],
                                "snippet": clean_snippet,
                                "subject": subject,
                                "received_in": user
                            }
            mail.close()
            mail.logout()
        except Exception as e:
            logger.debug(f"IMAP check error on {user}: {e}")

    return replies


def sync_tracking_sheet(live_check: bool = True):
    if not TRACKING_SHEET_PATH.exists():
        print(f"❌ No tracking sheet found at {TRACKING_SHEET_PATH}. Run send_ugc_campaign.py first.")
        return

    rows = []
    with open(TRACKING_SHEET_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        for r in reader:
            rows.append(r)

    print("=" * 80)
    print("📊 AI UGC Outreach Tracking Dashboard (Diptimai Playbook)")
    print(f"📁 Tracking Sheet: file://{TRACKING_SHEET_PATH}")
    print("=" * 80)

    pending_leads = [r["Brand Email"].strip().lower() for r in rows if r.get("Brand Email") and r.get("Reply Received") != "Yes"]
    
    if live_check and pending_leads:
        print(f"🔍 Checking Gmail for replies from {len(pending_leads)} contacted brands...")
        found_replies = check_inbox_replies(pending_leads)
        
        updated_count = 0
        for r in rows:
            em = r.get("Brand Email", "").strip().lower()
            if em in found_replies:
                rep = found_replies[em]
                r["Reply Received"] = "Yes"
                r["Reply Date"] = rep["date"]
                r["Notes"] = f"Reply: {rep['snippet']}"
                updated_count += 1
                print(f"   🎉 NEW REPLY DETECTED! [{r['Brand Name']}] -> \"{rep['snippet'][:60]}...\"")

        if updated_count > 0:
            with open(TRACKING_SHEET_PATH, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            print(f"✅ Successfully updated {updated_count} records in {TRACKING_SHEET_PATH.name}!")

    # Summary Statistics
    total_contacted = len(rows)
    replies_count = sum(1 for r in rows if r.get("Reply Received") == "Yes")
    deals_closed = sum(1 for r in rows if r.get("Deal Closed") == "Yes")
    total_revenue = sum(float(r.get("Deal Value ($)") or 0) for r in rows if r.get("Deal Value ($)"))

    print("\n📈 Pipeline Performance Metrics:")
    print(f"   • Total Brands Contacted:  {total_contacted}")
    print(f"   • Replies Received:        {replies_count} ({ (replies_count/total_contacted*100) if total_contacted else 0:.1f}% Response Rate)")
    print(f"   • Deals Closed:            {deals_closed}")
    print(f"   • Total Revenue Earned:    ${total_revenue:,.2f}")
    print("-" * 80)

    if rows:
        print(f"{'Brand Name':<25} | {'Brand Email':<30} | {'Sent':<5} | {'Replied':<8} | {'Deal':<5}")
        print("-" * 80)
        for r in rows[:15]:
            print(f"{r['Brand Name'][:24]:<25} | {r['Brand Email'][:29]:<30} | {r['Outreach Sent']:<5} | {r['Reply Received']:<8} | {r['Deal Closed']:<5}")
        if len(rows) > 15:
            print(f"... and {len(rows) - 15} more rows in CSV.")

    print("=" * 80)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI UGC Campaign Reply Tracker")
    parser.add_argument("--no-check", action="store_true", help="Display stats without connecting to IMAP")
    args = parser.parse_args()
    sync_tracking_sheet(live_check=not args.no_check)
