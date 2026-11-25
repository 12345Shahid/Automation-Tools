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

console = Console()
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_FILE = DATA_DIR / "whatsapp_sent_history.json"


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

    for idx, lead in enumerate(leads):
        name = lead.get("name") or lead.get("full_name") or lead.get("first_name", "there")
        first_name = name.split()[0] if name else "there"
        company = lead.get("company", "your company")
        phone = lead.get("phone_e164") or lead.get("phone") or ""

        if not phone:
            console.print(f"[dim]⏩ Skipping {name} (no phone number)[/dim]")
            skipped_count += 1
            continue

        if is_already_messaged(phone):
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

    for idx, r in enumerate(records):
        fname = r.get("first_name") or r.get("name", "there").split()[0]
        phone = r.get("phone", "")
        if not phone or is_already_messaged(phone):
            continue

        msg = f"Hi {fname}, are you still looking to get your {service_name} done this month?"
        console.print(f"[cyan]🔄 ({idx+1}/{len(records)}) Reactivating [bold]{fname}[/bold] (+{phone})...[/cyan]")
        if browser.open_chat(phone):
            browser.send_text_message(msg)
            record_sent_message(phone, fname, msg, campaign=f"reactivation_{company_name}")
            wait_sec = random.randint(*delay_range)
            console.print(f"[dim]⏳ Pausing {wait_sec}s...[/dim]")
            time.sleep(wait_sec)

    browser.close()


def run_listen_daemon(mode: str = "ceo_acquisition", company_name: str = "", service_name: str = ""):
    """
    Autonomous multi-chat listener:
    - Scans unread chats
    - Detects text replies AND voice notes
    - Transcribes voice notes via faster-whisper
    - Generates 1-2 sentence replies via OpenCode
    - Places phone calls if requested
    """
    console.print(Panel(
        f"[bold magenta]👂 Autonomous WhatsApp Conversational Listener Active[/bold magenta]\n"
        f"Mode: [bold]{mode}[/bold] | AI Engine: [bold]OpenCode / DeepSeek[/bold]\n"
        f"Features: Voice Note Transcription (Whisper) • Autonomous Text Replies • Native Call Dispatch",
        border_style="magenta"
    ))

    brain = WhatsAppChatBrain(mode=mode, company_name=company_name, service_name=service_name)
    browser = WhatsAppBrowser(headless=False)
    browser.start()

    if not browser.is_logged_in:
        if not browser.wait_for_manual_login(timeout_sec=120):
            browser.close()
            return

    console.print("[green]✔ WhatsApp Web authenticated. Monitoring inbox in real-time...[/green]")
    last_replied_cache = {}

    try:
        while True:
            unread_items = browser.get_unread_conversations()
            if unread_items:
                console.print(f"\n[bold yellow]📬 Incoming Activity: {len(unread_items)} unread chat(s) detected[/bold yellow]")

                for item in unread_items:
                    title = item.get("title", "")
                    console.print(f"[cyan]👉 Opening conversation with: [bold]{title}[/bold]...[/cyan]")

                    # Click into the unread chat
                    try:
                        chat_el = browser.page.locator(f"span[title=\"{title}\"]").first
                        chat_el.click()
                        time.sleep(2)
                    except Exception as e:
                        logger.debug(f"Failed to click chat row: {e}")
                        continue

                    # Fetch conversation turns
                    history = browser.get_conversation_history(max_messages=8)
                    if not history:
                        continue

                    latest_msg = history[-1]
                    if latest_msg.get("sender") == "assistant":
                        # We were the last to speak
                        continue

                    # Check for Voice Note
                    if latest_msg.get("is_voice_note"):
                        console.print("[bold magenta]🎙️ INCOMING VOICE NOTE DETECTED! Downloading & Transcribing...[/bold magenta]")
                        audio_bytes = browser.extract_latest_incoming_voice_note_bytes()
                        if audio_bytes:
                            transcription = transcribe_voice_message_bytes(audio_bytes)
                            if transcription:
                                latest_msg["text"] = transcription
                                console.print(f"[bold green]🗣️ [Transcribed Voice Note]:[/bold green] \"{transcription}\"")

                    content_hash = latest_msg.get("text", "")
                    if last_replied_cache.get(title) == content_hash:
                        # Already processed this exact utterance
                        continue

                    console.print(f"[dim]Incoming message from {title}: \"{latest_msg.get('text')}\"[/dim]")

                    # Formulate reply using AI Brain
                    decision = brain.formulate_reply(history, contact_name=title)
                    reply_text = decision.get("reply_text")
                    should_call = decision.get("should_call")

                    console.print(f"[bold cyan]🤖 AI Decision:[/bold cyan] Intent={decision.get('intent')} | Call={should_call}")
                    console.print(f"[italic]Sending reply: \"{reply_text}\"[/italic]")

                    # Simulate typing delay
                    time.sleep(random.uniform(2.0, 4.5))
                    browser.send_text_message(reply_text)
                    last_replied_cache[title] = content_hash

                    # Trigger call if lead asked for it
                    if should_call:
                        console.print(f"[bold yellow]📞 Lead requested phone call! Triggering native WhatsApp Voice Call...[/bold yellow]")
                        time.sleep(2)
                        call_placed = browser.click_voice_call_button()
                        if call_placed:
                            console.print("[bold green]📞 Call connected in browser! Audio bridge active.[/bold green]")
                            # Let call run for a bit or until user hangs up
                            time.sleep(25)
                            browser.hangup_call()

            time.sleep(3)

    except KeyboardInterrupt:
        console.print("\n[yellow]Stopping listener...[/yellow]")
    finally:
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


def run_direct_call(phone: str):
    """Directly calls a lead via native WhatsApp Web call button with two-way AI speech loop."""
    # Pre-check LLM latency & select fast failover for live real-time voice
    cfg = load_ai_config()
    active_llm_label = f"{cfg.get('provider')}/{cfg.get('model')}"
    if cfg.get("provider") == "dahl" and os.getenv("MOONMATH_API_KEY"):
        probe = test_provider_connection("dahl", cfg.get("api_key", ""), cfg.get("model"))
        if probe.get("status") != "ok":
            os.environ["FAST_VOICE_LLM_PROVIDER"] = "moonmath"
            active_llm_label = "moonmath/deepseek-v4.1-flash (Dahl timed out -> <2s voice failover)"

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
        "Hi there! This is Sarah calling from Digital Growth Partners. "
        "Thanks for picking up! How's your day going?"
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
        while not stop_worker.is_set():
            try:
                base64_audio = incoming_speech_q.get(timeout=0.3)
            except queue.Empty:
                continue

            if stop_worker.is_set() or call_ended_flag.is_set():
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
                        "LIVE VOICE CALL: Reply naturally in 1-2 short spoken sentences "
                        "strictly under 25 words so speech stays under 6 seconds."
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
                        answered_time = time.time()
                        answered_at_iso = datetime.now().isoformat()
                        protect_ms = int((intro_audio_metrics.get("dur_sec", 5.5) + 1.5) * 1000)
                        protect_ms = max(6500, min(9000, protect_ms))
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
        stop_worker.set()
        browser.set_call_connected(False)
        try:
            time.sleep(0.8)
            wa_voip_metrics = browser.get_latest_voip_internal_logs(call_start_ms)
        except Exception as e:
            logger.debug(f"Failed collecting WhatsApp VoIP metrics: {e}")
        worker_thread.join(timeout=2)
        os.environ.pop("FAST_VOICE_LLM_PROVIDER", None)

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
        run_listen_daemon(mode="ceo_acquisition" if not args.reactivate else "client_reactivation", company_name=args.company, service_name=args.service)
    elif args.call:
        run_direct_call(args.call)
    elif args.test_message:
        run_single_test_message(args.test_message, text=args.text)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
