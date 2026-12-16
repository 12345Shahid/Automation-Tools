#!/usr/bin/env python3
"""
OmniCall Omnichannel Persistent Memory Engine (omnichannel_memory.py)

SQLite-backed (WAL mode) 3-tier per-contact persistent memory across:
- Browser Voice Calls (duration, status, intro pitch, transcript)
- WhatsApp Text Messages (inbound & outbound)
- WhatsApp Voice Notes (PTT audio transcripts)

Architecture:
1. Unified Contact Identity (`contacts` + `contact_aliases`): merges WhatsApp
   `@lid` IDs and phone numbers into one canonical contact record.
2. Exact Message Ledger (`messages`): deduplicates every message by immutable
   WhatsApp message ID (`wa_msg_id`), safe across restarts and concurrent runs.
3. Three-Tier Prompt Context (`build_llm_context`):
   - Tier 1: Pinned contact profile (name, company, business_type, email,
             preferred_time, stage, durable key facts, promises made, time gap).
   - Tier 2: Rolling condensed summary of older conversation turns.
   - Tier 3: Exact recent chronological messages.
"""

import json
import logging
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_FILE = os.path.join(BASE_DIR, "omnichannel_memory.json")
DATA_DIR = os.path.join(BASE_DIR, "data")
DEFAULT_DB_FILE = os.path.join(DATA_DIR, "whatsapp_memory.db")

PROTECTED_NUMBERS = [
    "8801712394812",
    "01712394812",
    "+8801712394812",
]

RECENT_WINDOW_MESSAGES = 12
COMPACT_THRESHOLD_MESSAGES = 18
COMPACT_BATCH_OLDER = 6
MAX_KEY_FACTS = 12
MAX_PROMISES = 6


def normalize_phone(phone: str) -> str:
    """Normalizes phone numbers, WhatsApp JIDs, or LID strings into a clean identifier."""
    raw = str(phone or "").strip()
    if "@" in raw:
        raw = raw.split("@", 1)[0]
    digits = re.sub(r"\D", "", raw)
    clean = digits if digits else raw
    if clean.isdigit() and clean.startswith("0") and len(clean) == 11:
        clean = "88" + clean
    return clean


def _normalize_alias(alias: str) -> str:
    """Canonicalizes an alias string (preserving @lid suffix or clean digits)."""
    val = str(alias or "").strip()
    if not val:
        return ""
    if val.endswith("@lid"):
        return val
    return normalize_phone(val)


def is_protected(phone: str) -> bool:
    clean = normalize_phone(phone)
    return any(normalize_phone(p) == clean for p in PROTECTED_NUMBERS)


def _format_time_gap(iso_ts: str) -> str:
    """Formats elapsed duration since an ISO timestamp for human conversational awareness."""
    if not iso_ts:
        return ""
    try:
        prev = datetime.fromisoformat(iso_ts.replace("Z", "+00:00")).replace(tzinfo=None)
        delta_sec = max(0, int((datetime.now() - prev).total_seconds()))
    except Exception:
        return ""

    if delta_sec < 120:
        return "just now (<2m ago)"
    if delta_sec < 3600:
        return f"{delta_sec // 60}m ago"
    if delta_sec < 86400:
        hours = delta_sec // 3600
        return f"{hours}h ago"
    days = delta_sec // 86400
    return f"{days} day{'s' if days != 1 else ''} ago"


def _json_load_list(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except Exception:
        pass
    return []


def _merge_unique_list(existing: List[str], additions: List[str], limit: int) -> List[str]:
    """Appends non-duplicate case-insensitive items while keeping bounded capacity."""
    out = list(existing)
    seen = {item.lower() for item in out}
    for item in additions:
        cleaned = str(item or "").strip()
        if not cleaned or cleaned.lower() in seen:
            continue
        out.append(cleaned)
        seen.add(cleaned.lower())
    if len(out) > limit:
        out = out[-limit:]
    return out


class OmnichannelMemory:
    """Thread-safe SQLite-backed persistent conversational memory engine."""

    def __init__(self, filepath: str = MEMORY_FILE, db_path: Optional[str] = None):
        self.filepath = os.path.abspath(filepath)
        if db_path:
            self.db_path = os.path.abspath(db_path)
        elif self.filepath == os.path.abspath(MEMORY_FILE):
            self.db_path = os.path.abspath(DEFAULT_DB_FILE)
        else:
            self.db_path = str(Path(self.filepath).with_suffix(".db"))

        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()
        self._migrate_from_json_if_needed()

    @contextmanager
    def _connect(self):
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=5000;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TABLE IF NOT EXISTS contacts (
                    contact_key TEXT PRIMARY KEY,
                    phone TEXT NOT NULL DEFAULT '',
                    display_name TEXT NOT NULL DEFAULT '',
                    contact_name TEXT NOT NULL DEFAULT '',
                    company_name TEXT NOT NULL DEFAULT 'Target Business',
                    business_type TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    preferred_time TEXT NOT NULL DEFAULT '',
                    stage TEXT NOT NULL DEFAULT 'new',
                    campaign_source TEXT NOT NULL DEFAULT '',
                    do_not_contact INTEGER NOT NULL DEFAULT 0,
                    key_facts_json TEXT NOT NULL DEFAULT '[]',
                    promises_made_json TEXT NOT NULL DEFAULT '[]',
                    rolling_summary TEXT NOT NULL DEFAULT '',
                    summarized_up_to_id INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    last_interaction_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS contact_aliases (
                    alias TEXT PRIMARY KEY,
                    contact_key TEXT NOT NULL REFERENCES contacts(contact_key) ON DELETE CASCADE,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_aliases_contact ON contact_aliases(contact_key);

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contact_key TEXT NOT NULL REFERENCES contacts(contact_key) ON DELETE CASCADE,
                    wa_msg_id TEXT,
                    channel TEXT NOT NULL DEFAULT 'whatsapp_line_1',
                    direction TEXT NOT NULL,
                    msg_type TEXT NOT NULL DEFAULT 'text',
                    content TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    timestamp TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_wa_id
                    ON messages(contact_key, wa_msg_id)
                    WHERE wa_msg_id IS NOT NULL AND wa_msg_id != '';
                CREATE INDEX IF NOT EXISTS idx_messages_contact_id
                    ON messages(contact_key, id);
                """
            )

    def _migrate_from_json_if_needed(self):
        """One-time lossless import from legacy omnichannel_memory.json into SQLite."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM metadata WHERE key = 'migrated_from_json'"
            ).fetchone()
            if row and row["value"] == "1":
                return

            existing_count = conn.execute("SELECT COUNT(*) AS cnt FROM contacts").fetchone()["cnt"]
            if existing_count > 0:
                conn.execute(
                    "INSERT OR REPLACE INTO metadata(key, value) VALUES ('migrated_from_json', '1')"
                )
                return

            if not os.path.exists(self.filepath):
                conn.execute(
                    "INSERT OR REPLACE INTO metadata(key, value) VALUES ('migrated_from_json', '1')"
                )
                return

            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    raw_data = json.load(f)
            except Exception as e:
                logging.warning(f"Legacy memory JSON could not be parsed cleanly ({e}); skipping import.")
                return

            if not isinstance(raw_data, dict):
                return

            imported_contacts = 0
            for raw_key, rec in raw_data.items():
                if not isinstance(rec, dict):
                    continue
                canonical = normalize_phone(rec.get("phone") or raw_key)
                if not canonical:
                    continue
                now = datetime.now().isoformat()
                created_at = rec.get("created_at") or now
                last_at = rec.get("last_interaction_at") or created_at
                company_name = rec.get("company_name") or "Target Business"
                contact_name = rec.get("contact_name") or "Client"
                status = rec.get("status") or "new"

                conn.execute(
                    """
                    INSERT OR IGNORE INTO contacts(
                        contact_key, phone, display_name, contact_name, company_name,
                        stage, do_not_contact, created_at, last_interaction_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        canonical,
                        canonical,
                        company_name if company_name != "Target Business" else "",
                        contact_name,
                        company_name,
                        status,
                        1 if status in ("not_interested", "do_not_contact") else 0,
                        created_at,
                        last_at,
                    ),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO contact_aliases(alias, contact_key, created_at) VALUES (?, ?, ?)",
                    (canonical, canonical, now),
                )

                for ev in rec.get("history") or []:
                    if not isinstance(ev, dict):
                        continue
                    ev_type = ev.get("type") or "text"
                    direction = ev.get("direction") or "outbound"
                    channel = ev.get("channel") or "whatsapp_line_1"
                    ts = ev.get("timestamp") or last_at
                    ev_id = str(ev.get("id") or "").strip()

                    if ev_type == "call":
                        ans = "Answered" if ev.get("answered") else "Unanswered / Voicemail"
                        dur = ev.get("duration_seconds", 0)
                        pitch = ev.get("pitch_summary", "")
                        content = f"Outcome: {ans}, Duration: {dur}s | Pitch: {pitch}"
                        meta = {
                            "answered": bool(ev.get("answered")),
                            "duration_seconds": dur,
                            "pitch_summary": pitch,
                        }
                    else:
                        content = str(ev.get("text") or "").strip()
                        meta = {}

                    if not content:
                        continue
                    # Legacy JSON used 1-second IDs that occasionally collided; preserve unique composite
                    if ev_id and ev_id.startswith("msg_"):
                        legacy_id = None
                    else:
                        legacy_id = ev_id or None

                    conn.execute(
                        """
                        INSERT OR IGNORE INTO messages(
                            contact_key, wa_msg_id, channel, direction, msg_type, content, meta_json, timestamp
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            canonical,
                            legacy_id,
                            channel,
                            direction,
                            ev_type,
                            content,
                            json.dumps(meta, ensure_ascii=False),
                            ts,
                        ),
                    )
                imported_contacts += 1

            conn.execute(
                "INSERT OR REPLACE INTO metadata(key, value) VALUES ('migrated_from_json', '1')"
            )
            if imported_contacts:
                logging.info(f"📦 Migrated {imported_contacts} contact(s) from {os.path.basename(self.filepath)} into SQLite memory.")

    def _find_contact_key(self, conn: sqlite3.Connection, candidates: List[str]) -> Optional[str]:
        for cand in candidates:
            if not cand:
                continue
            row = conn.execute(
                "SELECT contact_key FROM contact_aliases WHERE alias = ?",
                (cand,),
            ).fetchone()
            if row:
                return row["contact_key"]
            row = conn.execute(
                "SELECT contact_key FROM contacts WHERE contact_key = ?",
                (cand,),
            ).fetchone()
            if row:
                return row["contact_key"]
        return None

    def _merge_contacts_tx(self, conn: sqlite3.Connection, source_key: str, target_key: str):
        """Merges secondary contact row (e.g., an unresolved @lid row) into canonical phone row."""
        if not source_key or not target_key or source_key == target_key:
            return
        src = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (source_key,)).fetchone()
        tgt = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (target_key,)).fetchone()
        if not src or not tgt:
            return

        merged_facts = _merge_unique_list(
            _json_load_list(tgt["key_facts_json"]),
            _json_load_list(src["key_facts_json"]),
            MAX_KEY_FACTS,
        )
        merged_promises = _merge_unique_list(
            _json_load_list(tgt["promises_made_json"]),
            _json_load_list(src["promises_made_json"]),
            MAX_PROMISES,
        )

        contact_name = tgt["contact_name"] if tgt["contact_name"] not in ("", "Client") else src["contact_name"]
        company_name = tgt["company_name"] if tgt["company_name"] not in ("", "Target Business") else src["company_name"]
        display_name = tgt["display_name"] or src["display_name"]
        business_type = tgt["business_type"] or src["business_type"]
        email = tgt["email"] or src["email"]
        preferred_time = tgt["preferred_time"] or src["preferred_time"]
        campaign_source = tgt["campaign_source"] or src["campaign_source"]
        stage = tgt["stage"] if tgt["stage"] not in ("", "new") else src["stage"]
        created_at = min(tgt["created_at"], src["created_at"])
        last_at = max(tgt["last_interaction_at"], src["last_interaction_at"])

        rolling_summary = tgt["rolling_summary"]
        if src["rolling_summary"] and src["rolling_summary"] not in rolling_summary:
            rolling_summary = f"{src['rolling_summary']}\n{rolling_summary}".strip()

        conn.execute(
            """
            UPDATE contacts SET
                display_name = ?, contact_name = ?, company_name = ?, business_type = ?,
                email = ?, preferred_time = ?, campaign_source = ?, stage = ?,
                key_facts_json = ?, promises_made_json = ?,
                rolling_summary = ?, do_not_contact = MAX(do_not_contact, ?),
                created_at = ?, last_interaction_at = ?
            WHERE contact_key = ?
            """,
            (
                display_name,
                contact_name,
                company_name,
                business_type,
                email,
                preferred_time,
                campaign_source,
                stage,
                json.dumps(merged_facts, ensure_ascii=False),
                json.dumps(merged_promises, ensure_ascii=False),
                rolling_summary,
                int(src["do_not_contact"] or 0),
                created_at,
                last_at,
                target_key,
            ),
        )

        # Re-point non-colliding messages, preserving chronological order
        src_msgs = conn.execute("SELECT * FROM messages WHERE contact_key = ? ORDER BY id ASC", (source_key,)).fetchall()
        for m in src_msgs:
            wa_id = m["wa_msg_id"]
            if wa_id:
                dup = conn.execute(
                    "SELECT 1 FROM messages WHERE contact_key = ? AND wa_msg_id = ?",
                    (target_key, wa_id),
                ).fetchone()
                if dup:
                    continue
            conn.execute("UPDATE messages SET contact_key = ? WHERE id = ?", (target_key, m["id"]))

        conn.execute("UPDATE OR IGNORE contact_aliases SET contact_key = ? WHERE contact_key = ?", (target_key, source_key))
        conn.execute("DELETE FROM contact_aliases WHERE contact_key = ?", (source_key,))
        conn.execute("DELETE FROM contacts WHERE contact_key = ?", (source_key,))
        logging.info(f"🔗 Merged alias profile {source_key} -> canonical contact {target_key}")

    def resolve_contact(
        self,
        phone: str,
        aliases: Optional[List[str]] = None,
        display_name: str = "",
        contact_name: str = "",
        company_name: str = "",
    ) -> str:
        """
        Resolves any phone / @lid / chat_id to one canonical contact_key,
        automatically merging split @lid/phone profiles if discovered later.
        """
        is_primary_lid = "@lid" in str(phone or "")
        clean_phone = normalize_phone(phone)
        has_real_phone = bool(clean_phone and clean_phone.isdigit() and len(clean_phone) >= 7 and not is_primary_lid)

        alias_list: List[str] = []
        for raw_a in [phone, clean_phone] + list(aliases or []):
            na = _normalize_alias(raw_a)
            if na and na not in alias_list:
                alias_list.append(na)
            stripped = normalize_phone(raw_a)
            if stripped and stripped not in alias_list:
                alias_list.append(stripped)

        with self._connect() as conn:
            found_keys: List[str] = []
            for a in alias_list:
                k = self._find_contact_key(conn, [a])
                if k and k not in found_keys:
                    found_keys.append(k)

            if has_real_phone:
                canonical = clean_phone
                if canonical not in found_keys and found_keys:
                    now = datetime.now().isoformat()
                    conn.execute(
                        "INSERT INTO contacts(contact_key, phone, created_at, last_interaction_at) VALUES (?, ?, ?, ?)",
                        (canonical, canonical, now, now),
                    )
                for other_k in found_keys:
                    if other_k != canonical:
                        self._merge_contacts_tx(conn, other_k, canonical)
            else:
                if found_keys:
                    # Prefer any non-LID canonical key if multiple exist
                    canonical = next((k for k in found_keys if "@lid" not in k), found_keys[0])
                    for other_k in found_keys:
                        if other_k != canonical:
                            self._merge_contacts_tx(conn, other_k, canonical)
                else:
                    canonical = _normalize_alias(phone) if is_primary_lid else (clean_phone or alias_list[0] if alias_list else "unknown")

            now = datetime.now().isoformat()
            existing = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (canonical,)).fetchone()
            stored_phone = clean_phone if has_real_phone else ("" if is_primary_lid else clean_phone)
            if not existing:
                conn.execute(
                    """
                    INSERT INTO contacts(
                        contact_key, phone, display_name, contact_name, company_name, created_at, last_interaction_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        canonical,
                        stored_phone,
                        display_name or "",
                        contact_name or "Client",
                        company_name or "Target Business",
                        now,
                        now,
                    ),
                )
            else:
                updates = {}
                if has_real_phone and not existing["phone"]:
                    updates["phone"] = clean_phone
                if display_name and not existing["display_name"] and not display_name.startswith("+"):
                    updates["display_name"] = display_name
                if contact_name and existing["contact_name"] in ("", "Client", "there") and contact_name not in ("Client", "there"):
                    updates["contact_name"] = contact_name
                if company_name and existing["company_name"] in ("", "Target Business") and company_name != "Target Business":
                    updates["company_name"] = company_name
                if updates:
                    sets = ", ".join(f"{k} = ?" for k in updates)
                    conn.execute(
                        f"UPDATE contacts SET {sets} WHERE contact_key = ?",
                        (*updates.values(), canonical),
                    )

            for a in alias_list:
                conn.execute(
                    "INSERT OR REPLACE INTO contact_aliases(alias, contact_key, created_at) VALUES (?, ?, ?)",
                    (a, canonical, now),
                )

            return canonical

    def get_contact_record(self, phone: str, aliases: Optional[List[str]] = None) -> Dict[str, Any]:
        """Returns contact profile and full chronological history (backward-compatible dict)."""
        clean = normalize_phone(phone)
        with self._connect() as conn:
            cand_aliases = [clean, _normalize_alias(phone)] + [_normalize_alias(a) for a in (aliases or [])]
            key = self._find_contact_key(conn, [c for c in cand_aliases if c])
            if not key:
                now = datetime.now().isoformat()
                return {
                    "phone": clean,
                    "company_name": "Target Business",
                    "contact_name": "Client",
                    "display_name": "",
                    "business_type": "",
                    "email": "",
                    "preferred_time": "",
                    "status": "new",
                    "stage": "new",
                    "campaign_source": "",
                    "do_not_contact": False,
                    "key_facts": [],
                    "promises_made": [],
                    "rolling_summary": "",
                    "created_at": now,
                    "last_interaction_at": now,
                    "history": [],
                }

            c = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (key,)).fetchone()
            rows = conn.execute(
                "SELECT * FROM messages WHERE contact_key = ? ORDER BY id ASC",
                (key,),
            ).fetchall()

            history = []
            for r in rows:
                meta = {}
                try:
                    meta = json.loads(r["meta_json"] or "{}")
                except Exception:
                    pass
                if r["msg_type"] == "call":
                    history.append({
                        "id": r["wa_msg_id"] or f"call_{r['id']}",
                        "timestamp": r["timestamp"],
                        "channel": r["channel"],
                        "direction": r["direction"],
                        "type": "call",
                        "answered": bool(meta.get("answered")),
                        "duration_seconds": meta.get("duration_seconds", 0),
                        "pitch_summary": meta.get("pitch_summary", ""),
                        "summary": r["content"],
                    })
                else:
                    history.append({
                        "id": r["wa_msg_id"] or f"msg_{r['id']}_{r['direction']}",
                        "timestamp": r["timestamp"],
                        "channel": r["channel"],
                        "direction": r["direction"],
                        "type": r["msg_type"],
                        "text": r["content"],
                        "summary": f"[{r['direction'].upper()} {r['msg_type'].upper()}] {r['content']}",
                    })

            return {
                "phone": c["phone"] or c["contact_key"],
                "company_name": c["company_name"],
                "contact_name": c["contact_name"],
                "display_name": c["display_name"],
                "business_type": c["business_type"],
                "email": c["email"],
                "preferred_time": c["preferred_time"],
                "status": c["stage"],
                "stage": c["stage"],
                "campaign_source": c["campaign_source"],
                "do_not_contact": bool(c["do_not_contact"]),
                "key_facts": _json_load_list(c["key_facts_json"]),
                "promises_made": _json_load_list(c["promises_made_json"]),
                "rolling_summary": c["rolling_summary"],
                "created_at": c["created_at"],
                "last_interaction_at": c["last_interaction_at"],
                "history": history,
            }

    def is_opted_out(self, phone: str, aliases: Optional[List[str]] = None) -> bool:
        """Returns True if contact previously opted out / marked not_interested."""
        rec = self.get_contact_record(phone, aliases=aliases)
        return bool(rec.get("do_not_contact")) or rec.get("stage") in ("not_interested", "do_not_contact")

    def has_prior_outreach(self, phone: str, aliases: Optional[List[str]] = None) -> bool:
        """Returns True if we already logged outbound messages/calls for this contact."""
        rec = self.get_contact_record(phone, aliases=aliases)
        return any(ev.get("direction") == "outbound" for ev in rec.get("history", []))

    def record_call(
        self,
        phone: str,
        answered: bool,
        duration_seconds: float,
        pitch_summary: str,
        company_name: str = "",
        aliases: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        key = self.resolve_contact(phone, aliases=aliases, company_name=company_name)
        now = datetime.now().isoformat()
        stage = "called_answered" if answered else "called_unanswered"
        summary = (
            f"Sarah placed a WhatsApp voice call ({'Answered' if answered else 'Unanswered'}, "
            f"duration: {round(duration_seconds, 1)}s). Pitch: {pitch_summary}"
        )
        meta = {
            "answered": bool(answered),
            "duration_seconds": round(duration_seconds, 1),
            "pitch_summary": pitch_summary,
        }
        ev_id = f"call_{int(time.time() * 1000)}"

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE contacts SET last_interaction_at = ?,
                    stage = CASE WHEN do_not_contact = 1 THEN stage ELSE ? END
                WHERE contact_key = ?
                """,
                (now, stage, key),
            )
            conn.execute(
                """
                INSERT INTO messages(contact_key, wa_msg_id, channel, direction, msg_type, content, meta_json, timestamp)
                VALUES (?, ?, 'browser_voice_call', 'outbound', 'call', ?, ?, ?)
                """,
                (key, ev_id, summary, json.dumps(meta, ensure_ascii=False), now),
            )

        logging.info(f"💾 Recorded voice call for +{key}: answered={answered}, duration={round(duration_seconds, 1)}s")

        # Sync to Supabase if configured
        try:
            from supabase_db import sync_call_to_supabase
            rec = self.get_contact_record(key)
            sync_call_to_supabase(
                phone_number=f"+{key}",
                company_name=rec.get("company_name", "Target Business"),
                picked_up=answered,
                duration_seconds=duration_seconds,
                outcome="answered" if answered else "unanswered",
                group_name="Browser Outreach",
                transcript=[{"role": "assistant", "text": pitch_summary, "timestamp": now}],
            )
        except Exception as e:
            logging.debug(f"Supabase sync notice: {e}")

        return {
            "id": ev_id,
            "timestamp": now,
            "channel": "browser_voice_call",
            "direction": "outbound",
            "type": "call",
            "answered": answered,
            "duration_seconds": round(duration_seconds, 1),
            "pitch_summary": pitch_summary,
            "summary": summary,
        }

    def record_message(
        self,
        phone: str,
        direction: str,
        text: str,
        msg_type: str = "text",
        company_name: str = "",
        wa_msg_id: str = "",
        aliases: Optional[List[str]] = None,
        contact_name: str = "",
        display_name: str = "",
        channel: str = "whatsapp_line_1",
        campaign_source: str = "",
        meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Records an inbound/outbound text or voice note idempotently (deduped by wa_msg_id)."""
        cleaned_text = str(text or "").strip()
        if not cleaned_text:
            return {}

        key = self.resolve_contact(
            phone,
            aliases=aliases,
            display_name=display_name,
            contact_name=contact_name,
            company_name=company_name,
        )
        now = datetime.now().isoformat()
        clean_wa_id = str(wa_msg_id or "").strip() or None

        with self._connect() as conn:
            if clean_wa_id:
                existing = conn.execute(
                    "SELECT id, timestamp FROM messages WHERE contact_key = ? AND wa_msg_id = ?",
                    (key, clean_wa_id),
                ).fetchone()
                if existing:
                    return {
                        "id": clean_wa_id,
                        "timestamp": existing["timestamp"],
                        "channel": channel,
                        "direction": direction,
                        "type": msg_type,
                        "text": cleaned_text,
                        "deduplicated": True,
                    }

            conn.execute(
                """
                INSERT INTO messages(contact_key, wa_msg_id, channel, direction, msg_type, content, meta_json, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key,
                    clean_wa_id,
                    channel,
                    direction,
                    msg_type,
                    cleaned_text,
                    json.dumps(meta or {}, ensure_ascii=False),
                    now,
                ),
            )

            # Update contact stage cleanly without clobbering qualified/booked/do_not_contact
            c = conn.execute("SELECT stage, campaign_source FROM contacts WHERE contact_key = ?", (key,)).fetchone()
            cur_stage = (c["stage"] if c else "new") or "new"
            new_stage = cur_stage
            if direction == "inbound":
                if cur_stage in ("new", "outreach_sent", "called_answered", "called_unanswered"):
                    new_stage = "in_conversation"
            elif direction == "outbound" and campaign_source and cur_stage == "new":
                new_stage = "outreach_sent"

            new_campaign = (c["campaign_source"] if c and c["campaign_source"] else campaign_source) or ""
            conn.execute(
                "UPDATE contacts SET last_interaction_at = ?, stage = ?, campaign_source = ? WHERE contact_key = ?",
                (now, new_stage, new_campaign, key),
            )

        logging.info(f"💾 Recorded {direction} message for +{key}: \"{cleaned_text[:40]}...\"")
        return {
            "id": clean_wa_id or f"msg_{int(time.time() * 1000)}_{direction}",
            "timestamp": now,
            "channel": channel,
            "direction": direction,
            "type": msg_type,
            "text": cleaned_text,
            "summary": f"[{direction.upper()} {msg_type.upper()}] {cleaned_text}",
        }

    def update_contact_intel(
        self,
        phone: str,
        aliases: Optional[List[str]] = None,
        lead_capture: Optional[Dict[str, Any]] = None,
        intent: str = "",
        key_facts: Optional[List[str]] = None,
        promises_made: Optional[List[str]] = None,
    ):
        """Persists extracted CRM fields, durable facts, commitments, and qualification stage."""
        key = self.resolve_contact(phone, aliases=aliases)
        capture = lead_capture or {}

        with self._connect() as conn:
            c = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (key,)).fetchone()
            if not c:
                return

            contact_name = str(capture.get("name") or "").strip()
            company = str(capture.get("company") or "").strip()
            email = str(capture.get("email") or "").strip()
            btype = str(capture.get("business_type") or "").strip()
            pref_time = str(capture.get("preferred_time") or "").strip()

            cur_facts = _json_load_list(c["key_facts_json"])
            auto_facts: List[str] = list(key_facts or [])
            if btype:
                auto_facts.append(f"Business type: {btype}")
            if company:
                auto_facts.append(f"Company: {company}")
            if email:
                auto_facts.append(f"Email shared: {email}")
            if pref_time:
                auto_facts.append(f"Preferred time: {pref_time}")
            merged_facts = _merge_unique_list(cur_facts, auto_facts, MAX_KEY_FACTS)

            cur_promises = _json_load_list(c["promises_made_json"])
            merged_promises = _merge_unique_list(cur_promises, list(promises_made or []), MAX_PROMISES)

            stage = c["stage"]
            dnc = int(c["do_not_contact"] or 0)
            if intent in ("not_interested", "stop", "unsubscribe"):
                stage = "not_interested"
                dnc = 1
            elif intent == "booking":
                stage = "booked"
                dnc = 0
            elif intent in ("interested", "wants_call") and stage != "booked":
                stage = "qualified"
                dnc = 0

            conn.execute(
                """
                UPDATE contacts SET
                    contact_name = COALESCE(NULLIF(?, ''), contact_name),
                    company_name = CASE WHEN ? != '' THEN ? ELSE company_name END,
                    email = COALESCE(NULLIF(?, ''), email),
                    business_type = COALESCE(NULLIF(?, ''), business_type),
                    preferred_time = COALESCE(NULLIF(?, ''), preferred_time),
                    stage = ?,
                    do_not_contact = ?,
                    key_facts_json = ?,
                    promises_made_json = ?
                WHERE contact_key = ?
                """,
                (
                    contact_name,
                    company,
                    company,
                    email,
                    btype,
                    pref_time,
                    stage,
                    dnc,
                    json.dumps(merged_facts, ensure_ascii=False),
                    json.dumps(merged_promises, ensure_ascii=False),
                    key,
                ),
            )

    def compact_if_needed(
        self,
        phone: str,
        summarizer: Callable[[str, List[Dict[str, Any]], str], Optional[str]],
        aliases: Optional[List[str]] = None,
    ) -> bool:
        """
        Compresses messages older than the recent sliding window into `rolling_summary`
        so multi-week / multi-session conversations retain key details without prompt bloat.
        """
        key = self.resolve_contact(phone, aliases=aliases)
        with self._connect() as conn:
            c = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (key,)).fetchone()
            if not c:
                return False
            watermark = int(c["summarized_up_to_id"] or 0)
            unsummarized = conn.execute(
                "SELECT id, direction, msg_type, content, timestamp FROM messages WHERE contact_key = ? AND id > ? ORDER BY id ASC",
                (key, watermark),
            ).fetchall()

            if len(unsummarized) <= COMPACT_THRESHOLD_MESSAGES:
                return False

            older_rows = unsummarized[:-RECENT_WINDOW_MESSAGES]
            if len(older_rows) < COMPACT_BATCH_OLDER:
                return False

            existing_summary = c["rolling_summary"] or ""
            contact_label = c["contact_name"] if c["contact_name"] not in ("", "Client") else (c["display_name"] or key)
            turns = [
                {
                    "id": r["id"],
                    "direction": r["direction"],
                    "type": r["msg_type"],
                    "text": r["content"],
                    "timestamp": r["timestamp"],
                }
                for r in older_rows
            ]

        # Run LLM summarization outside the DB lock
        try:
            new_summary = summarizer(existing_summary, turns, contact_label)
        except Exception as e:
            logging.debug(f"Rolling summary callback skipped cleanly: {e}")
            new_summary = None

        if not new_summary or not new_summary.strip():
            return False

        new_watermark = older_rows[-1]["id"]
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE contacts
                SET rolling_summary = ?, summarized_up_to_id = ?
                WHERE contact_key = ? AND summarized_up_to_id < ?
                """,
                (new_summary.strip(), new_watermark, key, new_watermark),
            )
        logging.info(f"🧠 Compacted {len(older_rows)} older turns into rolling summary for +{key}")
        return True

    def build_llm_context(
        self,
        phone: str,
        aliases: Optional[List[str]] = None,
        recent_limit: int = RECENT_WINDOW_MESSAGES,
    ) -> str:
        """
        Builds structured 3-tier prompt context:
        1. Pinned profile, stage, key facts, promises & elapsed time since last touchpoint.
        2. Rolling summary of older historical turns (never lost to truncation).
        3. Exact recent chronological turns.
        """
        clean = normalize_phone(phone)
        with self._connect() as conn:
            cand_aliases = [clean, _normalize_alias(phone)] + [_normalize_alias(a) for a in (aliases or [])]
            key = self._find_contact_key(conn, [c for c in cand_aliases if c])
            if not key:
                return "No previous interactions found for this contact. This is the start of the conversation."

            c = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (key,)).fetchone()
            recent_rows = conn.execute(
                """
                SELECT id, channel, direction, msg_type, content, meta_json, timestamp
                FROM messages
                WHERE contact_key = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (key, recent_limit),
            ).fetchall()

        if not c or (not recent_rows and not c["rolling_summary"] and not _json_load_list(c["key_facts_json"])):
            return "No previous interactions found for this contact. This is the start of the conversation."

        recent_rows = list(reversed(recent_rows))
        facts = _json_load_list(c["key_facts_json"])
        promises = _json_load_list(c["promises_made_json"])

        # Compute time gap from last prior turn (skipping the instant inbound burst just logged)
        now_dt = datetime.now()
        last_ts = ""
        for r in reversed(recent_rows):
            ts_str = r["timestamp"] or ""
            try:
                prev_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).replace(tzinfo=None)
                age_sec = (now_dt - prev_dt).total_seconds()
            except Exception:
                age_sec = 999
            if r["direction"] == "outbound" or age_sec > 90:
                last_ts = ts_str
                break
        if not last_ts:
            last_ts = recent_rows[-1]["timestamp"] if recent_rows else c["last_interaction_at"]
        time_gap = _format_time_gap(last_ts)

        lines = [
            f"=== CONTACT MEMORY (+{c['phone'] or c['contact_key']}) ===",
            f"Name: {c['contact_name'] if c['contact_name'] not in ('', 'Client') else (c['display_name'] or 'Unknown')} | Company: {c['company_name'] or 'Unknown'} | Stage: {c['stage'] or 'new'}",
        ]
        if c["business_type"]:
            lines.append(f"Business Type: {c['business_type']}")
        if c["email"]:
            lines.append(f"Email: {c['email']}")
        if c["preferred_time"]:
            lines.append(f"Preferred Time: {c['preferred_time']}")
        if c["campaign_source"]:
            lines.append(f"Campaign Origin: {c['campaign_source']}")
        if time_gap:
            lines.append(f"Last Recorded Touchpoint: {time_gap}")
        if facts:
            lines.append("Pinned Facts Learned (NEVER re-ask these): " + " ; ".join(facts))
        if promises:
            lines.append("Previous Commitments / Offers Made: " + " ; ".join(promises))

        if c["rolling_summary"]:
            lines.append(f"\nEarlier Conversation Summary:\n{c['rolling_summary']}")

        if recent_rows:
            lines.append("\nRecent Stored Turns:")
            for idx, r in enumerate(recent_rows, 1):
                ts = (r["timestamp"] or "").replace("T", " ")[:19]
                direction = r["direction"]
                ev_type = r["msg_type"]
                content = r["content"]
                if ev_type == "call":
                    lines.append(f"  {idx}. [{ts}] [OUTBOUND VOICE CALL] {content}")
                elif direction == "outbound":
                    lines.append(f"  {idx}. [{ts}] [SARAH OUTBOUND ({ev_type})]: \"{content}\"")
                else:
                    lines.append(f"  {idx}. [{ts}] [CLIENT INBOUND ({ev_type})]: \"{content}\"")

        lines.append("=== END OF CONTACT MEMORY ===")
        return "\n".join(lines)


memory = OmnichannelMemory()
