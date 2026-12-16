#!/usr/bin/env python3
"""
One-Click Autonomous WhatsApp 6-Hour Outreach & Live Sales Agent (one_click_agent.py)

Single-session, end-to-end dual-track pipeline:
  1. Continuously harvests fresh businesses from Google Maps via Serper + enriches websites
     (direct wa.me links, mobile phones, emails, socials, booking/chat signals) and classifies:
       - Track A (`no_website`): Free custom website + zero-risk database reactivation
       - Track B (`has_website`): Free SEO/UX upgrade + 1-month free AI chatbot + zero-risk reactivation
  2. Persists all leads safely & atomically to local CSV (`data/master_leads.csv`).
  3. Verifies whether candidate phone numbers exist on WhatsApp Web (`inpage_query` + fast modal check).
  4. Runs continuously for up to `--duration-hours` (default 6 hours), sending human-paced
     personalized WhatsApp openers (with Google Maps & ChatGPT ranking hook) ONLY to verified numbers.
  5. INTERLEAVES LIVE INBOUND REPLY HANDLING during every anti-ban pause between sends —
     triggering on-demand Online Presence Quick Audits ONLY when a prospect talks/shows interest,
     asking for convenient 10-15 min time, and capturing Zoom / Google Meet meeting preferences.
  6. Transitions seamlessly in the SAME Chrome session into 24/7 live reply listening when finished.
"""

import argparse
import json
import logging
import os
import random
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv()

from src.lead_harvester import (
    DEFAULT_PRESET,
    MARKET_PRESETS,
    generate_personalized_opener,
    harvest_google_maps_leads,
)
from src.lead_store import DEFAULT_MASTER_CSV, LocalLeadStore
from src.whatsapp_browser import PROFILE_DIR, WhatsAppBrowser
from whatsapp_reactivation_agent import (
    WhatsAppInboundSession,
    _get_omni_memory,
    is_already_messaged,
    record_sent_message,
    run_listen_daemon,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("one_click_agent")
console = Console()
SCHEDULE_STATE_FILE = BASE_DIR / "data" / "scheduled_campaign.json"


def parse_schedule_time(schedule_str: str, now: Optional[datetime] = None) -> datetime:
    """
    Parses a local schedule time string:
      - 'HH:MM' (today if still in the future, otherwise tomorrow)
      - 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DDTHH:MM'
    """
    raw = (schedule_str or "").strip()
    ref = now or datetime.now()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            pass
    try:
        parsed_hm = datetime.strptime(raw, "%H:%M")
        target = ref.replace(hour=parsed_hm.hour, minute=parsed_hm.minute, second=0, microsecond=0)
        if target <= ref:
            target = target + timedelta(days=1)
        return target
    except ValueError:
        raise ValueError(f"Invalid --schedule-at format '{schedule_str}'. Use 'HH:MM' or 'YYYY-MM-DD HH:MM'.")


def _save_schedule_status(payload: Dict[str, Any]):
    try:
        SCHEDULE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        out = dict(payload)
        out["updated_at"] = datetime.now().isoformat(timespec="seconds")
        tmp = SCHEDULE_STATE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SCHEDULE_STATE_FILE)
    except Exception as e:
        logger.debug(f"Schedule status write warning: {e}")


def _release_existing_listener_if_needed(profile_dir: Path) -> bool:
    """
    Cleanly hands over the shared Chrome profile from any running listener
    so this unified single-session agent never hits Chrome SingletonLock errors.
    """
    lock_path = Path(profile_dir) / "SingletonLock"
    holder_pid = None
    if lock_path.is_symlink():
        try:
            target = os.readlink(lock_path)
            if "-" in target:
                pid_cand = int(target.rsplit("-", 1)[-1])
                os.kill(pid_cand, 0)
                holder_pid = pid_cand
        except Exception:
            holder_pid = None

    if not holder_pid:
        return False

    console.print(
        f"[yellow]🔄 Active WhatsApp Chrome session detected (PID {holder_pid}). "
        f"Handing over cleanly to unified single-session agent...[/yellow]"
    )
    try:
        out = subprocess.check_output(["pgrep", "-f", "whatsapp_reactivation_agent.py"], text=True).strip()
        for line in out.splitlines():
            p = int(line.strip())
            if p != os.getpid():
                try:
                    os.kill(p, signal.SIGTERM)
                except Exception:
                    pass
    except Exception:
        pass

    deadline = time.time() + 6.0
    while time.time() < deadline:
        try:
            os.kill(holder_pid, 0)
            time.sleep(0.35)
        except ProcessLookupError:
            return True
        except Exception:
            break

    try:
        os.kill(holder_pid, signal.SIGTERM)
        time.sleep(1.5)
    except Exception:
        pass
    return True


def _print_presets():
    table = Table(title="Market-Researched Target Presets", border_style="cyan")
    table.add_column("Preset Key", style="bold green")
    table.add_column("Target Market", style="white")
    table.add_column("Country", style="yellow")
    table.add_column("Queries", style="cyan", width=7)
    for k, cfg in MARKET_PRESETS.items():
        tag = f"{k} (default)" if k == DEFAULT_PRESET else k
        table.add_row(tag, cfg["label"], cfg["country"], str(len(cfg["queries"])))
    console.print(table)


def _print_leads_table(leads: List[Dict[str, Any]], title: str = "Harvested Leads"):
    table = Table(title=title, border_style="cyan")
    table.add_column("#", style="dim", width=3)
    table.add_column("Company", style="bold white", max_width=24)
    table.add_column("Track", style="yellow", width=11)
    table.add_column("Best Phone", style="green", max_width=17)
    table.add_column("Email", style="cyan", max_width=22)
    table.add_column("WA Status", style="magenta", width=15)
    table.add_column("Outreach", style="blue", width=10)

    for i, ld in enumerate(leads[:25], 1):
        best_phone = (
            ld.get("whatsapp_verified_phone")
            or ld.get("website_whatsapp_phone")
            or ld.get("maps_phone")
            or "-"
        )
        table.add_row(
            str(i),
            (ld.get("company_name") or "")[:24],
            ld.get("campaign_segment") or "-",
            best_phone,
            (ld.get("email") or "-")[:22],
            ld.get("whatsapp_status") or "pending",
            ld.get("outreach_status") or "pending",
        )
    console.print(table)


def verify_lead_on_whatsapp(
    browser: WhatsAppBrowser,
    store: LocalLeadStore,
    lead: Dict[str, str],
    open_chat_if_valid: bool = False,
) -> Dict[str, Any]:
    """
    Tests each candidate phone for a lead in priority order (website wa.me -> mobile -> landline).
    Stops at the first verified WhatsApp number and persists status immediately to master_leads.csv.
    """
    candidates = store.get_candidate_phones(lead)
    now_iso = datetime.now().isoformat(timespec="seconds")

    if not candidates:
        store.update_lead(lead["lead_id"], {
            "whatsapp_status": "not_on_whatsapp",
            "whatsapp_checked_at": now_iso,
            "outreach_status": "skipped_not_on_wa",
            "notes": "No valid phone candidates",
        })
        return {"verified": False, "phone": "", "chat_open": False, "reason": "no_candidates"}

    had_transient_error = False
    last_reason = "not_on_whatsapp"

    for phone in candidates:
        res = browser.verify_whatsapp_number(phone, open_chat_if_valid=open_chat_if_valid, timeout_sec=14.0)
        exists = res.get("exists")
        last_reason = str(res.get("reason") or "")

        if exists is True:
            verified_phone = res.get("phone") or phone
            store.update_lead(lead["lead_id"], {
                "whatsapp_status": "verified",
                "whatsapp_verified_phone": verified_phone,
                "whatsapp_checked_at": now_iso,
                "notes": f"Verified via {res.get('method', 'web_url')}",
            })
            return {
                "verified": True,
                "phone": verified_phone,
                "chat_open": bool(res.get("chat_open")),
                "reason": last_reason,
                "method": res.get("method", "web_url"),
            }
        elif exists is None:
            had_transient_error = True

        time.sleep(random.uniform(0.8, 1.6))

    final_status = "error" if had_transient_error else "not_on_whatsapp"
    updates: Dict[str, Any] = {
        "whatsapp_status": final_status,
        "whatsapp_checked_at": now_iso,
        "notes": f"Checked {len(candidates)} candidate(s): {last_reason}",
    }
    if final_status == "not_on_whatsapp" and lead.get("outreach_status", "pending") in ("", "pending"):
        updates["outreach_status"] = "skipped_not_on_wa"
    store.update_lead(lead["lead_id"], updates)
    return {"verified": False, "phone": "", "chat_open": False, "reason": last_reason}


def _pause_for_active_conversations(
    browser: WhatsAppBrowser,
    inbound: Optional[WhatsAppInboundSession],
    stop_event: threading.Event,
    convo_settle_sec: float = 120.0,
) -> int:
    """
    Checks for incoming WhatsApp replies. If anyone replied, PAUSES outbound
    sending and stays dedicated to back-and-forth replies until the conversation
    settles (no new incoming messages for `convo_settle_sec` seconds).
    """
    if inbound is None or stop_event.is_set():
        return 0

    replied_now = 0
    try:
        replied_now = inbound.poll_once(browser, stop_event=stop_event)
    except Exception as e:
        logger.debug(f"Inbound check warning: {e}")
        return 0

    if replied_now <= 0:
        return 0

    total_replied = replied_now
    last_activity_ts = time.time()
    console.print(
        f"[bold magenta]💬 Prospect replied! Pausing outbound outreach to talk live "
        f"(will resume sending once conversation settles for {int(convo_settle_sec)}s)...[/bold magenta]"
    )

    while not stop_event.is_set():
        if browser.page and browser.page.is_closed():
            break
        quiet_for = time.time() - last_activity_ts
        if quiet_for >= convo_settle_sec:
            console.print("[bold green]▶ Active conversation settled — resuming outbound lead list...[/bold green]")
            break

        try:
            more = inbound.poll_once(browser, stop_event=stop_event)
            if more > 0:
                total_replied += more
                last_activity_ts = time.time()
        except Exception as e:
            logger.debug(f"Active convo poll warning: {e}")

        sleep_slice = min(
            3.0,
            max(0.02, convo_settle_sec / 4.0),
            max(0.02, convo_settle_sec - (time.time() - last_activity_ts)),
        )
        try:
            if browser.page and not browser.page.is_closed():
                browser.page.wait_for_timeout(int(sleep_slice * 1000))
            else:
                time.sleep(sleep_slice)
        except Exception:
            time.sleep(sleep_slice)

    return total_replied


def _wait_while_replying_inbound(
    browser: WhatsAppBrowser,
    inbound: Optional[WhatsAppInboundSession],
    wait_seconds: float,
    stop_event: threading.Event,
    deadline_ts: Optional[float] = None,
    convo_settle_sec: float = 120.0,
) -> int:
    """
    Waits for `wait_seconds` between outbound sends (or during scheduled countdown)
    while actively polling and replying to incoming WhatsApp DMs every ~4 seconds.
    If someone replies, dedicates attention until the conversation settles.
    """
    if wait_seconds <= 0:
        return 0

    end_wait = time.time() + wait_seconds
    if deadline_ts is not None:
        end_wait = min(end_wait, deadline_ts)

    replied = 0
    while time.time() < end_wait and not stop_event.is_set():
        if inbound is not None:
            got = _pause_for_active_conversations(
                browser, inbound, stop_event, convo_settle_sec=convo_settle_sec
            )
            replied += got

        rem = end_wait - time.time()
        if rem <= 0 or stop_event.is_set():
            break
        sleep_slice = min(4.0, rem)
        try:
            if browser.page and not browser.page.is_closed():
                browser.page.wait_for_timeout(int(sleep_slice * 1000))
            else:
                time.sleep(sleep_slice)
        except Exception:
            time.sleep(sleep_slice)
    return replied


def _harvest_batch_into_store(
    store: LocalLeadStore,
    preset: str,
    industry: Optional[str],
    location: Optional[str],
    count: int,
    enrich_websites: bool,
) -> tuple:
    existing_cids = {r.get("place_cid", "") for r in store.leads if r.get("place_cid")}
    existing_phones = set()
    for r in store.leads:
        for ph in store.get_candidate_phones(r):
            existing_phones.add("".join(ch for ch in ph if ch.isdigit()))

    fresh_leads = harvest_google_maps_leads(
        preset=preset,
        industry=industry,
        location=location,
        count=count,
        enrich_websites=enrich_websites,
        skip_existing_cids=existing_cids,
        skip_existing_phones=existing_phones,
    )
    added, updated = store.upsert_leads(fresh_leads)
    return fresh_leads, added, updated


def run_one_click_pipeline(
    preset: str = DEFAULT_PRESET,
    industry: Optional[str] = None,
    location: Optional[str] = None,
    count: int = 20,
    max_send: int = 50,
    duration_hours: float = 0.0,
    finish_list: bool = True,
    schedule_at: Optional[str] = None,
    convo_settle_sec: float = 120.0,
    delay_min: int = 165,
    delay_max: int = 270,
    cooldown_every: int = 12,
    cooldown_minutes: float = 5.0,
    csv_path: Optional[Path] = None,
    dry_run: bool = False,
    verify_only: bool = False,
    skip_harvest: bool = False,
    no_listen: bool = False,
    headless: bool = False,
    use_ai_opener: bool = True,
    enrich_websites: bool = True,
    interleave_replies: bool = True,
    allow_incoming_calls: bool = True,
) -> Dict[str, Any]:
    """Runs the complete scheduled or immediate Harvest -> CSV -> Verify -> Dual-Track Send + Convo Pause -> Listen pipeline."""
    store = LocalLeadStore(csv_path or DEFAULT_MASTER_CSV)

    scheduled_dt: Optional[datetime] = None
    if schedule_at:
        scheduled_dt = parse_schedule_time(schedule_at)

    preset_label = (
        f"{industry} in {location}"
        if (industry and location)
        else MARKET_PRESETS.get(preset, MARKET_PRESETS[DEFAULT_PRESET])["label"]
    )
    if dry_run:
        mode_label = "DRY RUN (Harvest + Dual-Track Enrich + Preview Only)"
    elif verify_only:
        mode_label = "VERIFY ONLY (Harvest + WhatsApp Check, No Sends)"
    else:
        sched_txt = f"SCHEDULED {scheduled_dt.strftime('%Y-%m-%d %H:%M')} | " if scheduled_dt else ""
        finish_txt = "Finish entire verified list" if finish_list else (f"{duration_hours:g}h window" if duration_hours > 0 else "Single batch")
        mode_label = f"{sched_txt}{finish_txt} (target {max_send} safe sends | auto-pause on replies)"

    console.print(Panel(
        f"[bold green]⚡ One-Click Autonomous WhatsApp 6-Hour Outreach & Sales Agent[/bold green]\n"
        f"[white]Target:[/white] [bold cyan]{preset_label}[/bold cyan]\n"
        f"[white]Campaigns:[/white] Dual-Track Simultaneous ([yellow]no_website[/yellow]: Free Site + Reactivation | [yellow]has_website[/yellow]: Free SEO/UX + 1-Mo Chatbot + Reactivation)\n"
        f"[white]Mode:[/white] [yellow]{mode_label}[/yellow]\n"
        f"[white]Master CSV:[/white] [dim]{store.csv_path}[/dim]",
        border_style="bright_green",
    ))

    summary: Dict[str, Any] = {
        "csv_path": str(store.csv_path),
        "harvested_new": 0,
        "harvested_updated": 0,
        "verified_yes": 0,
        "verified_no": 0,
        "verified_err": 0,
        "sent": 0,
        "sent_no_website": 0,
        "sent_has_website": 0,
        "inbound_replied": 0,
        "skipped": 0,
        "failed": 0,
    }

    # ── PHASE 1: INITIAL HARVEST + ENRICH + SAVE ATOMICALLY ──
    fresh_leads: List[Dict[str, Any]] = []
    if not skip_harvest:
        console.print(f"\n[bold cyan]Phase 1: Harvesting initial batch of up to {count} fresh Google Maps leads via Serper...[/bold cyan]")
        fresh_leads, added, updated = _harvest_batch_into_store(
            store, preset, industry, location, count, enrich_websites
        )
        summary["harvested_new"] += added
        summary["harvested_updated"] += updated
        st = store.stats()
        console.print(
            f"[bold green]✔ Saved to {store.csv_path.name}:[/bold green] "
            f"[bold]{added}[/bold] new leads added, {updated} enriched "
            f"(Total: {st['total']} | no_website: {st['segment_no_website']} | has_website: {st['segment_has_website']})"
        )
        if fresh_leads:
            _print_leads_table(fresh_leads, title=f"Newly Harvested Leads ({len(fresh_leads)})")
    else:
        console.print(f"\n[dim]Initial harvest skipped (--skip-harvest). Loaded {len(store.leads)} leads from {store.csv_path.name}.[/dim]")

    # ── DRY-RUN EXIT WITH DUAL-TRACK PERSONALIZED OPENER PREVIEW ──
    if dry_run:
        preview_targets = fresh_leads or store.leads[-min(5, len(store.leads)):]
        console.print("\n[bold yellow]🔍 DRY-RUN PREVIEW (Dual-Track WhatsApp Openers — No Messages Sent):[/bold yellow]")
        for ld in preview_targets[:5]:
            opener = generate_personalized_opener(ld, use_ai=use_ai_opener)
            best_p = ld.get("website_whatsapp_phone") or ld.get("maps_phone") or "N/A"
            console.print(
                f"\n• [bold white]{ld.get('company_name')}[/bold white] ({best_p}) | "
                f"Track: [yellow]{ld.get('campaign_segment') or 'has_website'}[/yellow]"
            )
            console.print(f"  [green]\"{opener}\"[/green]")
        console.print(f"\n[bold green]✅ Dry run complete. All leads safely saved in {store.csv_path}[/bold green]")
        return summary

    # ── PHASE 2 & 3: SINGLE BROWSER SESSION FOR CONTINUOUS VERIFY + SEND + LIVE REPLIES ──
    filter_preset = None if (industry and location) else (preset if not skip_harvest else None)

    _release_existing_listener_if_needed(PROFILE_DIR)

    browser = WhatsAppBrowser(headless=headless)
    browser.start()
    if not browser.is_logged_in:
        console.print("[yellow]WhatsApp Web not logged in yet. Waiting for QR pairing...[/yellow]")
        if not browser.wait_for_manual_login(timeout_sec=120):
            console.print("[bold red]❌ WhatsApp Web authentication failed. Leads remain safely saved in CSV.[/bold red]")
            browser.close()
            return summary

    console.print("[bold green]✔ WhatsApp Web authenticated in single unified session.[/bold green]")

    omni_memory = _get_omni_memory()
    inbound_session: Optional[WhatsAppInboundSession] = None
    if interleave_replies and not verify_only:
        inbound_session = WhatsAppInboundSession(
            mode="ceo_acquisition",
            allow_calls=False,
            allow_incoming_calls=allow_incoming_calls,
            master_csv_path=store.csv_path,
        )
        try:
            inbound_session.snapshot_read_baselines_and_aliases(browser.get_dm_chats_snapshot())
        except Exception:
            pass

    stop_event = threading.Event()

    def _handle_sig(signum, frame):
        stop_event.set()
        console.print("\n[yellow]⏹ Graceful stop requested — saving CSV and finishing current step...[/yellow]")

    prev_int = signal.signal(signal.SIGINT, _handle_sig)
    prev_term = signal.signal(signal.SIGTERM, _handle_sig)

    start_ts = time.time()
    deadline_ts = (start_ts + duration_hours * 3600.0) if (not finish_list and duration_hours and duration_hours > 0) else None
    empty_harvest_streak = 0
    sends_since_cooldown = 0

    try:
        # ── OPTIONAL SCHEDULED LAUNCH COUNTDOWN (WITH LIVE INBOUND LISTENING!) ──
        if scheduled_dt is not None and not verify_only:
            wait_until_ts = scheduled_dt.timestamp()
            rem_sec = wait_until_ts - time.time()
            st_pre = store.stats(preset=filter_preset)
            _save_schedule_status({
                "status": "scheduled",
                "preset": preset,
                "scheduled_start_local": scheduled_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "target_sends": max_send,
                "ready_verified_in_csv": st_pre["outreach_pending"],
                "sent_so_far": 0,
                "inbound_replied": 0,
                "csv_path": str(store.csv_path),
            })
            if rem_sec > 0:
                console.print(Panel(
                    f"[bold yellow]🕒 Campaign Scheduled & Armed[/bold yellow]\n"
                    f"Launch Time (Local): [bold cyan]{scheduled_dt.strftime('%Y-%m-%d %H:%M:%S')}[/bold cyan] "
                    f"(in ~{round(rem_sec / 60.0, 1)} minutes)\n"
                    f"Verified Leads Ready: [bold green]{st_pre['outreach_pending']}[/bold green] | "
                    f"Target Safe Sends: [bold]{max_send}[/bold]\n"
                    f"[dim]Live inbound WhatsApp listener stays active while waiting for launch...[/dim]",
                    border_style="yellow",
                ))
                while time.time() < wait_until_ts and not stop_event.is_set():
                    chunk = min(60.0, max(1.0, wait_until_ts - time.time()))
                    summary["inbound_replied"] += _wait_while_replying_inbound(
                        browser, inbound_session, chunk, stop_event, convo_settle_sec=convo_settle_sec
                    )
                    try:
                        browser.check_and_recover_connection()
                    except Exception:
                        pass
                if stop_event.is_set():
                    return summary
                console.print(f"\n[bold green]🚀 Scheduled start time reached ({datetime.now().strftime('%H:%M:%S')}) — launching campaign now![/bold green]")
            start_ts = time.time()
            deadline_ts = (start_ts + duration_hours * 3600.0) if (not finish_list and duration_hours and duration_hours > 0) else None

        if not verify_only:
            _save_schedule_status({
                "status": "running",
                "preset": preset,
                "scheduled_start_local": scheduled_dt.strftime("%Y-%m-%d %H:%M:%S") if scheduled_dt else datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "target_sends": max_send,
                "sent_so_far": 0,
                "inbound_replied": summary["inbound_replied"],
                "csv_path": str(store.csv_path),
            })

        while not stop_event.is_set():
            if browser.page and browser.page.is_closed():
                console.print("[yellow]Browser closed — exiting campaign loop.[/yellow]")
                break

            if deadline_ts is not None and time.time() >= deadline_ts:
                console.print(f"\n[bold green]⏰ Reached {duration_hours:g}-hour continuous campaign target![/bold green]")
                break

            # 1. Verify any pending leads in CSV first
            pending_verify = store.get_leads_pending_verification(
                preset=filter_preset,
                limit=max(count, max_send, 20),
            )
            if pending_verify:
                console.print(f"\n[bold cyan]🔎 Verifying {len(pending_verify)} lead(s) on WhatsApp...[/bold cyan]")
                for idx, lead in enumerate(pending_verify, 1):
                    if stop_event.is_set():
                        break
                    console.print(
                        f"  [{idx}/{len(pending_verify)}] Checking [bold]{lead.get('company_name')}[/bold] "
                        f"([{lead.get('campaign_segment') or 'has_website'}]: {', '.join(store.get_candidate_phones(lead))})..."
                    )
                    vres = verify_lead_on_whatsapp(browser, store, lead, open_chat_if_valid=False)
                    if vres["verified"]:
                        summary["verified_yes"] += 1
                        console.print(f"    [bold green]✅ ON WHATSAPP:[/bold green] {vres['phone']} ({vres.get('method')})")
                    elif vres.get("reason") == "timeout" or str(vres.get("reason", "")).startswith("error"):
                        summary["verified_err"] += 1
                        console.print(f"    [yellow]⚠️ Verification timeout/error: {vres.get('reason')}[/yellow]")
                    else:
                        summary["verified_no"] += 1
                        console.print("    [dim]🚫 Not on WhatsApp (saved & skipped)[/dim]")

            if verify_only:
                ready_now = store.get_leads_ready_for_outreach(preset=filter_preset)
                console.print(
                    f"\n[bold green]✅ Verification complete (--verify-only, 0 messages sent).[/bold green]\n"
                    f"Verified on WhatsApp: [bold]{summary['verified_yes']}[/bold] | "
                    f"Not on WhatsApp: [bold]{summary['verified_no']}[/bold] | "
                    f"Ready in CSV: [bold]{len(ready_now)}[/bold]"
                )
                return summary

            if summary["sent"] >= max_send:
                console.print(f"\n[bold green]🎯 Reached max outreach cap ({max_send} verified sends).[/bold green]")
                break

            # 2. Fetch ready-to-send verified leads
            remaining_quota = max_send - summary["sent"]
            ready_to_send = store.get_leads_ready_for_outreach(preset=filter_preset, limit=remaining_quota)

            if not ready_to_send:
                if skip_harvest or (not finish_list and duration_hours <= 0) or empty_harvest_streak >= 2:
                    console.print("[yellow]All verified leads in the target list have been contacted![/yellow]")
                    break
                console.print(f"\n[bold cyan]🔄 Queue empty — auto-harvesting next batch of {count} fresh leads...[/bold cyan]")
                _, added_more, updated_more = _harvest_batch_into_store(
                    store, preset, industry, location, count, enrich_websites
                )
                summary["harvested_new"] += added_more
                summary["harvested_updated"] += updated_more
                if added_more == 0:
                    empty_harvest_streak += 1
                else:
                    empty_harvest_streak = 0
                    console.print(f"[green]✔ Auto-refilled {added_more} fresh leads into {store.csv_path.name}[/green]")
                continue

            # 3. Send next verified lead + interleave live inbound reply polling
            for lead in ready_to_send:
                if stop_event.is_set() or summary["sent"] >= max_send:
                    break
                if deadline_ts is not None and time.time() >= deadline_ts:
                    break

                # If any prospect replied, PAUSE outbound sending until the active conversation finishes!
                if inbound_session is not None:
                    summary["inbound_replied"] += _pause_for_active_conversations(
                        browser, inbound_session, stop_event, convo_settle_sec=convo_settle_sec
                    )
                    if stop_event.is_set():
                        break

                phone = lead.get("whatsapp_verified_phone", "")
                company = lead.get("company_name") or "your team"
                seg = lead.get("campaign_segment") or ("has_website" if lead.get("website") else "no_website")
                if not phone:
                    continue

                if omni_memory and omni_memory.is_opted_out(phone):
                    console.print(f"  [dim]⛔ Skipping {company} ({phone}) — opted out[/dim]")
                    store.update_lead(lead["lead_id"], {"outreach_status": "skipped_opted_out"})
                    summary["skipped"] += 1
                    continue

                if is_already_messaged(phone) or (omni_memory and omni_memory.has_prior_outreach(phone)):
                    console.print(f"  [dim]⏩ Skipping {company} ({phone}) — already messaged previously[/dim]")
                    store.update_lead(lead["lead_id"], {"outreach_status": "skipped_duplicate"})
                    summary["skipped"] += 1
                    continue

                opener = generate_personalized_opener(lead, use_ai=use_ai_opener)
                elapsed_min = round((time.time() - start_ts) / 60.0, 1)
                console.print(
                    f"  📤 [Send {summary['sent'] + 1}/{max_send} | {elapsed_min}m elapsed] "
                    f"[bold]{company}[/bold] ({phone}) | Track: [yellow]{seg}[/yellow]..."
                )

                opened = browser.open_chat(phone)
                if not opened:
                    console.print(f"    [red]❌ Could not open chat for {phone}[/red]")
                    store.update_lead(lead["lead_id"], {"outreach_status": "failed", "notes": "Failed to open verified chat"})
                    summary["failed"] += 1
                    continue

                sent_ok = browser.send_text_message(opener)
                now_iso = datetime.now().isoformat(timespec="seconds")
                if sent_ok:
                    record_sent_message(phone, company, opener, campaign=f"one_click_{seg}_{lead.get('preset', preset)}")
                    if omni_memory:
                        omni_memory.record_message(
                            phone,
                            "outbound",
                            opener,
                            msg_type="text",
                            company_name=company,
                            contact_name=company,
                            campaign_source=f"one_click_{seg}",
                        )
                        key_facts = [
                            f"Campaign segment: {seg}",
                            f"Location: {lead.get('location', '')}",
                            f"Category: {lead.get('category', '')}",
                        ]
                        if lead.get("rating"):
                            key_facts.append(f"Google rating: {lead.get('rating')} ({lead.get('review_count') or '0'} reviews)")
                        if lead.get("website"):
                            key_facts.append(f"Website: {lead.get('website')}")
                        omni_memory.update_contact_intel(
                            phone,
                            lead_capture={
                                "company": company,
                                "email": lead.get("email", ""),
                                "business_type": lead.get("category", "") or lead.get("industry", ""),
                            },
                            key_facts=key_facts,
                        )
                    store.update_lead(lead["lead_id"], {
                        "outreach_status": "sent",
                        "outreach_message": opener,
                        "outreach_sent_at": now_iso,
                    })
                    summary["sent"] += 1
                    sends_since_cooldown += 1
                    if seg == "no_website":
                        summary["sent_no_website"] += 1
                    else:
                        summary["sent_has_website"] += 1
                    _save_schedule_status({
                        "status": "running",
                        "preset": preset,
                        "scheduled_start_local": scheduled_dt.strftime("%Y-%m-%d %H:%M:%S") if scheduled_dt else "",
                        "target_sends": max_send,
                        "sent_so_far": summary["sent"],
                        "sent_no_website": summary["sent_no_website"],
                        "sent_has_website": summary["sent_has_website"],
                        "inbound_replied": summary["inbound_replied"],
                        "last_contacted": f"{company} ({phone})",
                        "csv_path": str(store.csv_path),
                    })
                    console.print(f"    [bold green]✔ Sent ({seg}) to {company} ({phone}) & saved to CSV + Memory[/bold green]")
                else:
                    store.update_lead(lead["lead_id"], {"outreach_status": "failed", "notes": "send_text_message returned False"})
                    summary["failed"] += 1
                    console.print(f"    [red]❌ Send failed for {company}[/red]")

                # Anti-ban human pause + periodic micro-cooldown while actively answering incoming replies!
                if summary["sent"] < max_send and not stop_event.is_set():
                    if deadline_ts is not None and time.time() >= deadline_ts:
                        break
                    if cooldown_every > 0 and sends_since_cooldown >= cooldown_every and cooldown_minutes > 0:
                        sends_since_cooldown = 0
                        cool_s = int(cooldown_minutes * 60)
                        console.print(
                            f"    [bold yellow]☕ Anti-ban batch cooldown ({cooldown_minutes:g}m) — "
                            f"continuing live inbound DM replies during break...[/bold yellow]"
                        )
                        summary["inbound_replied"] += _wait_while_replying_inbound(
                            browser, inbound_session, cool_s, stop_event, deadline_ts=deadline_ts, convo_settle_sec=convo_settle_sec
                        )
                    elif delay_max > 0:
                        pause_s = random.randint(min(delay_min, delay_max), max(delay_min, delay_max))
                        if pause_s > 0:
                            console.print(
                                f"    [dim]⏳ Safe pacing pause: {pause_s}s (watching & replying to inbound DMs live)...[/dim]"
                            )
                            summary["inbound_replied"] += _wait_while_replying_inbound(
                                browser, inbound_session, pause_s, stop_event, deadline_ts=deadline_ts, convo_settle_sec=convo_settle_sec
                            )

            # Single-batch non-finish-list mode stops after draining the initial queue
            if not finish_list and duration_hours <= 0:
                break

        _save_schedule_status({
            "status": "listening" if (not no_listen and not stop_event.is_set()) else "completed",
            "preset": preset,
            "scheduled_start_local": scheduled_dt.strftime("%Y-%m-%d %H:%M:%S") if scheduled_dt else "",
            "target_sends": max_send,
            "sent_so_far": summary["sent"],
            "sent_no_website": summary["sent_no_website"],
            "sent_has_website": summary["sent_has_website"],
            "inbound_replied": summary["inbound_replied"],
            "csv_path": str(store.csv_path),
        })

        st = store.stats()
        console.print(Panel(
            f"[bold green]✅ One-Click Outreach Session Complete[/bold green]\n"
            f"Harvested New: [bold]{summary['harvested_new']}[/bold] | "
            f"WA Verified: [bold]{summary['verified_yes']}[/bold] | Not on WA: [bold]{summary['verified_no']}[/bold]\n"
            f"Messages Sent: [bold green]{summary['sent']}[/bold green] "
            f"(no_website: {summary['sent_no_website']} | has_website: {summary['sent_has_website']}) | "
            f"Live Replies Handled: [bold cyan]{summary['inbound_replied']}[/bold cyan]\n"
            f"Skipped: {summary['skipped']} | Failed: {summary['failed']}\n"
            f"Master CSV ({store.csv_path.name}): {st['total']} total | {st['wa_verified']} WA-verified | "
            f"{st['outreach_sent']} contacted | {st['with_email']} emails",
            border_style="green",
        ))

        # Phase 4: Seamless handoff into 24/7 Live Reply Listener using the SAME browser + inbound session!
        if not no_listen and not stop_event.is_set():
            signal.signal(signal.SIGINT, prev_int)
            signal.signal(signal.SIGTERM, prev_term)
            console.print("\n[bold magenta]Phase 4: Continuing seamlessly in 24/7 Live Reply Listener (same Chrome session)...[/bold magenta]")
            run_listen_daemon(
                mode="ceo_acquisition",
                allow_calls=False,
                allow_incoming_calls=allow_incoming_calls,
                headless=headless,
                existing_browser=browser,
                inbound_session=inbound_session,
            )
            return summary

    finally:
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)
        if inbound_session is not None:
            inbound_session.persist_state()
        try:
            browser.close()
        except Exception:
            pass

    return summary


def main():
    parser = argparse.ArgumentParser(
        description="One-Click Autonomous 6-Hour Dual-Track WhatsApp Outreach & Live Sales Agent"
    )
    parser.add_argument("--preset", type=str, default=DEFAULT_PRESET, choices=list(MARKET_PRESETS.keys()),
                        help=f"Market-researched target preset (default: {DEFAULT_PRESET})")
    parser.add_argument("--list-presets", action="store_true", help="List available market presets and exit")
    parser.add_argument("--industry", type=str, default=None, help="Custom industry override (use with --location)")
    parser.add_argument("--location", type=str, default=None, help="Custom city/country override (use with --industry)")
    parser.add_argument("--count", "-n", type=int, default=20, help="Fresh leads harvested per batch refill (default: 20)")
    parser.add_argument("--max-send", type=int, default=50, help="Target safe outbound messages to finish (default: 50)")
    parser.add_argument("--duration-hours", type=float, default=0.0, help="Optional hard cap in hours (used only with --strict-duration)")
    parser.add_argument("--strict-duration", action="store_true", help="Stop strictly at --duration-hours instead of finishing the lead list")
    parser.add_argument("--schedule-at", type=str, default=None, help="Schedule campaign launch time (e.g. '17:00' or '2026-12-15 17:00')")
    parser.add_argument("--convo-settle-sec", type=float, default=120.0, help="Seconds of quiet after a reply before resuming outbound sends (default: 120)")
    parser.add_argument("--delay-min", type=int, default=165, help="Min anti-ban delay seconds between sends (default: 165)")
    parser.add_argument("--delay-max", type=int, default=270, help="Max anti-ban delay seconds between sends (default: 270)")
    parser.add_argument("--cooldown-every", type=int, default=12, help="Take a breather every N sends (default: 12; 0 = disable)")
    parser.add_argument("--cooldown-minutes", type=float, default=5.0, help="Minutes per anti-ban cooldown breather (default: 5.0)")
    parser.add_argument("--csv", type=str, default=None, help="Custom local CSV path (default: data/master_leads.csv)")
    parser.add_argument("--dry-run", action="store_true", help="Harvest + enrich + save CSV + preview pitches without opening WhatsApp")
    parser.add_argument("--verify-only", action="store_true", help="Harvest + verify on WhatsApp Web + save CSV without sending messages")
    parser.add_argument("--skip-harvest", action="store_true", help="Skip Google Maps harvest and process pending leads already in CSV")
    parser.add_argument("--no-listen", action="store_true", help="Exit after outreach session instead of staying in 24/7 live reply listener")
    parser.add_argument("--no-incoming-calls", action="store_true", help="Disable auto-answering incoming WhatsApp voice calls")
    parser.add_argument("--headless", action="store_true", help="Run Chrome headless (ideal for closed-lid Amphetamine mode)")
    parser.add_argument("--no-ai-opener", action="store_true", help="Use fast local templates instead of LLM for opening messages")
    parser.add_argument("--no-enrich", action="store_true", help="Skip website scraping enrichment during harvest")

    args = parser.parse_args()

    if args.list_presets:
        _print_presets()
        return

    run_one_click_pipeline(
        preset=args.preset,
        industry=args.industry,
        location=args.location,
        count=args.count,
        max_send=args.max_send,
        duration_hours=args.duration_hours,
        finish_list=not args.strict_duration,
        schedule_at=args.schedule_at,
        convo_settle_sec=args.convo_settle_sec,
        delay_min=args.delay_min,
        delay_max=args.delay_max,
        cooldown_every=args.cooldown_every,
        cooldown_minutes=args.cooldown_minutes,
        csv_path=Path(args.csv) if args.csv else None,
        dry_run=args.dry_run,
        verify_only=args.verify_only,
        skip_harvest=args.skip_harvest,
        no_listen=args.no_listen,
        headless=args.headless,
        use_ai_opener=not args.no_ai_opener,
        enrich_websites=not args.no_enrich,
        allow_incoming_calls=not args.no_incoming_calls,
    )


if __name__ == "__main__":
    main()
