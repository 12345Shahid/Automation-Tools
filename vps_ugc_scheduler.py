#!/usr/bin/env python3
"""
Autonomous 24/7 Cloud UGC Campaign Scheduler Daemon
Runs continuously under PM2 on the VPS (187.52.124.4).
Dispatches scheduled batches at exact target hours (BST, UTC+6) even if user laptop is off:
  - 15:00 BST (03:00 PM): Slot 1 (UK / Europe)
  - 20:00 BST (08:00 PM): Slot 2 (US Eastern)
  - 23:00 BST (11:00 PM): Slot 5 (US Pacific)
"""

import datetime
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from send_ugc_campaign import run_dispatcher, load_sent_emails

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [ugc_scheduler]: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(PROJECT_ROOT / "data" / "vps_scheduler.log")
    ]
)
logger = logging.getLogger("ugc_scheduler")

TARGET_FILE_100 = PROJECT_ROOT / "data" / "ugc_prospects_today_verified_100.json"
TARGET_FILE_10 = PROJECT_ROOT / "data" / "ugc_prospects_today_verified_10.json"
TARGET_FILE = TARGET_FILE_100 if TARGET_FILE_100.exists() else TARGET_FILE_10

SCHEDULE_MAP = [
    {"slot": "1", "name": "Slot 1: UK / Europe", "trigger_hour": 15, "trigger_minute": 0},
    {"slot": "2", "name": "Slot 2: US Eastern", "trigger_hour": 20, "trigger_minute": 0},
    {"slot": "3", "name": "Slot 3: US Central", "trigger_hour": 21, "trigger_minute": 0},
    {"slot": "4", "name": "Slot 4: US Mountain", "trigger_hour": 22, "trigger_minute": 0},
    {"slot": "5", "name": "Slot 5: US Pacific", "trigger_hour": 23, "trigger_minute": 0},
]


def resolve_target_file() -> Path:
    """Selects the 100-lead file if present, else falls back to 10-lead file."""
    if TARGET_FILE_100.exists():
        return TARGET_FILE_100
    return TARGET_FILE_10


def get_pending_counts() -> Dict[str, int]:
    """Calculates how many verified leads remain unsent in each slot."""
    target = resolve_target_file()
    if not target.exists():
        return {}
    try:
        with open(target, "r", encoding="utf-8") as f:
            leads = json.load(f)
        sent = load_sent_emails()
        counts = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
        for l in leads:
            email = (l.get("best_contact_email") or "").strip().lower()
            if email and email not in sent:
                slot_str = l.get("schedule", {}).get("region_slot", "").lower()
                for s in counts.keys():
                    if f"slot {s}" in slot_str:
                        counts[s] += 1
        return counts
    except Exception as e:
        logger.error(f"Error reading target prospects: {e}")
        return {}


def run_scheduler_daemon():
    logger.info("=" * 80)
    logger.info("🚀 VPS Autonomous UGC Campaign Scheduler Started (24/7 PM2 Daemon)")
    logger.info(f"📁 Target Prospects: {TARGET_FILE}")
    logger.info("⏰ Timezone: BST (UTC+6)")
    logger.info("=" * 80)

    # Track dispatches per calendar day
    dispatched_today: Set[str] = set()
    current_day = datetime.datetime.now().strftime("%Y-%m-%d")

    while True:
        now = datetime.datetime.now()
        day_str = now.strftime("%Y-%m-%d")

        # Reset daily dispatch memory on day crossover
        if day_str != current_day:
            current_day = day_str
            dispatched_today.clear()
            logger.info(f"📅 New calendar day ({current_day}). Dispatch memory reset.")

        pending = get_pending_counts()

        for task in SCHEDULE_MAP:
            slot_id = task["slot"]
            slot_name = task["name"]
            th = task["trigger_hour"]
            tm = task["trigger_minute"]
            task_key = f"{day_str}_slot_{slot_id}"

            # Check if current time has reached or passed trigger time
            is_time_to_fire = (now.hour > th) or (now.hour == th and now.minute >= tm)
            rem_leads = pending.get(slot_id, 0)

            if is_time_to_fire and task_key not in dispatched_today and rem_leads > 0:
                target_to_use = resolve_target_file()
                logger.info(f"🎯 TRIGGER REACHED: Launching {slot_name} ({rem_leads} leads pending from {target_to_use.name})...")
                try:
                    # Live dispatch with safe 180s human pacing across 4 Gmail inboxes
                    run_dispatcher(
                        file_path=str(target_to_use),
                        max_emails=rem_leads + 5,
                        delay_seconds=180,
                        dry_run=False,
                        slot_filter=slot_id
                    )
                    dispatched_today.add(task_key)
                    logger.info(f"✅ Successfully completed {slot_name} live dispatch.")
                except Exception as e:
                    logger.error(f"❌ Error dispatching {slot_name}: {e}")

        # Log heartbeat status every 5 minutes
        if now.minute % 5 == 0 and now.second < 20:
            next_slots = [
                f"{t['name']} @ {t['trigger_hour']:02d}:00 BST ({pending.get(t['slot'], 0)} leads pending)"
                for t in SCHEDULE_MAP
                if f"{day_str}_slot_{t['slot']}" not in dispatched_today and pending.get(t['slot'], 0) > 0
            ]
            next_str = " | ".join(next_slots) if next_slots else "All scheduled slots for today completed!"
            logger.info(f"💓 Heartbeat [{now.strftime('%H:%M:%S BST')}]: Standing by. Upcoming: {next_str}")

        time.sleep(20)


if __name__ == "__main__":
    run_scheduler_daemon()
