import datetime
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.ai_provider import call_active_llm, load_ai_config
from src.email_sender import EmailSender
from src.email_writer import generate_outreach_email

logger = logging.getLogger("email_scheduler")
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SCHEDULE_FILE = DATA_DIR / "email_schedule.json"


class EmailScheduler:
    def __init__(self):
        self.lock = threading.RLock()
        self.running_tasks = set()
        self.is_running = False
        self._daemon_thread: Optional[threading.Thread] = None
        self.check_interval_seconds = 20
        self.sender = EmailSender()
        self._init_storage()

    def _init_storage(self):
        with self.lock:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if not SCHEDULE_FILE.exists():
                default_data = {
                    "enabled": True,
                    "timezone": "Asia/Dhaka",
                    "tasks": [],
                    "logs": []
                }
                with open(SCHEDULE_FILE, "w", encoding="utf-8") as f:
                    json.dump(default_data, f, indent=2)

    def _read_data(self) -> Dict[str, Any]:
        with self.lock:
            try:
                with open(SCHEDULE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Error reading schedule file: {e}")
                return {"enabled": True, "timezone": "Asia/Dhaka", "tasks": [], "logs": []}

    def _write_data(self, data: Dict[str, Any]):
        with self.lock:
            try:
                temp_file = SCHEDULE_FILE.with_suffix(".tmp")
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                temp_file.replace(SCHEDULE_FILE)
            except Exception as e:
                logger.error(f"Error writing schedule file: {e}")

    def start(self):
        """Starts the background checking thread if not already running."""
        with self.lock:
            if self.is_running:
                return
            self.is_running = True
            self._daemon_thread = threading.Thread(target=self._loop, name="EmailSchedulerLoop", daemon=True)
            self._daemon_thread.start()
            logger.info("EmailScheduler background engine started.")

    def stop(self):
        """Stops the background loop."""
        with self.lock:
            self.is_running = False
            logger.info("EmailScheduler background engine stopped.")

    def _loop(self):
        """Continuous background loop checking for due scheduled tasks."""
        while self.is_running:
            try:
                self.check_and_fire_due_tasks()
            except Exception as e:
                logger.error(f"Unhandled exception in scheduler loop: {e}", exc_info=True)
            time.sleep(self.check_interval_seconds)

    def get_status(self) -> Dict[str, Any]:
        """Returns engine status and next scheduled run time."""
        data = self._read_data()
        now = datetime.datetime.now().astimezone()
        now_iso = now.isoformat()

        pending_tasks = [
            t for t in data.get("tasks", [])
            if t.get("status") == "pending" and not t.get("paused", False)
        ]

        # Sort by scheduled time
        pending_tasks.sort(key=lambda t: t.get("scheduled_at", "9999"))
        next_task = pending_tasks[0] if pending_tasks else None

        seconds_to_next = None
        if next_task and next_task.get("scheduled_at"):
            try:
                sched_dt = datetime.datetime.fromisoformat(next_task["scheduled_at"])
                diff = (sched_dt - now).total_seconds()
                seconds_to_next = max(0, int(diff))
            except Exception:
                pass

        return {
            "is_running": self.is_running,
            "enabled": data.get("enabled", True),
            "current_time": now_iso,
            "total_tasks": len(data.get("tasks", [])),
            "pending_tasks_count": len(pending_tasks),
            "active_running_tasks": list(self.running_tasks),
            "next_task": next_task,
            "seconds_to_next": seconds_to_next
        }

    def set_enabled(self, enabled: bool) -> bool:
        """Globally enable or disable the scheduler."""
        data = self._read_data()
        data["enabled"] = bool(enabled)
        self._write_data(data)
        logger.info(f"EmailScheduler globally enabled={enabled}")
        return data["enabled"]

    def get_7_day_calendar(self) -> List[Dict[str, Any]]:
        """
        Generates the 7-day calendar bucket (Days 0 to 6) starting today.
        Populates each day with its scheduled tasks and aggregated email volume.
        """
        data = self._read_data()
        all_tasks = data.get("tasks", [])
        now = datetime.datetime.now().astimezone()
        today = now.date()

        days = []
        for i in range(7):
            target_date = today + datetime.timedelta(days=i)
            date_str = target_date.strftime("%Y-%m-%d")
            day_name = target_date.strftime("%A")

            if i == 0:
                display_label = f"Today ({target_date.strftime('%b %d')})"
            elif i == 1:
                display_label = f"Tomorrow ({target_date.strftime('%b %d')})"
            else:
                display_label = f"{day_name[:3]} ({target_date.strftime('%b %d')})"

            # Find matching tasks for this specific date
            matching_tasks = [
                t for t in all_tasks
                if t.get("date") == date_str
            ]
            matching_tasks.sort(key=lambda x: x.get("time", "00:00"))

            planned_emails = 0
            sent_emails = 0
            for t in matching_tasks:
                count = t.get("target_count") or len(t.get("recipients", [])) or t.get("daily_limit", 10)
                planned_emails += count
                sent_emails += t.get("sent_count", 0)

            days.append({
                "day_index": i,
                "date": date_str,
                "day_name": day_name,
                "display_label": display_label,
                "is_today": (i == 0),
                "tasks": matching_tasks,
                "stats": {
                    "task_count": len(matching_tasks),
                    "pending_count": sum(1 for t in matching_tasks if t.get("status") == "pending" and not t.get("paused")),
                    "completed_count": sum(1 for t in matching_tasks if t.get("status") == "completed"),
                    "failed_count": sum(1 for t in matching_tasks if t.get("status") == "failed"),
                    "planned_emails": planned_emails,
                    "sent_emails": sent_emails
                }
            })

        return days

    def create_task(self, task_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Creates a new scheduled task for a specific day and time.
        """
        task_id = f"task_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        date_str = task_data.get("date")
        time_str = task_data.get("time", "09:30")

        # Fallback date if not provided
        now = datetime.datetime.now().astimezone()
        if not date_str:
            day_index = int(task_data.get("day_index", 0))
            target_date = now.date() + datetime.timedelta(days=day_index)
            date_str = target_date.strftime("%Y-%m-%d")
        else:
            try:
                target_date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
            except Exception:
                target_date = now.date()
                date_str = target_date.strftime("%Y-%m-%d")

        # Parse hour & minute
        try:
            parts = time_str.split(":")
            hour = int(parts[0])
            minute = int(parts[1]) if len(parts) > 1 else 0
        except Exception:
            hour, minute = 9, 30
            time_str = "09:30"

        # Construct scheduled_at ISO timestamp
        sched_dt = datetime.datetime(
            target_date.year, target_date.month, target_date.day,
            hour, minute, 0, tzinfo=now.tzinfo
        )

        task = {
            "id": task_id,
            "title": task_data.get("title") or f"Campaign for {target_date.strftime('%a, %b %d')}",
            "date": date_str,
            "time": time_str,
            "scheduled_at": sched_dt.isoformat(),
            "day_name": target_date.strftime("%A"),
            "type": task_data.get("type", "autonomous"),  # "autonomous", "leads_list", "custom"
            "prompt": task_data.get("prompt", ""),
            "recipients": task_data.get("recipients", []),
            "subject": task_data.get("subject", ""),
            "body": task_data.get("body", ""),
            "campaign_type": task_data.get("campaign_type", "contractor"),
            "target_count": int(task_data.get("target_count", 10)),
            "daily_limit": int(task_data.get("daily_limit", 35)),
            "preferred_sender": task_data.get("preferred_sender") or None,
            "test_recipient": task_data.get("test_recipient") or None,
            "status": "pending",  # "pending", "running", "completed", "failed"
            "paused": False,
            "sent_count": 0,
            "failed_count": 0,
            "send_logs": [],
            "last_error": None,
            "created_at": now.isoformat(),
            "executed_at": None,
            "duration_seconds": None
        }

        data = self._read_data()
        data.setdefault("tasks", []).append(task)
        self._write_data(data)
        logger.info(f"Scheduled new task {task_id} for {date_str} at {time_str}")
        return task

    def update_task(self, task_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Updates an existing scheduled task."""
        data = self._read_data()
        found = None
        now = datetime.datetime.now().astimezone()

        for task in data.get("tasks", []):
            if task.get("id") == task_id:
                # Update allowed fields
                for k in ["title", "time", "date", "prompt", "subject", "body", "recipients",
                          "target_count", "campaign_type", "preferred_sender", "test_recipient"]:
                    if k in updates:
                        task[k] = updates[k]

                # Recalculate scheduled_at if date or time changed
                if "date" in updates or "time" in updates:
                    date_str = task.get("date", now.strftime("%Y-%m-%d"))
                    time_str = task.get("time", "09:30")
                    try:
                        target_date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
                        parts = time_str.split(":")
                        hour, minute = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
                        sched_dt = datetime.datetime(
                            target_date.year, target_date.month, target_date.day,
                            hour, minute, 0, tzinfo=now.tzinfo
                        )
                        task["scheduled_at"] = sched_dt.isoformat()
                        task["day_name"] = target_date.strftime("%A")
                    except Exception as e:
                        logger.error(f"Failed to update scheduled_at: {e}")

                # If resetting status
                if "status" in updates:
                    task["status"] = updates["status"]
                if "paused" in updates:
                    task["paused"] = bool(updates["paused"])

                found = task
                break

        if found:
            self._write_data(data)
            logger.info(f"Updated task {task_id}")
        return found

    def delete_task(self, task_id: str) -> bool:
        """Removes a task from schedule."""
        data = self._read_data()
        initial_len = len(data.get("tasks", []))
        data["tasks"] = [t for t in data.get("tasks", []) if t.get("id") != task_id]
        if len(data["tasks"]) < initial_len:
            self._write_data(data)
            logger.info(f"Deleted task {task_id}")
            return True
        return False

    def toggle_pause_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Toggles between paused and active for a pending task."""
        data = self._read_data()
        for task in data.get("tasks", []):
            if task.get("id") == task_id:
                task["paused"] = not task.get("paused", False)
                self._write_data(data)
                logger.info(f"Toggled task {task_id} paused={task['paused']}")
                return task
        return None

    def check_and_fire_due_tasks(self):
        """Scans pending tasks and fires any whose scheduled_at <= current time."""
        data = self._read_data()
        if not data.get("enabled", True):
            return

        now = datetime.datetime.now().astimezone()
        tasks = data.get("tasks", [])

        for task in tasks:
            task_id = task.get("id")
            if task_id in self.running_tasks:
                continue

            status = task.get("status")
            paused = task.get("paused", False)
            scheduled_at_str = task.get("scheduled_at")

            if status == "pending" and not paused and scheduled_at_str:
                try:
                    sched_dt = datetime.datetime.fromisoformat(scheduled_at_str)
                    if now >= sched_dt:
                        # Task is due! Fire it asynchronously in a worker thread
                        logger.info(f"Task {task_id} is DUE! Scheduled: {scheduled_at_str}, Now: {now.isoformat()}")
                        threading.Thread(
                            target=self.execute_task,
                            args=(task_id,),
                            name=f"ExecTask-{task_id}",
                            daemon=True
                        ).start()
                except Exception as e:
                    logger.error(f"Error evaluating task {task_id} due time: {e}")

    def execute_task(self, task_id: str, force: bool = False) -> Dict[str, Any]:
        """
        Executes a scheduled task, dispatches emails through the multi-inbox pool,
        and logs full results.
        """
        with self.lock:
            if task_id in self.running_tasks and not force:
                logger.warning(f"Task {task_id} is already running.")
                return {"success": False, "error": "Task is already executing"}
            self.running_tasks.add(task_id)

        start_time = time.time()
        start_iso = datetime.datetime.now().astimezone().isoformat()
        logger.info(f"Starting execution of scheduled task: {task_id}")

        # Update task status to running
        data = self._read_data()
        target_task = None
        for t in data.get("tasks", []):
            if t.get("id") == task_id:
                t["status"] = "running"
                t["executed_at"] = start_iso
                target_task = t
                break
        self._write_data(data)

        if not target_task:
            with self.lock:
                self.running_tasks.discard(task_id)
            return {"success": False, "error": "Task not found"}

        task_type = target_task.get("type", "autonomous")
        sent_count = 0
        failed_count = 0
        send_logs = []
        error_message = None

        try:
            if task_type == "autonomous":
                # Execute via AutonomousCampaignEngine
                from src.autonomous_campaign_engine import AutonomousCampaignEngine
                engine = AutonomousCampaignEngine()
                prompt = target_task.get("prompt", "")
                test_recip = target_task.get("test_recipient")
                target_count = target_task.get("target_count", 10)

                # Ensure prompt mentions count if needed
                if target_count and str(target_count) not in prompt:
                    prompt = f"{prompt} (Find up to {target_count} leads)"

                logger.info(f"Running autonomous campaign engine with prompt: '{prompt}'")
                res = engine.run_autonomous_campaign(
                    user_prompt=prompt,
                    mode="send",
                    test_recipient=test_recip
                )
                sent_count = res.get("sent_count", 0)
                failed_count = res.get("failed_count", 0)
                send_logs = res.get("dispatched_leads", [])

            elif task_type == "leads_list":
                # Execute direct lead list
                recipients = target_task.get("recipients", [])
                campaign_type = target_task.get("campaign_type", "contractor")
                test_recip = target_task.get("test_recipient")
                preferred_sender = target_task.get("preferred_sender")

                logger.info(f"Dispatching to {len(recipients)} leads with campaign type: {campaign_type}")
                for idx, r in enumerate(recipients):
                    email = test_recip if test_recip else r.get("email", "").strip()
                    if not email:
                        continue

                    # Jitter delay
                    if idx > 0:
                        time.sleep(3.0)

                    company = r.get("company") or r.get("company_name", "your business")
                    name = r.get("name") or r.get("first_name", "there")
                    custom_notes = r.get("notes", "")

                    # Generate pitch if not explicitly provided
                    subject = target_task.get("subject") or f"Quick question for {company}"
                    body = target_task.get("body")
                    if not body:
                        pitch = generate_outreach_email(
                            company=company,
                            name=name,
                            custom_notes=custom_notes,
                            campaign_type=campaign_type
                        )
                        body = pitch.get("body", "")
                        subject = pitch.get("subject", subject)

                    send_res = self.sender.send_email(
                        to_email=email,
                        subject=subject,
                        body_text=body,
                        preferred_sender=preferred_sender,
                        force=bool(test_recip)
                    )

                    log_entry = {
                        "recipient": email,
                        "company": company,
                        "subject": subject,
                        "success": send_res.get("success", False),
                        "sender_email": send_res.get("sender_email"),
                        "error": send_res.get("error")
                    }
                    send_logs.append(log_entry)

                    if send_res.get("success"):
                        sent_count += 1
                    else:
                        failed_count += 1

            elif task_type == "custom":
                # Direct single/custom emails
                test_recip = target_task.get("test_recipient")
                preferred_sender = target_task.get("preferred_sender")
                recips = target_task.get("recipients", [])
                if not recips and target_task.get("email"):
                    recips = [{"email": target_task.get("email")}]

                for idx, r in enumerate(recips):
                    email = test_recip if test_recip else r.get("email", "").strip()
                    if not email:
                        continue
                    if idx > 0:
                        time.sleep(2.0)

                    subject = target_task.get("subject", "Follow up")
                    body = target_task.get("body", "")
                    send_res = self.sender.send_email(
                        to_email=email,
                        subject=subject,
                        body_text=body,
                        preferred_sender=preferred_sender,
                        force=bool(test_recip)
                    )
                    send_logs.append({
                        "recipient": email,
                        "subject": subject,
                        "success": send_res.get("success", False),
                        "sender_email": send_res.get("sender_email"),
                        "error": send_res.get("error")
                    })
                    if send_res.get("success"):
                        sent_count += 1
                    else:
                        failed_count += 1

        except Exception as e:
            error_message = str(e)
            logger.error(f"Task {task_id} execution failed: {e}", exc_info=True)

        duration = round(time.time() - start_time, 2)
        final_status = "completed" if (error_message is None and sent_count > 0) else ("failed" if error_message or (sent_count == 0 and failed_count > 0) else "completed")

        # Update persistent data
        data = self._read_data()
        for t in data.get("tasks", []):
            if t.get("id") == task_id:
                t["status"] = final_status
                t["sent_count"] = sent_count
                t["failed_count"] = failed_count
                t["duration_seconds"] = duration
                t["last_error"] = error_message
                t["send_logs"] = send_logs[-50:]  # Keep latest 50 logs per task
                break

        # Append to global scheduler logs
        log_record = {
            "id": f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
            "task_id": task_id,
            "title": target_task.get("title"),
            "date": target_task.get("date"),
            "time": target_task.get("time"),
            "status": final_status,
            "sent_count": sent_count,
            "failed_count": failed_count,
            "duration_seconds": duration,
            "executed_at": start_iso,
            "error": error_message
        }
        data.setdefault("logs", []).insert(0, log_record)
        data["logs"] = data["logs"][:200]  # retain 200 entries
        self._write_data(data)

        with self.lock:
            self.running_tasks.discard(task_id)

        logger.info(f"Task {task_id} completed in {duration}s. Status: {final_status}, Sent: {sent_count}, Failed: {failed_count}")
        return {
            "success": (final_status == "completed"),
            "status": final_status,
            "sent_count": sent_count,
            "failed_count": failed_count,
            "duration_seconds": duration,
            "error": error_message
        }

    def get_logs(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns recent execution logs."""
        data = self._read_data()
        return data.get("logs", [])[:limit]


# Global singleton
scheduler = EmailScheduler()
