#!/usr/bin/env python3
"""
Mishkah AI — $0 Anti-Bounce Python Pre-Filter Engine (Steps 1–3).

Pipeline Flow:
  1. Discover Mosque URLs (Serper / OSM / Wikidata / Official Registries)
       ↓
  2. Live Website & /contact Page Scraper ($0 via `httpx` + `https://r.jina.ai/<url>` fallback)
     - Verifies the mosque's website is genuinely alive (HTTP 200, not parked/expired/dead).
     - Scrapes the live `/contact` (and localized `/kontakt`, `/impressum`, `/hubungi-kami`,
       `/contactez-nous`, `/iletisim`, `/contacto`, `/contatti`, `/about`) page to extract
       the email *currently published* on their live website.
     - Drops dead mosque websites and unverified directory-only freemails at $0.
       ↓
  3. Free Python Pre-Filter ($0):
     - Strict RFC syntax cleanup & role/junk/disposable trap rejection.
     - Persistent SQLite deduplication (`data/mishkah_leads.db`) across all historical sends,
       bounces, custom mosque domains, and known dead websites.
     - Live `dnspython` MX lookup + MX mail-host A/AAAA DNS resolution (cached in SQLite).
       ↓
  4. Ready for Paid Verification API Gate (e.g., Reoon Power Mode -> allow ONLY `safe`/`valid`).
"""

import csv
import datetime
import json
import logging
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import unquote as urllib_unquote, urljoin, urlparse

import dns.resolver
import httpx

from src.email_verifier import (
    BLOCKED_PREFIXES,
    DISPOSABLE_DOMAINS,
    PLACEHOLDER_EMAILS,
    clean_scraped_email,
)

logger = logging.getLogger("lead_prefilter")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SQLITE_DB_PATH = DATA_DIR / "mishkah_leads.db"

PUBLIC_FREEMAIL_DOMAINS: Set[str] = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.co.uk",
    "live.com", "live.co.uk", "yahoo.com", "yahoo.co.uk", "yahoo.com.au",
    "yahoo.ca", "yahoo.com.my", "yahoo.com.sg", "yahoo.co.id", "yahoo.co.nz",
    "ymail.com", "rocketmail.com", "hotmail.my", "hotmail.sg", "hotmail.es",
    "hotmail.fr", "hotmail.de", "hotmail.co.th", "outlook.my", "outlook.sg", "outlook.co.th",
    "outlook.co", "outlook.live.com", "singnet.com.sg", "icloud.com", "me.com", "aol.com",
    "proton.me", "protonmail.com", "btinternet.com", "sky.com", "gmx.de",
    "gmx.net", "gmx.at", "gmx.ch", "web.de", "t-online.de", "freenet.de",
    "orange.fr", "free.fr", "wanadoo.fr", "laposte.net", "sfr.fr", "mail.com",
    "zoho.com", "yandex.com", "yandex.ru", "mail.ru",
}

PARKED_REDIRECT_DOMAINS = (
    "expireddomains.com", "sedoparking.com", "sedo.com", "dan.com",
    "hugedomains.com", "afternic.com", "parkingcrew.net", "bodis.com",
    "above.com", "outlook.live.com", "login.live.com",
)

PARKED_HTML_MARKERS = (
    "sedoparking.com",
    "parkingcrew.net",
    "hugedomains.com",
    "afternic.com",
    "dan.com/buy-domain",
    "this domain is for sale",
    "domain is parked",
    "buy this domain",
    "cgi-sys/suspendedpage.cgi",
    "cgi-sys/defaultwebpage.cgi",
    "account suspended",
    "website expired",
    "future home of something quite cool",
)

PARKED_OR_BOGUS_MX_MARKERS = (
    "sedoparking",
    "parkingcrew",
    "bodis.com",
    "above.com",
    "rookdns",
    "parklogic",
    "localhost",
    "0.0.0.0",
    "127.0.0.1",
    "nxdomain",
    "suspended",
)

JUNK_SCRAPED_EMAIL_SUBSTRINGS = (
    "noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon",
    "postmaster@", "hostmaster@", "abuse@", "dmca@", "privacy@", "gdpr@",
    "dpo@", "legal@", "press@", "webmaster@wix", "support@squarespace",
    "sentry", "wixpress", "wix.com", "wordpress", "cloudflare",
    "example.com", "exemple.com", "example.org", "example.net",
    "domain.com", "yourdomain", "yoursite", "test@", "filler@",
    "placeholder", "email@email", "name@email", "user@domain",
    "w3.org", "schema.org", "googletagmanager", "google.com",
    "facebook.com", "instagram.com", "twitter.com", "@www.",
    "mosquedirectory.", "salatomatic.", "islamicfinder.", "mawaqit.",
    "justgiving.", "viator.com", "getyourguide.", "expedia.", "booking.com",
    "r.jina.ai", "jina.ai", "vk.com", "notify.vk.com",
)

CONTACT_LINK_KEYWORDS_PRIMARY = (
    "contact", "kontakt", "impressum", "contactez", "nous-contacter",
    "hubungi", "iletisim", "contacto", "contato", "contatti",
    "enquir", "get-in-touch", "reach-us",
)

CONTACT_LINK_KEYWORDS_SECONDARY = (
    "about", "ueber-uns", "uber-uns", "a-propos", "over-ons",
    "hakkimizda", "quienes-somos", "chi-siamo", "tentang", "imam", "committee", "board",
)

DEFAULT_CONTACT_PATHS = (
    "/contact",
    "/contact-us",
    "/kontakt",
    "/impressum",
    "/hubungi-kami",
    "/contactez-nous",
    "/about-us",
)

STRICT_EMAIL_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9._%+\-]{0,62}[a-z0-9])?@[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?)+$"
)

_DB_INIT_LOCK = threading.Lock()
_DB_INITIALIZED_PATHS: Set[str] = set()
_MX_MEM_CACHE: Dict[str, Tuple[bool, str]] = {}
_MX_CACHE_LOCK = threading.Lock()


def canonicalize_email(email: str) -> str:
    """Canonicalizes email for strict dedupe (strips Gmail dots/+tags & maps googlemail.com -> gmail.com)."""
    em = (email or "").strip().lower()
    if "@" not in em:
        return em
    local, dom = em.split("@", 1)
    if dom in ("gmail.com", "googlemail.com"):
        local = local.split("+", 1)[0].replace(".", "")
        dom = "gmail.com"
    return f"{local}@{dom}"


def norm_domain(url_or_dom: str) -> str:
    s = (url_or_dom or "").strip().lower()
    if not s:
        return ""
    if "://" in s:
        s = urlparse(s).netloc.lower()
    else:
        s = s.split("/")[0]
    s = s.split(":")[0].strip(".")
    return s[4:] if s.startswith("www.") else s


def _decode_cf_email(hex_str: str) -> Optional[str]:
    try:
        key = int(hex_str[:2], 16)
        chars = [chr(int(hex_str[i : i + 2], 16) ^ key) for i in range(2, len(hex_str), 2)]
        res = "".join(chars).strip().lower()
        return res if "@" in res else None
    except Exception:
        return None


def _deobfuscate_text(txt: str) -> str:
    t = txt or ""
    t = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", t)
    t = re.sub(r"\s*\[\s*dot\s*\]\s*", ".", t, flags=re.I)
    t = re.sub(r"\s*\(\s*dot\s*\)\s*", ".", t, flags=re.I)
    t = re.sub(r"\s*\[\s*(?:@|at)\s*\]\s*", "@", t, flags=re.I)
    t = re.sub(r"\s*\(\s*(?:@|at)\s*\)\s*", "@", t, flags=re.I)
    return t


def extract_emails_from_content(content: str) -> Set[str]:
    """Extracts and de-obfuscates emails from raw HTML or Jina Reader Markdown."""
    if not content:
        return set()
    found: Set[str] = set()
    for cf_hex in re.findall(r'data-cfemail=["\']([0-9a-fA-F]+)["\']', content):
        dec = _decode_cf_email(cf_hex)
        if dec:
            found.add(dec)
    for m in re.findall(r"mailto:([^\s\"'<>?&#]+)", content, flags=re.I):
        unq = urllib_unquote(m).strip().lower()
        if "@" in unq:
            found.add(unq)
    plain = _deobfuscate_text(re.sub(r"<[^>]+>", " ", content))
    for m in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", plain):
        found.add(m.lower().strip())
    return found


def validate_email_syntax_strict(raw_email: str) -> Tuple[bool, str, str]:
    """
    $0 strict syntax & role/trap cleaner before DNS MX or paid verification API.
    Returns (ok, reason, cleaned_email).
    """
    if not raw_email or "@" not in raw_email:
        return False, "Missing '@'", ""
    unq = urllib_unquote(raw_email).strip()
    unq = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", unq)
    cleaned = clean_scraped_email(unq)
    if not cleaned or "@" not in cleaned or len(cleaned) > 120:
        return False, "Empty or overly long email", cleaned
    if ".." in cleaned:
        return False, "Consecutive dots in email", cleaned
    if any(cleaned.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".css", ".js", ".pdf", ".woff", ".woff2", ".ico", ".mp4")):
        return False, "Asset filename matched as email", cleaned
    if cleaned in PLACEHOLDER_EMAILS or any(cleaned.startswith(p) for p in BLOCKED_PREFIXES):
        return False, "Placeholder or noreply prefix", cleaned
    if any(bad in cleaned for bad in JUNK_SCRAPED_EMAIL_SUBSTRINGS):
        return False, "System/directory/junk address", cleaned
    if not STRICT_EMAIL_RE.match(cleaned):
        return False, f"Strict RFC syntax check failed: {cleaned}", cleaned
    local, dom = cleaned.split("@", 1)
    if len(local) < 2 or local.isdigit():
        return False, "Suspicious numeric/1-char local part", cleaned
    if dom in DISPOSABLE_DOMAINS:
        return False, "Disposable domain", cleaned
    return True, "Syntax valid", cleaned


# =============================================================================
# SQLITE DEDUPLICATION & CACHING LEDGER ($0)
# =============================================================================

class LeadDedupeStore:
    """
    Thread-safe SQLite store (`data/mishkah_leads.db`) for $0 deduplication of:
      - All historically contacted & bounced emails
      - All contacted custom mosque domains
      - Dead mosque website domains (dropped at $0 so we never re-crawl or pay API credits)
      - DNS MX verification cache
    """

    def __init__(self, db_path: Path = SQLITE_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_initialized()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _ensure_initialized(self) -> None:
        key = str(self.db_path.resolve())
        if key in _DB_INITIALIZED_PATHS:
            return
        with _DB_INIT_LOCK:
            if key in _DB_INITIALIZED_PATHS:
                return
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
                    CREATE INDEX IF NOT EXISTS idx_seen_emails_domain ON seen_emails(domain);
                    CREATE INDEX IF NOT EXISTS idx_seen_emails_status ON seen_emails(status);

                    CREATE TABLE IF NOT EXISTS seen_domains (
                        domain TEXT PRIMARY KEY,
                        status TEXT,
                        live_http_code INTEGER DEFAULT 0,
                        mx_host TEXT DEFAULT '',
                        reason TEXT DEFAULT '',
                        updated_at TEXT
                    );

                    CREATE TABLE IF NOT EXISTS mx_cache (
                        domain TEXT PRIMARY KEY,
                        mx_ok INTEGER,
                        mx_host TEXT,
                        checked_at TEXT
                    );
                    """
                )
            self.sync_historical_records()
            _DB_INITIALIZED_PATHS.add(key)

    def sync_historical_records(self) -> None:
        """Backfills SQLite from JSON/CSV history & bounce tracker so zero past leads ever repeat."""
        now_iso = datetime.datetime.now().isoformat()
        data_dir = self.db_path.parent
        email_rows: Dict[str, Tuple[str, str, str, int]] = {}
        domain_rows: Set[str] = set()

        # 1. Agent 2 + Agent 1 sent history JSONs
        for h_name in ("email_sent_history_agent2.json", "email_sent_history.json"):
            hist_file = data_dir / h_name
            if hist_file.exists():
                try:
                    for h in json.loads(hist_file.read_text(encoding="utf-8")):
                        if h.get("status") == "sent" and h.get("to"):
                            em = h["to"].strip().lower()
                            ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
                            email_rows[em] = (ed, "", "sent", 0)
                            if ed and ed not in PUBLIC_FREEMAIL_DOMAINS:
                                domain_rows.add(ed)
                except Exception as e:
                    logger.debug(f"SQLite backfill {h_name} read warning: {e}")

        # 2. Agent 2 + Agent 1 tracking CSVs
        for c_name in ("ugc_tracking_sheet_agent2.csv", "ugc_tracking_sheet.csv"):
            csv_file = data_dir / c_name
            if csv_file.exists():
                try:
                    with open(csv_file, "r", encoding="utf-8") as f:
                        for row in csv.DictReader(f):
                            if row.get("Outreach Sent") == "Yes":
                                em = (row.get("Brand Email") or "").strip().lower()
                                dom = norm_domain(row.get("Website Domain") or "")
                                name = (row.get("Brand Name") or "").strip()
                                if em:
                                    ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
                                    email_rows[em] = (dom or ed, name, "sent", 0)
                                    if ed and ed not in PUBLIC_FREEMAIL_DOMAINS:
                                        domain_rows.add(ed)
                                if dom and dom not in PUBLIC_FREEMAIL_DOMAINS:
                                    domain_rows.add(dom)
                except Exception as e:
                    logger.debug(f"SQLite backfill {c_name} read warning: {e}")

        # 3. mishkah_followup_state.json (includes bounce flags!)
        crm_file = data_dir / "mishkah_followup_state.json"
        if crm_file.exists():
            try:
                recs = json.loads(crm_file.read_text(encoding="utf-8")).get("records", {})
                for em_raw, r in recs.items():
                    em = (em_raw or "").strip().lower()
                    if not em:
                        continue
                    dom = norm_domain(r.get("domain") or "")
                    ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
                    bounced = 1 if r.get("bounced") else 0
                    st_label = "bounced" if bounced else "sent"
                    email_rows[em] = (dom or ed, r.get("mosque_name", ""), st_label, bounced)
                    if dom and dom not in PUBLIC_FREEMAIL_DOMAINS:
                        domain_rows.add(dom)
                    if ed and ed not in PUBLIC_FREEMAIL_DOMAINS:
                        domain_rows.add(ed)
            except Exception as e:
                logger.debug(f"SQLite backfill CRM read warning: {e}")

        if not email_rows and not domain_rows:
            return

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO seen_emails (email, domain, mosque_name, source, status, bounced, first_seen_at, updated_at)
                VALUES (?, ?, ?, 'historical', ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    status = CASE WHEN excluded.bounced = 1 THEN 'bounced' ELSE 'sent' END,
                    bounced = MAX(seen_emails.bounced, excluded.bounced),
                    updated_at = excluded.updated_at
                """,
                [
                    (em, dom, name, st_lbl, b_flag, now_iso, now_iso)
                    for em, (dom, name, st_lbl, b_flag) in email_rows.items()
                ],
            )
            conn.executemany(
                """
                INSERT INTO seen_domains (domain, status, reason, updated_at)
                VALUES (?, 'contacted', 'historical_outreach', ?)
                ON CONFLICT(domain) DO UPDATE SET
                    status = 'contacted',
                    updated_at = excluded.updated_at
                """,
                [(d, now_iso) for d in domain_rows if d and d not in PUBLIC_FREEMAIL_DOMAINS],
            )

    def is_email_blocked_or_sent(self, email: str) -> bool:
        em = (email or "").strip().lower()
        if not em:
            return True
        canon = canonicalize_email(em)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status, bounced FROM seen_emails WHERE email = ? OR email = ?",
                (em, canon),
            ).fetchone()
            if not row:
                return False
            st, bounced = row
            return bool(bounced) or st in ("sent", "bounced", "invalid", "rejected")

    def is_domain_blocked_or_sent(self, domain: str) -> bool:
        d = norm_domain(domain)
        if not d or d in PUBLIC_FREEMAIL_DOMAINS:
            return False
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM seen_domains WHERE domain = ?",
                (d,),
            ).fetchone()
            if not row:
                return False
            return row[0] in ("contacted", "dead_website", "no_mx")

    def mark_dead_domain(self, domain: str, reason: str, http_code: int = 0) -> None:
        d = norm_domain(domain)
        if not d or d in PUBLIC_FREEMAIL_DOMAINS:
            return
        now_iso = datetime.datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO seen_domains (domain, status, live_http_code, reason, updated_at)
                VALUES (?, 'dead_website', ?, ?, ?)
                ON CONFLICT(domain) DO UPDATE SET
                    status = CASE WHEN seen_domains.status = 'contacted' THEN 'contacted' ELSE 'dead_website' END,
                    live_http_code = excluded.live_http_code,
                    reason = excluded.reason,
                    updated_at = excluded.updated_at
                """,
                (d, http_code, reason[:180], now_iso),
            )

    def record_verified_stage(
        self,
        email: str,
        domain: str,
        mosque_name: str,
        source: str,
        mx_host: str,
        live_site_verified: bool = True,
        api_status: str = "",
    ) -> None:
        em = (email or "").strip().lower()
        d = norm_domain(domain)
        now_iso = datetime.datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO seen_emails (email, domain, mosque_name, source, live_site_verified, mx_host, api_status, status, first_seen_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'staged', ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    domain = CASE WHEN excluded.domain != '' THEN excluded.domain ELSE seen_emails.domain END,
                    source = excluded.source,
                    live_site_verified = MAX(seen_emails.live_site_verified, excluded.live_site_verified),
                    mx_host = excluded.mx_host,
                    api_status = CASE WHEN excluded.api_status != '' THEN excluded.api_status ELSE seen_emails.api_status END,
                    updated_at = excluded.updated_at
                """,
                (em, d, mosque_name[:120], source, 1 if live_site_verified else 0, mx_host, api_status, now_iso, now_iso),
            )

    def record_sent(self, email: str, domain: str, mosque_name: str = "") -> None:
        em = (email or "").strip().lower()
        d = norm_domain(domain)
        ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
        now_iso = datetime.datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO seen_emails (email, domain, mosque_name, source, status, first_seen_at, updated_at)
                VALUES (?, ?, ?, 'live_dispatch', 'sent', ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    status = 'sent',
                    updated_at = excluded.updated_at
                """,
                (em, d or ed, mosque_name[:120], now_iso, now_iso),
            )
            for dom_item in (d, ed):
                if dom_item and dom_item not in PUBLIC_FREEMAIL_DOMAINS:
                    conn.execute(
                        """
                        INSERT INTO seen_domains (domain, status, reason, updated_at)
                        VALUES (?, 'contacted', 'sent_outreach', ?)
                        ON CONFLICT(domain) DO UPDATE SET
                            status = 'contacted',
                            updated_at = excluded.updated_at
                        """,
                        (dom_item, now_iso),
                    )

    def get_cached_mx(self, domain: str) -> Optional[Tuple[bool, str]]:
        d = norm_domain(domain)
        if not d:
            return None
        with _MX_CACHE_LOCK:
            if d in _MX_MEM_CACHE:
                return _MX_MEM_CACHE[d]
        with self._connect() as conn:
            row = conn.execute("SELECT mx_ok, mx_host FROM mx_cache WHERE domain = ?", (d,)).fetchone()
            if row is not None:
                res = (bool(row[0]), str(row[1]))
                with _MX_CACHE_LOCK:
                    _MX_MEM_CACHE[d] = res
                return res
        return None

    def set_cached_mx(self, domain: str, mx_ok: bool, mx_host: str) -> None:
        d = norm_domain(domain)
        if not d:
            return
        with _MX_CACHE_LOCK:
            _MX_MEM_CACHE[d] = (mx_ok, mx_host)
        now_iso = datetime.datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mx_cache (domain, mx_ok, mx_host, checked_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(domain) DO UPDATE SET
                    mx_ok = excluded.mx_ok,
                    mx_host = excluded.mx_host,
                    checked_at = excluded.checked_at
                """,
                (d, 1 if mx_ok else 0, mx_host[:180], now_iso),
            )


# =============================================================================
# FREE DNS / MX + MAIL-HOST A/AAAA VERIFICATION ($0 via dnspython)
# =============================================================================

def check_domain_live_mx(
    domain: str,
    store: Optional[LeadDedupeStore] = None,
    timeout: float = 3.5,
) -> Tuple[bool, str]:
    """
    Verifies via `dnspython` that:
      1. `domain` is not disposable and has live DNS MX records (sorted by lowest preference).
      2. Primary MX is NOT Null MX (`.`), `localhost`, or a domain-parking sinkhole.
      3. Primary MX hostname itself resolves in DNS (`A` or `AAAA`), catching dangling MX records at $0.
    """
    d = norm_domain(domain)
    if not d or "." not in d:
        return False, "Invalid domain"
    if d in DISPOSABLE_DOMAINS:
        return False, "Disposable domain"

    if store is not None:
        cached = store.get_cached_mx(d)
        if cached is not None:
            return cached

    resolver = dns.resolver.Resolver()
    resolver.timeout = timeout
    resolver.lifetime = timeout

    try:
        answers = resolver.resolve(d, "MX")
        mx_hosts = sorted(
            [(int(r.preference), str(r.exchange).strip().lower().rstrip(".")) for r in answers],
            key=lambda x: x[0],
        )
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers):
        res = (False, "No MX records (NXDOMAIN/NoAnswer)")
        if store is not None:
            store.set_cached_mx(d, *res)
        return res
    except dns.resolver.Timeout:
        return False, "DNS MX lookup timed out"
    except Exception as e:
        return False, f"DNS MX error: {e}"

    if not mx_hosts:
        res = (False, "Empty MX record set")
        if store is not None:
            store.set_cached_mx(d, *res)
        return res

    for _, mx_host in mx_hosts[:3]:
        if not mx_host or mx_host in (".", "localhost") or any(p in mx_host for p in PARKED_OR_BOGUS_MX_MARKERS):
            continue
        # Confirm the MX exchange host resolves to a real IPv4/IPv6 server
        host_resolves = False
        for rtype in ("A", "AAAA"):
            try:
                ip_ans = resolver.resolve(mx_host, rtype)
                if ip_ans and len(ip_ans) > 0:
                    host_resolves = True
                    break
            except Exception:
                continue
        if host_resolves:
            res = (True, mx_host)
            if store is not None:
                store.set_cached_mx(d, *res)
            return res

    res = (False, f"Null, parked, or unresolvable MX ({mx_hosts[0][1]})")
    if store is not None:
        store.set_cached_mx(d, *res)
    return res


# =============================================================================
# STEP 2: LIVE WEBSITE & /CONTACT PAGE SCRAPER ($0 via httpx + r.jina.ai)
# =============================================================================

def _httpx_fetch(url: str, timeout: float = 6.0) -> Tuple[int, str, str]:
    """
    Fetches `url` using `httpx` with redirect following and SSL fallback for .gov.my/.gov.mv.
    Returns (status_code, final_url, body_text).
    """
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    for verify_ssl in (True, False):
        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=timeout,
                verify=verify_ssl,
                headers=headers,
            ) as client:
                resp = client.get(url)
                ct = (resp.headers.get("content-type") or "").lower()
                if any(b in ct for b in ("application/pdf", "image/", "audio/", "video/", "application/zip")):
                    return resp.status_code, str(resp.url), ""
                return resp.status_code, str(resp.url), resp.text or ""
        except httpx.TransportError as e:
            if verify_ssl and ("SSL" in str(e) or "certificate" in str(e).lower()):
                continue
            return 0, url, ""
        except Exception:
            return 0, url, ""
    return 0, url, ""


_JINA_COOLDOWN_UNTIL = 0.0
_JINA_LOCK = threading.Lock()


def _jina_reader_fetch(target_url: str, timeout: float = 8.0) -> str:
    """
    $0 JS-rendered / SPA fallback via `https://r.jina.ai/<url>` using `httpx`.
    Includes an automatic 60s cooldown circuit-breaker if free-tier Jina returns HTTP 429.
    """
    global _JINA_COOLDOWN_UNTIL
    if not target_url or not target_url.startswith(("http://", "https://")):
        return ""
    now_ts = datetime.datetime.now().timestamp()
    if now_ts < _JINA_COOLDOWN_UNTIL:
        return ""
    jina_url = f"https://r.jina.ai/{target_url}"
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; MishkahPrefilter/1.0)",
        "Accept": "text/plain, text/markdown;q=0.9, */*;q=0.5",
        "X-Return-Format": "markdown",
    }
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
            resp = client.get(jina_url)
            if resp.status_code == 429:
                with _JINA_LOCK:
                    _JINA_COOLDOWN_UNTIL = datetime.datetime.now().timestamp() + 60.0
                return ""
            if resp.status_code == 200 and resp.text and len(resp.text) > 60:
                return resp.text[:40000]
    except Exception:
        pass
    return ""


def _is_parked_or_dead_html(html: str) -> bool:
    if not html or len(html.strip()) < 40:
        return True
    low = html[:25000].lower()
    return any(m in low for m in PARKED_HTML_MARKERS)


def _needs_jina_js_render(html: str) -> bool:
    """Detects JS-rendered / SPA / website-builder pages where emails only appear after JS execution."""
    if not html:
        return False
    low = html[:30000].lower()
    js_builder_markers = (
        "wixstatic.com", "wix.com", "squarespace.com", "static1.squarespace",
        "wsimg.com", "__next_data__", "_next/static", "id=\"root\"", "id=\"app\"",
        "id=\"__nuxt\"", "webflow.com", "sites.google.com", "elementor",
        "et-db", "cloudflare", "email-protection", "obfuscat", "antispambot",
    )
    if any(m in low for m in js_builder_markers):
        return True
    plain = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", html[:15000], flags=re.S | re.I)
    plain = re.sub(r"<[^>]+>", " ", plain)
    return len(plain.strip()) < 450 and "<script" in low


def _discover_live_contact_urls(home_html: str, final_home_url: str, expected_dom: str) -> List[str]:
    """Finds live `/contact`, `/kontakt`, `/impressum`, `/hubungi-kami`, `/about` links on the homepage."""
    primary: List[str] = []
    secondary: List[str] = []
    seen: Set[str] = {final_home_url.rstrip("/")}

    for href in re.findall(r'href=["\']([^"\'#]+)["\']', home_html, flags=re.I):
        h = href.strip()
        if not h or h.startswith(("mailto:", "tel:", "javascript:", "whatsapp:", "data:")):
            continue
        if any(h.lower().endswith(ext) for ext in (".jpg", ".png", ".pdf", ".css", ".js", ".svg", ".webp", ".zip")):
            continue
        full = urljoin(final_home_url, h)
        if not full.startswith(("http://", "https://")):
            continue
        f_dom = norm_domain(full)
        if expected_dom and f_dom != expected_dom and not f_dom.endswith("." + expected_dom):
            continue
        norm_u = full.rstrip("/")
        if norm_u in seen:
            continue
        low_path = urlparse(full).path.lower()
        if any(k in low_path for k in CONTACT_LINK_KEYWORDS_PRIMARY):
            seen.add(norm_u)
            primary.append(full)
        elif any(k in low_path for k in CONTACT_LINK_KEYWORDS_SECONDARY):
            seen.add(norm_u)
            secondary.append(full)

    ordered = primary + secondary
    if not ordered:
        parsed = urlparse(final_home_url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        for p in DEFAULT_CONTACT_PATHS:
            cand_u = f"{root}{p}"
            if cand_u.rstrip("/") not in seen:
                ordered.append(cand_u)
    return ordered[:3]


def scrape_live_mosque_contact_emails(
    website_url: str,
    use_jina_fallback: bool = True,
) -> Dict[str, Any]:
    """
    Fetches the mosque's actual current website & `/contact` page(s) via `httpx`
    (with `https://r.jina.ai/<url>` fallback when raw HTML is JS-rendered and yields 0 emails).

    Returns:
      {
        "live_site_ok": bool,
        "http_status": int,
        "final_url": str,
        "final_domain": str,
        "contact_emails": List[str],   # Ranked: /contact page emails FIRST, then homepage, then Jina render
        "email_sources": Dict[str, str],
        "page_snippet": str,
        "drop_reason": str,
      }
    """
    u = (website_url or "").strip()
    if not u:
        return {
            "live_site_ok": False,
            "http_status": 0,
            "final_url": "",
            "final_domain": "",
            "contact_emails": [],
            "email_sources": {},
            "page_snippet": "",
            "drop_reason": "No mosque website URL (directory-only lead dropped at $0)",
        }
    if not u.startswith(("http://", "https://")):
        u = "https://" + u

    status, final_url, home_html = _httpx_fetch(u, timeout=6.0)
    if (status == 0 or status >= 400) and u.startswith("https://"):
        # Retry http:// once for older mosque sites without SSL configured
        status, final_url, home_html = _httpx_fetch("http://" + u[8:], timeout=5.5)

    final_dom = norm_domain(final_url or u)
    if (
        status < 200
        or status >= 400
        or _is_parked_or_dead_html(home_html)
        or any(final_dom == p or final_dom.endswith("." + p) for p in PARKED_REDIRECT_DOMAINS)
    ):
        return {
            "live_site_ok": False,
            "http_status": status,
            "final_url": final_url,
            "final_domain": final_dom,
            "contact_emails": [],
            "email_sources": {},
            "page_snippet": "",
            "drop_reason": f"Dead or parked mosque website (HTTP {status})",
        }

    # Build clean page snippet
    snippet_clean = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", home_html[:16000], flags=re.S | re.I)
    snippet_clean = re.sub(r"<[^>]+>", " ", snippet_clean)
    snippet_clean = re.sub(r"\s+", " ", snippet_clean).strip()[:260]

    email_sources: Dict[str, str] = {}
    contact_page_emails: Set[str] = set()
    homepage_emails: Set[str] = extract_emails_from_content(home_html)

    # Always scrape live /contact page(s) so we get the up-to-date contact inbox published on /contact
    contact_urls = _discover_live_contact_urls(home_html, final_url, final_dom)
    checked_contact_urls: List[str] = []
    for c_url in contact_urls:
        c_status, _, c_html = _httpx_fetch(c_url, timeout=5.0)
        if 200 <= c_status < 400 and c_html and not _is_parked_or_dead_html(c_html):
            checked_contact_urls.append(c_url)
            extracted_c = extract_emails_from_content(c_html)
            for em in extracted_c:
                contact_page_emails.add(em)
                email_sources[em] = "live_contact_page"
            if any(em.endswith("@" + final_dom) for em in contact_page_emails):
                break

    for em in homepage_emails:
        if em not in email_sources:
            email_sources[em] = "live_homepage"

    # $0 Jina Reader fallback when live site is up (HTTP 200) and JS-rendered / SPA HTML yielded 0 valid emails
    valid_so_far = [
        em for em in (list(contact_page_emails) + list(homepage_emails))
        if validate_email_syntax_strict(em)[0]
    ]
    if not valid_so_far and use_jina_fallback and _needs_jina_js_render(home_html):
        jina_targets = (checked_contact_urls[:1] or []) + [final_url]
        for jt in jina_targets[:2]:
            md = _jina_reader_fetch(jt, timeout=7.5)
            if md:
                for em in extract_emails_from_content(md):
                    if em not in email_sources:
                        email_sources[em] = "live_jina_render"
                if email_sources:
                    break

    # Rank candidate emails:
    #   1. Published on live /contact page > live homepage > live Jina render
    #   2. Custom mosque domain match (email@<final_dom>) > other custom domain > public freemail published on live site
    #   3. Leadership/contact inbox (imam/secretary/admin/info/contact/salam) > generic
    def _rank_email(em: str) -> Tuple[int, int, int, str]:
        src = email_sources.get(em, "live_homepage")
        src_rank = 0 if src == "live_contact_page" else (1 if src == "live_homepage" else 2)
        ed = norm_domain(em.split("@", 1)[1]) if "@" in em else ""
        if final_dom and (ed == final_dom or ed.endswith("." + final_dom)):
            dom_rank = 0
        elif ed not in PUBLIC_FREEMAIL_DOMAINS:
            dom_rank = 1
        else:
            dom_rank = 2
        local = em.split("@", 1)[0]
        if any(local.startswith(p) for p in ("imam", "secretary", "secretariat", "vorstand", "admin", "office", "board", "committee", "trustees", "chairman", "president", "pro", "tourism")):
            role_rank = 0
        elif any(local.startswith(p) for p in ("info", "contact", "kontakt", "enquiries", "enquiry", "hello", "mosque", "masjid", "salam", "general", "mail")):
            role_rank = 1
        else:
            role_rank = 2
        return (src_rank, dom_rank, role_rank, em)

    valid_cleaned: Dict[str, str] = {}
    for raw_em, src in email_sources.items():
        ok, _, clean_em = validate_email_syntax_strict(raw_em)
        if ok:
            # Keep highest-priority source label if duplicate after cleaning
            if clean_em not in valid_cleaned or src == "live_contact_page":
                valid_cleaned[clean_em] = src

    ranked = sorted(valid_cleaned.keys(), key=_rank_email)
    return {
        "live_site_ok": True,
        "http_status": status,
        "final_url": final_url,
        "final_domain": final_dom,
        "contact_emails": ranked,
        "email_sources": valid_cleaned,
        "page_snippet": snippet_clean,
        "drop_reason": "" if ranked else "No email published on live website or /contact page",
    }


def run_zero_cost_prefilter(
    raw_website: str,
    directory_emails: Optional[List[str]] = None,
    mosque_name: str = "",
    store: Optional[LeadDedupeStore] = None,
    use_jina_fallback: bool = True,
    allow_same_domain_official_fallback: bool = True,
) -> Dict[str, Any]:
    """
    Executes the complete $0 Anti-Bounce Pre-Filter (Steps 1–3) for a mosque candidate:
      1. Resolves target website URL (deriving `https://<custom_domain>` when a directory row
         supplies a custom-domain email like `info@iccuk.org`, while dropping pure directory-only
         freemails with no mosque website at $0).
      2. Checks SQLite `seen_domains` so known dead websites & already-contacted mosque domains
         are skipped in 0ms.
      3. Scrapes live website & `/contact` page (`httpx` + `https://r.jina.ai/<url>` fallback).
         Any dead/parked mosque website is marked dead in SQLite and dropped at $0.
      4. Drops directory-only freemails; only accepts emails actively published on the live site
         (or, if `allow_same_domain_official_fallback=True` and the live site uses a contact form
         only, an official registry email whose domain matches the live HTTP-200 mosque domain).
      5. Runs strict syntax check + SQLite email/domain dedupe + `dnspython` live MX & A/AAAA check.
    """
    db = store or LeadDedupeStore()
    dir_ems = [e.strip().lower() for e in (directory_emails or []) if e and "@" in e]

    # Derive custom website URL if raw_website is empty but directory email uses a custom mosque domain
    target_web = (raw_website or "").strip()
    if not target_web:
        for de in dir_ems:
            ok_s, _, clean_de = validate_email_syntax_strict(de)
            if not ok_s:
                continue
            ed = norm_domain(clean_de.split("@", 1)[1])
            if ed and ed not in PUBLIC_FREEMAIL_DOMAINS:
                target_web = f"https://{ed}"
                break

    if not target_web:
        return {
            "passed": False,
            "reason": "Dropped directory-only freemail with no mosque website ($0 pre-filter)",
            "dead_domain": "",
        }

    initial_dom = norm_domain(target_web)
    if initial_dom and db.is_domain_blocked_or_sent(initial_dom):
        return {
            "passed": False,
            "reason": f"Domain {initial_dom} already contacted or marked dead in SQLite",
            "dead_domain": "",
        }

    scrape = scrape_live_mosque_contact_emails(target_web, use_jina_fallback=use_jina_fallback)
    final_dom = scrape["final_domain"] or initial_dom

    if not scrape["live_site_ok"]:
        if initial_dom:
            db.mark_dead_domain(initial_dom, scrape["drop_reason"], scrape["http_status"])
        if final_dom and final_dom != initial_dom:
            db.mark_dead_domain(final_dom, scrape["drop_reason"], scrape["http_status"])
        return {
            "passed": False,
            "reason": scrape["drop_reason"],
            "dead_domain": final_dom,
        }

    if final_dom and db.is_domain_blocked_or_sent(final_dom):
        return {
            "passed": False,
            "reason": f"Resolved domain {final_dom} already contacted or blocked in SQLite",
            "dead_domain": "",
        }

    candidate_pool: List[Tuple[str, str]] = [
        (em, scrape["email_sources"].get(em, "live_contact_page"))
        for em in scrape["contact_emails"]
    ]

    # ONLY if live website is HTTP-200 active (e.g. contact-form-only official mosque site) and
    # an official registry had an email on that EXACT live custom domain (NEVER freemail!), allow testing it.
    if not candidate_pool and allow_same_domain_official_fallback and final_dom and final_dom not in PUBLIC_FREEMAIL_DOMAINS:
        for de in dir_ems:
            ok_s, _, clean_de = validate_email_syntax_strict(de)
            if not ok_s:
                continue
            ed = norm_domain(clean_de.split("@", 1)[1])
            if ed == final_dom or ed.endswith("." + final_dom):
                candidate_pool.append((clean_de, "live_domain_verified_official"))

    if not candidate_pool:
        return {
            "passed": False,
            "reason": "No live published email found (directory-only freemails dropped at $0)",
            "dead_domain": final_dom,
        }

    for cand_em, em_source in candidate_pool:
        if db.is_email_blocked_or_sent(cand_em):
            continue
        em_dom = norm_domain(cand_em.split("@", 1)[1])
        if em_dom not in PUBLIC_FREEMAIL_DOMAINS and db.is_domain_blocked_or_sent(em_dom):
            continue

        mx_ok, mx_host = check_domain_live_mx(em_dom, store=db)
        if not mx_ok:
            continue

        eff_dom = final_dom if (final_dom and final_dom not in PUBLIC_FREEMAIL_DOMAINS) else (
            em_dom if em_dom not in PUBLIC_FREEMAIL_DOMAINS else ""
        )
        db.record_verified_stage(
            email=cand_em,
            domain=eff_dom,
            mosque_name=mosque_name,
            source=em_source,
            mx_host=mx_host,
            live_site_verified=True,
        )
        return {
            "passed": True,
            "email": cand_em,
            "email_source": em_source,
            "mx_server": f"Verified MX: {mx_host}",
            "mx_host": mx_host,
            "website_url": scrape["final_url"],
            "website_domain": eff_dom,
            "http_status": scrape["http_status"],
            "page_snippet": scrape["page_snippet"],
            "reason": "Passed $0 Live Website + SQLite Dedupe + dnspython MX Pre-Filter",
        }

    return {
        "passed": False,
        "reason": "All extracted emails failed SQLite dedupe or dnspython MX check",
        "dead_domain": "",
    }
