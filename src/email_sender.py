import datetime
import json
import os
import random
import smtplib
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
HISTORY_FILE = DATA_DIR / "email_sent_history.json"
SENDERS_FILE = DATA_DIR / "smtp_senders.json"


class EmailSender:
    """
    Multi-Account Email Sender with Round-Robin Rotation, Daily Quota Protection,
    and automatic load balancing across 4+ email accounts.
    """

    _rotation_index = 0

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        sender_name: Optional[str] = None,
        sender_email: Optional[str] = None,
    ):
        self._ensure_history_file()
        self.senders = self._load_senders()

        # If explicit credentials were provided, override with single sender
        if user and password:
            self.senders = [{
                "id": "custom_sender",
                "name": sender_name or "Shahid Hasan",
                "email": sender_email or user,
                "password": password.replace(" ", ""),
                "host": host or "smtp.gmail.com",
                "port": int(port or 587),
                "daily_limit": 50,
                "active": True
            }]

        # Backwards compatibility attributes pointing to default/first sender
        default_sender = self.senders[0] if self.senders else {}
        self.host = default_sender.get("host", os.getenv("SMTP_HOST", "smtp.gmail.com"))
        self.port = int(default_sender.get("port", os.getenv("SMTP_PORT", 587)))
        self.user = default_sender.get("email", os.getenv("SMTP_USER", ""))
        self.password = default_sender.get("password", os.getenv("SMTP_PASSWORD", "")).replace(" ", "")
        self.sender_name = default_sender.get("name", os.getenv("SENDER_NAME", "Shahid Hasan"))
        self.sender_email = default_sender.get("email", os.getenv("SENDER_EMAIL", self.user))

    def _ensure_history_file(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not HISTORY_FILE.exists():
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump([], f)

    def _load_senders(self) -> List[Dict[str, Any]]:
        """Load sender pool from smtp_senders.json, fallback to .env."""
        if SENDERS_FILE.exists():
            try:
                with open(SENDERS_FILE, "r", encoding="utf-8") as f:
                    senders = json.load(f)
                    if isinstance(senders, list) and len(senders) > 0:
                        for s in senders:
                            s["password"] = s.get("password", "").replace(" ", "")
                        return senders
            except Exception:
                pass

        # Fallback to single .env account
        env_user = os.getenv("SMTP_USER", "")
        env_pass = os.getenv("SMTP_PASSWORD", "").replace(" ", "")
        if env_user and env_pass:
            return [{
                "id": "sender_env",
                "name": os.getenv("SENDER_NAME", "Shahid Hasan"),
                "email": os.getenv("SENDER_EMAIL", env_user),
                "password": env_pass,
                "host": os.getenv("SMTP_HOST", "smtp.gmail.com"),
                "port": int(os.getenv("SMTP_PORT", 587)),
                "daily_limit": 35,
                "active": True
            }]
        return []

    def get_history(self) -> List[Dict[str, Any]]:
        """Return all sent email logs."""
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def is_already_sent(self, to_email: str) -> bool:
        """Check if an email has already been sent to this recipient."""
        email_clean = to_email.strip().lower()
        history = self.get_history()
        for entry in history:
            if entry.get("to", "").strip().lower() == email_clean and entry.get("status") == "sent":
                return True
        return False

    def get_sender_stats(self) -> List[Dict[str, Any]]:
        """Return usage stats (sent today vs daily limit) for all senders."""
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        history = self.get_history()

        stats = []
        for s in self.senders:
            email = s["email"]
            limit = s.get("daily_limit", 35)
            active = s.get("active", True)
            sent_today = sum(
                1 for h in history
                if (h.get("sender_email") == email or (not h.get("sender_email") and email == self.user))
                and h.get("status") == "sent"
                and str(h.get("timestamp", "")).startswith(today)
            )
            remaining = max(0, limit - sent_today)
            stats.append({
                "id": s.get("id"),
                "name": s.get("name", "Shahid Hasan"),
                "email": email,
                "host": s.get("host", "smtp.gmail.com"),
                "port": s.get("port", 587),
                "daily_limit": limit,
                "sent_today": sent_today,
                "remaining_today": remaining,
                "active": active,
                "is_limit_reached": (sent_today >= limit)
            })
        return stats

    def get_available_senders(self) -> List[Dict[str, Any]]:
        """Return active senders that have not reached their daily quota."""
        stats = self.get_sender_stats()
        available_emails = {s["email"] for s in stats if s["active"] and not s["is_limit_reached"]}
        return [s for s in self.senders if s["email"] in available_emails]

    def get_next_sender(self) -> Optional[Dict[str, Any]]:
        """Pick the next available sender in round-robin order."""
        available = self.get_available_senders()
        if not available:
            # Emergency: check if any active sender exists even if quota met
            active = [s for s in self.senders if s.get("active", True)]
            if active:
                stats_map = {s["email"]: s["sent_today"] for s in self.get_sender_stats()}
                return min(active, key=lambda s: stats_map.get(s["email"], 0))
            return None

        # Round robin over available senders
        idx = EmailSender._rotation_index % len(available)
        EmailSender._rotation_index += 1
        return available[idx]

    def test_connection(self, account_email: Optional[str] = None) -> Tuple[bool, str]:
        """Test SMTP server connectivity and authentication."""
        senders_to_test = self.senders
        if account_email:
            senders_to_test = [s for s in self.senders if s["email"].lower() == account_email.lower()]

        if not senders_to_test:
            return False, "No sender accounts configured."

        all_ok = True
        messages = []
        for s in senders_to_test:
            email = s["email"]
            pwd = s.get("password", "")
            host = s.get("host", "smtp.gmail.com")
            port = int(s.get("port", 587))

            try:
                with smtplib.SMTP(host, port, timeout=12) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(email, pwd)
                messages.append(f"✅ {email}: Authenticated")
            except Exception as e:
                all_ok = False
                messages.append(f"❌ {email}: {str(e)}")

        return all_ok, " | ".join(messages)

    def record_sent(
        self,
        to_email: str,
        subject: str,
        status: str,
        details: Optional[str] = None,
        sender_email: Optional[str] = None
    ):
        """Record an email sending event in history."""
        history = self.get_history()
        record = {
            "to": to_email.strip(),
            "sender_email": (sender_email or self.sender_email).strip(),
            "subject": subject,
            "status": status,
            "timestamp": datetime.datetime.now().isoformat(),
            "details": details or ""
        }
        history.append(record)
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)

    def send_email(
        self,
        to_email: str,
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
        force: bool = False,
        preferred_sender: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Send an email via SMTP rotating through sender pool.
        If `force` is False and the email was already contacted, skips sending.
        """
        to_clean = to_email.strip()
        if not to_clean:
            return {"success": False, "error": "Recipient email address is empty"}

        if not force and self.is_already_sent(to_clean):
            return {
                "success": False,
                "skipped": True,
                "error": f"Recipient {to_clean} was already contacted previously (duplicate safety check)."
            }

        sender_account = None
        if preferred_sender:
            for s in self.senders:
                if s["email"].lower() == preferred_sender.lower():
                    sender_account = s
                    break

        if not sender_account:
            sender_account = self.get_next_sender()

        if not sender_account:
            return {
                "success": False,
                "error": "No available active sender account with remaining daily quota."
            }

        host = sender_account.get("host", "smtp.gmail.com")
        port = int(sender_account.get("port", 587))
        user = sender_account.get("email", "")
        password = sender_account.get("password", "").replace(" ", "")
        sender_name = sender_account.get("name", "Shahid Hasan")

        # Build MIME Message
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{sender_name} <{user}>"
        msg["To"] = to_clean
        msg["Date"] = formatdate(localtime=True)
        domain = user.split("@")[-1] if "@" in user else "gmail.com"
        msg["Message-ID"] = make_msgid(domain=domain)

        # Attach text part
        part_text = MIMEText(body_text, "plain", "utf-8")
        msg.attach(part_text)

        # Attach HTML part if provided
        if body_html:
            part_html = MIMEText(body_html, "html", "utf-8")
            msg.attach(part_html)

        try:
            with smtplib.SMTP(host, port, timeout=25) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(user, password)
                server.send_message(msg)

            self.record_sent(to_clean, subject, "sent", sender_email=user)
            return {
                "success": True,
                "to": to_clean,
                "sender_email": user,
                "sender_name": sender_name,
                "subject": subject
            }
        except Exception as e:
            error_msg = str(e)
            self.record_sent(to_clean, subject, "failed", error_msg, sender_email=user)
            return {
                "success": False,
                "to": to_clean,
                "sender_email": user,
                "error": error_msg
            }

    def send_batch(
        self,
        recipients: List[Dict[str, Any]],
        delay_range: Tuple[int, int] = (6, 14),
        force: bool = False,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """
        Send emails to a list of recipients rotating across active accounts with safe delays.
        Each recipient item is a dict with: 'email', 'subject', 'body_text', 'body_html'
        """
        results = {"sent": 0, "skipped": 0, "failed": 0, "details": []}

        for i, item in enumerate(recipients):
            email = item.get("email")
            subject = item.get("subject", "Quick question")
            body_text = item.get("body_text", "")
            body_html = item.get("body_html")

            status = self.send_email(email, subject, body_text, body_html, force=force)
            results["details"].append(status)

            if status.get("success"):
                results["sent"] += 1
            elif status.get("skipped"):
                results["skipped"] += 1
            else:
                results["failed"] += 1

            if on_progress:
                on_progress({
                    "current": i + 1,
                    "total": len(recipients),
                    "item": status
                })

            # Safe delay between emails if there are more to send
            if i < len(recipients) - 1:
                sleep_time = random.uniform(delay_range[0], delay_range[1])
                time.sleep(sleep_time)

        return results
