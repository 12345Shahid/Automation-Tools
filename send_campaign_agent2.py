#!/usr/bin/env python3
"""
Agent 2: Multi-Account Safe Email Campaign Dispatcher & Tracking Engine
Operates completely independently from Agent 1.
Rotates between:
  1. muhaiminhasan2233@gmail.com
  2. create.contact.369@gmail.com
Maintains its own isolated tracking sheet, history file, and prospect queue.
"""

import argparse
import csv
import datetime
import json
import logging
import os
import random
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
from src.lead_prefilter import LeadDedupeStore, check_domain_live_mx, validate_email_syntax_strict
from src.reoon_verifier import get_reoon_rotator
from mishkah_followup_engine import record_initial_send, STATE_FILE as FOLLOWUP_STATE_FILE
from mishkah_templates import build_localized_pitch
from mishkah_ai_helper import ai_personalize_tourist_pitch

PRIORITY_TOURIST_COUNTRIES = {"malaysia", "thailand", "maldives"}
ALLOWED_MY_GOV_HINTS = (
    "masjid", "islam", "jawi", "jais", "jaim", "jaik", "jheaipp", "jheains",
    "mainpp", "maim", "muis", "maij", "maidam", "mssaas", "jakim",
)
ALLOWED_MV_GOV_DOMAINS = {
    "islamicaffairs.gov.mv", "malecity.gov.mv", "adducity.gov.mv",
    "fuvahmulah.gov.mv", "maafushi.gov.mv", "kulhudhuffushicity.gov.mv",
    "ukulhas.gov.mv", "dhigurah.gov.mv", "thulusdhoo.gov.mv", "rasdhoo.gov.mv",
    "gulhi.gov.mv", "dhangethi.gov.mv", "huraa.gov.mv", "naifaru.gov.mv",
    "maamigili.gov.mv", "fonadhoo.gov.mv", "vilufushi.gov.mv", "eydhafushi.gov.mv",
    "mathiveri.gov.mv", "feridhoo.gov.mv", "fulhadhoo.gov.mv", "goidhoo.gov.mv",
    "kudahuvadhoo.gov.mv", "dhiffushi.gov.mv", "guraidhoo.gov.mv", "thoddoo.gov.mv",
    "fulidhoo.gov.mv", "dharavandhoo.gov.mv", "hangnaameedhoo.gov.mv",
    "himmafushi.gov.mv", "omadhoo.gov.mv", "keyodhoo.gov.mv", "felidhoo.gov.mv",
    "thinadhoo.gov.mv", "thinadhoocity.gov.mv", "gan.gov.mv", "mahibadhoo.gov.mv",
    "velidhoo.gov.mv", "ungoofaru.gov.mv", "manadhoo.gov.mv", "nilandhoo.gov.mv",
    "veymandoo.gov.mv", "villingili.gov.mv", "bodufolhudhoo.gov.mv", "aamaalhos.gov.mv",
    "kamadhoo.gov.mv", "kendhoo.gov.mv", "kudarikilu.gov.mv", "fenfushi.gov.mv",
    "meedhoo.gov.mv", "bodufulhadhoo.gov.mv",
}


def _is_allowed_mosque_gov(dom: str) -> bool:
    d = _norm_domain(dom)
    if not d:
        return False
    if d.endswith(".gov.my") and any(h in d for h in ALLOWED_MY_GOV_HINTS):
        return True
    return d in ALLOWED_MV_GOV_DOMAINS or any(d.endswith("." + a) for a in ALLOWED_MV_GOV_DOMAINS)

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] [agent2_dispatcher]: %(message)s")
logger = logging.getLogger("agent2_dispatcher")

DATA_DIR = PROJECT_ROOT / "data"
SENDERS_FILE = DATA_DIR / "smtp_senders_agent2.json"
HISTORY_FILE = DATA_DIR / "email_sent_history_agent2.json"
TRACKING_SHEET_PATH = DATA_DIR / "ugc_tracking_sheet_agent2.csv"
DEFAULT_PROSPECTS_FILE = DATA_DIR / "ugc_prospects_agent2.json"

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
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.co.uk",
    "live.com", "live.co.uk", "yahoo.com", "yahoo.co.uk", "yahoo.com.au",
    "yahoo.ca", "yahoo.com.my", "yahoo.com.sg", "yahoo.co.id", "ymail.com",
    "rocketmail.com", "hotmail.my", "hotmail.sg", "hotmail.es", "hotmail.fr",
    "hotmail.de", "outlook.my", "outlook.sg", "outlook.co.th", "outlook.co",
    "singnet.com.sg", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
    "btinternet.com", "sky.com", "gmx.de", "web.de", "t-online.de", "orange.fr",
    "free.fr", "wanadoo.fr", "laposte.net", "mail.com",
}


def _norm_domain(dom: str) -> str:
    d = (dom or "").strip().lower()
    return d[4:] if d.startswith("www.") else d


def load_sent_domains() -> set:
    """Reads Agent 2 tracking sheet and sent history JSON to prevent contacting the same mosque domain twice."""
    domains = set()
    if TRACKING_SHEET_PATH.exists():
        try:
            with open(TRACKING_SHEET_PATH, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row.get("Outreach Sent") == "Yes":
                        dom = _norm_domain(row.get("Website Domain") or "")
                        if dom:
                            domains.add(dom)
                        em = (row.get("Brand Email") or "").strip().lower()
                        if "@" in em:
                            ed = _norm_domain(em.split("@", 1)[1])
                            if ed and ed not in PUBLIC_EMAIL_DOMAINS:
                                domains.add(ed)
        except Exception as e:
            logger.debug(f"Error reading Agent 2 sent domains from CSV: {e}")

    if HISTORY_FILE.exists():
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                history = json.load(f)
                for h in history:
                    if h.get("status") == "sent" and h.get("to"):
                        to = h["to"].strip().lower()
                        if "@" in to:
                            ed = _norm_domain(to.split("@", 1)[1])
                            if ed and ed not in PUBLIC_EMAIL_DOMAINS:
                                domains.add(ed)
        except Exception as e:
            logger.debug(f"Error reading Agent 2 sent domains from history JSON: {e}")
    if FOLLOWUP_STATE_FILE.exists():
        try:
            st = json.loads(FOLLOWUP_STATE_FILE.read_text(encoding="utf-8"))
            for em, rec in st.get("records", {}).items():
                dom = _norm_domain(rec.get("domain") or "")
                if dom and dom not in PUBLIC_EMAIL_DOMAINS:
                    domains.add(dom)
                if "@" in em:
                    ed = _norm_domain(em.split("@", 1)[1])
                    if ed and ed not in PUBLIC_EMAIL_DOMAINS:
                        domains.add(ed)
        except Exception as e:
            logger.debug(f"Error reading Agent 2 sent domains from followup state: {e}")
    return domains


def load_sent_emails() -> set:
    """Reads Agent 2 tracking sheet, history JSON, and follow-up state to prevent emailing the same recipient twice."""
    sent = set()
    if TRACKING_SHEET_PATH.exists():
        try:
            with open(TRACKING_SHEET_PATH, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row.get("Outreach Sent") == "Yes" and row.get("Brand Email"):
                        sent.add(row["Brand Email"].strip().lower())
        except Exception as e:
            logger.debug(f"Error reading Agent 2 sent emails from CSV: {e}")

    if HISTORY_FILE.exists():
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                history = json.load(f)
                for h in history:
                    if h.get("status") == "sent" and h.get("to"):
                        sent.add(h["to"].strip().lower())
        except Exception as e:
            logger.debug(f"Error reading Agent 2 sent emails from history JSON: {e}")

    if FOLLOWUP_STATE_FILE.exists():
        try:
            st = json.loads(FOLLOWUP_STATE_FILE.read_text(encoding="utf-8"))
            for em in st.get("records", {}).keys():
                if em:
                    sent.add(em.strip().lower())
        except Exception as e:
            logger.debug(f"Error reading Agent 2 sent emails from followup state: {e}")
    return sent


def append_to_tracking_sheet(record: Dict[str, Any]):
    """Appends a lead row in the Agent 2 tracking CSV."""
    file_exists = TRACKING_SHEET_PATH.exists()
    os.makedirs(TRACKING_SHEET_PATH.parent, exist_ok=True)
    with open(TRACKING_SHEET_PATH, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=TRACKING_COLUMNS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(record)


def get_agent2_prospect_file() -> Optional[Path]:
    """Finds the Agent 2 prospect target file."""
    if DEFAULT_PROSPECTS_FILE.exists():
        return DEFAULT_PROSPECTS_FILE
    files = list(DATA_DIR.glob("ugc_prospects_agent2*.json"))
    if files:
        return sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[0]
    return None


def run_dispatcher(
    file_path: Optional[str] = None,
    max_emails: int = 10,
    delay_seconds: int = 180,
    dry_run: bool = True,
    slot_filter: Optional[Any] = None,
    allow_overflow: bool = False,
):
    target_file = Path(file_path) if file_path else get_agent2_prospect_file()
    if not target_file or not target_file.exists():
        print(f"❌ No Agent 2 prospect JSON file found at {target_file}. Please stage prospects in {DEFAULT_PROSPECTS_FILE.name}.")
        return

    email_sender = EmailSender(
        senders_file=SENDERS_FILE,
        history_file=HISTORY_FILE
    )
    active_senders = email_sender.get_available_senders()

    print("=" * 80)
    print("🚀 AGENT 2: Multi-Inbox Campaign Dispatcher & Tracking Engine")
    print(f"📁 Source Prospects: {target_file.name}")
    print(f"📊 Dedicated Tracking Sheet: {TRACKING_SHEET_PATH.name}")
    print(f"⚙️  Mode: {'🔍 DRY RUN (Preview Only)' if dry_run else '🚀 LIVE DISPATCH'}")
    if slot_filter:
        print(f"📍 Slot Filter: Slot {slot_filter}")
    print(f"🔄 Active Sender Pool: {len(active_senders)} Inboxes (Isolated Round-Robin Rotation)")
    for s in active_senders:
        print(f"   ↳ ✉️  {s['email']} (Daily limit: {s.get('daily_limit', 35)})")
    print(f"⏱️  Pacing: Max {max_emails} emails | Delay: {delay_seconds}s between sends")
    print("=" * 80)

    with open(target_file, "r", encoding="utf-8") as f:
        leads = json.load(f)

    dedupe_store = LeadDedupeStore()
    dedupe_store.sync_historical_records()
    reoon = get_reoon_rotator()
    if not dry_run and reoon.keys:
        r_sum = reoon.sync_balances()
        print(
            f"🔐 Reoon Power Mode Gate: {r_sum['active_keys']}/{r_sum['configured_keys']} active keys | "
            f"Free Daily Credits Available: {r_sum['remaining_daily_credits']} (Send ONLY to safe/valid)"
        )
    sent_emails = load_sent_emails()
    sent_domains = load_sent_domains()
    seen_in_batch = set()
    seen_domains_in_batch = set()
    valid_leads = []
    overflow_leads = []

    target_slots = [s.strip() for s in str(slot_filter).split(",")] if slot_filter else []

    for l in leads:
        email = (l.get("best_contact_email") or "").strip().lower()
        dom = _norm_domain(l.get("website_domain") or "")
        em_dom = _norm_domain(email.split("@", 1)[1]) if "@" in email else ""
        if not email or "@" not in email or email == "need manual check":
            continue
        # Anti-bounce gate: drop legacy unverified directory-only freemails that lack a live mosque website
        if not l.get("prefilter_verified") and not dom and em_dom in PUBLIC_EMAIL_DOMAINS:
            continue
        if dedupe_store.is_email_blocked_or_sent(email):
            continue
        if dom and dom not in PUBLIC_EMAIL_DOMAINS and dedupe_store.is_domain_blocked_or_sent(dom):
            continue
        # Hard safety gate: never dispatch to US, Hong Kong (handled locally), or placeholder/tour/AV vendor domains
        country_low = (l.get("country") or "").strip().lower()
        city_low = (l.get("city") or "").strip().lower()
        addr_low = (l.get("address") or "").strip().lower()
        title_low = (l.get("brand_name") or "").strip().lower()
        if country_low in ("hong kong", "hongkong", "hk", "usa", "united states", "us") or "hong kong" in city_low or "hong kong" in addr_low:
            continue
        if dom.endswith((".hk", ".us", ".gov", ".mil", ".edu")) or em_dom.endswith((".hk", ".us", ".gov", ".mil", ".edu")):
            continue
        is_allowed_gov = _is_allowed_mosque_gov(dom) or _is_allowed_mosque_gov(em_dom)
        if not is_allowed_gov and any(g in dom or g in em_dom for g in (".gov.", ".gob.", ".gouv.", ".go.id", ".go.kr", ".go.jp", ".go.th", ".go.my", ".go.ke", ".go.tz", "comune.", "komdigi.")):
            continue
        if title_low in ("indonesia", "malaysia", "europe", "germany", "france", "turkey", "canada", "uk", "uae", "qatar", "brazil"):
            continue
        if em_dom in ("exemple.com", "example.com", "example.org", "viator.com", "getyourguide.com", "pbase.com", "advantour.com", "erbimelektronik.com", "exploregranada.org", "company.com", "evil.com", "theearth.com", "infinite.com", "thic.or.th", "forevervacation.com", "holidaygogogo.com", "holidify.com", "timeout.com", "persee.fr", "phuket.net", "ffthai.com"):
            continue
        if any(bad in title_low for bad in ("sound system", ": history", "guided tour", "private transfer", "junk removal", "movers", "cleaning service", "pest control", "car rental", "plumber", "locksmith", "primary school", "high school", "secondary school", "kindergarten", "grammar school", "preparatory school", "girls school", "boys school", "schools trust", "health service", "grabfeld", "friedhof", "burial")):
            continue
        if email in sent_emails or email in seen_in_batch:
            continue
        if dom and dom not in PUBLIC_EMAIL_DOMAINS and (dom in sent_domains or dom in seen_domains_in_batch):
            continue
        if em_dom and em_dom not in PUBLIC_EMAIL_DOMAINS and (em_dom in sent_domains or em_dom in seen_domains_in_batch):
            continue

        slot_matched = True
        if target_slots:
            slot_name = l.get("schedule", {}).get("region_slot", "").lower()
            slot_matched = any(f"slot {ts}" in slot_name for ts in target_slots)
            if not slot_matched and not allow_overflow:
                continue

        seen_in_batch.add(email)
        if dom and dom not in PUBLIC_EMAIL_DOMAINS:
            seen_domains_in_batch.add(dom)
        if em_dom and em_dom not in PUBLIC_EMAIL_DOMAINS:
            seen_domains_in_batch.add(em_dom)
        if slot_matched:
            valid_leads.append(l)
        else:
            overflow_leads.append(l)

    def _dispatch_priority(item: Dict[str, Any]):
        r_ready = 0 if item.get("reoon_verified") else 1
        co = (item.get("country") or "").strip().lower()
        is_target = 0 if co in PRIORITY_TOURIST_COUNTRIES else 1
        t_score = int(item.get("tourist_score") or 5)
        return (r_ready, is_target, -t_score)

    valid_leads.sort(key=_dispatch_priority)
    overflow_leads.sort(key=_dispatch_priority)

    if allow_overflow and overflow_leads:
        if len(valid_leads) < max_emails:
            needed_extra = max_emails - len(valid_leads)
            print(f"🔄 [Overflow Fill] Slot {slot_filter} had {len(valid_leads)} leads; filling +{min(needed_extra, len(overflow_leads))} ready diversity leads (+ standby buffer) to hit full batch target ({max_emails}).")
        # Append all overflow_leads behind valid_leads so if Reoon Power Mode skips risky leads on-the-fly, we still hit max_emails
        valid_leads.extend(overflow_leads)

    filter_info = f" in Slot {slot_filter}" if slot_filter else ""
    print(f"Total leads in file: {len(leads)} | Already contacted by Agent 2: {len(sent_emails)} | Candidate pool: {len(valid_leads)}\n")

    if not valid_leads:
        print(f"ℹ️ No qualified leads found{filter_info} for Agent 2.")
        return

    sent_count = 0
    reoon_skipped_count = 0
    target_batch = min(len(valid_leads), max_emails)
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    for lead in valid_leads:
        if sent_count >= max_emails:
            break
        raw_to_email = lead["best_contact_email"]
        brand = lead["brand_name"]
        subject = (lead.get("cold_email_subject") or "").strip()
        body = (lead.get("cold_email_body") or "").strip()
        if not subject or not body:
            subject, body, _ = ai_personalize_tourist_pitch(
                name=brand,
                city=lead.get("city", ""),
                country=lead.get("country", ""),
                lang=lead.get("language", "en"),
                tourist_hook=lead.get("tourist_hook", ""),
                tourist_score=int(lead.get("tourist_score") or 7),
                entity_type=lead.get("entity_type", "mosque"),
                seed_key=raw_to_email,
            )
        product = lead.get("product_name", "")
        domain = lead.get("website_domain", "")

        syn_ok, syn_reason, to_email = validate_email_syntax_strict(raw_to_email)
        if not syn_ok:
            print(f"   ⚠️ [PRE-FILTER SKIP] {brand} ({raw_to_email}): {syn_reason}.")
            continue
        mx_ok, mx_info = check_domain_live_mx(to_email.split("@", 1)[1], store=dedupe_store)
        if not mx_ok:
            print(f"   ⚠️ [PRE-FILTER SKIP] {brand} ({to_email}): Failed MX ({mx_info}).")
            continue

        # Step 4 & 5: Reoon Power Mode Strict Gate (Send ONLY to safe / valid / deliverable non-catch-all mosque role inbox)
        reoon_note = ""
        if reoon.keys:
            if dry_run:
                rv = reoon.get_cached_verification(to_email) or {
                    "checked": False,
                    "approved": True,
                    "status": "dry_run_unverified",
                    "reason": "Dry-run preview (0 Reoon credits spent)",
                }
                if rv["checked"] and not rv["approved"]:
                    reoon_skipped_count += 1
                    print(f"   🛡️ [REOON POWER SKIP] {brand} ({to_email}): {rv['reason']}.")
                    continue
                reoon_note = rv["reason"]
            else:
                rv = reoon.verify_email_power(to_email)
                if rv["checked"] and not rv["approved"]:
                    reoon_skipped_count += 1
                    print(f"   🛡️ [REOON POWER SKIP] {brand} ({to_email}): {rv['reason']}.")
                    continue
                if not rv["checked"]:
                    if rv.get("status") == "quota_exhausted":
                        print(f"⏸️ [REOON QUOTA GUARD] Pausing batch before sending unverified {to_email}: {rv['reason']}.")
                        break
                    reoon_skipped_count += 1
                    print(f"   ⚠️ [REOON API TIMEOUT SKIP] Skipping {brand} ({to_email}): {rv['reason']}.")
                    continue
                reoon_note = rv["reason"]

        next_sender = email_sender.get_next_sender()
        if not next_sender:
            print("🛑 All active Mishkah AI sender accounts have reached their safe daily quota. Pausing until tomorrow.")
            break
        sender_email = next_sender["email"]

        idx_display = sent_count + 1
        print(f"[{idx_display}/{target_batch}] 🎯 [Mishkah AI] Mosque: {brand} -> {to_email}")
        if reoon_note:
            print(f"   ↳ 🔐 Verification: {reoon_note}")
        print(f"   ↳ 📤 Sending From: {sender_email}")
        print(f"   ↳ 📝 Subject: \"{subject}\"")

        if dry_run:
            print("   ↳ [DRY-RUN PREVIEW] Ready to send.")
            sent_count += 1
        else:
            res = email_sender.send_email(
                to_email=to_email,
                subject=subject,
                body_text=body,
                force=False,
                preferred_sender=sender_email,
                failover=True,
                strict_sender=False,
                email_type="initial",
            )
            if res.get("success"):
                sent_count += 1
                actual_sender = res.get("sender_email") or sender_email
                msg_id = res.get("message_id") or ""
                sent_emails.add(to_email.strip().lower())
                dedupe_store.record_sent(to_email, domain, brand)
                print(f"   ↳ ✅ Successfully dispatched from: {actual_sender}")

                tracking_entry = {
                    "Brand Name": brand,
                    "Brand Email": to_email,
                    "Website Domain": domain,
                    "Product Name": product or "Mishkah AI (Real-Time Khutbah Translation)",
                    "Outreach Sent": "Yes",
                    "Date Sent": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "Sender Account": actual_sender,
                    "Reply Received": "No",
                    "Reply Date": "",
                    "Sample Video Sent": "No",
                    "Deal Closed": "No",
                    "Deal Value ($)": "",
                    "Notes": f"{lead.get('city', '')}, {lead.get('country', '')} | {lead.get('schedule', {}).get('region_slot', '')}".strip(" |,")
                }
                append_to_tracking_sheet(tracking_entry)
                record_initial_send(
                    email_addr=to_email,
                    mosque_name=brand,
                    domain=domain,
                    sender_account=actual_sender,
                    subject=subject,
                    message_id=msg_id,
                    city=lead.get("city", ""),
                    country=lead.get("country", ""),
                    language=lead.get("language"),
                )
                print(f"   ↳ 📝 Logged to {TRACKING_SHEET_PATH.name} & {FOLLOWUP_STATE_FILE.name}")

                if sent_count < max_emails:
                    jitter = random.uniform(max(20, delay_seconds * 0.75), delay_seconds * 1.25)
                    print(f"   ⏳ Sleeping {jitter:.0f}s for human inbox jitter...")
                    time.sleep(jitter)
            else:
                print(f"   ↳ ❌ Send failed: {res.get('error')}")

    print("\n" + "=" * 80)
    print(f"🎉 Agent 2 Session Complete! Sent: {sent_count} Reoon-verified emails | Skipped risky by Reoon: {reoon_skipped_count} | Inboxes: {len(active_senders)}.")
    print(f"📊 Agent 2 Tracking Sheet: file://{TRACKING_SHEET_PATH}")
    print("=" * 80)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Agent 2 Multi-Account Safe Email Campaign Dispatcher")
    parser.add_argument("--file", "-f", type=str, help="Specific prospects JSON file for Agent 2")
    parser.add_argument("--max", "-m", type=int, default=10, help="Maximum emails to send in this batch (default: 10)")
    parser.add_argument("--delay", "-d", type=int, default=180, help="Seconds to pause between sends (default: 180s)")
    parser.add_argument("--slot", "-s", type=str, help="Target specific timezone slot (e.g., '1', '2')")
    parser.add_argument("--send", action="store_true", help="Set to actually send emails via SMTP (default is dry-run)")

    args = parser.parse_args()
    run_dispatcher(
        file_path=args.file,
        max_emails=args.max,
        delay_seconds=args.delay,
        dry_run=not args.send,
        slot_filter=args.slot
    )
