#!/usr/bin/env python3
"""
Multi-Account Human-Jittered Safe Email Dispatcher & Automated Tracking Engine
Rotates across all 4 authenticated Gmail inboxes in round-robin fashion.
Saves every sent message, timestamp, and sender account directly into
the master Diptimai Tracking Spreadsheet (CSV).
"""

import argparse
import csv
import datetime
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.email_sender import EmailSender
from src.email_verifier import verify_email

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("campaign_dispatcher")

TRACKING_SHEET_PATH = PROJECT_ROOT / "data" / "ugc_tracking_sheet.csv"
TRACKING_COLUMNS = [
    "Brand Name",
    "Brand Email",
    "Website Domain",
    "Product Name",
    "Outreach Sent",
    "Date Sent",
    "Sender Account",
    "Reply Received",
    "Reply Date",
    "Sample Video Sent",
    "Deal Closed",
    "Deal Value ($)",
    "Notes"
]


PUBLIC_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com",
    "yahoo.com", "yahoo.co.uk", "yahoo.com.au", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com"
}


def _norm_domain(dom: str) -> str:
    d = (dom or "").strip().lower()
    return d[4:] if d.startswith("www.") else d


def load_sent_domains() -> set:
    """Reads previously contacted website/corporate domains from tracking sheet and history JSON."""
    domains = set()
    if TRACKING_SHEET_PATH.exists():
        try:
            with open(TRACKING_SHEET_PATH, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row.get("Outreach Sent") == "Yes":
                        dom = _norm_domain(row.get("Website Domain") or "")
                        if dom and dom not in {"play.google.com", "apps.apple.com", "linktr.ee"}:
                            domains.add(dom)
                        em = (row.get("Brand Email") or "").strip().lower()
                        if "@" in em:
                            ed = _norm_domain(em.split("@", 1)[1])
                            if ed and ed not in PUBLIC_EMAIL_DOMAINS:
                                domains.add(ed)
        except Exception as e:
            logger.debug(f"Error reading sent domains from CSV: {e}")

    history_path = PROJECT_ROOT / "data" / "email_sent_history.json"
    if history_path.exists():
        try:
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
                for h in history:
                    if h.get("status") == "sent" and h.get("to"):
                        to = h["to"].strip().lower()
                        if "@" in to:
                            ed = _norm_domain(to.split("@", 1)[1])
                            if ed and ed not in PUBLIC_EMAIL_DOMAINS:
                                domains.add(ed)
        except Exception as e:
            logger.debug(f"Error reading sent domains from history JSON: {e}")
    return domains


def load_sent_emails() -> set:
    """Reads the master tracking sheet and sent history JSON to prevent emailing the same brand twice."""
    sent = set()
    if TRACKING_SHEET_PATH.exists():
        try:
            with open(TRACKING_SHEET_PATH, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row.get("Outreach Sent") == "Yes" and row.get("Brand Email"):
                        sent.add(row["Brand Email"].strip().lower())
        except Exception as e:
            logger.debug(f"Error reading sent emails from CSV: {e}")

    history_path = PROJECT_ROOT / "data" / "email_sent_history.json"
    if history_path.exists():
        try:
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
                for h in history:
                    if h.get("status") == "sent" and h.get("to"):
                        sent.add(h["to"].strip().lower())
        except Exception as e:
            logger.debug(f"Error reading sent emails from history JSON: {e}")
    return sent


def append_to_tracking_sheet(record: Dict[str, Any]):
    """Appends or updates a lead row in the master tracking CSV."""
    file_exists = TRACKING_SHEET_PATH.exists()
    os.makedirs(TRACKING_SHEET_PATH.parent, exist_ok=True)
    with open(TRACKING_SHEET_PATH, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=TRACKING_COLUMNS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(record)


def get_latest_prospect_file() -> Optional[Path]:
    """Finds the most recent prospect file, prioritizing the 100-lead scheduled file."""
    scheduled_100 = PROJECT_ROOT / "data" / "ugc_prospects_100_scheduled.json"
    if scheduled_100.exists():
        return scheduled_100
    data_dir = PROJECT_ROOT / "data"
    files = list(data_dir.glob("ugc_prospects_*.json"))
    if not files:
        return None
    return sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[0]


def run_dispatcher(
    file_path: Optional[str] = None,
    max_emails: int = 10,
    delay_seconds: int = 180,
    dry_run: bool = True,
    slot_filter: Optional[Any] = None
):
    target_file = Path(file_path) if file_path else get_latest_prospect_file()
    if not target_file or not target_file.exists():
        print("❌ No prospect JSON file found in data/. Run ad_engine_cli.py first.")
        return

    email_sender = EmailSender()
    active_senders = email_sender.get_available_senders()

    print("=" * 80)
    print("📬 AI UGC Multi-Inbox Campaign Dispatcher & Tracking Engine")
    print(f"📁 Source Prospects: {target_file.name}")
    print(f"📊 Master Tracking Sheet: {TRACKING_SHEET_PATH.name}")
    print(f"⚙️  Mode: {'🔍 DRY RUN (Preview Only)' if dry_run else '🚀 LIVE DISPATCH'}")
    if slot_filter:
        print(f"📍 Slot Filter: Slot {slot_filter}")
    print(f"🔄 Active Sender Pool: {len(active_senders)} Gmail Inboxes (Safe Round-Robin Rotation)")
    for s in active_senders:
        print(f"   ↳ ✉️  {s['email']} (Daily limit: {s.get('daily_limit', 35)})")
    print(f"⏱️  Pacing: Max {max_emails} emails | Jitter: {delay_seconds}s delay between sends")
    print("=" * 80)

    with open(target_file, "r", encoding="utf-8") as f:
        leads = json.load(f)

    sent_emails = load_sent_emails()
    sent_domains = load_sent_domains()
    seen_in_batch = set()
    seen_domains_in_batch = set()
    valid_leads = []

    target_slots = [s.strip() for s in str(slot_filter).split(",")] if slot_filter else []

    for l in leads:
        email = (l.get("best_contact_email") or "").strip().lower()
        dom = _norm_domain(l.get("website_domain") or "")
        em_dom = _norm_domain(email.split("@", 1)[1]) if "@" in email else ""
        if not email or "@" not in email or email == "need manual check":
            continue
        if email in sent_emails or email in seen_in_batch:
            continue
        if dom and dom not in {"play.google.com", "apps.apple.com", "linktr.ee"} and (dom in sent_domains or dom in seen_domains_in_batch):
            continue
        if em_dom and em_dom not in PUBLIC_EMAIL_DOMAINS and (em_dom in sent_domains or em_dom in seen_domains_in_batch):
            continue

        # Apply slot filtering if requested
        if target_slots:
            slot_name = l.get("schedule", {}).get("region_slot", "").lower()
            if not any(f"slot {ts}" in slot_name for ts in target_slots):
                continue

        seen_in_batch.add(email)
        if dom and dom not in {"play.google.com", "apps.apple.com", "linktr.ee"}:
            seen_domains_in_batch.add(dom)
        if em_dom and em_dom not in PUBLIC_EMAIL_DOMAINS:
            seen_domains_in_batch.add(em_dom)
        valid_leads.append(l)

    # Smart Time-Aligned Sequencing for Combined Slots 2 & 3
    if "2" in target_slots and "3" in target_slots:
        slot2_leads = [l for l in valid_leads if "slot 2" in l.get("schedule", {}).get("region_slot", "").lower()]
        slot3_leads = [l for l in valid_leads if "slot 3" in l.get("schedule", {}).get("region_slot", "").lower()]
        other_leads = [l for l in valid_leads if l not in slot2_leads and l not in slot3_leads]
        valid_leads = slot2_leads[:20] + slot3_leads + slot2_leads[20:] + other_leads

    filter_info = f" in Slot {slot_filter}" if slot_filter else ""
    print(f"Total leads: {len(leads)} | Already contacted: {len(sent_emails)} | Unique fresh{filter_info} to send: {len(valid_leads)}\n")

    if not valid_leads:
        print(f"ℹ️ No qualified leads found{filter_info}. Check tracking sheet or select another slot.")
        return

    sent_count = 0
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    for i, lead in enumerate(valid_leads[:max_emails], 1):
        raw_to_email = lead["best_contact_email"]
        subject = lead["cold_email_subject"]
        body = lead["cold_email_body"]
        brand = lead["brand_name"]
        product = lead.get("product_name", "")
        domain = lead.get("website_domain", "")

        # Real-time DNS MX & Syntax pre-send verification gate
        is_valid, reason, to_email = verify_email(raw_to_email)
        if not is_valid:
            print(f"[{i}/{min(len(valid_leads), max_emails)}] ⚠️ REJECTED {brand} ({raw_to_email}): {reason}. Skipping to protect sender reputation.")
            continue

        # Peek the next sender in round-robin pool
        next_sender = email_sender.get_next_sender()
        sender_email = next_sender["email"] if next_sender else "default"

        print(f"[{i}/{min(len(valid_leads), max_emails)}] 🎯 Brand: {brand} -> {to_email}")
        print(f"   ↳ 📤 Sending From: {sender_email}")
        print(f"   ↳ 📝 Subject: \"{subject}\"")

        if dry_run:
            print("   ↳ [DRY-RUN PREVIEW] Ready to send. Body snippet:")
            print("   " + "-" * 50)
            for line in body.split("\n")[:4]:
                print(f"   | {line}")
            print("   | ...")
            print("   " + "-" * 50)
            sent_count += 1
        else:
            res = email_sender.send_email(
                to_email=to_email,
                subject=subject,
                body_text=body,
                force=True,
                preferred_sender=sender_email
            )
            if res.get("success"):
                sent_count += 1
                actual_sender = res.get("sender_email") or sender_email
                sent_emails.add(to_email.strip().lower())
                print(f"   ↳ ✅ Successfully dispatched from: {actual_sender}")

                # Automatically record into the Diptimai Master Tracking Sheet
                tracking_entry = {
                    "Brand Name": brand,
                    "Brand Email": to_email,
                    "Website Domain": domain,
                    "Product Name": product,
                    "Outreach Sent": "Yes",
                    "Date Sent": now_str,
                    "Sender Account": actual_sender,
                    "Reply Received": "No",
                    "Reply Date": "",
                    "Sample Video Sent": "No",
                    "Deal Closed": "No",
                    "Deal Value ($)": "",
                    "Notes": f"Ad ID: {lead.get('ad_id', '')} | Media: {lead.get('media_type', '')}"
                }
                append_to_tracking_sheet(tracking_entry)
                print(f"   ↳ 📝 Logged to {TRACKING_SHEET_PATH.name}")

                if i < min(len(valid_leads), max_emails):
                    print(f"   ⏳ Sleeping {delay_seconds}s for human inbox jitter...")
                    time.sleep(delay_seconds)
            else:
                print(f"   ↳ ❌ Send failed: {res.get('error')}")

    print("\n" + "=" * 80)
    print(f"🎉 Session Complete! Processed: {sent_count} emails across {len(active_senders)} inboxes.")
    print(f"📊 Master Tracking Sheet: file://{TRACKING_SHEET_PATH}")
    print("=" * 80)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI UGC Multi-Account Safe Email Campaign Dispatcher")
    parser.add_argument("--file", "-f", type=str, help="Specific ugc_prospects_*.json file to send")
    parser.add_argument("--max", "-m", type=int, default=10, help="Maximum emails to send in this batch (default: 10)")
    parser.add_argument("--delay", "-d", type=int, default=180, help="Seconds to pause between sends (default: 180s = 3 mins)")
    parser.add_argument("--slot", "-s", type=str, help="Target specific timezone slot or slots (e.g., '2' or '2,3')")
    parser.add_argument("--send", action="store_true", help="Set to actually send emails via SMTP (default is dry-run preview)")

    args = parser.parse_args()
    run_dispatcher(
        file_path=args.file,
        max_emails=args.max,
        delay_seconds=args.delay,
        dry_run=not args.send,
        slot_filter=args.slot
    )
