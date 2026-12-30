#!/usr/bin/env python3
"""
Mishkah AI — 10-Key Reoon Email Verifier (Power Mode) Rotation & SQLite Cache Engine.

Architecture (Steps 4 & 5 of the <2% Bounce Pipeline):
  - Loads team pool of Reoon API keys from `REOON_API_KEYS` (comma-separated in `.env`).
  - Daily-Credits-First Round-Robin Rotation:
      Each free Reoon account provides 20 renewable daily credits/day (10 keys = 200/day)
      plus one-time instant credits. The rotator ALWAYS distributes requests evenly across
      keys that still have `remaining_daily_credits > 0` first (round-robin Key 1..10),
      protecting one-time instant credits from being burned unnecessarily.
  - Zero-Credit Balance Sync:
      Uses `GET /api/v1/check-account-balance/?key=...` (0 verification credits) to know
      exact `remaining_daily_credits` and `remaining_instant_credits` per key.
  - Persistent SQLite Verification Cache (`reoon_verifications` in `data/mishkah_leads.db`):
      Never spends 2 credits verifying the same email twice.
  - Strict <2% Bounce Status Gate (Power Mode):
      ALLOWS ONLY:
        * `status in ("safe", "valid")` (with deliverable=True and zero risk flags), OR
        * `status == "role_account"` (e.g. `info@mosque.org`, `imam@mosque.org`) ONLY when
          Reoon Power Mode explicitly confirms `is_safe_to_send == True` AND
          `is_deliverable == True` AND `is_catch_all == False`.
      SKIPS:
        * `invalid`, `disabled`, `inbox_full`, `disposable`, `spamtrap`, `catch_all`, `unknown`,
          and any `role_account` where `is_safe_to_send` or `is_deliverable` is False.
"""

import concurrent.futures
import datetime
import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx
from dotenv import load_dotenv

logger = logging.getLogger("reoon_verifier")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SQLITE_DB_PATH = DATA_DIR / "mishkah_leads.db"

REOON_BALANCE_URL = "https://emailverifier.reoon.com/api/v1/check-account-balance/"
REOON_VERIFY_URL = "https://emailverifier.reoon.com/api/v1/verify"

REJECTED_STATUSES = {
    "invalid",
    "disabled",
    "inbox_full",
    "disposable",
    "spamtrap",
    "catch_all",
    "unknown",
}

_ROTATOR_SINGLETON: Optional["ReoonKeyRotator"] = None
_SINGLETON_LOCK = threading.Lock()


def _mask_key(key: str) -> str:
    k = (key or "").strip()
    if len(k) <= 9:
        return "***"
    return f"{k[:5]}...{k[-4:]}"


def _key_id(key: str) -> str:
    return hashlib.sha256(key.strip().encode("utf-8")).hexdigest()[:12]


def evaluate_reoon_power_result(payload: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Applies the strict <2% bounce gate to a Reoon Power Mode JSON payload.
    Returns (is_safe_to_send_outreach: bool, human_reason: str).
    """
    status = str(payload.get("status") or "unknown").strip().lower()
    score = payload.get("overall_score", 0)
    is_safe = bool(payload.get("is_safe_to_send"))
    is_deliv = bool(payload.get("is_deliverable"))
    is_catch_all = bool(payload.get("is_catch_all"))
    is_disabled = bool(payload.get("is_disabled"))
    inbox_full = bool(payload.get("has_inbox_full"))
    is_disp = bool(payload.get("is_disposable"))
    is_trap = bool(payload.get("is_spamtrap"))

    if status in REJECTED_STATUSES:
        return False, f"Reoon skipped status='{status}' (score={score})"
    if is_disabled or inbox_full or is_disp or is_trap or is_catch_all or not is_deliv:
        return (
            False,
            f"Reoon skipped flags (status='{status}', deliverable={is_deliv}, catch_all={is_catch_all}, "
            f"disabled={is_disabled}, full={inbox_full}, disp={is_disp}, trap={is_trap})",
        )
    if status in ("safe", "valid"):
        return True, f"Reoon Power verified '{status}' (score={score})"
    if status == "role_account" and is_safe and is_deliv and not is_catch_all:
        return True, f"Reoon Power verified deliverable mosque role inbox (score={score}, safe_to_send=True)"
    return False, f"Reoon skipped status='{status}' (is_safe_to_send={is_safe}, score={score})"


def load_reoon_keys_from_env() -> List[str]:
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    raw = os.getenv("REOON_API_KEYS", "") or os.getenv("REOON_API_KEY", "")
    seen = set()
    keys: List[str] = []
    for part in raw.replace("\n", ",").split(","):
        k = part.strip()
        if k and k not in seen:
            seen.add(k)
            keys.append(k)
    return keys


class ReoonKeyRotator:
    """
    Thread-safe 10-key Reoon Power Mode rotator backed by SQLite caching and live balance tracking.
    """

    def __init__(
        self,
        keys: Optional[List[str]] = None,
        db_path: Path = SQLITE_DB_PATH,
        allow_instant_credits_fallback: bool = False,
    ):
        self.keys = keys if keys is not None else load_reoon_keys_from_env()
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # Allow env override REOON_ALLOW_INSTANT_CREDITS=1 if user ever wants to dip into bonus instant credits;
        # default False protects the 1,000 non-renewable instant credits and strictly uses the 200/day free renewable pool!
        env_inst = os.getenv("REOON_ALLOW_INSTANT_CREDITS", "").strip().lower()
        if env_inst in ("1", "true", "yes"):
            self.allow_instant_credits_fallback = True
        else:
            self.allow_instant_credits_fallback = allow_instant_credits_fallback

        self._lock = threading.Lock()
        self._rr_index = 0
        self._balances: Dict[str, Dict[str, Any]] = {}
        self._balance_synced_date = ""
        self._init_tables()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_tables(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS seen_emails (
                    email TEXT PRIMARY KEY,
                    domain TEXT,
                    mosque_name TEXT,
                    source TEXT,
                    live_site_verified INTEGER DEFAULT 0,
                    mx_host TEXT,
                    api_status TEXT DEFAULT '',
                    status TEXT DEFAULT 'staged',
                    bounced INTEGER DEFAULT 0,
                    first_seen_at TEXT,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS reoon_verifications (
                    email TEXT PRIMARY KEY,
                    status TEXT,
                    approved INTEGER DEFAULT 0,
                    overall_score INTEGER DEFAULT 0,
                    is_safe_to_send INTEGER DEFAULT 0,
                    is_deliverable INTEGER DEFAULT 0,
                    is_catch_all INTEGER DEFAULT 0,
                    is_role_account INTEGER DEFAULT 0,
                    key_id TEXT,
                    raw_json TEXT,
                    verified_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_reoon_approved ON reoon_verifications(approved);

                CREATE TABLE IF NOT EXISTS reoon_key_usage (
                    key_id TEXT,
                    utc_day TEXT,
                    masked_key TEXT,
                    calls_made INTEGER DEFAULT 0,
                    rem_daily INTEGER DEFAULT 0,
                    rem_instant INTEGER DEFAULT 0,
                    updated_at TEXT,
                    PRIMARY KEY (key_id, utc_day)
                );
                """
            )

    def sync_balances(self, force: bool = False) -> Dict[str, Any]:
        """Queries Reoon's 0-credit `check-account-balance/` endpoint for all configured keys."""
        utc_today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            if not force and self._balances and self._balance_synced_date == utc_today:
                return self.get_pool_summary()

        fresh_balances: Dict[str, Dict[str, Any]] = {}
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            for idx, k in enumerate(self.keys, 1):
                kid = _key_id(k)
                masked = _mask_key(k)
                try:
                    r = client.get(REOON_BALANCE_URL, params={"key": k})
                    if r.status_code == 200:
                        js = r.json()
                        rem_d = int(js.get("remaining_daily_credits", 0) or 0)
                        rem_i = int(js.get("remaining_instant_credits", 0) or 0)
                        active = str(js.get("api_status", "active")).lower() == "active"
                        fresh_balances[k] = {
                            "slot": idx,
                            "key_id": kid,
                            "masked": masked,
                            "active": active,
                            "remaining_daily": rem_d,
                            "remaining_instant": rem_i,
                            "cooldown_until": 0.0,
                        }
                    else:
                        fresh_balances[k] = {
                            "slot": idx,
                            "key_id": kid,
                            "masked": masked,
                            "active": False,
                            "remaining_daily": 0,
                            "remaining_instant": 0,
                            "cooldown_until": time.time() + 300,
                        }
                except Exception as e:
                    logger.warning(f"Reoon balance check warning for key #{idx} ({masked}): {e}")
                    # Optimistically keep key active with unknown daily balance fallback if transient network hiccup
                    fresh_balances[k] = {
                        "slot": idx,
                        "key_id": kid,
                        "masked": masked,
                        "active": True,
                        "remaining_daily": 20,
                        "remaining_instant": 0,
                        "cooldown_until": 0.0,
                    }

        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self._connect() as conn:
            for k, info in fresh_balances.items():
                conn.execute(
                    """
                    INSERT INTO reoon_key_usage (key_id, utc_day, masked_key, calls_made, rem_daily, rem_instant, updated_at)
                    VALUES (?, ?, ?, 0, ?, ?, ?)
                    ON CONFLICT(key_id, utc_day) DO UPDATE SET
                        rem_daily = excluded.rem_daily,
                        rem_instant = excluded.rem_instant,
                        updated_at = excluded.updated_at
                    """,
                    (info["key_id"], utc_today, info["masked"], info["remaining_daily"], info["remaining_instant"], now_iso),
                )

        with self._lock:
            self._balances = fresh_balances
            self._balance_synced_date = utc_today
        return self.get_pool_summary()

    def get_pool_summary(self) -> Dict[str, Any]:
        tot_d = sum(int(v.get("remaining_daily", 0)) for v in self._balances.values() if v.get("active"))
        tot_i = sum(int(v.get("remaining_instant", 0)) for v in self._balances.values() if v.get("active"))
        active_cnt = sum(1 for v in self._balances.values() if v.get("active"))
        return {
            "configured_keys": len(self.keys),
            "active_keys": active_cnt,
            "remaining_daily_credits": tot_d,
            "remaining_instant_credits": tot_i,
            "usable_credits_now": tot_d + (tot_i if self.allow_instant_credits_fallback else 0),
            "keys": [
                {
                    "slot": v["slot"],
                    "masked": v["masked"],
                    "active": v["active"],
                    "remaining_daily": v["remaining_daily"],
                    "remaining_instant": v["remaining_instant"],
                }
                for v in self._balances.values()
            ],
        }

    def get_cached_verification(self, email: str) -> Optional[Dict[str, Any]]:
        em = (email or "").strip().lower()
        if not em:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status, approved, overall_score, is_safe_to_send, is_deliverable, is_catch_all, is_role_account, raw_json, verified_at "
                "FROM reoon_verifications WHERE email = ?",
                (em,),
            ).fetchone()
            if not row:
                return None
            status, approved, score, is_safe, is_deliv, is_ca, is_role, raw_js, ver_at = row
            try:
                payload = json.loads(raw_js) if raw_js else {}
            except Exception:
                payload = {}
            ok, reason = evaluate_reoon_power_result(payload) if payload else (bool(approved), f"Cached Reoon status='{status}'")
            return {
                "checked": True,
                "cached": True,
                "approved": ok,
                "status": status,
                "overall_score": score,
                "is_safe_to_send": bool(is_safe),
                "is_deliverable": bool(is_deliv),
                "is_catch_all": bool(is_ca),
                "is_role_account": bool(is_role),
                "reason": f"{reason} [SQLite cached, 0 credits used]",
                "verified_at": ver_at,
            }

    def _checkout_next_key(self) -> Optional[Tuple[str, Dict[str, Any], bool]]:
        """
        Atomically selects and reserves 1 credit from the next round-robin key.
        Pass 1: strictly prefers keys with `remaining_daily > 0` (free daily renewable pool).
        Pass 2: only if `allow_instant_credits_fallback=True` and all daily credits are 0, uses `remaining_instant > 0`.
        """
        if not self.keys:
            return None
        utc_today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        if not self._balances or self._balance_synced_date != utc_today:
            self.sync_balances(force=True)

        now_ts = time.time()
        with self._lock:
            n = len(self.keys)
            # Pass 1: Renewable daily credits round-robin across all 10 keys
            for offset in range(n):
                idx = (self._rr_index + offset) % n
                k = self.keys[idx]
                info = self._balances.get(k)
                if not info or not info.get("active") or info.get("cooldown_until", 0.0) > now_ts:
                    continue
                if int(info.get("remaining_daily", 0)) > 0:
                    info["remaining_daily"] -= 1
                    self._rr_index = (idx + 1) % n
                    return k, dict(info), True

            # Pass 2: Optional instant credits fallback
            if self.allow_instant_credits_fallback:
                for offset in range(n):
                    idx = (self._rr_index + offset) % n
                    k = self.keys[idx]
                    info = self._balances.get(k)
                    if not info or not info.get("active") or info.get("cooldown_until", 0.0) > now_ts:
                        continue
                    if int(info.get("remaining_instant", 0)) > 0:
                        info["remaining_instant"] -= 1
                        self._rr_index = (idx + 1) % n
                        return k, dict(info), False

        return None

    def _refund_reservation(self, key: str, used_daily: bool, cooldown_sec: float = 0.0) -> None:
        with self._lock:
            info = self._balances.get(key)
            if not info:
                return
            if used_daily:
                info["remaining_daily"] = int(info.get("remaining_daily", 0)) + 1
            else:
                info["remaining_instant"] = int(info.get("remaining_instant", 0)) + 1
            if cooldown_sec > 0:
                info["cooldown_until"] = time.time() + cooldown_sec

    def has_available_credits(self) -> bool:
        if not self.keys:
            return False
        utc_today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        if not self._balances or self._balance_synced_date != utc_today:
            self.sync_balances(force=True)
        summary = self.get_pool_summary()
        return int(summary.get("usable_credits_now", 0)) > 0

    def verify_email_power(self, email: str) -> Dict[str, Any]:
        """
        Verifies `email` via Reoon Power Mode using 10-key round-robin rotation + SQLite cache.
        Returns:
          {
            "checked": bool,      # True if Reoon evaluated (or cached); False if all keys out of daily quota
            "cached": bool,
            "approved": bool,     # True ONLY for safe/valid or deliverable non-catch-all role_account
            "status": str,
            "overall_score": int,
            "reason": str,
            "key_masked": str,
          }
        """
        em = (email or "").strip().lower()
        if not em or "@" not in em:
            return {
                "checked": True,
                "cached": False,
                "approved": False,
                "status": "invalid",
                "overall_score": 0,
                "reason": "Invalid empty email",
                "key_masked": "",
            }

        cached = self.get_cached_verification(em)
        if cached is not None:
            return cached

        if not self.keys:
            return {
                "checked": False,
                "cached": False,
                "approved": False,
                "status": "unconfigured",
                "overall_score": 0,
                "reason": "No REOON_API_KEYS configured",
                "key_masked": "",
            }

        max_attempts = min(3, len(self.keys))
        for _ in range(max_attempts):
            checkout = self._checkout_next_key()
            if checkout is None:
                return {
                    "checked": False,
                    "cached": False,
                    "approved": False,
                    "status": "quota_exhausted",
                    "overall_score": 0,
                    "reason": "All 10 Reoon keys reached today's 20/day free daily credit limit (200/200 used)",
                    "key_masked": "",
                }

            api_key, key_info, used_daily = checkout
            masked = key_info["masked"]
            kid = key_info["key_id"]
            try:
                # Reoon Power Mode performs live deep SMTP handshakes which can take up to 55s on slow mail servers.
                with httpx.Client(timeout=55.0, follow_redirects=True) as client:
                    resp = client.get(
                        REOON_VERIFY_URL,
                        params={"email": em, "key": api_key, "mode": "power"},
                    )
                if resp.status_code == 200:
                    payload = resp.json()
                    # Detect Reoon quota/error message returned with HTTP 200 if any
                    if "status" not in payload or ("error" in payload and not payload.get("verification_mode")):
                        with self._lock:
                            if api_key in self._balances:
                                self._balances[api_key]["remaining_daily"] = 0
                                self._balances[api_key]["cooldown_until"] = time.time() + 600
                        continue

                    approved, reason = evaluate_reoon_power_result(payload)
                    st_val = str(payload.get("status") or "unknown").strip().lower()
                    score = int(payload.get("overall_score") or 0)
                    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    utc_day = now_iso[:10]

                    with self._connect() as conn:
                        conn.execute(
                            """
                            INSERT INTO reoon_verifications (
                                email, status, approved, overall_score, is_safe_to_send,
                                is_deliverable, is_catch_all, is_role_account, key_id, raw_json, verified_at
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(email) DO UPDATE SET
                                status = excluded.status,
                                approved = excluded.approved,
                                overall_score = excluded.overall_score,
                                is_safe_to_send = excluded.is_safe_to_send,
                                is_deliverable = excluded.is_deliverable,
                                is_catch_all = excluded.is_catch_all,
                                is_role_account = excluded.is_role_account,
                                key_id = excluded.key_id,
                                raw_json = excluded.raw_json,
                                verified_at = excluded.verified_at
                            """,
                            (
                                em,
                                st_val,
                                1 if approved else 0,
                                score,
                                1 if payload.get("is_safe_to_send") else 0,
                                1 if payload.get("is_deliverable") else 0,
                                1 if payload.get("is_catch_all") else 0,
                                1 if payload.get("is_role_account") else 0,
                                kid,
                                json.dumps(payload, ensure_ascii=False),
                                now_iso,
                            ),
                        )
                        conn.execute(
                            """
                            UPDATE reoon_key_usage
                            SET calls_made = calls_made + 1,
                                rem_daily = ?,
                                rem_instant = ?,
                                updated_at = ?
                            WHERE key_id = ? AND utc_day = ?
                            """,
                            (
                                self._balances.get(api_key, {}).get("remaining_daily", 0),
                                self._balances.get(api_key, {}).get("remaining_instant", 0),
                                now_iso,
                                kid,
                                utc_day,
                            ),
                        )
                        # If Reoon rejected this email, permanently mark it rejected in seen_emails so we never retry it
                        if not approved:
                            conn.execute(
                                """
                                INSERT INTO seen_emails (email, domain, mosque_name, source, live_site_verified, mx_host, api_status, status, first_seen_at, updated_at)
                                VALUES (?, ?, '', 'reoon_power', 1, '', ?, 'rejected', ?, ?)
                                ON CONFLICT(email) DO UPDATE SET
                                    api_status = excluded.api_status,
                                    status = CASE WHEN seen_emails.status IN ('sent', 'bounced') THEN seen_emails.status ELSE 'rejected' END,
                                    updated_at = excluded.updated_at
                                """,
                                (em, em.split("@", 1)[1], st_val, now_iso, now_iso),
                            )
                        else:
                            conn.execute(
                                """
                                UPDATE seen_emails
                                SET api_status = ?, updated_at = ?
                                WHERE email = ?
                                """,
                                (st_val, now_iso, em),
                            )

                    return {
                        "checked": True,
                        "cached": False,
                        "approved": approved,
                        "status": st_val,
                        "overall_score": score,
                        "reason": f"{reason} [Key #{key_info['slot']} {masked}]",
                        "key_masked": masked,
                    }

                elif resp.status_code in (401, 403, 429):
                    self._refund_reservation(api_key, used_daily, cooldown_sec=600.0)
                    continue
                else:
                    self._refund_reservation(api_key, used_daily, cooldown_sec=60.0)
                    continue
            except httpx.ReadTimeout:
                # ReadTimeout after 55s means the TARGET mosque's mail server hung/tar-pitted SMTP (not a bad Reoon key!).
                # Do NOT retry on another key (which would waste credits) and cache as 'unknown' (unverifiable -> skip).
                logger.warning(f"Reoon Power Mode 55s target-SMTP timeout for {em} on key #{key_info['slot']} ({masked}); marking status='unknown' (skip).")
                now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO reoon_verifications (
                            email, status, approved, overall_score, is_safe_to_send,
                            is_deliverable, is_catch_all, is_role_account, key_id, raw_json, verified_at
                        )
                        VALUES (?, 'unknown', 0, 0, 0, 0, 0, 0, ?, '{"status":"unknown","reason":"smtp_read_timeout_55s"}', ?)
                        ON CONFLICT(email) DO UPDATE SET
                            status = 'unknown',
                            approved = 0,
                            verified_at = excluded.verified_at
                        """,
                        (em, kid, now_iso),
                    )
                return {
                    "checked": True,
                    "cached": False,
                    "approved": False,
                    "status": "unknown",
                    "overall_score": 0,
                    "reason": f"Reoon skipped status='unknown' (target SMTP server timed out >55s) [Key #{key_info['slot']} {masked}]",
                    "key_masked": masked,
                }
            except Exception as e:
                logger.warning(f"Reoon Power Mode transport error on key #{key_info['slot']} ({masked}) for {em}: {e}")
                self._refund_reservation(api_key, used_daily, cooldown_sec=30.0)
                continue

        return {
            "checked": False,
            "cached": False,
            "approved": False,
            "status": "api_error",
            "overall_score": 0,
            "reason": "Transient Reoon API network timeout across retries",
            "key_masked": "",
        }


def get_reoon_rotator() -> ReoonKeyRotator:
    global _ROTATOR_SINGLETON
    if _ROTATOR_SINGLETON is None:
        with _SINGLETON_LOCK:
            if _ROTATOR_SINGLETON is None:
                _ROTATOR_SINGLETON = ReoonKeyRotator()
    return _ROTATOR_SINGLETON


def verify_batch_from_prospects_file(
    prospects_path: Path,
    sent_emails: Set[str],
    max_to_verify: int = 200,
    workers: int = 5,
) -> Dict[str, Any]:
    """
    Takes up to `max_to_verify` (default: 200 = 10 keys x 20 daily verifications) unsent
    $0-pre-filtered leads from `prospects_path`, verifies them concurrently in Reoon Power Mode
    across the 10-key rotator, prunes all rejected leads (`invalid`, `disabled`, `inbox_full`,
    `disposable`, `spamtrap`, `catch_all`, `unknown`), and writes back the updated queue.
    """
    p_file = Path(prospects_path)
    if not p_file.exists():
        return {"checked_now": 0, "approved_now": 0, "rejected_now": 0, "total_verified_ready": 0}

    rot = get_reoon_rotator()
    pool_before = rot.sync_balances(force=True)
    avail_daily = int(pool_before.get("usable_credits_now", 0))
    verify_budget = min(max_to_verify, avail_daily)

    leads: List[Dict[str, Any]] = json.loads(p_file.read_text(encoding="utf-8"))
    sent_low = {e.strip().lower() for e in sent_emails if e}

    # First apply any already-cached SQLite Reoon verdicts at 0 credit cost
    kept_leads: List[Dict[str, Any]] = []
    need_live_indices: List[int] = []
    cached_rejected = 0

    for item in leads:
        em = (item.get("best_contact_email") or "").strip().lower()
        if not em or em in sent_low:
            continue
        cached = rot.get_cached_verification(em)
        if cached is not None:
            if not cached["approved"]:
                cached_rejected += 1
                continue
            item["reoon_verified"] = True
            item["reoon_status"] = cached["status"]
            item["reoon_score"] = int(cached.get("overall_score") or 0)
            kept_leads.append(item)
        else:
            item["reoon_verified"] = False
            item["reoon_status"] = "pending_reoon"
            idx_pos = len(kept_leads)
            kept_leads.append(item)
            need_live_indices.append(idx_pos)

    targets_idx = need_live_indices[:verify_budget]
    checked_now = 0
    approved_now = 0
    rejected_now = 0
    status_breakdown: Dict[str, int] = {}

    if targets_idx:
        print(
            f"🔐 [Reoon 10-Key Batch Verifier] Verifying {len(targets_idx)} $0-pre-filtered leads in Power Mode "
            f"(available free daily credits={avail_daily}, workers={workers})..."
        )

        def _check_idx(i_pos: int) -> Tuple[int, Dict[str, Any]]:
            em_target = kept_leads[i_pos]["best_contact_email"].strip().lower()
            return i_pos, rot.verify_email_power(em_target)

        drop_indices: Set[int] = set()
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            for i_pos, rv in ex.map(_check_idx, targets_idx):
                if not rv.get("checked"):
                    continue
                checked_now += 1
                st_lbl = str(rv.get("status") or "unknown")
                status_breakdown[st_lbl] = status_breakdown.get(st_lbl, 0) + 1
                em_disp = kept_leads[i_pos]["best_contact_email"]
                if rv.get("approved"):
                    approved_now += 1
                    kept_leads[i_pos]["reoon_verified"] = True
                    kept_leads[i_pos]["reoon_status"] = st_lbl
                    kept_leads[i_pos]["reoon_score"] = int(rv.get("overall_score") or 0)
                    print(f"   ✅ [{checked_now}/{len(targets_idx)}] APPROVED ({st_lbl}, score={rv.get('overall_score')}): {em_disp}")
                else:
                    rejected_now += 1
                    drop_indices.add(i_pos)
                    print(f"   🛡️ [{checked_now}/{len(targets_idx)}] SKIPPED ({st_lbl}): {em_disp}")

        if drop_indices:
            kept_leads = [item for idx_i, item in enumerate(kept_leads) if idx_i not in drop_indices]

    # Put Reoon-verified safe leads first
    kept_leads.sort(key=lambda x: 0 if x.get("reoon_verified") else 1)

    tmp_path = str(p_file) + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(kept_leads, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, p_file)

    total_verified_ready = sum(1 for x in kept_leads if x.get("reoon_verified"))
    pool_after = rot.sync_balances(force=True)
    return {
        "checked_now": checked_now,
        "approved_now": approved_now,
        "rejected_now": rejected_now,
        "cached_rejected_pruned": cached_rejected,
        "status_breakdown": status_breakdown,
        "total_verified_ready": total_verified_ready,
        "total_unverified_buffer": len(kept_leads) - total_verified_ready,
        "remaining_daily_credits": pool_after.get("remaining_daily_credits", 0),
        "remaining_instant_credits": pool_after.get("remaining_instant_credits", 0),
    }
