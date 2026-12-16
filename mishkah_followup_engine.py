#!/usr/bin/env python3
"""
Mishkah AI Read-Only Follow-Up Tracker & IMAP Reply/Bounce Monitor.

Maintains ONE single persistent CRM record (`data/mishkah_followup_state.json`)
for every contacted mosque — tracks who was emailed, when, from which inbox,
who replied, who bounced, and who is due for a MANUAL follow-up.

GUARANTEE:
  - NEVER sends follow-up emails.
  - NEVER drafts follow-up emails.
  - Pure read/track utility so you can ask anytime which mosques are due for
    manual follow-up (Day 4+ for Follow-Up #1, Day 10+ for Follow-Up #2).
"""

import argparse
import csv
import datetime
import email as email_lib
from email.header import decode_header
from email.utils import parseaddr
import imaplib
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [mishkah_tracker]: %(message)s",
)
logger = logging.getLogger("mishkah_tracker")

DATA_DIR = PROJECT_ROOT / "data"
SENDERS_FILE = DATA_DIR / "smtp_senders_agent2.json"
HISTORY_FILE = DATA_DIR / "email_sent_history_agent2.json"
TRACKING_CSV = DATA_DIR / "ugc_tracking_sheet_agent2.csv"
STATE_FILE = DATA_DIR / "mishkah_followup_state.json"

PUBLIC_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.co.uk",
    "live.com", "live.co.uk", "yahoo.com", "yahoo.co.uk", "yahoo.com.au",
    "yahoo.ca", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
    "btinternet.com", "sky.com", "gmx.de", "web.de", "t-online.de", "orange.fr",
    "free.fr", "wanadoo.fr", "laposte.net", "mail.com",
}

BOUNCE_SENDERS = ("mailer-daemon", "postmaster", "mail-daemon", "noreply-dmarc")
BOUNCE_SUBJECT_HINTS = (
    "delivery status notification",
    "undeliverable",
    "undelivered mail",
    "mail delivery failed",
    "mail delivery subsystem",
    "address not found",
    "returned mail",
    "failure notice",
)


def norm_domain(dom: str) -> str:
    d = (dom or "").strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0]
    return d[4:] if d.startswith("www.") else d


def infer_language(country: str = "", domain: str = "", email_addr: str = "") -> str:
    c = (country or "").strip().lower()
    d = norm_domain(domain)
    ed = norm_domain(email_addr.split("@", 1)[1]) if "@" in (email_addr or "") else ""
    if c in {"germany", "austria", "deutschland", "österreich"} or d.endswith((".de", ".at")) or ed.endswith((".de", ".at")):
        return "de"
    if c in {"france"} or d.endswith(".fr") or ed.endswith(".fr"):
        return "fr"
    return "en"


def parse_dt(val: str) -> Optional[datetime.datetime]:
    if not val:
        return None
    s = val.strip()
    for fmt in (
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ):
        try:
            return datetime.datetime.strptime(s[:26], fmt)
        except ValueError:
            continue
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", ""))
    except Exception:
        return None


def decode_mime_str(raw: Optional[str]) -> str:
    if not raw:
        return ""
    parts = []
    for chunk, enc in decode_header(raw):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(enc or "utf-8", errors="replace"))
            except Exception:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def load_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "records" in data:
                data.setdefault("meta", {})
                return data
        except Exception as e:
            logger.warning(f"Failed loading {STATE_FILE.name}: {e}")
    return {
        "meta": {
            "last_imap_sync": "",
            "last_bootstrap_sync": "",
            "sender_last_imap_ok": {},
        },
        "records": {},
    }


def save_state(state: Dict[str, Any]):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE_FILE)


def sync_from_logs(state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Bootstraps and updates the single follow-up tracking record from
    `ugc_tracking_sheet_agent2.csv` and `email_sent_history_agent2.json`.
    """
    if state is None:
        state = load_state()
    records: Dict[str, Dict[str, Any]] = state.setdefault("records", {})

    hist_by_email: Dict[str, List[Dict[str, Any]]] = {}
    if HISTORY_FILE.exists():
        try:
            hist = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            for h in hist:
                if h.get("status") != "sent":
                    continue
                to_em = (h.get("to") or "").strip().lower()
                if not to_em:
                    continue
                hist_by_email.setdefault(to_em, []).append(h)
        except Exception as e:
            logger.warning(f"Could not read {HISTORY_FILE.name}: {e}")

    if TRACKING_CSV.exists():
        try:
            with open(TRACKING_CSV, "r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if (row.get("Outreach Sent") or "").strip().lower() != "yes":
                        continue
                    em = (row.get("Brand Email") or "").strip().lower()
                    if not em or "@" not in em:
                        continue
                    name = (row.get("Brand Name") or "").strip()
                    dom = norm_domain(row.get("Website Domain") or "")
                    if not dom and "@" in em:
                        ed = norm_domain(em.split("@", 1)[1])
                        if ed not in PUBLIC_DOMAINS:
                            dom = ed
                    sender = (row.get("Sender Account") or "").strip().lower()
                    date_sent = (row.get("Date Sent") or "").strip()
                    reply_yes = (row.get("Reply Received") or "").strip().lower() == "yes"
                    reply_date = (row.get("Reply Date") or "").strip()

                    h_list = hist_by_email.get(em, [])
                    initial_h = h_list[0] if h_list else {}
                    subj = initial_h.get("subject") or f"Live Khutbah translation for {name}'s congregation (Free Friday trial)"
                    msg_id = initial_h.get("message_id") or ""
                    if not sender:
                        sender = (initial_h.get("sender_email") or "").strip().lower()
                    sent_ts = initial_h.get("timestamp") or date_sent

                    if em not in records:
                        records[em] = {
                            "email": em,
                            "mosque_name": name or em,
                            "domain": dom,
                            "city": "",
                            "country": "",
                            "language": infer_language("", dom, em),
                            "sender_account": sender,
                            "initial_subject": subj,
                            "initial_sent_at": sent_ts,
                            "last_sent_at": sent_ts,
                            "last_message_id": msg_id,
                            "followup_stage": 0,
                            "replied": reply_yes,
                            "replied_at": reply_date,
                            "reply_from": "",
                            "reply_subject": "",
                            "bounced": False,
                            "bounce_reason": "",
                            "opted_out": False,
                        }
                    else:
                        rec = records[em]
                        if not rec.get("sender_account") and sender:
                            rec["sender_account"] = sender
                        if not rec.get("initial_subject") and subj:
                            rec["initial_subject"] = subj
                        if not rec.get("last_message_id") and msg_id:
                            rec["last_message_id"] = msg_id
                        if not rec.get("domain") and dom:
                            rec["domain"] = dom
                        if reply_yes and not rec.get("replied"):
                            rec["replied"] = True
                            rec["replied_at"] = reply_date
        except Exception as e:
            logger.warning(f"Could not read {TRACKING_CSV.name}: {e}")

    for em, h_list in hist_by_email.items():
        if em not in records:
            h0 = h_list[0]
            subj = h0.get("subject") or "Live Khutbah translation (Free Friday trial)"
            ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
            dom = ed if ed not in PUBLIC_DOMAINS else ""
            records[em] = {
                "email": em,
                "mosque_name": em.split("@")[0].replace(".", " ").title(),
                "domain": dom,
                "city": "",
                "country": "",
                "language": infer_language("", dom, em),
                "sender_account": (h0.get("sender_email") or "").strip().lower(),
                "initial_subject": subj,
                "initial_sent_at": h0.get("timestamp") or "",
                "last_sent_at": h0.get("timestamp") or "",
                "last_message_id": h0.get("message_id") or "",
                "followup_stage": 0,
                "replied": False,
                "replied_at": "",
                "reply_from": "",
                "reply_subject": "",
                "bounced": False,
                "bounce_reason": "",
                "opted_out": False,
            }

    state.setdefault("meta", {})["last_bootstrap_sync"] = datetime.datetime.now().isoformat()
    save_state(state)
    return state


def record_initial_send(
    email_addr: str,
    mosque_name: str,
    domain: str,
    sender_account: str,
    subject: str,
    message_id: str = "",
    city: str = "",
    country: str = "",
    language: Optional[str] = None,
):
    """Registers a freshly sent mosque into the single persistent follow-up tracking record."""
    state = load_state()
    em = email_addr.strip().lower()
    dom = norm_domain(domain)
    if not dom and "@" in em:
        ed = norm_domain(em.split("@", 1)[1])
        if ed not in PUBLIC_DOMAINS:
            dom = ed
    now_iso = datetime.datetime.now().isoformat()
    state.setdefault("records", {})[em] = {
        "email": em,
        "mosque_name": mosque_name.strip(),
        "domain": dom,
        "city": city.strip(),
        "country": country.strip(),
        "language": language or infer_language(country, dom, em),
        "sender_account": sender_account.strip().lower(),
        "initial_subject": subject.strip(),
        "initial_sent_at": now_iso,
        "last_sent_at": now_iso,
        "last_message_id": message_id or "",
        "followup_stage": 0,
        "replied": False,
        "replied_at": "",
        "reply_from": "",
        "reply_subject": "",
        "bounced": False,
        "bounce_reason": "",
        "opted_out": False,
    }
    save_state(state)


def mark_manual_followup(emails: List[str], stage: Optional[int] = None) -> List[str]:
    """Marks one or more mosques as manually followed up so they advance cleanly in the tracker."""
    state = load_state()
    records = state.get("records", {})
    updated: List[str] = []
    now_iso = datetime.datetime.now().isoformat()
    for raw in emails:
        em = raw.strip().lower()
        if em in records:
            cur = int(records[em].get("followup_stage", 0))
            records[em]["followup_stage"] = stage if stage is not None else min(2, cur + 1)
            records[em]["last_sent_at"] = now_iso
            updated.append(em)
    if updated:
        save_state(state)
    return updated


def update_csv_replies(replied_map: Dict[str, Tuple[str, str]], bounced_emails: Set[str]):
    """Reflects newly detected replies and bounces back into ugc_tracking_sheet_agent2.csv."""
    if not TRACKING_CSV.exists() or (not replied_map and not bounced_emails):
        return
    try:
        with open(TRACKING_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)

        changed = False
        for row in rows:
            em = (row.get("Brand Email") or "").strip().lower()
            if em in replied_map and (row.get("Reply Received") or "").strip().lower() != "yes":
                rdate, rnote = replied_map[em]
                row["Reply Received"] = "Yes"
                row["Reply Date"] = rdate[:16]
                existing_note = (row.get("Notes") or "").strip()
                if "IMAP reply detected" not in existing_note:
                    row["Notes"] = f"{existing_note} | IMAP reply detected ({rnote})".strip(" |")
                changed = True
            if em in bounced_emails:
                existing_note = (row.get("Notes") or "").strip()
                if "BOUNCED" not in existing_note:
                    row["Notes"] = f"{existing_note} | BOUNCED (auto-suppressed)".strip(" |")
                    changed = True

        if changed and fieldnames:
            tmp = TRACKING_CSV.with_suffix(".csv.tmp")
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                w.writerows(rows)
            tmp.replace(TRACKING_CSV)
    except Exception as e:
        logger.warning(f"Failed updating CSV with IMAP statuses: {e}")


def sync_replies_and_bounces(
    state: Optional[Dict[str, Any]] = None,
    lookback_days: int = 35,
) -> Dict[str, Any]:
    """
    Read-only IMAP scan across all active Gmail inboxes to detect replies (exact email OR
    custom mosque domain), delivery bounces, and manual follow-ups sent from Gmail Sent Mail.
    """
    if state is None:
        state = sync_from_logs()

    records: Dict[str, Dict[str, Any]] = state.get("records", {})
    if not SENDERS_FILE.exists():
        logger.warning(f"Senders file missing: {SENDERS_FILE}")
        return {"checked_accounts": 0, "new_replies": 0, "new_bounces": 0, "errors": []}

    senders = json.loads(SENDERS_FILE.read_text(encoding="utf-8"))
    active_senders = [s for s in senders if s.get("active", True)]

    email_to_rec = {em: rec for em, rec in records.items()}
    domain_to_emails: Dict[str, List[str]] = {}
    for em, rec in records.items():
        dom = norm_domain(rec.get("domain") or "")
        if dom and dom not in PUBLIC_DOMAINS:
            domain_to_emails.setdefault(dom, []).append(em)
        if "@" in em:
            ed = norm_domain(em.split("@", 1)[1])
            if ed and ed not in PUBLIC_DOMAINS:
                domain_to_emails.setdefault(ed, []).append(em)

    our_emails = {s["email"].strip().lower() for s in senders}
    since_str = (datetime.datetime.now() - datetime.timedelta(days=lookback_days)).strftime("%d-%b-%Y")

    new_replies_map: Dict[str, Tuple[str, str]] = {}
    new_bounces_set: Set[str] = set()
    manual_fu_detected = 0
    errors: List[str] = []
    checked = 0
    sender_ok_map = state.setdefault("meta", {}).setdefault("sender_last_imap_ok", {})

    for s in active_senders:
        acct = s["email"].strip().lower()
        pwd = (s.get("password") or "").replace(" ", "")
        imap_host = s.get("imap_host", "imap.gmail.com")
        try:
            mail = imaplib.IMAP4_SSL(imap_host, 993)
            mail.login(acct, pwd)

            # 1. Scan INBOX for replies & bounces (read-only)
            mail.select("INBOX", readonly=True)
            status, data = mail.search(None, f'(SINCE "{since_str}")')
            msg_ids = data[0].split() if status == "OK" and data and data[0] else []

            bounce_candidate_ids: List[bytes] = []
            chunk_size = 100
            for start in range(0, len(msg_ids), chunk_size):
                chunk = msg_ids[start : start + chunk_size]
                id_range = b",".join(chunk)
                st, fetched = mail.fetch(id_range, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                if st != "OK" or not fetched:
                    continue
                for item in fetched:
                    if not isinstance(item, tuple) or len(item) < 2:
                        continue
                    meta_line = item[0].decode("utf-8", errors="ignore")
                    raw_hdr = item[1]
                    if not isinstance(raw_hdr, bytes):
                        continue
                    msg = email_lib.message_from_bytes(raw_hdr)
                    from_raw = decode_mime_str(msg.get("From", ""))
                    subj_raw = decode_mime_str(msg.get("Subject", ""))
                    date_raw = msg.get("Date", "")
                    _, from_addr = parseaddr(from_raw)
                    from_low = (from_addr or "").strip().lower()
                    if not from_low or from_low in our_emails:
                        continue

                    subj_low = subj_raw.lower()
                    if any(b in from_low for b in BOUNCE_SENDERS) or any(h in subj_low for h in BOUNCE_SUBJECT_HINTS):
                        m_num = re.match(r"(\d+)\s+\(", meta_line)
                        if m_num:
                            bounce_candidate_ids.append(m_num.group(1).encode())
                        continue

                    matched_targets: Set[str] = set()
                    if from_low in email_to_rec:
                        matched_targets.add(from_low)
                    elif "@" in from_low:
                        fdom = norm_domain(from_low.split("@", 1)[1])
                        if fdom and fdom not in PUBLIC_DOMAINS and fdom in domain_to_emails:
                            for t_em in domain_to_emails[fdom]:
                                matched_targets.add(t_em)

                    for t_em in matched_targets:
                        rec = records[t_em]
                        if not rec.get("replied"):
                            rec["replied"] = True
                            rec["replied_at"] = date_raw or datetime.datetime.now().isoformat()
                            rec["reply_from"] = from_low
                            rec["reply_subject"] = subj_raw[:160]
                            new_replies_map[t_em] = (
                                datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                f"from {from_low} via {acct}",
                            )
                            logger.info(f"📩 Reply detected: {rec.get('mosque_name')} ({from_low}) in {acct}")

            for b_id in bounce_candidate_ids:
                try:
                    st, bdata = mail.fetch(b_id, "(BODY.PEEK[TEXT])")
                    if st != "OK" or not bdata:
                        continue
                    body_chunks = [
                        part[1].decode("utf-8", errors="ignore")
                        for part in bdata
                        if isinstance(part, tuple) and isinstance(part[1], bytes)
                    ]
                    body_text = "\n".join(body_chunks).lower()
                    found_addrs = set(re.findall(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", body_text))
                    for addr in found_addrs:
                        if addr in email_to_rec and not records[addr].get("bounced"):
                            records[addr]["bounced"] = True
                            records[addr]["bounce_reason"] = f"DSN detected in {acct}"
                            new_bounces_set.add(addr)
                            logger.info(f"🚫 Bounce detected: {addr} in {acct}")
                except Exception:
                    continue

            # 2. Scan Gmail Sent Mail (read-only) to auto-detect manual follow-ups you already sent!
            try:
                st_sent, _ = mail.select('"[Gmail]/Sent Mail"', readonly=True)
                if st_sent == "OK":
                    st_s, s_data = mail.search(None, f'(SINCE "{since_str}")')
                    s_ids = s_data[0].split() if st_s == "OK" and s_data and s_data[0] else []
                    sent_counts: Dict[str, int] = {}
                    sent_latest_dt: Dict[str, datetime.datetime] = {}
                    for start in range(0, len(s_ids), chunk_size):
                        chunk = s_ids[start : start + chunk_size]
                        st_f, sfetched = mail.fetch(b",".join(chunk), "(BODY.PEEK[HEADER.FIELDS (TO DATE)])")
                        if st_f != "OK" or not sfetched:
                            continue
                        for item in sfetched:
                            if not isinstance(item, tuple) or len(item) < 2 or not isinstance(item[1], bytes):
                                continue
                            smsg = email_lib.message_from_bytes(item[1])
                            _, to_addr = parseaddr(smsg.get("To", ""))
                            to_low = (to_addr or "").strip().lower()
                            if to_low in email_to_rec:
                                sent_counts[to_low] = sent_counts.get(to_low, 0) + 1
                                try:
                                    dt_obj = email_lib.utils.parsedate_to_datetime(smsg.get("Date", "")).replace(tzinfo=None)
                                    if to_low not in sent_latest_dt or dt_obj > sent_latest_dt[to_low]:
                                        sent_latest_dt[to_low] = dt_obj
                                except Exception:
                                    pass
                    for to_low, total_sent in sent_counts.items():
                        # 1 sent = initial only (stage 0); 2 sent = FU#1 done (stage 1); 3+ sent = FU#2 done (stage 2)
                        inferred_stage = min(2, max(0, total_sent - 1))
                        rec = records[to_low]
                        if inferred_stage > int(rec.get("followup_stage", 0)):
                            rec["followup_stage"] = inferred_stage
                            if to_low in sent_latest_dt:
                                rec["last_sent_at"] = sent_latest_dt[to_low].isoformat()
                            manual_fu_detected += 1
            except Exception:
                pass

            mail.logout()
            checked += 1
            sender_ok_map[acct] = datetime.datetime.now().isoformat()
            logger.info(f"✅ Read-only IMAP sync OK for {acct} (scanned {len(msg_ids)} inbox msgs)")
        except Exception as e:
            errors.append(f"{acct}: {e}")
            logger.error(f"❌ IMAP sync failed for {acct}: {e}")

    state.setdefault("meta", {})["last_imap_sync"] = datetime.datetime.now().isoformat()
    save_state(state)
    update_csv_replies(new_replies_map, new_bounces_set)

    return {
        "checked_accounts": checked,
        "new_replies": len(new_replies_map),
        "new_bounces": len(new_bounces_set),
        "manual_followups_detected": manual_fu_detected,
        "errors": errors,
    }


def get_due_followups(
    state: Optional[Dict[str, Any]] = None,
    fu1_days: int = 4,
    fu2_days: int = 6,
    require_imap_verified: bool = True,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Read-only query returning the deduplicated list of mosques due for MANUAL follow-up today.
    Never sends or drafts anything.
    """
    if state is None:
        state = load_state()

    senders = json.loads(SENDERS_FILE.read_text(encoding="utf-8")) if SENDERS_FILE.exists() else []
    active_sender_emails = {s["email"].strip().lower() for s in senders if s.get("active", True)}
    imap_ok_map = state.get("meta", {}).get("sender_last_imap_ok", {})

    now = datetime.datetime.now()
    due: List[Dict[str, Any]] = []
    summary = {
        "total_tracked": 0,
        "replied": 0,
        "bounced": 0,
        "opted_out": 0,
        "completed_all_stages": 0,
        "waiting_cooldown": 0,
        "skipped_inactive_or_unchecked_sender": 0,
        "due_fu1": 0,
        "due_fu2": 0,
    }

    for em, rec in state.get("records", {}).items():
        summary["total_tracked"] += 1
        if rec.get("replied"):
            summary["replied"] += 1
            continue
        if rec.get("bounced"):
            summary["bounced"] += 1
            continue
        if rec.get("opted_out"):
            summary["opted_out"] += 1
            continue

        stage = int(rec.get("followup_stage", 0))
        if stage >= 2:
            summary["completed_all_stages"] += 1
            continue

        sender = (rec.get("sender_account") or "").strip().lower()
        if not sender or sender not in active_sender_emails:
            summary["skipped_inactive_or_unchecked_sender"] += 1
            continue
        if require_imap_verified and sender not in imap_ok_map:
            summary["skipped_inactive_or_unchecked_sender"] += 1
            continue

        last_dt = parse_dt(rec.get("last_sent_at") or rec.get("initial_sent_at") or "")
        if not last_dt:
            summary["waiting_cooldown"] += 1
            continue

        elapsed_days = (now - last_dt).total_seconds() / 86400.0
        needed_days = fu1_days if stage == 0 else fu2_days
        if elapsed_days < needed_days:
            summary["waiting_cooldown"] += 1
            continue

        next_stage = stage + 1
        if next_stage == 1:
            summary["due_fu1"] += 1
        else:
            summary["due_fu2"] += 1

        due.append({
            "email": em,
            "mosque_name": rec.get("mosque_name", ""),
            "sender_account": sender,
            "next_stage": next_stage,
            "elapsed_days": round(elapsed_days, 1),
            "initial_sent_at": (rec.get("initial_sent_at") or "")[:10],
            "initial_subject": rec.get("initial_subject", ""),
        })

    due.sort(key=lambda x: -x["elapsed_days"])
    return due, summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Mishkah AI Read-Only Follow-Up Tracker (NEVER sends or drafts)")
    parser.add_argument("--sync", action="store_true", help="Sync logs + read-only IMAP scan across all active accounts")
    parser.add_argument("--due", action="store_true", help="Print the list of mosques due for manual follow-up")
    parser.add_argument("--limit", type=int, default=30, help="Max due items to display (default: 30)")
    parser.add_argument("--mark-done", nargs="+", help="Mark email(s) as manually followed up")
    parser.add_argument("--fu1-days", type=int, default=4, help="Days after initial email for FU#1 reminder (default: 4)")
    parser.add_argument("--fu2-days", type=int, default=6, help="Days after FU#1 for FU#2 reminder (default: 6)")
    args = parser.parse_args()

    if args.mark_done:
        upd = mark_manual_followup(args.mark_done)
        print(f"✅ Marked {len(upd)} mosque(s) as manually followed up: {upd}")
        sys.exit(0)

    st = sync_from_logs()
    imap_out = None
    if args.sync:
        imap_out = sync_replies_and_bounces(state=st)

    due_list, summ = get_due_followups(state=st, fu1_days=args.fu1_days, fu2_days=args.fu2_days)
    out = {
        "mode": "READ_ONLY_TRACKER (never sends or drafts follow-ups)",
        "imap": imap_out,
        "summary": summ,
        "due_count": len(due_list),
        "due_list": due_list[: args.limit] if args.due else due_list[:10],
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
