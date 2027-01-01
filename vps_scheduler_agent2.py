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
import math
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
from src.reoon_verifier import get_reoon_rotator, verify_batch_from_prospects_file

DATA_DIR = PROJECT_ROOT / "data"
LOG_FILE = DATA_DIR / "vps_scheduler_agent2.log"
TARGET_FILE = DATA_DIR / "ugc_prospects_agent2.json"
DAILY_STATE_FILE = DATA_DIR / "mishkah_scheduler_daily_state.json"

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

# High-Volume Safe Daily Throughput Target:
# 8 Gmail accounts x 28/day safe limit = 224 emails/day (well above 160/day floor while staying below Google's 30+ cold-spam trigger).
AUTO_HARVEST_HOUR = 10
AUTO_HARVEST_MINUTE = 30
AUTO_HARVEST_MIN_QUEUE = 230
AUTO_HARVEST_TARGET_NEW = 240
AUTO_HARVEST_MAX_QUERIES = 200

DISPATCH_DELAY_SECONDS = 33  # 8 accounts round-robin => ~4.4 min gap per individual Gmail inbox

TRACKER_SYNC_HOUR = 18
TRACKER_SYNC_MINUTE = 0

SCHEDULE_MAP = [
    {"slot": "1", "name": "Slot 1: Malaysia & Thailand Tourist Mosques (KL, Putrajaya, Penang, Langkawi, Melaka, Sabah, Bangkok, Phuket, Krabi, Chiang Mai)", "trigger_hour": 12, "trigger_minute": 0, "max_per_slot": 56, "allow_overflow": True},
    {"slot": "2", "name": "Slot 2: Maldives Tourist Islands & Regional Tourist Hubs (Male, Hulhumale, Maafushi, Dhigurah, Ukulhas, Addu, Fuvahmulah)", "trigger_hour": 14, "trigger_minute": 15, "max_per_slot": 56, "allow_overflow": True},
    {"slot": "3", "name": "Slot 3: Priority MY/TH/MV Overflow & Eurasian/Med Tourism Crossroads", "trigger_hour": 16, "trigger_minute": 30, "max_per_slot": 56, "allow_overflow": True},
    {"slot": "4", "name": "Slot 4: Priority MY/TH/MV Overflow & Americas Gateways", "trigger_hour": 20, "trigger_minute": 0, "max_per_slot": 104, "allow_overflow": True},
    {"slot": "5", "name": "Slot 5: Daily Safe-Quota Completion Sweep (Fills all 8 accounts up to 224/day)", "trigger_hour": 21, "trigger_minute": 30, "max_per_slot": 120, "allow_overflow": True, "is_sweep": True},
]


def _load_daily_state(day_str: str) -> Dict[str, Any]:
    if DAILY_STATE_FILE.exists():
        try:
            st = json.loads(DAILY_STATE_FILE.read_text(encoding="utf-8"))
            if st.get("day") == day_str:
                return st
        except Exception:
            pass
    return {"day": day_str, "dispatched": [], "last_topup_ts": 0.0}


def _save_daily_state(day_str: str, dispatched_set: Set[str], last_topup_ts: float) -> None:
    try:
        DAILY_STATE_FILE.write_text(
            json.dumps({"day": day_str, "dispatched": sorted(list(dispatched_set)), "last_topup_ts": last_topup_ts}, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning(f"Could not save daily scheduler state: {e}")


def _get_remaining_daily_quota() -> int:
    try:
        sender_engine = EmailSender(senders_file=SENDERS_FILE, history_file=HISTORY_FILE)
        return sum(int(s.get("remaining_today", 0)) for s in sender_engine.get_sender_stats() if s.get("active"))
    except Exception:
        return 0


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
            if not l.get("prefilter_verified") and not dom and em_dom in PUBLIC_EMAIL_DOMAINS:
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


def get_reoon_verified_pending_count() -> int:
    """Counts how many unsent leads in TARGET_FILE are ALREADY verified safe by Reoon Power Mode."""
    if not TARGET_FILE.exists():
        return 0
    try:
        leads = json.loads(TARGET_FILE.read_text(encoding="utf-8"))
        sent_emails = load_sent_emails()
        sent_domains = load_sent_domains()
        seen_e: Set[str] = set()
        seen_d: Set[str] = set()
        cnt = 0
        for l in leads:
            if not l.get("reoon_verified"):
                continue
            email = (l.get("best_contact_email") or "").strip().lower()
            dom = _norm_domain(l.get("website_domain") or "")
            em_dom = _norm_domain(email.split("@", 1)[1]) if "@" in email else ""
            if not email or "@" not in email or email in sent_emails or email in seen_e:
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
            cnt += 1
        return cnt
    except Exception:
        return 0


def get_full_status() -> Dict[str, Any]:
    """Returns comprehensive health & queue snapshot for Mishkah AI."""
    pending = get_pending_counts()
    reoon_ready = get_reoon_verified_pending_count()
    reoon_pool = get_reoon_rotator().sync_balances()
    sender_engine = EmailSender(senders_file=SENDERS_FILE, history_file=HISTORY_FILE)
    sender_stats = sender_engine.get_sender_stats()
    st = sync_from_logs()
    due_fu, fu_summary = get_due_followups(state=st)
    return {
        "timestamp_bst": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S BST"),
        "pending_fresh_by_slot": pending,
        "total_pending_fresh": sum(pending.values()),
        "reoon_verified_ready": reoon_ready,
        "reoon_pool": {
            "active_keys": reoon_pool.get("active_keys", 0),
            "remaining_daily_credits": reoon_pool.get("remaining_daily_credits", 0),
            "remaining_instant_credits": reoon_pool.get("remaining_instant_credits", 0),
        },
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
    logger.info("⏰ Timezone: BST (UTC+6) | Target: 224/day (28 x 8 accounts) | Harvest: 10:30 + Dynamic Top-Up | Slots: 12:00, 14:15, 16:30, 20:00, 21:45 Sweep | Tracker: 18:00")
    logger.info("=" * 80)

    current_day = datetime.datetime.now().strftime("%Y-%m-%d")
    d_state = _load_daily_state(current_day)
    dispatched_today: Set[str] = set(d_state.get("dispatched", []))
    last_topup_ts: float = float(d_state.get("last_topup_ts", 0.0))

    while True:
        now = datetime.datetime.now()
        day_str = now.strftime("%Y-%m-%d")

        if day_str != current_day:
            current_day = day_str
            dispatched_today.clear()
            last_topup_ts = 0.0
            _save_daily_state(current_day, dispatched_today, last_topup_ts)
            logger.info(f"📅 New calendar day ({current_day}). Mishkah AI daily memory reset.")

        pending = get_pending_counts()
        total_pending = sum(pending.values())
        rem_quota = _get_remaining_daily_quota()

        # 1. Daily Morning 200-Lead $0 Harvest + Reoon Power Mode Batch Verification (10:30 BST)
        harvest_key = f"{day_str}_auto_harvest"
        is_harvest_time = (now.hour > AUTO_HARVEST_HOUR) or (now.hour == AUTO_HARVEST_HOUR and now.minute >= AUTO_HARVEST_MINUTE)
        if is_harvest_time and harvest_key not in dispatched_today:
            dispatched_today.add(harvest_key)
            _save_daily_state(current_day, dispatched_today, last_topup_ts)
            if total_pending < AUTO_HARVEST_MIN_QUEUE:
                logger.info(f"🌾 [Phase A: $0 Live-Site Harvest] Pending queue ({total_pending}) < {AUTO_HARVEST_MIN_QUEUE}. Harvesting up to {AUTO_HARVEST_TARGET_NEW} live-contact mosques...")
                try:
                    h_res = harvest_non_us_mosques(
                        target_new=AUTO_HARVEST_TARGET_NEW,
                        max_queries=AUTO_HARVEST_MAX_QUERIES,
                        preserve_existing=True,
                        dry_run=False,
                        verify_with_reoon=False,
                    )
                    last_topup_ts = time.time()
                    _save_daily_state(current_day, dispatched_today, last_topup_ts)
                    logger.info(f"✅ [Phase A: $0 Harvest] Complete: {h_res}")
                except Exception as e:
                    logger.error(f"❌ [Phase A: $0 Harvest] Error: {e}")

            # Phase B: Verify leads upfront across ALL active Reoon keys (12 keys x 20/day = 240/day)
            try:
                reoon_daily_cap = max(200, len(get_reoon_rotator().keys) * 20)
                b_res = verify_batch_from_prospects_file(
                    prospects_path=TARGET_FILE,
                    sent_emails=load_sent_emails(),
                    max_to_verify=reoon_daily_cap,
                    workers=5,
                )
                logger.info(
                    f"🔐 [Phase B: {reoon_daily_cap}-Lead Reoon Batch Verify] Complete: {b_res} "
                    f"(Even target across 8 Gmail accounts: ~{b_res.get('total_verified_ready', 0) / 8:.1f}/account)"
                )
            except Exception as e:
                logger.error(f"❌ [Phase B: Reoon Batch Verify] Error: {e}")

            pending = get_pending_counts()
            total_pending = sum(pending.values())

        # 2. Daily International Outreach Slots — Evenly Distributed from Today's Reoon-Verified List (<200) Across All 8 Gmail Accounts
        for task in SCHEDULE_MAP:
            slot_id = task["slot"]
            slot_name = task["name"]
            th = task["trigger_hour"]
            tm = task["trigger_minute"]
            max_slot = task["max_per_slot"]
            allow_overflow = bool(task.get("allow_overflow", True))
            is_sweep = bool(task.get("is_sweep", False))
            task_key = f"{day_str}_mishkah_slot_{slot_id}"

            is_time_to_fire = (now.hour > th) or (now.hour == th and now.minute >= tm)
            if not is_time_to_fire or task_key in dispatched_today:
                continue

            rem_quota = _get_remaining_daily_quota()
            if rem_quota <= 0:
                dispatched_today.add(task_key)
                _save_daily_state(current_day, dispatched_today, last_topup_ts)
                logger.info(f"🏁 [Daily Quota Reached] All 8 sender accounts reached their safe daily limit. Marking {slot_name} done.")
                continue

            # If free daily Reoon credits remain (e.g. mid-day restart or remaining credits), verify any unverified leads up to 200/day first
            reoon_rot = get_reoon_rotator()
            reoon_bal = int(reoon_rot.sync_balances().get("usable_credits_now", 0))
            if reoon_bal > 0:
                if total_pending < reoon_bal + get_reoon_verified_pending_count() and (time.time() - last_topup_ts) > 2400:
                    needed_topup = max(80, reoon_bal + 30)
                    logger.info(f"🌾 [Pre-Slot $0 Top-Up] Topping up +{needed_topup} live-contact mosques to utilize {reoon_bal} remaining daily Reoon credits...")
                    try:
                        harvest_non_us_mosques(target_new=needed_topup, max_queries=150, preserve_existing=True, dry_run=False, verify_with_reoon=False)
                        last_topup_ts = time.time()
                        _save_daily_state(current_day, dispatched_today, last_topup_ts)
                    except Exception as e:
                        logger.error(f"❌ [Pre-Slot $0 Top-Up] Error: {e}")
                try:
                    b_res = verify_batch_from_prospects_file(TARGET_FILE, load_sent_emails(), max_to_verify=reoon_bal, workers=5)
                    logger.info(f"🔐 [Pre-Slot Reoon Batch Verify] {b_res}")
                except Exception as e:
                    logger.error(f"❌ [Pre-Slot Reoon Batch Verify] Error: {e}")
                pending = get_pending_counts()
                total_pending = sum(pending.values())

            verified_ready = get_reoon_verified_pending_count()
            if verified_ready <= 0:
                dispatched_today.add(task_key)
                _save_daily_state(current_day, dispatched_today, last_topup_ts)
                logger.info(f"✅ [Reoon Verified List Completed] 0 Reoon-verified leads remaining and 0 daily Reoon credits left today. Marking {slot_name} done.")
                continue

            # Divide remaining verified leads (<200) evenly across remaining main slots (Slots 1..4), or sweep all in Slot 5
            rem_main_slots = sum(
                1 for t in SCHEDULE_MAP
                if not t.get("is_sweep") and f"{day_str}_mishkah_slot_{t['slot']}" not in dispatched_today
            )
            if is_sweep or rem_main_slots <= 1:
                slot_share = verified_ready
            else:
                slot_share = math.ceil(verified_ready / rem_main_slots)

            batch_cap = min(verified_ready, rem_quota, max_slot, slot_share)
            if batch_cap > 0:
                logger.info(
                    f"🎯 [Mishkah AI] TRIGGER REACHED: Launching {slot_name} "
                    f"(reoon_verified_ready={verified_ready}, rem_main_slots={rem_main_slots}, rem_sender_quota={rem_quota}, batch_cap={batch_cap})..."
                )
                try:
                    run_dispatcher(
                        file_path=str(TARGET_FILE),
                        max_emails=batch_cap,
                        delay_seconds=DISPATCH_DELAY_SECONDS,
                        dry_run=False,
                        slot_filter=None if is_sweep else slot_id,
                        allow_overflow=allow_overflow,
                    )
                    dispatched_today.add(task_key)
                    _save_daily_state(current_day, dispatched_today, last_topup_ts)
                    pending = get_pending_counts()
                    total_pending = sum(pending.values())
                    logger.info(f"✅ [Mishkah AI] Completed {slot_name} live dispatch.")
                except Exception as e:
                    logger.error(f"❌ [Mishkah AI] Error dispatching {slot_name}: {e}")

        # 3. Daily Read-Only IMAP Reply/Bounce/Follow-Up Tracker Sync (18:00 BST — NEVER sends or drafts)
        sync_key = f"{day_str}_mishkah_tracker_sync"
        is_sync_time = (now.hour > TRACKER_SYNC_HOUR) or (now.hour == TRACKER_SYNC_HOUR and now.minute >= TRACKER_SYNC_MINUTE)
        if is_sync_time and sync_key not in dispatched_today:
            logger.info("🔎 [Mishkah AI] READ-ONLY TRACKER SYNC (18:00 BST): Updating replies, bounces & manual follow-up due list...")
            try:
                st = sync_from_logs()
                sync_res = sync_replies_and_bounces(state=st)
                due_list, _ = get_due_followups(state=st)
                dispatched_today.add(sync_key)
                _save_daily_state(current_day, dispatched_today, last_topup_ts)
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
                f"Pending fresh: {total_pending} {pending} | Remaining daily quota: {_get_remaining_daily_quota()}"
            )

        time.sleep(20)


if __name__ == "__main__":
    run_agent2_daemon()
