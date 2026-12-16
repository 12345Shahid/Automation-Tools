#!/usr/bin/env python3
"""
Autonomous WhatsApp Reactivation & Sales Agent (whatsapp_reactivation_agent.py)

Operates directly on WhatsApp Web via a persistent linked device in Google Chrome:
1. Zero cost: No paid Twilio / WhatsApp Cloud API fees.
2. Dual-mode:
   - CEO Outreach Mode: Reaches out to business owners to pitch the Revenue Leak Audit & Reactivation.
   - Client Reactivation Mode: Revives dead 2024-2025 customer databases using the 9-word formula.
3. Multi-Person Conversation Manager:
   - Reads incoming text messages and transcribes voice notes via faster-whisper.
   - Generates contextual 1-2 sentence replies powered by OpenCode / DeepSeek.
   - Automatically clicks the native Voice Call button when a lead requests a call!
"""

import argparse
import csv
import json
import logging
import os
import queue
import random
import re
import signal
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Confirm, Prompt

import base64
from src.whatsapp_browser import WhatsAppBrowser
from src.whatsapp_audio_processor import get_whisper, transcribe_voice_message_bytes, synthesize_speech_wav
from src.whatsapp_chat_brain import WhatsAppChatBrain
from src.ai_provider import load_ai_config, test_provider_connection

logger = logging.getLogger("whatsapp_agent")
console = Console()
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_FILE = DATA_DIR / "whatsapp_sent_history.json"


def _get_omni_memory():
    """Returns shared SQLite-backed OmnichannelMemory instance if importable."""
    try:
        from omnichannel_memory import memory as omni_memory
        return omni_memory
    except Exception as e:
        logger.debug(f"Omnichannel memory unavailable: {e}")
        return None


def load_sent_history() -> List[Dict[str, Any]]:
    if not HISTORY_FILE.exists():
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def record_sent_message(phone: str, name: str, text: str, campaign: str = "outreach"):
    history = load_sent_history()
    history.append({
        "phone": phone,
        "name": name,
        "text": text,
        "campaign": campaign,
        "timestamp": datetime.now().isoformat()
    })
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)


def is_already_messaged(phone: str) -> bool:
    clean_p = phone.replace("+", "").replace(" ", "").replace("-", "")
    for entry in load_sent_history():
        stored = entry.get("phone", "").replace("+", "").replace(" ", "").replace("-", "")
        if stored and stored == clean_p:
            return True
    return False


def run_login_flow(headless: bool = False):
    """Launches visible Chrome browser to pair WhatsApp Web with phone via QR code."""
    console.print(Panel(
        "[bold cyan]📱 WhatsApp Web Device Pairing[/bold cyan]\n\n"
        "1. A Google Chrome window will open to [bold]web.whatsapp.com[/bold].\n"
        "2. Open WhatsApp on your phone -> [bold]Settings[/bold] -> [bold]Linked Devices[/bold] -> [bold]Link a Device[/bold].\n"
        "3. Scan the QR code on your screen.\n\n"
        "[green]The session will be permanently saved to disk so you only link it once![/green]",
        border_style="cyan"
    ))

    browser = WhatsAppBrowser(headless=headless)
    try:
        browser.start()
        if browser.is_logged_in:
            console.print("[bold green]✅ WhatsApp Web is already authenticated and linked![/bold green]")
        else:
            success = browser.wait_for_manual_login(timeout_sec=120)
            if success:
                console.print("[bold green]🎉 Device successfully paired! Profile saved.[/bold green]")
            else:
                console.print("[bold red]❌ Pairing timed out. Please run --login again when ready to scan.[/bold red]")
    finally:
        browser.close()


def run_outreach_campaign(
    input_file: Path,
    max_leads: Optional[int] = None,
    delay_range: tuple = (20, 35),
    dry_run: bool = False
):
    """Executes CEO acquisition outreach campaign on WhatsApp."""
    console.print(Panel(
        f"[bold cyan]🚀 Initiating WhatsApp CEO Outreach Campaign[/bold cyan]\n"
        f"Input Queue: [white]{input_file.name}[/white]\n"
        f"Anti-Ban Pause: [yellow]{delay_range[0]}s – {delay_range[1]}s[/yellow] between contacts",
        border_style="cyan"
    ))

    # Read queue
    leads = []
    if input_file.suffix.lower() == ".json":
        with open(input_file, "r", encoding="utf-8") as f:
            leads = json.load(f)
    else:
        with open(input_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            leads = list(reader)

    if max_leads:
        leads = leads[:max_leads]

    console.print(f"[green]Loaded [bold]{len(leads)}[/bold] contact(s) from {input_file.name}[/green]\n")

    if dry_run:
        console.print("[yellow]🔍 DRY-RUN MODE: Previewing messages without opening WhatsApp.[/yellow]\n")
        table = Table(title="Outreach Message Preview", border_style="cyan")
        table.add_column("Name / Company", style="white")
        table.add_column("Phone Number", style="green")
        table.add_column("WhatsApp Pitch", style="yellow")

        for l in leads:
            name = l.get("name") or l.get("full_name") or l.get("first_name", "Lead")
            company = l.get("company", "Company")
            phone = l.get("phone_e164") or l.get("phone") or "N/A"
            pitch = l.get("whatsapp_text") or (
                f"Hey {name.split()[0]}, saw {company}'s work. "
                "Put together a quick 1-page digital revenue leak audit for your team showing where traffic drops off after-hours. "
                "We set up 24/7 WhatsApp AI booking & performance lead reactivation—mind if I send the breakdown over here?"
            )
            table.add_row(f"{name} ({company})", phone, pitch)
        console.print(table)
        return

    browser = WhatsAppBrowser(headless=False)
    browser.start()

    if not browser.is_logged_in:
        console.print("[yellow]WhatsApp not logged in. Waiting for device pairing...[/yellow]")
        if not browser.wait_for_manual_login(timeout_sec=90):
            console.print("[bold red]❌ Failed to authenticate WhatsApp. Exiting.[/bold red]")
            browser.close()
            return

    sent_count = 0
    skipped_count = 0
    omni_memory = _get_omni_memory()

    for idx, lead in enumerate(leads):
        name = lead.get("name") or lead.get("full_name") or lead.get("first_name", "there")
        first_name = name.split()[0] if name else "there"
        company = lead.get("company", "your company")
        phone = lead.get("phone_e164") or lead.get("phone") or ""

        if not phone:
            console.print(f"[dim]⏩ Skipping {name} (no phone number)[/dim]")
            skipped_count += 1
            continue

        if omni_memory and omni_memory.is_opted_out(phone):
            console.print(f"[dim]⛔ Skipping +{phone} (opted out / not interested)[/dim]")
            skipped_count += 1
            continue

        if is_already_messaged(phone) or (omni_memory and omni_memory.has_prior_outreach(phone)):
            console.print(f"[dim]⏩ Skipping +{phone} (already messaged previously)[/dim]")
            skipped_count += 1
            continue

        pitch = lead.get("whatsapp_text")
        if not pitch:
            pitch = (
                f"Hey {first_name}, saw {company}'s work. "
                "Put together a quick 1-page revenue leak audit for your team showing where after-hours mobile traffic drops off. "
                "We set up 24/7 AI WhatsApp booking and zero-risk performance lead reactivation—mind if I share the 1-page overview with you here?"
            )

        console.print(f"[cyan]📤 ({idx+1}/{len(leads)}) Contacting [bold]{name}[/bold] (+{phone})...[/cyan]")
        ok = browser.open_chat(phone)
        if ok:
            sent_ok = browser.send_text_message(pitch)
            if sent_ok:
                record_sent_message(phone, name, pitch, campaign="ceo_outreach")
                if omni_memory:
                    omni_memory.record_message(
                        phone,
                        "outbound",
                        pitch,
                        msg_type="text",
                        company_name=company,
                        contact_name=name,
                        campaign_source="ceo_outreach",
                    )
                console.print(f"[bold green]✔ Sent successfully to {name} (+{phone})[/bold green]")
                sent_count += 1
            else:
                console.print(f"[red]❌ Failed to send message to {name}[/red]")
        else:
            console.print(f"[red]❌ Could not open chat for +{phone} (invalid WhatsApp number or blocked)[/red]")

        # Humanized delay between messages
        if idx < len(leads) - 1:
            wait_sec = random.randint(*delay_range)
            console.print(f"[dim]⏳ Waiting {wait_sec}s before next contact to simulate natural human pacing...[/dim]")
            time.sleep(wait_sec)

    console.print(Panel(
        f"[bold green]✅ Outreach Batch Completed![/bold green]\n"
        f"Messages Sent: [bold]{sent_count}[/bold] | Skipped: [bold]{skipped_count}[/bold]",
        border_style="green"
    ))
    console.print("[cyan]Leaving browser open to monitor for instant replies. Press Ctrl+C when done.[/cyan]")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        browser.close()


def run_reactivation_campaign(
    client_csv: Path,
    company_name: str,
    service_name: str,
    delay_range: tuple = (15, 30),
    dry_run: bool = False
):
    """Executes 9-word lead reactivation sequence for a client's past customer database."""
    console.print(Panel(
        f"[bold green]🔄 Running Lead Reactivation Sprint for: {company_name}[/bold green]\n"
        f"Target Service: [white]{service_name}[/white]\n"
        f"Input Database: [white]{client_csv.name}[/white]",
        border_style="green"
    ))

    with open(client_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        records = list(reader)

    if dry_run:
        console.print("[yellow]🔍 PREVIEW: 9-Word Reactivation Messages[/yellow]")
        for r in records[:5]:
            fname = r.get("first_name") or r.get("name", "there").split()[0]
            phone = r.get("phone", "N/A")
            msg = f"Hi {fname}, are you still looking to get your {service_name} done this month?"
            console.print(f"• +{phone} ({fname}): [italic]\"{msg}\"[/italic]")
        return

    browser = WhatsAppBrowser(headless=False)
    browser.start()

    if not browser.is_logged_in:
        if not browser.wait_for_manual_login(timeout_sec=90):
            browser.close()
            return

    omni_memory = _get_omni_memory()
    for idx, r in enumerate(records):
        fname = r.get("first_name") or r.get("name", "there").split()[0]
        full_name = r.get("name") or fname
        phone = r.get("phone", "")
        if not phone or is_already_messaged(phone):
            continue
        if omni_memory and (omni_memory.is_opted_out(phone) or omni_memory.has_prior_outreach(phone)):
            continue

        msg = f"Hi {fname}, are you still looking to get your {service_name} done this month?"
        console.print(f"[cyan]🔄 ({idx+1}/{len(records)}) Reactivating [bold]{fname}[/bold] (+{phone})...[/cyan]")
        if browser.open_chat(phone):
            if browser.send_text_message(msg):
                record_sent_message(phone, fname, msg, campaign=f"reactivation_{company_name}")
                if omni_memory:
                    omni_memory.record_message(
                        phone,
                        "outbound",
                        msg,
                        msg_type="text",
                        company_name=company_name,
                        contact_name=full_name,
                        campaign_source=f"reactivation_{company_name}",
                    )
            wait_sec = random.randint(*delay_range)
            console.print(f"[dim]⏳ Pausing {wait_sec}s...[/dim]")
            time.sleep(wait_sec)

    browser.close()


def _save_whatsapp_lead_csv(phone: str, title: str, capture: Dict[str, Any], intent: str = ""):
    """Persists voluntarily shared lead details extracted during WhatsApp chats."""
    if not capture or not any(str(v).strip() for v in capture.values() if v):
        return
    leads_csv = DATA_DIR / "whatsapp_leads.csv"
    is_new = not leads_csv.exists()
    try:
        with open(leads_csv, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if is_new:
                writer.writerow(["Timestamp", "Phone", "DisplayName", "ContactName", "Company", "Email", "BusinessType", "PreferredTime", "MeetingPlatform", "Intent"])
            writer.writerow([
                datetime.now().isoformat(),
                phone,
                title,
                capture.get("name", ""),
                capture.get("company", ""),
                capture.get("email", ""),
                capture.get("business_type", ""),
                capture.get("preferred_time", ""),
                capture.get("meeting_platform", ""),
                intent,
            ])
        console.print(f"[bold green]💾 Saved captured lead details for {title or phone} -> {leads_csv.name}[/bold green]")
    except Exception as e:
        logger.debug(f"Failed saving lead CSV: {e}")


def _normalize_inbound_sig(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())).strip()[:180]


def _is_automated_bot_menu(text: str) -> bool:
    """Detects WhatsApp Business automated greetings, IVR menus, and email-redirect auto-replies."""
    low = (text or "").lower()
    if not low.strip():
        return False
    bot_markers = (
        "please select an option",
        "from above given choices",
        "given choices",
        "reply with 1",
        "press 1",
        "type *",
        "select an option",
        "choose an option",
        "automated message",
        "this is an automated",
        "away message",
        "out of office",
        "we are currently closed",
        "outside our working hours",
        "thank you for contacting",
        "thanks for contacting",
        "welcome to ",
        "how can we help you today?",
        "how may we assist you",
        "reach out to our marketing team",
        "marketingmanager@",
    )
    return any(m in low for m in bot_markers)


def _should_trigger_online_audit(incoming_text: str) -> bool:
    """
    Returns True ONLY when an inbound prospect is actively talking / showing interest
    in the free offers (never wasted on cold non-responders or opt-outs).
    """
    txt = (incoming_text or "").strip().lower()
    if not txt or len(txt) < 2:
        return False

    opt_out_phrases = (
        "stop", "not interested", "no thanks", "no thank you", "unsubscribe",
        "wrong number", "spam", "remove me", "do not message", "don't message",
        "leave me alone", "block", "fuck",
    )
    if any(p in txt for p in opt_out_phrases) or txt in ("no", "nah", "nope"):
        return False

    interest_signals = (
        "yes", "yeah", "yep", "sure", "interested", "tell me", "how", "free",
        "website", "site", "seo", "chatbot", "chatgpt", "google", "rank",
        "more", "details", "info", "call", "meeting", "zoom", "meet",
        "time", "price", "cost", "what", "sounds good", "send", "share",
        "show", "ok", "okay", "alright", "let's", "lets", "talk", "when",
        "available", "tomorrow", "today", "reactivat",
    )
    if any(sig in txt for sig in interest_signals):
        return True
    # Any substantive multi-word reply from a prospect chatting with us
    return len(txt.split()) >= 4


class WhatsAppInboundSession:
    """
    Reusable stateful inbound reply handler supporting:
    - Multi-DM scanning, typing-settle debounce, voice note transcription
    - On-demand Online Presence Quick Audit ONLY when a prospect is talking/interested
    - Persistent OmnichannelMemory + master_leads.csv & whatsapp_leads.csv syncing
    Used by both `run_listen_daemon()` and `one_click_agent.py` (during 6-hour runs).
    """

    def __init__(
        self,
        mode: str = "ceo_acquisition",
        company_name: str = "",
        service_name: str = "",
        allow_calls: bool = False,
        allow_incoming_calls: bool = True,
        voice_model: Optional[str] = None,
        master_csv_path: Optional[Path] = None,
    ):
        self.mode = mode
        self.allow_calls = allow_calls
        self.allow_incoming_calls = allow_incoming_calls
        self.voice_model = voice_model
        self.brain = WhatsAppChatBrain(mode=mode, company_name=company_name, service_name=service_name)
        self.omni_memory = _get_omni_memory()
        self.master_csv_path = master_csv_path
        self.state_file = DATA_DIR / "listen_state.json"

        state_data: Dict[str, Any] = {
            "last_answered": {},
            "voice_transcripts": {},
            "recorded_ids": [],
            "audited_contacts": {},
            "bot_muted_chats": {},
            "recent_inbound_sigs": {},
            "auto_reply_counts": {},
        }
        if self.state_file.exists():
            try:
                loaded = json.loads(self.state_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    state_data["last_answered"] = loaded.get("last_answered", {}) or {}
                    state_data["voice_transcripts"] = loaded.get("voice_transcripts", {}) or {}
                    state_data["recorded_ids"] = loaded.get("recorded_ids", []) or []
                    state_data["audited_contacts"] = loaded.get("audited_contacts", {}) or {}
                    state_data["bot_muted_chats"] = loaded.get("bot_muted_chats", {}) or {}
                    state_data["recent_inbound_sigs"] = loaded.get("recent_inbound_sigs", {}) or {}
                    state_data["auto_reply_counts"] = loaded.get("auto_reply_counts", {}) or {}
            except Exception:
                pass

        self.last_answered: Dict[str, str] = state_data["last_answered"]
        self.voice_transcripts: Dict[str, str] = state_data["voice_transcripts"]
        self.recorded_ids_list: List[str] = state_data["recorded_ids"][-500:]
        self.recorded_ids = set(self.recorded_ids_list)
        self.audited_contacts: Dict[str, str] = state_data["audited_contacts"]
        self.bot_muted_chats: Dict[str, str] = state_data["bot_muted_chats"]
        self.recent_inbound_sigs: Dict[str, List[str]] = state_data["recent_inbound_sigs"]
        self.auto_reply_counts: Dict[str, int] = state_data["auto_reply_counts"]

        self.startup_ts = time.time()
        self.baseline_read_ids: Dict[str, str] = {}
        self.baseline_read_ts: Dict[str, int] = {}

    def persist_state(self):
        try:
            if len(self.voice_transcripts) > 400:
                for k in list(self.voice_transcripts.keys())[:-300]:
                    self.voice_transcripts.pop(k, None)
            payload = {
                "last_answered": self.last_answered,
                "voice_transcripts": self.voice_transcripts,
                "recorded_ids": self.recorded_ids_list[-500:],
                "audited_contacts": self.audited_contacts,
                "bot_muted_chats": self.bot_muted_chats,
                "recent_inbound_sigs": self.recent_inbound_sigs,
                "auto_reply_counts": self.auto_reply_counts,
                "updated_at": datetime.now().isoformat(),
            }
            self.state_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            logger.debug(f"Failed persisting listen state: {e}")

    def snapshot_read_baselines_and_aliases(self, chats_snapshot: List[Dict[str, Any]]):
        for c in chats_snapshot:
            cid = c.get("chat_id", "")
            real_phone = c.get("phone") or ""
            phone = real_phone or cid
            title = c.get("title") or ""
            clean_title = "" if (not title or title.strip().startswith("+") or title.replace(" ", "").isdigit()) else title.strip()
            if self.omni_memory and phone and cid:
                try:
                    self.omni_memory.resolve_contact(
                        phone,
                        aliases=[cid, cid.split("@")[0]],
                        display_name=clean_title,
                    )
                except Exception as e:
                    logger.debug(f"Alias resolution skip for {cid}: {e}")
            lid = c.get("latest_msg_id", "")
            lt = int(c.get("last_msg_t", 0) or 0)
            if cid and int(c.get("unread_count", 0)) == 0:
                if lid:
                    self.baseline_read_ids[cid] = lid
                self.baseline_read_ts[cid] = lt

    def _get_lead_store(self):
        try:
            from src.lead_store import DEFAULT_MASTER_CSV, LocalLeadStore
            return LocalLeadStore(self.master_csv_path or DEFAULT_MASTER_CSV)
        except Exception:
            return None

    def _maybe_run_on_demand_audit(
        self,
        phone: str,
        cid: str,
        title: str,
        incoming_summary: str,
        aliases: List[str],
    ) -> str:
        """
        Runs a lightweight online presence audit ONCE when an engaged prospect is
        actively talking about the free offers. Returns context note string for LLM.
        """
        if self.mode != "ceo_acquisition":
            return ""

        store = self._get_lead_store()
        lead_row = store.find_by_phone(phone) if store else None
        audit_key = (lead_row.get("lead_id") if lead_row else "") or phone or cid

        # Return cached audit summary if already performed for this prospect
        if lead_row and lead_row.get("online_audit_summary"):
            return f"Online Presence Audit (already checked): {lead_row['online_audit_summary']}"
        if audit_key in self.audited_contacts:
            return f"Online Presence Audit (already checked): {self.audited_contacts[audit_key]}"

        if not _should_trigger_online_audit(incoming_summary):
            return ""

        company = (lead_row.get("company_name") if lead_row else "") or ""
        website = (lead_row.get("website") if lead_row else "") or ""
        city = ((lead_row.get("location") if lead_row else "") or "Dubai").split(",")[0].strip()
        category = (lead_row.get("category") if lead_row else "") or ""

        if not company and self.omni_memory:
            try:
                rec = self.omni_memory.get_contact_record(phone, aliases=aliases)
                company = (rec.get("company_name") or "").strip()
                if company.lower() in ("unknown", "client", ""):
                    company = ""
            except Exception:
                pass
        if not company and title and not title.strip().startswith("+") and not title.replace(" ", "").isdigit():
            company = title.strip()

        if not company and not website:
            return ""

        try:
            from src.online_presence_audit import run_online_presence_audit
            console.print(f"[bold yellow]🔎 Prospect is engaged — running on-demand online presence check for {company or website}...[/bold yellow]")
            audit = run_online_presence_audit(
                company_name=company,
                website=website,
                city=city,
                category=category,
                check_rankings=True,
                timeout=6.0,
            )
            summary = audit.get("summary", "")
            if summary:
                self.audited_contacts[audit_key] = summary
                self.persist_state()
                if store and lead_row:
                    store.update_lead(lead_row["lead_id"], {
                        "campaign_segment": audit.get("segment") or lead_row.get("campaign_segment", ""),
                        "website": audit.get("website_url") or lead_row.get("website", ""),
                        "online_audit_summary": summary,
                    })
                if self.omni_memory:
                    self.omni_memory.update_contact_intel(
                        phone,
                        aliases=aliases,
                        key_facts=[f"Segment: {audit.get('segment')}", summary],
                    )
                console.print(f"[green]✔ On-demand audit complete: {summary}[/green]")
                return f"Online Presence Audit (just checked right now): {summary} (Segment: {audit.get('segment')})"
        except Exception as e:
            logger.debug(f"On-demand online presence audit skipped: {e}")
        return ""

    def check_and_answer_incoming_call(
        self,
        browser: WhatsAppBrowser,
        stop_event: Optional[threading.Event] = None,
    ) -> bool:
        """
        Checks WhatsApp Web for a ringing incoming call. If detected and
        `allow_incoming_calls` is enabled with `GEMINI_API_KEY` set, picks up
        the call automatically and runs Sarah via Gemini Live with autonomous hang-up.
        """
        if not self.allow_incoming_calls:
            return False
        if not os.getenv("GEMINI_API_KEY", "").strip():
            return False
        if not hasattr(browser, "detect_incoming_call"):
            return False

        try:
            incoming = browser.detect_incoming_call()
        except Exception as e:
            logger.debug(f"Incoming call check error: {e}")
            return False

        if not isinstance(incoming, dict) or incoming.get("ringing") is not True:
            return False

        caller_name = (incoming.get("caller_name") or "Unknown Caller").strip()
        caller_phone = (incoming.get("caller_phone") or "").strip()
        call_kind = "video" if incoming.get("is_video") else "voice"
        console.print(
            f"\n[bold green]📲 Incoming WhatsApp {call_kind} call from {caller_name}"
            f"{f' (+{caller_phone})' if caller_phone else ''} — picking up with Sarah (Gemini Live)![/bold green]"
        )

        if not browser.accept_incoming_call():
            console.print("[bold red]❌ Failed clicking Accept on incoming WhatsApp call.[/bold red]")
            return False

        run_gemini_live_call_on_browser(
            browser=browser,
            phone=caller_phone or caller_name,
            call_direction="inbound",
            caller_name=caller_name,
            model=self.voice_model,
            already_connected=True,
            chat_already_open=True,
            stop_event=stop_event,
            omni_memory=self.omni_memory,
            master_csv_path=self.master_csv_path,
        )
        return True

    def poll_once(self, browser: WhatsAppBrowser, stop_event: Optional[threading.Event] = None) -> int:
        """
        Polls WhatsApp Web once for:
        1) Ringing incoming WhatsApp voice calls (auto-picked up via Gemini Live), and
        2) Unread/new incoming DMs (text & voice notes), replying to each pending thread.
        Returns number of calls/chats handled in this poll.
        """
        if self.check_and_answer_incoming_call(browser, stop_event=stop_event):
            return 1

        chats = browser.get_dm_chats_snapshot()
        candidates = []
        now_epoch = time.time()

        for c in chats:
            cid = c.get("chat_id", "")
            if not cid:
                continue
            unread = int(c.get("unread_count", 0) or 0)
            latest_id = c.get("latest_msg_id", "")
            latest_from_me = bool(c.get("latest_from_me"))
            last_t = int(c.get("last_msg_t", 0) or 0)

            if latest_id and latest_id == self.last_answered.get(cid):
                continue

            c_phone = c.get("phone") or ""
            if cid in self.bot_muted_chats or (c_phone and c_phone in self.bot_muted_chats):
                if latest_id:
                    self.last_answered[cid] = latest_id
                    self.persist_state()
                continue

            if unread > 0:
                if last_t == 0 or (now_epoch - last_t) < 86400 or last_t >= (self.startup_ts - 60):
                    candidates.append(c)
            elif (
                latest_id
                and not latest_from_me
                and latest_id != self.baseline_read_ids.get(cid)
                and last_t > self.baseline_read_ts.get(cid, int(self.startup_ts - 60))
            ):
                candidates.append(c)

        candidates.sort(key=lambda x: x.get("last_msg_t") or 0)
        replied_count = 0

        for c in candidates:
            if stop_event and stop_event.is_set():
                break
            cid = c["chat_id"]
            real_phone = c.get("phone") or ""
            phone = real_phone or cid
            title = c.get("title") or real_phone or cid.split("@")[0]
            aliases = [cid, cid.split("@")[0]]
            clean_title = "" if (not title or title.strip().startswith("+") or title.replace(" ", "").isdigit()) else title.strip()
            display_name = clean_title.split()[0] if clean_title else "there"

            if self.omni_memory and display_name == "there":
                try:
                    rec = self.omni_memory.get_contact_record(phone, aliases=aliases)
                    known_name = (rec.get("contact_name") or "").strip()
                    if known_name and known_name not in ("Client", "there", "Unknown"):
                        display_name = known_name.split()[0]
                except Exception:
                    pass

            settle_start = time.time()
            while time.time() - settle_start < 5.0 and not (stop_event and stop_event.is_set()):
                fresh = next((x for x in browser.get_dm_chats_snapshot() if x.get("chat_id") == cid), c)
                age = time.time() - float(fresh.get("last_msg_t") or 0)
                if fresh.get("is_typing_or_recording") or (fresh.get("last_msg_t") and age < 2.0):
                    try:
                        browser.page.wait_for_timeout(1200)
                    except Exception:
                        break
                else:
                    break

            console.print(f"\n[cyan]💬 Opening chat: [bold]{title}[/bold] ({'+' + real_phone if real_phone else cid})...[/cyan]")
            if not browser.open_chat_by_id(cid, phone=real_phone):
                console.print(f"[dim yellow]⚠️ Could not open chat for {title}, skipping this tick.[/dim yellow]")
                continue

            history = browser.get_conversation_history(max_messages=16, chat_id=cid)
            if not history:
                continue

            for msg in history:
                mid = msg.get("id", "")
                if msg.get("is_voice_note") and mid in self.voice_transcripts and not msg.get("text"):
                    msg["text"] = self.voice_transcripts[mid]

            pending_incoming = []
            last_ans_id = self.last_answered.get(cid, "")
            for msg in reversed(history):
                if msg.get("sender") == "assistant" or (last_ans_id and msg.get("id") == last_ans_id):
                    break
                pending_incoming.append(msg)
            pending_incoming.reverse()

            if not pending_incoming:
                latest_hist_id = history[-1].get("id", "")
                if latest_hist_id:
                    self.last_answered[cid] = latest_hist_id
                    self.persist_state()
                continue

            for msg in pending_incoming:
                mid = msg.get("id", "")
                if msg.get("is_voice_note"):
                    if mid and mid in self.voice_transcripts:
                        msg["text"] = self.voice_transcripts[mid]
                    else:
                        console.print(f"[bold magenta]🎙️ Incoming voice note ({msg.get('duration', '?')}s) from {title} — decrypting & transcribing...[/bold magenta]")
                        audio_bytes = browser.extract_voice_note_bytes_by_id(mid, chat_id=cid)
                        transcription = transcribe_voice_message_bytes(audio_bytes) if audio_bytes else None
                        if transcription:
                            msg["text"] = transcription
                            if mid:
                                self.voice_transcripts[mid] = transcription
                            console.print(f"[bold green]🗣️ [Voice Note -> Text]:[/bold green] \"{transcription}\"")
                        else:
                            msg["text"] = "[Unintelligible voice note]"
                            console.print("[dim yellow]⚠️ Could not transcribe voice note cleanly.[/dim yellow]")

                if self.omni_memory and mid:
                    self.omni_memory.record_message(
                        phone,
                        "inbound",
                        msg.get("text", ""),
                        msg_type="voice_note" if msg.get("is_voice_note") else "text",
                        company_name=title if clean_title else "",
                        wa_msg_id=mid,
                        aliases=aliases,
                        display_name=clean_title,
                    )
                    if mid not in self.recorded_ids:
                        self.recorded_ids.add(mid)
                        self.recorded_ids_list.append(mid)

            summary_in = " | ".join(
                (f"[Voice] {m.get('text')}" if m.get("is_voice_note") else m.get("text", ""))
                for m in pending_incoming
            )
            console.print(f"[dim]📩 {title}: \"{summary_in}\"[/dim]")

            # Anti-bot-loop & automated menu guard: never loop with another clinic's auto-responder
            store = self._get_lead_store()
            lead_row = store.find_by_phone(phone) if store else None
            sig = _normalize_inbound_sig(summary_in)
            prev_sigs = self.recent_inbound_sigs.get(cid, [])
            is_repeat_loop = bool(sig and sig in prev_sigs[-4:])
            is_bot_menu = _is_automated_bot_menu(summary_in)
            cur_replies = int(self.auto_reply_counts.get(cid, 0) or 0)

            if sig:
                prev_sigs.append(sig)
                self.recent_inbound_sigs[cid] = prev_sigs[-6:]

            mute_reason = ""
            if is_repeat_loop:
                mute_reason = "repeated identical message (auto-responder loop)"
            elif is_bot_menu and cur_replies >= 1:
                mute_reason = "automated clinic menu/greeting bot"
            elif is_bot_menu and len(history) <= 3:
                mute_reason = "initial automated clinic greeting/menu"
            elif cur_replies >= 10:
                mute_reason = "max consecutive auto-reply cap (10)"

            if mute_reason:
                console.print(f"[bold yellow]🔇 Stopping & muting auto-replies for {title}: {mute_reason}[/bold yellow]")
                self.bot_muted_chats[cid] = mute_reason
                if phone:
                    self.bot_muted_chats[phone] = mute_reason
                self.last_answered[cid] = pending_incoming[-1].get("id") or self.last_answered.get(cid, "")
                self.baseline_read_ids[cid] = self.last_answered[cid]
                if store and lead_row:
                    store.update_lead(lead_row["lead_id"], {"reply_status": "auto_bot_muted", "notes": mute_reason})
                self.persist_state()
                continue

            mem_ctx = ""
            if self.omni_memory:
                mem_raw = self.omni_memory.build_llm_context(phone, aliases=aliases)
                if "No previous interactions" not in mem_raw:
                    mem_ctx = mem_raw

            # On-demand Online Presence Audit ONLY when prospect is engaged & talking
            audit_note = self._maybe_run_on_demand_audit(phone, cid, title, summary_in, aliases)
            context_notes_parts = []
            if audit_note:
                context_notes_parts.append(audit_note)

            if lead_row and lead_row.get("campaign_segment"):
                context_notes_parts.append(f"Lead campaign segment from CSV: {lead_row['campaign_segment']}")

            t_llm = time.time()
            decision = self.brain.formulate_reply(
                history,
                contact_name=display_name,
                context_notes="\n".join(context_notes_parts),
                memory_context=mem_ctx,
                allow_calls=self.allow_calls,
            )
            llm_ms = round((time.time() - t_llm) * 1000)
            reply_text = decision.get("reply_text", "").strip()
            should_call = bool(decision.get("should_call")) if self.allow_calls else False
            lead_capture = decision.get("lead_capture") or {}
            intent = str(decision.get("intent", "neutral"))
            memory_notes = list(decision.get("memory_notes") or [])
            promise_made = str(decision.get("promise_made") or "").strip()

            if lead_capture.get("meeting_platform"):
                memory_notes.append(f"Preferred meeting platform: {lead_capture['meeting_platform']}")

            console.print(f"[bold cyan]🤖 AI ({llm_ms}ms, intent={intent}):[/bold cyan] \"{reply_text}\"")

            if lead_capture:
                _save_whatsapp_lead_csv(phone, title, lead_capture, intent=intent)

            # Sync reply / booking progress right back to master_leads.csv
            if store and lead_row:
                csv_updates: Dict[str, Any] = {"reply_status": intent}
                if lead_capture.get("preferred_time"):
                    csv_updates["preferred_time"] = lead_capture["preferred_time"]
                if lead_capture.get("meeting_platform"):
                    csv_updates["meeting_platform"] = lead_capture["meeting_platform"]
                if lead_capture.get("email") and not lead_row.get("email"):
                    csv_updates["email"] = lead_capture["email"]
                store.update_lead(lead_row["lead_id"], csv_updates)

            if intent in ("booking", "interested", "wants_call") and (
                lead_capture.get("preferred_time") or lead_capture.get("meeting_platform")
            ):
                console.print(Panel(
                    f"[bold green]📅 HOT LEAD / MEETING TIME CAPTURED![/bold green]\n"
                    f"Contact: [bold]{title}[/bold] ({phone})\n"
                    f"Convenient Time: [yellow]{lead_capture.get('preferred_time') or 'Pending'}[/yellow]\n"
                    f"Platform: [cyan]{lead_capture.get('meeting_platform') or 'Ask Zoom / Google Meet'}[/cyan]\n"
                    f"Intent: {intent}",
                    border_style="bright_green",
                ))

            if self.omni_memory:
                self.omni_memory.update_contact_intel(
                    phone,
                    aliases=aliases,
                    lead_capture=lead_capture,
                    intent=intent,
                    key_facts=memory_notes,
                    promises_made=[promise_made] if promise_made else None,
                )

            if reply_text:
                typing_wait_ms = int(min(3000, max(900, 750 + len(reply_text) * 14)))
                try:
                    browser.page.wait_for_timeout(typing_wait_ms)
                except Exception:
                    pass

                if browser.send_text_message(reply_text):
                    replied_count += 1
                    self.auto_reply_counts[cid] = int(self.auto_reply_counts.get(cid, 0) or 0) + 1
                    self.last_answered[cid] = pending_incoming[-1].get("id") or self.last_answered.get(cid, "")
                    self.baseline_read_ids[cid] = self.last_answered[cid]
                    if self.omni_memory:
                        out_id = f"out_{int(time.time() * 1000)}"
                        self.omni_memory.record_message(
                            phone,
                            "outbound",
                            reply_text,
                            msg_type="text",
                            company_name=title if clean_title else "",
                            wa_msg_id=out_id,
                            aliases=aliases,
                            display_name=clean_title,
                            meta={"intent": intent},
                        )
                        self.omni_memory.compact_if_needed(
                            phone,
                            self.brain.summarize_older_turns,
                            aliases=aliases,
                        )
                    self.persist_state()
                else:
                    console.print(f"[bold red]❌ Failed sending reply to {title}[/bold red]")

            if should_call and self.allow_calls:
                console.print(f"[bold yellow]📞 Lead requested call — placing WhatsApp Voice Call to {title}...[/bold yellow]")
                if os.getenv("GEMINI_API_KEY", "").strip():
                    run_gemini_live_call_on_browser(
                        browser=browser,
                        phone=phone,
                        call_direction="outbound",
                        caller_name=clean_title or title,
                        model=self.voice_model,
                        already_connected=False,
                        chat_already_open=True,
                        stop_event=stop_event,
                        omni_memory=self.omni_memory,
                        master_csv_path=self.master_csv_path,
                    )
                else:
                    browser.click_voice_call_button()

        return replied_count


def run_listen_daemon(
    mode: str = "ceo_acquisition",
    company_name: str = "",
    service_name: str = "",
    allow_calls: bool = False,
    allow_incoming_calls: bool = True,
    voice_model: Optional[str] = None,
    headless: bool = False,
    existing_browser: Optional[WhatsAppBrowser] = None,
    inbound_session: Optional[WhatsAppInboundSession] = None,
):
    """
    Autonomous multi-user WhatsApp Web listener:
    - Auto-picks up incoming WhatsApp voice calls via Gemini Live and hangs up autonomously when done
    - Scans all 1-on-1 DMs (unread sidebar chats AND active open chat), skipping groups/channels/self
    - Debounces rapid multi-bubble bursts and checks live typing/recording presence
    - Decrypts & transcribes incoming voice notes (PTT / audio) via local faster-whisper small.en
    - Runs on-demand Online Presence Quick Audits ONLY when a prospect is engaged & talking
    - Maintains isolated per-contact memory (OmnichannelMemory) and syncs Zoom/Meet bookings to CSV
    """
    os.environ["VOICE_CALL_MODE"] = "1"
    cfg = load_ai_config()
    active_prov = cfg.get("provider", "offline")
    active_llm_label = f"{active_prov}/{cfg.get('model')}"
    if active_prov in ("dahl", "mixroute") and os.getenv("MOONMATH_API_KEY"):
        timeout_sec = 4.5 if active_prov == "mixroute" else 3.5
        max_ms = 4000 if active_prov == "mixroute" else 2200
        probe = test_provider_connection(active_prov, cfg.get("api_key", ""), cfg.get("model"), timeout=timeout_sec)
        if probe.get("status") != "ok" or not probe.get("reply") or (probe.get("latency_ms") or 9999) > max_ms:
            os.environ["FAST_VOICE_LLM_PROVIDER"] = "moonmath"
            active_llm_label = "moonmath/deepseek-v4-flash-0731 (fast failover)"

    incoming_call_status = (
        "ON (Gemini Live + Auto-Hangup)"
        if (allow_incoming_calls and os.getenv("GEMINI_API_KEY", "").strip())
        else "OFF"
    )
    console.print(Panel(
        f"[bold magenta]👂 Autonomous Multi-User WhatsApp Conversational Agent[/bold magenta]\n"
        f"Mode: [bold]{mode}[/bold] | AI: [bold]{active_llm_label}[/bold] • Whisper small.en (local)\n"
        f"Capabilities: Dual-Track Free Offers • On-Demand Online Audit • Zoom/Meet Booking\n"
        f"Voice Calling: Incoming Auto-Answer: [bold]{incoming_call_status}[/bold] • Outbound On-Request: {'ON' if allow_calls else 'PAUSED'}",
        border_style="magenta"
    ))

    # Pre-warm local Whisper so incoming voice notes transcribe immediately
    get_whisper()

    inbound = inbound_session or WhatsAppInboundSession(
        mode=mode,
        company_name=company_name,
        service_name=service_name,
        allow_calls=allow_calls,
        allow_incoming_calls=allow_incoming_calls,
        voice_model=voice_model,
    )

    stop_requested = threading.Event()
    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM)

    def _request_clean_stop(signum, frame):
        stop_requested.set()

    signal.signal(signal.SIGINT, _request_clean_stop)
    signal.signal(signal.SIGTERM, _request_clean_stop)

    owns_browser = existing_browser is None
    if existing_browser is not None:
        browser = existing_browser
    else:
        browser = WhatsAppBrowser(headless=headless)
        browser.start()

    if not browser.is_logged_in:
        if not browser.wait_for_manual_login(timeout_sec=120):
            signal.signal(signal.SIGINT, prev_sigint)
            signal.signal(signal.SIGTERM, prev_sigterm)
            if owns_browser:
                browser.close()
            os.environ.pop("FAST_VOICE_LLM_PROVIDER", None)
            os.environ.pop("VOICE_CALL_MODE", None)
            return

    console.print("[green]✔ WhatsApp Web authenticated. Snapshotting existing read threads...[/green]")
    inbound.snapshot_read_baselines_and_aliases(browser.get_dm_chats_snapshot())

    console.print("[bold cyan]🟢 Listening live for incoming voice calls, texts & voice notes across all DM chats...[/bold cyan]")
    loop_ticks = 0
    empty_snapshot_streak = 0
    unpaired_warned = False

    try:
        while not stop_requested.is_set():
            if browser.page.is_closed():
                console.print("[yellow]Browser closed — stopping listener.[/yellow]")
                break

            loop_ticks += 1
            chats = browser.get_dm_chats_snapshot()
            if not chats:
                empty_snapshot_streak += 1
            else:
                empty_snapshot_streak = 0

            # Periodic session keepalive watchdog (every ~45s or if snapshots stall)
            if loop_ticks % 45 == 0 or empty_snapshot_streak >= 10:
                empty_snapshot_streak = 0
                conn_state = browser.check_and_recover_connection()
                if conn_state == "unpaired":
                    if not unpaired_warned:
                        console.print("[bold red]⚠️ WhatsApp Web was unlinked on phone! Scan QR with --login to re-link.[/bold red]")
                        unpaired_warned = True
                    browser.page.wait_for_timeout(5000)
                    continue
                elif conn_state == "recovered":
                    unpaired_warned = False
                    inbound.snapshot_read_baselines_and_aliases(browser.get_dm_chats_snapshot())
                elif conn_state == "connected":
                    unpaired_warned = False

            inbound.poll_once(browser, stop_event=stop_requested)

            try:
                browser.page.wait_for_timeout(1000)
            except Exception:
                break

    except KeyboardInterrupt:
        console.print("\n[yellow]Stopping listener cleanly...[/yellow]")
    finally:
        signal.signal(signal.SIGINT, prev_sigint)
        signal.signal(signal.SIGTERM, prev_sigterm)
        inbound.persist_state()
        os.environ.pop("FAST_VOICE_LLM_PROVIDER", None)
        os.environ.pop("VOICE_CALL_MODE", None)
        browser.close()


def run_single_test_message(phone: str, text: Optional[str] = None):
    """Sends a single test message to verify chat opening and dispatch."""
    clean_p = phone.replace("+", "").replace(" ", "").replace("-", "")
    test_text = text or "👋 Hi! This is a test message from your autonomous WhatsApp Reactivation Agent."

    console.print(Panel(
        f"[bold cyan]🧪 Testing WhatsApp Message Dispatch[/bold cyan]\n"
        f"Recipient Phone: [bold green]+{clean_p}[/bold green]\n"
        f"Message: [italic]\"{test_text}\"[/italic]",
        border_style="cyan"
    ))

    browser = WhatsAppBrowser(headless=False)
    try:
        browser.start()
        if not browser.is_logged_in:
            console.print("[yellow]WhatsApp session not authenticated. Waiting for login...[/yellow]")
            if not browser.wait_for_manual_login(timeout_sec=120):
                console.print("[bold red]❌ Failed to authenticate. Exiting.[/bold red]")
                return

        console.print(f"[cyan]💬 Opening chat with +{clean_p}...[/cyan]")
        if browser.open_chat(clean_p):
            time.sleep(1.5)
            console.print("[cyan]⌨️ Typing test message...[/cyan]")
            ok = browser.send_text_message(test_text)
            if ok:
                console.print(f"[bold green]✔ Test message successfully delivered to +{clean_p}![/bold green]")
                console.print("[dim]Leaving browser open for 10s so you can see it on your screen...[/dim]")
                time.sleep(10)
            else:
                console.print(f"[bold red]❌ Failed to send message in chat.[/bold red]")
        else:
            console.print(f"[bold red]❌ Could not open chat for +{clean_p}. Check if number has active WhatsApp.[/bold red]")
    finally:
        browser.close()


def run_gemini_live_call_on_browser(
    browser: WhatsAppBrowser,
    phone: str,
    *,
    call_direction: str = "outbound",
    caller_name: str = "",
    model: Optional[str] = None,
    voice: str = "Aoede",
    already_connected: bool = False,
    chat_already_open: bool = False,
    max_duration_sec: float = 300.0,
    idle_timeout_sec: float = 35.0,
    stop_event: Optional[threading.Event] = None,
    omni_memory=None,
    master_csv_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Runs a full-duplex Gemini Live WhatsApp Voice Call on an ALREADY-OPEN `WhatsAppBrowser`.
    Supports BOTH:
      - Outbound calls (`call_direction="outbound"`, `already_connected=False`)
      - Incoming call pickup (`call_direction="inbound"`, `already_connected=True`)
    Includes autonomous hang-up (`end_call` tool + farewell safety net + silence watchdog)
    with graceful audio drain so Sarah finishes her goodbye before clicking End Call.
    """
    from src.gemini_live_bridge import GeminiLiveVoiceSession

    prev_voice_mode = os.environ.get("VOICE_CALL_MODE")
    os.environ["VOICE_CALL_MODE"] = "1"
    if omni_memory is None:
        omni_memory = _get_omni_memory()

    # Load contact & online-presence audit context for continuity
    mem_parts: List[str] = []
    if omni_memory and phone:
        try:
            mem_raw = omni_memory.build_llm_context(phone)
            if mem_raw and "No previous interactions" not in mem_raw:
                mem_parts.append(mem_raw)
        except Exception:
            pass
    try:
        from src.lead_store import DEFAULT_MASTER_CSV, LocalLeadStore
        store = LocalLeadStore(master_csv_path or DEFAULT_MASTER_CSV)
        lead_row = store.find_by_phone(phone) if phone else None
        if lead_row:
            mem_parts.append(
                f"Business: {lead_row.get('company_name')} | City: {lead_row.get('location')} | "
                f"Segment: {lead_row.get('campaign_segment') or 'has_website'} | "
                f"Website: {lead_row.get('website') or 'None'}"
            )
            if lead_row.get("online_audit_summary"):
                mem_parts.append(f"Online Audit: {lead_row['online_audit_summary']}")
            if not caller_name and lead_row.get("company_name"):
                caller_name = str(lead_row.get("company_name"))
    except Exception:
        pass
    mem_context = "\n".join(mem_parts)

    ai_pcm_q: "queue.Queue[str]" = queue.Queue(maxsize=400)
    interrupt_flag = threading.Event()
    hangup_event = threading.Event()
    hangup_meta: Dict[str, Any] = {"reason": "", "requested_at": 0.0}

    def _on_gemini_audio(pcm24k_b64: str):
        if ai_pcm_q.full():
            try:
                ai_pcm_q.get_nowait()
            except Exception:
                pass
        try:
            ai_pcm_q.put_nowait(pcm24k_b64)
        except Exception:
            pass

    def _on_gemini_interrupted():
        while not ai_pcm_q.empty():
            try:
                ai_pcm_q.get_nowait()
            except Exception:
                break
        interrupt_flag.set()

    def _on_gemini_transcript(speaker: str, text: str):
        tag = "🗣️ [Lead]" if speaker == "lead" else "✨ [Sarah]"
        color = "bold green" if speaker == "lead" else "bold magenta"
        console.print(f"[{color}]{tag}:[/{color}] {text}")

    def _on_gemini_hangup(reason: str):
        hangup_meta["reason"] = reason or "conversation_complete"
        if not hangup_meta["requested_at"]:
            hangup_meta["requested_at"] = time.time()
        hangup_event.set()
        console.print(f"[bold yellow]📴 Sarah decided call is complete ({hangup_meta['reason']}) — draining goodbye audio before hang-up...[/bold yellow]")

    live_session = GeminiLiveVoiceSession(
        model=model,
        voice_name=voice,
        memory_context=mem_context,
        call_direction=call_direction,
        caller_name=caller_name,
        enable_end_call_tool=True,
        on_audio_chunk=_on_gemini_audio,
        on_interrupted=_on_gemini_interrupted,
        on_transcript=_on_gemini_transcript,
        on_hangup_requested=_on_gemini_hangup,
    )

    if not live_session.start(timeout_sec=15.0):
        console.print(f"[bold red]❌ Could not connect Gemini Live session:[/bold red] {live_session.error}")
        if prev_voice_mode is None:
            os.environ.pop("VOICE_CALL_MODE", None)
        return {"connected": False, "error": live_session.error}

    console.print(
        f"[bold green]⚡ Gemini Live connected ([white]{live_session.active_model}[/white], {live_session.setup_ms}ms, direction={call_direction})[/bold green]"
    )

    prev_live_cb = getattr(browser, "on_live_pcm_callback", None)
    browser.on_live_pcm_callback = live_session.send_caller_pcm16

    call_ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    call_start_ms = int(time.time() * 1000)
    answered_at_iso: Optional[str] = None
    intro_triggered = False
    ai_hung_up = False
    end_reason = "remote_or_unknown"
    wa_voip_metrics: Dict[str, Any] = {}
    bridge_telemetry: Dict[str, Any] = {}

    try:
        call_started = False
        if already_connected:
            call_started = True
        else:
            opened = True if chat_already_open else browser.open_chat(phone)
            if opened:
                if not chat_already_open:
                    time.sleep(2)
                call_start_ms = int(time.time() * 1000)
                if browser.click_voice_call_button():
                    call_started = True
                    console.print("[bold green]✔ WhatsApp Voice Call ringing... Pick up on your phone![/bold green]")
                else:
                    console.print("[bold red]❌ Could not initiate WhatsApp Voice Call (see data/call_attempt.png).[/bold red]")

        if call_started:
            call_start = time.time()
            answered_time: Optional[float] = None
            inactive_count = 0
            last_status_poll = 0.0
            last_log_status = None
            last_log_print = 0.0
            idle_check_in_sent = False
            idle_check_in_ts = 0.0
            status: Dict[str, Any] = {
                "is_active": True,
                "connected": already_connected,
                "timer": None,
                "status_text": "connected" if already_connected else "calling",
            }

            if already_connected:
                intro_triggered = True
                answered_time = time.time()
                answered_at_iso = datetime.now().isoformat()
                browser.set_live_stream_mode(True)
                browser.set_call_connected(True, protect_greeting_ms=0)
                live_session.trigger_greeting()
                console.print(
                    "[bold green]🎉 Incoming call PICKED UP — streaming live 16kHz/24kHz PCM with Gemini Live![/bold green]"
                )

            while time.time() - call_start < max_duration_sec:
                if stop_event and stop_event.is_set():
                    console.print("[yellow]Stop requested — hanging up call cleanly...[/yellow]")
                    browser.hangup_call()
                    ai_hung_up = True
                    end_reason = "stop_requested"
                    break

                if browser.page and browser.page.is_closed():
                    console.print("[yellow]Browser window closed — ending call.[/yellow]")
                    end_reason = "browser_closed"
                    break

                # 1. Handle immediate caller barge-in cancellation
                if interrupt_flag.is_set():
                    interrupt_flag.clear()
                    browser.clear_ai_stream_queue()
                    # If caller spoke up with a new question while a heuristic farewell hangup was pending, cancel hangup!
                    if hangup_event.is_set() and live_session.hangup_source != "tool_call":
                        hangup_event.clear()
                        hangup_meta["requested_at"] = 0.0
                        live_session.cancel_pending_hangup()
                        console.print("[dim]🔄 Caller spoke again — cancelling pending hang-up to continue conversation.[/dim]")

                # 2. Drain up to 8 pending 24kHz PCM chunks every 25ms tick
                drained = 0
                while not ai_pcm_q.empty() and drained < 8:
                    if interrupt_flag.is_set():
                        break
                    try:
                        pcm_b64 = ai_pcm_q.get_nowait()
                        browser.enqueue_ai_pcm24k(pcm_b64)
                        drained += 1
                    except queue.Empty:
                        break

                # 3. Poll call DOM/VoIP status + handle autonomous hang-up drain every ~250ms
                now = time.time()
                if now - last_status_poll >= 0.25:
                    last_status_poll = now
                    status = browser.get_call_status()
                    cur_status_txt = f"{status.get('status_text')} (Connected: {status.get('connected')})"
                    if cur_status_txt != last_log_status or (now - last_log_print > 4.0):
                        console.print(f"[dim]📞 Call status: {cur_status_txt}[/dim]")
                        last_log_status = cur_status_txt
                        last_log_print = now

                    if (status.get("connected") or status.get("timer")) and not intro_triggered:
                        intro_triggered = True
                        answered_time = time.time()
                        answered_at_iso = datetime.now().isoformat()
                        browser.set_live_stream_mode(True)
                        browser.set_call_connected(True, protect_greeting_ms=0)
                        live_session.trigger_greeting()
                        console.print(
                            f"[bold green]🎉 Call ANSWERED ({status.get('timer', '0:01')}) — "
                            f"streaming live 16kHz/24kHz PCM with Gemini Live![/bold green]"
                        )

                    # 3a. Execute autonomous graceful hang-up once goodbye audio has finished playing
                    if hangup_event.is_set():
                        elapsed_since_req = now - (hangup_meta.get("requested_at") or now)
                        telem = browser.get_bridge_telemetry()
                        q_len = int(telem.get("scheduledQueueLen", 0) or 0)
                        speaking_until_ms = float(telem.get("aiSpeakingUntil", 0) or 0)
                        now_ms = time.time() * 1000.0
                        audio_finished = (
                            ai_pcm_q.empty()
                            and q_len == 0
                            and (speaking_until_ms == 0 or now_ms >= speaking_until_ms + 850.0)
                        )
                        if (elapsed_since_req >= 1.2 and audio_finished) or elapsed_since_req >= 8.0:
                            browser.hangup_call()
                            ai_hung_up = True
                            end_reason = f"ai_hangup:{hangup_meta.get('reason') or 'conversation_complete'}"
                            console.print(
                                f"[bold green]📴 Sarah hung up cleanly ({end_reason}).[/bold green]"
                            )
                            break

                    # 3b. Silence / idle watchdog when call is connected
                    if answered_time is not None and not hangup_event.is_set() and idle_timeout_sec > 0:
                        silent_for = now - max(answered_time, live_session.last_activity_ts)
                        if not idle_check_in_sent and silent_for >= idle_timeout_sec:
                            idle_check_in_sent = True
                            idle_check_in_ts = now
                            console.print("[dim]⏳ Line silent — prompting Sarah to gently check in...[/dim]")
                            live_session.trigger_check_in()
                        elif idle_check_in_sent and (now - max(idle_check_in_ts, live_session.last_activity_ts)) >= 14.0:
                            console.print("[yellow]📴 No response after check-in — hanging up cleanly (idle silence).[/yellow]")
                            browser.hangup_call()
                            ai_hung_up = True
                            end_reason = "ai_hangup:idle_silence"
                            break

                    # 3c. Remote hang-up / rejection detection
                    is_ended_signal = (status.get("status_text") == "ended")
                    if answered_time is not None:
                        if not status.get("is_active"):
                            inactive_count += 1
                            if (is_ended_signal and inactive_count >= 4) or (inactive_count >= 14 and now - answered_time > 8):
                                console.print("[yellow]Call ended cleanly.[/yellow]")
                                end_reason = "remote_hangup"
                                break
                        else:
                            inactive_count = 0
                    else:
                        if not status.get("is_active"):
                            inactive_count += 1
                            if (is_ended_signal and inactive_count >= 4 and now - call_start > 5) or (inactive_count >= 14 and now - call_start > 20):
                                console.print("[yellow]Call was not answered or rejected.[/yellow]")
                                end_reason = "no_answer_or_rejected"
                                break
                        else:
                            inactive_count = 0

                try:
                    browser.page.wait_for_timeout(25)
                except Exception:
                    break
            else:
                console.print("[yellow]⏱ Max call duration reached — hanging up cleanly.[/yellow]")
                browser.hangup_call()
                ai_hung_up = True
                end_reason = "ai_hangup:max_duration"
    except KeyboardInterrupt:
        console.print("\n[yellow]Hanging up Gemini Live call...[/yellow]")
        browser.hangup_call()
        ai_hung_up = True
        end_reason = "keyboard_interrupt"
    except Exception as e:
        console.print(f"[yellow]Gemini Live call monitor exited: {e}[/yellow]")
        end_reason = f"error:{e}"
    finally:
        browser.on_live_pcm_callback = prev_live_cb
        browser.set_call_connected(False)
        browser.set_live_stream_mode(False)
        browser.clear_ai_stream_queue()
        try:
            bridge_telemetry = browser.get_bridge_telemetry()
            wa_voip_metrics = browser.get_latest_voip_internal_logs(call_start_ms)
        except Exception:
            pass

        live_summary = live_session.stop(save_recordings=True, file_prefix=f"call_{call_ts_tag}")
        if prev_voice_mode is None:
            os.environ.pop("VOICE_CALL_MODE", None)
        else:
            os.environ["VOICE_CALL_MODE"] = prev_voice_mode

        if omni_memory and phone:
            try:
                transcript_lines = [
                    f"{t.get('sender')}: {t.get('text')}"
                    for t in live_summary.get("transcript_turns", [])
                    if t.get("text")
                ]
                call_summary = " | ".join(transcript_lines[:6]) or (
                    f"Gemini Live {call_direction} voice call ({live_summary.get('model')}), connected={bool(answered_at_iso)}"
                )
                omni_memory.record_call(
                    phone,
                    outcome=(
                        f"answered_gemini_live_{call_direction}"
                        if answered_at_iso
                        else "no_answer"
                    ),
                    duration_sec=int(live_summary.get("caller_audio_metrics", {}).get("dur_sec", 0)),
                    summary=call_summary[:400],
                )
            except Exception as e:
                logger.debug(f"Memory record_call skip: {e}")

        transcript_file = DATA_DIR / "latest_call_transcript.json"
        payload = {
            "engine": "gemini_live",
            "call_direction": call_direction,
            "phone": phone,
            "caller_name": caller_name,
            "timestamp": datetime.now().isoformat(),
            "answered_at": answered_at_iso,
            "intro_triggered": intro_triggered,
            "ai_hung_up": ai_hung_up,
            "end_reason": end_reason,
            "hangup_requested": live_summary.get("hangup_requested"),
            "hangup_reason": live_summary.get("hangup_reason"),
            "hangup_source": live_summary.get("hangup_source"),
            "llm_provider": live_summary.get("model"),
            "setup_ms": live_summary.get("setup_ms"),
            "first_greeting_ms": live_summary.get("first_greeting_ms"),
            "chunks_sent": live_summary.get("chunks_sent"),
            "chunks_received": live_summary.get("chunks_received"),
            "interruptions": live_summary.get("interruptions"),
            "history": live_summary.get("transcript_turns", []),
            "caller_audio_metrics": live_summary.get("caller_audio_metrics"),
            "sarah_audio_metrics": live_summary.get("sarah_audio_metrics"),
            "wav_files": live_summary.get("wav_files"),
            "bridge_telemetry": bridge_telemetry,
            "wa_voip_metrics": wa_voip_metrics,
        }
        try:
            with open(transcript_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            console.print(f"[dim]💾 Gemini Live call telemetry saved to: {transcript_file}[/dim]")
        except Exception as e:
            logger.debug(f"Failed saving Gemini Live call telemetry: {e}")

    return payload


def run_gemini_live_call(phone: str, model: Optional[str] = None, voice: str = "Aoede"):
    """
    Places a standalone WhatsApp Voice Call powered by sub-second Gemini Live native
    audio-to-audio WebSocket streaming (`gemini-4-live` with automatic fallbacks)
    and autonomous hang-up when Sarah finishes the call.
    """
    console.print(Panel(
        f"[bold cyan]📞 Placing Gemini Live Full-Duplex WhatsApp Call[/bold cyan]\n"
        f"Target Phone: [bold green]+{phone.lstrip('+')}[/bold green]\n"
        f"Voice Persona: [bold magenta]Sarah ({voice})[/bold magenta]\n"
        f"AI Stack: [white]Native Audio WebSocket ({model or 'gemini-4-live'} -> flash-live fallback) • 24kHz/16kHz Bridge • Auto-Hangup[/white]",
        border_style="cyan",
    ))

    browser = WhatsAppBrowser(headless=False)
    browser.start()
    try:
        if not browser.is_logged_in:
            if not browser.wait_for_manual_login(timeout_sec=120):
                console.print("[bold red]❌ WhatsApp not authenticated.[/bold red]")
                return
        run_gemini_live_call_on_browser(
            browser=browser,
            phone=phone,
            call_direction="outbound",
            model=model,
            voice=voice,
            already_connected=False,
            chat_already_open=False,
        )
    finally:
        browser.close()


def run_direct_call(phone: str, force_legacy: bool = False, model: Optional[str] = None):
    """Directly calls a lead via WhatsApp Web (prefers Gemini Live audio-to-audio when GEMINI_API_KEY is present)."""
    if not force_legacy and os.getenv("GEMINI_API_KEY", "").strip():
        return run_gemini_live_call(phone, model=model)
    return _run_legacy_direct_call(phone)


def _run_legacy_direct_call(phone: str):
    """Legacy serial Whisper + HTTP LLM + Edge-TTS fallback call loop."""
    os.environ["VOICE_CALL_MODE"] = "1"
    # Pre-check LLM latency & select fast failover for live real-time voice
    cfg = load_ai_config()
    active_llm_label = f"{cfg.get('provider')}/{cfg.get('model')}"
    if cfg.get("provider") == "dahl" and os.getenv("MOONMATH_API_KEY"):
        probe = test_provider_connection("dahl", cfg.get("api_key", ""), cfg.get("model"), timeout=3.5)
        if probe.get("status") != "ok" or not probe.get("reply") or (probe.get("latency_ms") or 9999) > 2200:
            os.environ["FAST_VOICE_LLM_PROVIDER"] = "moonmath"
            active_llm_label = "moonmath/deepseek-v4-flash-0731 (Dahl slow/thinking -> <1.5s voice failover)"

    console.print(Panel(
        f"[bold cyan]📞 Placing Direct WhatsApp Voice Call[/bold cyan]\n"
        f"Target Phone: [bold green]+{phone}[/bold green]\n"
        f"Voice Persona: [bold magenta]Sarah (Digital Growth Partners)[/bold magenta]\n"
        f"AI Stack: [white]Whisper small.en (local) • Edge-TTS (JennyNeural 16kHz) • {active_llm_label}[/white]",
        border_style="cyan"
    ))

    import array
    import io
    import math
    import wave

    call_ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    recordings_dir = DATA_DIR / "call_recordings"
    recordings_dir.mkdir(parents=True, exist_ok=True)
    recordings_log: List[Dict[str, Any]] = []

    def _analyze_and_save_wav(wav_bytes: bytes, filename: str) -> Dict[str, Any]:
        out_path = recordings_dir / filename
        metrics: Dict[str, Any] = {
            "file": f"data/call_recordings/{filename}",
            "bytes": len(wav_bytes),
            "dur_sec": 0.0,
            "sample_rate": 0,
            "rms_dbfs": -120.0,
            "peak_dbfs": -120.0,
        }
        try:
            out_path.write_bytes(wav_bytes)
            with wave.open(io.BytesIO(wav_bytes), "rb") as w:
                sr = w.getframerate()
                n_frames = w.getnframes()
                sw = w.getsampwidth()
                raw = w.readframes(n_frames)
            metrics["sample_rate"] = sr
            metrics["dur_sec"] = round(n_frames / float(sr), 3) if sr else 0.0
            if sw == 2 and raw:
                samples = array.array("h")
                samples.frombytes(raw)
                if samples:
                    peak = max(abs(s) for s in samples) / 32768.0
                    rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
                    metrics["rms_dbfs"] = round(20.0 * math.log10(rms), 2) if rms > 1e-9 else -120.0
                    metrics["peak_dbfs"] = round(20.0 * math.log10(peak), 2) if peak > 1e-9 else -120.0
        except Exception as e:
            metrics["error"] = str(e)
        return metrics

    # Pre-warm Whisper model & opening greeting before placing call (0ms delay on answer)
    get_whisper()
    intro_msg = (
        "Hi, this is Sarah from Digital Growth Partners, "
        "thanks for picking up, how's your day going?"
    )
    intro_wav_b64 = synthesize_speech_wav(intro_msg)
    intro_audio_metrics: Dict[str, Any] = {}
    if intro_wav_b64:
        intro_audio_metrics = _analyze_and_save_wav(
            base64.b64decode(intro_wav_b64),
            f"call_{call_ts_tag}_sarah_0.wav",
        )
        recordings_log.append({
            "role": "sarah",
            "turn": 0,
            "text": intro_msg,
            "timestamp": datetime.now().isoformat(),
            **intro_audio_metrics,
        })

    browser = WhatsAppBrowser(headless=False)
    brain = WhatsAppChatBrain(mode="ceo_acquisition")
    call_history: List[Dict[str, Any]] = []
    history_lock = threading.Lock()
    intro_spoken = False
    answered_at_iso: Optional[str] = None
    vad_packets_received = 0
    caller_rec_idx = 0
    sarah_rec_idx = 0
    stop_worker = threading.Event()
    call_ended_flag = threading.Event()
    call_start_ms = int(time.time() * 1000)
    wa_voip_metrics: Dict[str, Any] = {}
    incoming_speech_q: "queue.Queue[str]" = queue.Queue()
    outgoing_tts_q: "queue.Queue[tuple]" = queue.Queue()

    def speech_worker():
        nonlocal caller_rec_idx, sarah_rec_idx
        while not stop_worker.is_set() or not incoming_speech_q.empty():
            try:
                base64_audio = incoming_speech_q.get(timeout=0.3)
            except queue.Empty:
                if stop_worker.is_set():
                    break
                continue

            try:
                t_start = time.time()
                raw_bytes = base64.b64decode(base64_audio)
                with history_lock:
                    caller_rec_idx += 1
                    c_idx = caller_rec_idx
                caller_metrics = _analyze_and_save_wav(
                    raw_bytes,
                    f"call_{call_ts_tag}_caller_{c_idx}.wav",
                )
                caller_text = transcribe_voice_message_bytes(raw_bytes)
                stt_ms = round((time.time() - t_start) * 1000)
                with history_lock:
                    recordings_log.append({
                        "role": "caller",
                        "turn": c_idx,
                        "text": caller_text or "",
                        "stt_ms": stt_ms,
                        "timestamp": datetime.now().isoformat(),
                        **caller_metrics,
                    })
                if not caller_text or len(caller_text) < 2:
                    console.print(
                        f"[dim yellow]⚠️ Audio pulse #{c_idx} ({caller_metrics.get('dur_sec')}s, "
                        f"rms {caller_metrics.get('rms_dbfs')} dBFS) below speech clarity threshold.[/dim yellow]"
                    )
                    continue

                console.print(
                    f"\n[bold green]🗣️ [You Spoke #{c_idx}] ({stt_ms}ms STT, "
                    f"{caller_metrics.get('dur_sec')}s, {caller_metrics.get('rms_dbfs')} dBFS):[/bold green] \"{caller_text}\""
                )
                with history_lock:
                    call_history.append({
                        "sender": "lead",
                        "text": caller_text,
                        "timestamp": datetime.now().isoformat(),
                        "stt_ms": stt_ms,
                        "audio_file": caller_metrics.get("file"),
                        "audio_metrics": caller_metrics,
                    })
                    hist_snapshot = list(call_history)

                if stop_worker.is_set() or call_ended_flag.is_set():
                    break

                t_llm = time.time()
                console.print("[dim cyan]🧠 Sarah is thinking of a reply...[/dim cyan]")
                decision = brain.formulate_reply(
                    hist_snapshot,
                    contact_name="there",
                    context_notes=(
                        "LIVE VOICE CALL: Reply naturally in 1 short spoken sentence "
                        "strictly between 10 and 18 words so speech stays under 5 seconds."
                    ),
                )
                llm_ms = round((time.time() - t_llm) * 1000)

                if stop_worker.is_set() or call_ended_flag.is_set():
                    break

                reply_text = (decision or {}).get("reply_text") or (
                    "We help businesses capture missed leads automatically with zero upfront risk. "
                    "Want me to send a quick summary on WhatsApp?"
                )

                t_tts = time.time()
                wav_b64 = synthesize_speech_wav(reply_text)
                tts_ms = round((time.time() - t_tts) * 1000)
                with history_lock:
                    sarah_rec_idx += 1
                    s_idx = sarah_rec_idx
                sarah_metrics: Dict[str, Any] = {}
                if wav_b64:
                    sarah_metrics = _analyze_and_save_wav(
                        base64.b64decode(wav_b64),
                        f"call_{call_ts_tag}_sarah_{s_idx}.wav",
                    )
                    recordings_log.append({
                        "role": "sarah",
                        "turn": s_idx,
                        "text": reply_text,
                        "llm_ms": llm_ms,
                        "tts_ms": tts_ms,
                        "timestamp": datetime.now().isoformat(),
                        **sarah_metrics,
                    })

                console.print(
                    f"[bold magenta]✨ [Sarah Replies #{s_idx}] (LLM {llm_ms}ms, TTS {tts_ms}ms, "
                    f"{sarah_metrics.get('dur_sec', 0)}s):[/bold magenta] \"{reply_text}\""
                )

                with history_lock:
                    call_history.append({
                        "sender": "assistant",
                        "text": reply_text,
                        "timestamp": datetime.now().isoformat(),
                        "llm_ms": llm_ms,
                        "tts_ms": tts_ms,
                        "audio_file": sarah_metrics.get("file"),
                        "audio_metrics": sarah_metrics,
                    })

                if wav_b64 and not (stop_worker.is_set() or call_ended_flag.is_set()):
                    outgoing_tts_q.put((reply_text, wav_b64))
            except Exception as e:
                logger.error(f"Error in speech worker: {e}")
                console.print(f"[bold red]❌ Error handling caller speech:[/bold red] {e}")

    def on_caller_spoke(base64_audio: str):
        nonlocal vad_packets_received
        vad_packets_received += 1
        incoming_speech_q.put(base64_audio)

    worker_thread = threading.Thread(target=speech_worker, daemon=True)
    worker_thread.start()

    browser.on_caller_speech_callback = on_caller_spoke
    browser.start()

    try:
        if not browser.is_logged_in:
            if not browser.wait_for_manual_login(timeout_sec=120):
                console.print("[bold red]❌ WhatsApp not authenticated.[/bold red]")
                return

        if browser.open_chat(phone):
            time.sleep(2)
            call_start_ms = int(time.time() * 1000)
            call_ok = browser.click_voice_call_button()
            if call_ok:
                console.print("[bold green]✔ WhatsApp Voice Call ringing... Pick up on your phone![/bold green]")

                call_start = time.time()
                answered_time = None
                inactive_count = 0
                last_log_status = None
                last_poll_print = 0.0

                while time.time() - call_start < 240:  # Up to 4 minutes
                    if browser.page.is_closed():
                        console.print("[yellow]Browser window closed — ending call monitor.[/yellow]")
                        break

                    # Drain synthesized Sarah replies cleanly without interrupting active utterance
                    if not outgoing_tts_q.empty():
                        try:
                            is_busy = browser.page.evaluate("() => Date.now() < (window.__aiSpeakingUntil || 0)")
                        except Exception:
                            is_busy = False
                        if not is_busy:
                            try:
                                _, reply_wav_b64 = outgoing_tts_q.get_nowait()
                                ok = browser.play_ai_speech(reply_wav_b64)
                                if ok:
                                    console.print("[bold green]🔊 Sarah is speaking reply into call![/bold green]")
                            except queue.Empty:
                                pass

                    status = browser.get_call_status()
                    cur_status_txt = f"{status.get('status_text')} (Connected: {status.get('connected')})"
                    if cur_status_txt != last_log_status or (time.time() - last_poll_print > 3.0):
                        console.print(f"[dim]📞 Call status: {cur_status_txt}[/dim]")
                        last_log_status = cur_status_txt
                        last_poll_print = time.time()

                    # Detect when call is ANSWERED
                    if (status.get("connected") or status.get("timer")) and not intro_spoken:
                        intro_spoken = True
                        # Brief settle beat so peer earpiece route & jitter buffer stabilize before syllable 1
                        browser.page.wait_for_timeout(250)
                        answered_time = time.time()
                        answered_at_iso = datetime.now().isoformat()
                        protect_ms = int((intro_audio_metrics.get("dur_sec", 4.5) + 1.0) * 1000)
                        protect_ms = max(5500, min(8500, protect_ms))
                        browser.set_call_connected(True, protect_greeting_ms=protect_ms)
                        console.print(f"[bold green]🎉 Call ANSWERED! In-call timer: {status.get('timer', '0:01')}[/bold green]")
                        console.print("[cyan]🗣️ Streaming Sarah's opening greeting into call microphone...[/cyan]")

                        with history_lock:
                            call_history.append({
                                "sender": "assistant",
                                "text": intro_msg,
                                "timestamp": datetime.now().isoformat(),
                                "prewarmed": True,
                                "audio_file": intro_audio_metrics.get("file"),
                                "audio_metrics": intro_audio_metrics,
                            })
                        if intro_wav_b64:
                            ok = browser.play_ai_speech(intro_wav_b64, protect_greeting_ms=protect_ms)
                            if ok:
                                console.print("[bold magenta]✨ Sarah is speaking intro greeting into your call now![/bold magenta]")
                            else:
                                console.print("[bold red]⚠️ Failed to inject Sarah speech into Web Audio.[/bold red]")

                    # Detect disconnect safely
                    is_ended_signal = (status.get("status_text") == "ended")
                    if answered_time is not None:
                        if not status.get("is_active"):
                            inactive_count += 1
                            if is_ended_signal and inactive_count >= 4:
                                console.print("[yellow]Call ended cleanly (worklet stop signal).[/yellow]")
                                call_ended_flag.set()
                                break
                            if inactive_count >= 12 and time.time() - answered_time > 10:
                                console.print("[yellow]Call ended by caller.[/yellow]")
                                call_ended_flag.set()
                                break
                        else:
                            inactive_count = 0
                    else:
                        if not status.get("is_active"):
                            inactive_count += 1
                            if is_ended_signal and inactive_count >= 4 and time.time() - call_start > 5:
                                console.print("[yellow]Call ended before answer (worklet stop signal).[/yellow]")
                                call_ended_flag.set()
                                break
                            if inactive_count >= 12 and time.time() - call_start > 20:
                                console.print("[yellow]Call was not answered or rejected.[/yellow]")
                                call_ended_flag.set()
                                break
                        else:
                            inactive_count = 0

                    # Pump Playwright event loop smoothly instead of blocking with time.sleep
                    try:
                        browser.page.wait_for_timeout(300)
                    except Exception:
                        console.print("[yellow]Browser session ended.[/yellow]")
                        break
            else:
                console.print("[bold red]❌ Could not initiate WhatsApp Voice Call (see data/call_attempt.png).[/bold red]")

    except KeyboardInterrupt:
        console.print("\n[yellow]Hanging up call...[/yellow]")
        call_ended_flag.set()
        browser.hangup_call()
    except Exception as e:
        console.print(f"[yellow]Call monitor exited: {e}[/yellow]")
    finally:
        call_ended_flag.set()
        try:
            if browser.page and not browser.page.is_closed():
                browser.page.evaluate("() => { if (window.__flushVadAudio) window.__flushVadAudio('call_end'); }")
                browser.page.wait_for_timeout(300)
        except Exception:
            pass
        browser.set_call_connected(False)
        try:
            if browser.page and not browser.page.is_closed():
                browser.page.wait_for_timeout(800)
            else:
                time.sleep(0.8)
            wa_voip_metrics = browser.get_latest_voip_internal_logs(call_start_ms)
        except Exception as e:
            logger.debug(f"Failed collecting WhatsApp VoIP metrics: {e}")
        stop_worker.set()
        worker_thread.join(timeout=5)
        os.environ.pop("FAST_VOICE_LLM_PROVIDER", None)
        os.environ.pop("VOICE_CALL_MODE", None)

        # Save transcript + audio telemetry + WhatsApp VoIP metrics for post-call audit
        transcript_file = DATA_DIR / "latest_call_transcript.json"
        try:
            with history_lock:
                payload = {
                    "phone": phone,
                    "timestamp": datetime.now().isoformat(),
                    "answered_at": answered_at_iso,
                    "intro_spoken": intro_spoken,
                    "vad_packets_received": vad_packets_received,
                    "llm_provider": active_llm_label,
                    "total_turns": len(call_history),
                    "history": call_history,
                    "recordings": recordings_log,
                    "wa_voip_metrics": wa_voip_metrics,
                }
            with open(transcript_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            console.print(f"[dim]💾 Call transcript & analytics saved to: {transcript_file}[/dim]")
        except Exception as e:
            logger.debug(f"Failed to save call transcript: {e}")
        browser.close()


def main():
    parser = argparse.ArgumentParser(description="Autonomous WhatsApp Reactivation & Sales Agent")
    parser.add_argument("--login", action="store_true", help="Launch Chrome to link WhatsApp Web via QR code")
    parser.add_argument("--outreach", action="store_true", help="Execute CEO package outreach campaign")
    parser.add_argument("--reactivate", action="store_true", help="Execute 9-word customer reactivation for client database")
    parser.add_argument("--listen", action="store_true", help="Run autonomous conversation daemon (text + voice notes + calls)")
    parser.add_argument("--call", type=str, default=None, help="Place a direct WhatsApp voice call to a phone number")
    parser.add_argument("--test-message", type=str, default=None, help="Send a single test message to a phone number (e.g. +1234567890)")
    parser.add_argument("--text", type=str, default=None, help="Custom text for test message")
    parser.add_argument("--input", "-i", type=str, default=None, help="Path to leads CSV/JSON queue")
    parser.add_argument("--company", type=str, default="Digital Growth Partners", help="Company name for client campaign")
    parser.add_argument("--service", type=str, default="services", help="Service name for client campaign")
    parser.add_argument("--max", "-m", type=int, default=None, help="Limit number of leads to process")
    parser.add_argument("--dry-run", action="store_true", help="Preview messages without opening WhatsApp")
    parser.add_argument("--allow-calls", action="store_true", help="Allow listener to place outgoing voice calls when requested")
    parser.add_argument("--no-incoming-calls", action="store_true", help="Disable auto-answering incoming WhatsApp voice calls")
    parser.add_argument("--voice-model", type=str, default=None, help="Gemini Live voice model override (default: gemini-4-live)")
    parser.add_argument("--legacy-voice", action="store_true", help="Use legacy Whisper + Edge-TTS voice pipeline instead of Gemini Live")
    parser.add_argument("--headless", action="store_true", help="Run Chrome headless during --listen")

    args = parser.parse_args()

    console.print(Panel(
        f"[bold green]⚡ Autonomous WhatsApp Reactivation & Sales Agent[/bold green]\n"
        f"[white]Channels:[/white] WhatsApp Web (Playwright) • Voice Notes (Whisper) • Voice Calling (WebRTC)",
        border_style="bright_green"
    ))

    if args.login:
        run_login_flow(headless=False)
    elif args.outreach:
        in_file = Path(args.input or "data/whatsapp_calling_queue_20261117_151945.csv")
        if not in_file.exists():
            console.print(f"[bold red]❌ Input file not found:[/bold red] {in_file}")
            sys.exit(1)
        run_outreach_campaign(in_file, max_leads=args.max, dry_run=args.dry_run)
    elif args.reactivate:
        if not args.input:
            console.print("[bold red]❌ Please provide --input <client_dead_leads.csv>[/bold red]")
            sys.exit(1)
        run_reactivation_campaign(Path(args.input), company_name=args.company, service_name=args.service, dry_run=args.dry_run)
    elif args.listen:
        run_listen_daemon(
            mode="ceo_acquisition" if not args.reactivate else "client_reactivation",
            company_name=args.company,
            service_name=args.service,
            allow_calls=args.allow_calls,
            allow_incoming_calls=not args.no_incoming_calls,
            voice_model=args.voice_model,
            headless=args.headless,
        )
    elif args.call:
        run_direct_call(args.call, force_legacy=args.legacy_voice, model=args.voice_model)
    elif args.test_message:
        run_single_test_message(args.test_message, text=args.text)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
