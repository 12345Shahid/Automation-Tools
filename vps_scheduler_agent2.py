#!/usr/bin/env python3
"""
Mishkah AI: Dedicated Autonomous 24/7 Cloud Outreach & Follow-Up Daemon
Runs continuously under PM2 on the VPS (187.52.124.4) as 'ugc-scheduler-2'.

Features:
  - Uses the unified 6-account Mishkah AI Gmail pool (`data/smtp_senders_agent2.json`)
    with automatic SMTP failover and strict per-inbox daily quota protection.
  - Daily Auto-Harvest (11:00 BST): tops up fresh non-US mosques whenever pending < 75.
  - 4 Daily International Fresh Outreach Slots (non-US & non-Hong Kong, High-Diversity & Tourism Hubs):
      * Slot 1 (12:30 BST): Asia-Pacific Tourism & Multi-Lingual Hubs (MY, SG, JP, KR, TH, TW, ID, AU, NZ)
      * Slot 2 (14:30 BST): Gulf Expat Hubs, South Asia Tourism & Indian Ocean (UAE, QA, BH, OM, KW, NP, MV, LK, MU, KE)
      * Slot 3 (16:00 BST): Eurasian/Med Tourism Crossroads & Cosmopolitan Capitals (TR, Balkans, ES, IT, PT, GR, ZA, EU/UK Hubs)
      * Slot 4 (20:00 BST): Latin America, Caribbean & Cosmopolitan Americas Gateways (BR, MX, PA, CO, AR, TT, CA Hubs)
  - Daily Read-Only Follow-Up & Reply Tracker Sync (17:30 BST):
      * Checks all active Gmail inboxes (read-only IMAP) for replies, bounces, and
        any manual follow-ups you already sent.
      * Updates the single persistent record in `data/mishkah_followup_state.json`.
      * NEVER sends or drafts follow-ups automatically — you do all follow-ups manually.
"""

import datetime
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict, Set

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from send_campaign_agent2 import (
    run_dispatcher,
    load_sent_emails,
    load_sent_domains,
    PUBLIC_EMAIL_DOMAINS,
    _norm_domain,
    SENDERS_FILE,
    HISTORY_FILE,
)
from mishkah_followup_engine import sync_from_logs, sync_replies_and_bounces, get_due_followups
from harvest_mishkah_mosques import harvest_non_us_mosques
from src.email_sender import EmailSender

DATA_DIR = PROJECT_ROOT / "data"
LOG_FILE = DATA_DIR / "vps_scheduler_agent2.log"
TARGET_FILE = DATA_DIR / "ugc_prospects_agent2.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [mishkah_scheduler]: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE),
    ],
)
logger = logging.getLogger("mishkah_scheduler")

AUTO_HARVEST_HOUR = 11
AUTO_HARVEST_MINUTE = 0
AUTO_HARVEST_MIN_QUEUE = 75
AUTO_HARVEST_TARGET_NEW = 85

TRACKER_SYNC_HOUR = 17
TRACKER_SYNC_MINUTE = 30

SCHEDULE_MAP = [
    {"slot": "1", "name": "Slot 1: Asia-Pacific Tourism & Multi-Lingual Hubs (MY, SG, JP, KR, TH, TW, ID, AU, NZ)", "trigger_hour": 12, "trigger_minute": 30, "max_per_slot": 35},
    {"slot": "2", "name": "Slot 2: Gulf Expat Hubs, South Asia Tourism & Indian Ocean (UAE, QA, BH, OM, KW, NP, MV, LK, MU, KE)", "trigger_hour": 14, "trigger_minute": 30, "max_per_slot": 35},
    {"slot": "3", "name": "Slot 3: Eurasian/Med Tourism Crossroads & Cosmopolitan Capitals (TR, Balkans, ES, IT, PT, GR, ZA, EU/UK Hubs)", "trigger_hour": 16, "trigger_minute": 0, "max_per_slot": 35},
    {"slot": "4", "name": "Slot 4: Latin America, Caribbean & Cosmopolitan Americas Gateways (BR, MX, PA, CO, AR, TT, CA Hubs)", "trigger_hour": 20, "trigger_minute": 0, "max_per_slot": 35},
]


def get_pending_counts() -> Dict[str, int]:
    """Calculates how many fresh, unsent, non-duplicate verified mosques remain in each slot."""
    if not TARGET_FILE.exists():
        return {"1": 0, "2": 0, "3": 0, "4": 0}
    try:
        leads = json.loads(TARGET_FILE.read_text(encoding="utf-8"))
        sent_emails = load_sent_emails()
        sent_domains = load_sent_domains()
        seen_e: Set[str] = set()
        seen_d: Set[str] = set()
        counts = {"1": 0, "2": 0, "3": 0, "4": 0}
        for l in leads:
            email = (l.get("best_contact_email") or "").strip().lower()
            dom = _norm_domain(l.get("website_domain") or "")
            em_dom = _norm_domain(email.split("@", 1)[1]) if "@" in email else ""
            if not email or "@" not in email:
                continue
            if email in sent_emails or email in seen_e:
                continue
            if dom and dom not in PUBLIC_EMAIL_DOMAINS and (dom in sent_domains or dom in seen_d):
                continue
            if em_dom and em_dom not in PUBLIC_EMAIL_DOMAINS and (em_dom in sent_domains or em_dom in seen_d):
                continue
            seen_e.add(email)
            if dom and dom not in PUBLIC_EMAIL_DOMAINS:
                seen_d.add(dom)
            if em_dom and em_dom not in PUBLIC_EMAIL_DOMAINS:
                seen_d.add(em_dom)

            slot_str = l.get("schedule", {}).get("region_slot", "").lower()
            matched = False
            for s in counts.keys():
                if f"slot {s}" in slot_str:
                    counts[s] += 1
                    matched = True
                    break
            if not matched:
                counts["1"] += 1
        return counts
    except Exception as e:
        logger.error(f"Error reading Mishkah AI prospects: {e}")
        return {"1": 0, "2": 0, "3": 0, "4": 0}


def get_full_status() -> Dict[str, Any]:
    """Returns comprehensive health & queue snapshot for Mishkah AI."""
    pending = get_pending_counts()
    sender_engine = EmailSender(senders_file=SENDERS_FILE, history_file=HISTORY_FILE)
    sender_stats = sender_engine.get_sender_stats()
    st = sync_from_logs()
    due_fu, fu_summary = get_due_followups(state=st)
    return {
        "timestamp_bst": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S BST"),
        "pending_fresh_by_slot": pending,
        "total_pending_fresh": sum(pending.values()),
        "due_followups_now": len(due_fu),
        "followup_crm_summary": fu_summary,
        "senders": [
            {
                "email": s["email"],
                "active": s["active"],
                "sent_today": s["sent_today"],
                "daily_limit": s["daily_limit"],
                "remaining_today": s["remaining_today"],
            }
            for s in sender_stats
        ],
    }


def run_agent2_daemon():
    logger.info("=" * 80)
    logger.info("🕌 MISHKAH AI Dedicated Autonomous Outreach & Follow-Up Daemon Started (PM2: ugc-scheduler-2)")
    logger.info(f"📁 Target Prospects: {TARGET_FILE}")
    logger.info(f"📊 Tracking Sheet:   {DATA_DIR / 'ugc_tracking_sheet_agent2.csv'}")
    logger.info(f"🔁 Follow-Up CRM:    {DATA_DIR / 'mishkah_followup_state.json'}")
    logger.info("⏰ Timezone: BST (UTC+6) | Auto-Harvest: 11:00 | Fresh: 12:30, 14:30, 16:00, 20:00 | Read-Only Tracker Sync: 17:30")
    logger.info("=" * 80)

    dispatched_today: Set[str] = set()
    current_day = datetime.datetime.now().strftime("%Y-%m-%d")

    while True:
        now = datetime.datetime.now()
        day_str = now.strftime("%Y-%m-%d")

        if day_str != current_day:
            current_day = day_str
            dispatched_today.clear()
            logger.info(f"📅 New calendar day ({current_day}). Mishkah AI daily memory reset.")

        pending = get_pending_counts()
        total_pending = sum(pending.values())

        # 1. Daily Auto-Harvest Check (11:00 BST)
        harvest_key = f"{day_str}_auto_harvest"
        is_harvest_time = (now.hour > AUTO_HARVEST_HOUR) or (now.hour == AUTO_HARVEST_HOUR and now.minute >= AUTO_HARVEST_MINUTE)
        if is_harvest_time and harvest_key not in dispatched_today:
            dispatched_today.add(harvest_key)
            if total_pending < AUTO_HARVEST_MIN_QUEUE:
                logger.info(f"🌾 [Auto-Harvest] Pending queue ({total_pending}) < {AUTO_HARVEST_MIN_QUEUE}. Harvesting fresh non-US mosques...")
                try:
                    h_res = harvest_non_us_mosques(
                        target_new=AUTO_HARVEST_TARGET_NEW,
                        max_queries=45,
                        preserve_existing=True,
                        dry_run=False,
                    )
                    logger.info(f"✅ [Auto-Harvest] Complete: {h_res}")
                    pending = get_pending_counts()
                    total_pending = sum(pending.values())
                except Exception as e:
                    logger.error(f"❌ [Auto-Harvest] Error: {e}")
            else:
                logger.info(f"🌾 [Auto-Harvest] Queue already healthy ({total_pending} fresh mosques pending). Skipping harvest today.")

        # 2. Fresh International Outreach Slots
        for task in SCHEDULE_MAP:
            slot_id = task["slot"]
            slot_name = task["name"]
            th = task["trigger_hour"]
            tm = task["trigger_minute"]
            max_slot = task["max_per_slot"]
            task_key = f"{day_str}_mishkah_slot_{slot_id}"

            is_time_to_fire = (now.hour > th) or (now.hour == th and now.minute >= tm)
            rem_leads = pending.get(slot_id, 0)

            if is_time_to_fire and task_key not in dispatched_today and rem_leads > 0:
                batch_cap = min(rem_leads, max_slot)
                logger.info(f"🎯 [Mishkah AI] TRIGGER REACHED: Launching {slot_name} ({rem_leads} pending, cap {batch_cap})...")
                try:
                    run_dispatcher(
                        file_path=str(TARGET_FILE),
                        max_emails=batch_cap,
                        delay_seconds=75,
                        dry_run=False,
                        slot_filter=slot_id,
                    )
                    dispatched_today.add(task_key)
                    logger.info(f"✅ [Mishkah AI] Completed {slot_name} live dispatch.")
                except Exception as e:
                    logger.error(f"❌ [Mishkah AI] Error dispatching {slot_name}: {e}")

        # 3. Daily Read-Only IMAP Reply/Bounce/Follow-Up Tracker Sync (17:30 BST — NEVER sends or drafts)
        sync_key = f"{day_str}_mishkah_tracker_sync"
        is_sync_time = (now.hour > TRACKER_SYNC_HOUR) or (now.hour == TRACKER_SYNC_HOUR and now.minute >= TRACKER_SYNC_MINUTE)
        if is_sync_time and sync_key not in dispatched_today:
            logger.info("🔎 [Mishkah AI] READ-ONLY TRACKER SYNC (17:30 BST): Updating replies, bounces & manual follow-up due list...")
            try:
                st = sync_from_logs()
                sync_res = sync_replies_and_bounces(state=st)
                due_list, _ = get_due_followups(state=st)
                dispatched_today.add(sync_key)
                logger.info(
                    f"✅ [Mishkah AI] Read-only tracker sync complete (NO follow-ups sent/drafted): "
                    f"checked={sync_res.get('checked_accounts', 0)}, new_replies={sync_res.get('new_replies', 0)}, "
                    f"new_bounces={sync_res.get('new_bounces', 0)}, manual_followups_due={len(due_list)}"
                )
            except Exception as e:
                logger.error(f"❌ [Mishkah AI] Read-only tracker sync error: {e}")

        # Periodic status heartbeat every 10 minutes
        if now.minute % 10 == 0 and now.second < 20:
            logger.info(
                f"💓 [Mishkah Heartbeat {now.strftime('%H:%M:%S BST')}]: Standing by. "
                f"Pending fresh: {total_pending} {pending}"
            )

        time.sleep(20)


if __name__ == "__main__":
    run_agent2_daemon()
