"""
Safe Atomic Local Lead Store (src/lead_store.py)
Persists harvested Google Maps + website-enriched leads, WhatsApp verification results,
and outreach statuses safely into a deduplicated local CSV file using atomic writes.
"""

import csv
import hashlib
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_MASTER_CSV = DATA_DIR / "master_leads.csv"

MASTER_CSV_COLUMNS: List[str] = [
    "lead_id",
    "harvested_at",
    "preset",
    "campaign_segment",
    "industry",
    "location",
    "country",
    "company_name",
    "raw_title",
    "category",
    "rating",
    "review_count",
    "address",
    "website",
    "maps_phone",
    "website_whatsapp_phone",
    "candidate_phones",
    "phone_type",
    "email",
    "instagram_url",
    "facebook_url",
    "linkedin_url",
    "has_whatsapp_widget",
    "has_booking_widget",
    "has_live_chat",
    "site_headline",
    "pitch_angle",
    "whatsapp_status",
    "whatsapp_verified_phone",
    "whatsapp_checked_at",
    "outreach_status",
    "outreach_message",
    "outreach_sent_at",
    "reply_status",
    "preferred_time",
    "meeting_platform",
    "online_audit_summary",
    "place_cid",
    "notes",
]


def _digits_only(phone: str) -> str:
    return re.sub(r"\D", "", str(phone or ""))


def _normalize_domain(url: str) -> str:
    if not url:
        return ""
    raw = str(url).strip()
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urlparse(raw).netloc or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""


def _normalize_company_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name or "").lower())


def make_lead_id(
    company_name: str,
    primary_phone: str = "",
    place_cid: str = "",
    website: str = "",
) -> str:
    """Generates a deterministic short ID for a business lead."""
    seed = (
        str(place_cid or "").strip()
        or _digits_only(primary_phone)
        or f"{_normalize_company_key(company_name)}|{_normalize_domain(website)}"
    )
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]


class LocalLeadStore:
    """
    Deduplicated, atomic-write local CSV database for harvested leads,
    WhatsApp number verification, and outreach tracking.
    """

    def __init__(self, csv_path: Optional[Path] = None):
        self.csv_path = Path(csv_path) if csv_path else DEFAULT_MASTER_CSV
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self.leads: List[Dict[str, str]] = []
        self._load()

    def _load(self):
        self.leads = []
        if not self.csv_path.exists():
            return
        with open(self.csv_path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                clean_row = {col: str(row.get(col, "") or "") for col in MASTER_CSV_COLUMNS}
                if not clean_row["lead_id"]:
                    clean_row["lead_id"] = make_lead_id(
                        clean_row["company_name"],
                        clean_row["whatsapp_verified_phone"] or clean_row["maps_phone"],
                        clean_row["place_cid"],
                        clean_row["website"],
                    )
                self.leads.append(clean_row)

    def save(self):
        """Atomically writes the entire lead table to CSV via tmp + os.replace."""
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.csv_path.with_suffix(self.csv_path.suffix + ".tmp")
        with open(tmp_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=MASTER_CSV_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            for row in self.leads:
                writer.writerow({col: str(row.get(col, "") or "") for col in MASTER_CSV_COLUMNS})
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.csv_path)

    def _collect_row_phones(self, row: Dict[str, Any]) -> List[str]:
        phones = []
        for field in ("whatsapp_verified_phone", "website_whatsapp_phone", "maps_phone"):
            d = _digits_only(row.get(field, ""))
            if len(d) >= 7:
                phones.append(d)
        for p in str(row.get("candidate_phones", "") or "").split("|"):
            d = _digits_only(p)
            if len(d) >= 7:
                phones.append(d)
        return phones

    def find_existing_index(self, candidate: Dict[str, Any]) -> Optional[int]:
        """Finds an existing lead by CID, any overlapping phone number, or company+domain."""
        cand_cid = str(candidate.get("place_cid", "") or "").strip()
        cand_phones = set(self._collect_row_phones(candidate))
        cand_domain = _normalize_domain(candidate.get("website", ""))
        cand_comp = _normalize_company_key(candidate.get("company_name", "") or candidate.get("raw_title", ""))

        for idx, row in enumerate(self.leads):
            if cand_cid and row.get("place_cid") and row["place_cid"] == cand_cid:
                return idx
            row_phones = set(self._collect_row_phones(row))
            if cand_phones and row_phones and (cand_phones & row_phones):
                return idx
            row_domain = _normalize_domain(row.get("website", ""))
            row_comp = _normalize_company_key(row.get("company_name", "") or row.get("raw_title", ""))
            if cand_domain and row_domain and cand_domain == row_domain and cand_comp and cand_comp == row_comp:
                return idx
        return None

    def upsert_leads(self, new_leads: List[Dict[str, Any]]) -> Tuple[int, int]:
        """
        Adds new unique leads or fills missing enrichment fields on existing leads.
        Returns (added_count, updated_count).
        """
        added = 0
        updated = 0
        now_iso = datetime.now().isoformat(timespec="seconds")

        for item in new_leads:
            idx = self.find_existing_index(item)
            if idx is None:
                row = {col: "" for col in MASTER_CSV_COLUMNS}
                for col in MASTER_CSV_COLUMNS:
                    if col in item and item[col] is not None:
                        row[col] = str(item[col])
                if not row["harvested_at"]:
                    row["harvested_at"] = now_iso
                if not row["whatsapp_status"]:
                    row["whatsapp_status"] = "pending"
                if not row["outreach_status"]:
                    row["outreach_status"] = "pending"
                if not row["lead_id"]:
                    row["lead_id"] = make_lead_id(
                        row["company_name"] or row["raw_title"],
                        row["website_whatsapp_phone"] or row["maps_phone"],
                        row["place_cid"],
                        row["website"],
                    )
                self.leads.append(row)
                added += 1
            else:
                existing = self.leads[idx]
                changed = False
                # Only fill blank enrichment fields; never clobber verification/outreach progress
                preserve_fields = {
                    "lead_id",
                    "harvested_at",
                    "whatsapp_status",
                    "whatsapp_verified_phone",
                    "whatsapp_checked_at",
                    "outreach_status",
                    "outreach_message",
                    "outreach_sent_at",
                    "reply_status",
                }
                for col in MASTER_CSV_COLUMNS:
                    if col in preserve_fields:
                        continue
                    new_val = str(item.get(col, "") or "").strip()
                    if new_val and not existing.get(col, "").strip():
                        existing[col] = new_val
                        changed = True
                if changed:
                    updated += 1

        if added > 0 or updated > 0 or not self.csv_path.exists():
            self.save()
        return added, updated

    def find_by_phone(self, phone: str) -> Optional[Dict[str, str]]:
        """Finds a stored lead matching any phone column (verified, website WA, maps, or candidates)."""
        target = _digits_only(phone)
        if len(target) < 7:
            return None
        for row in self.leads:
            row_phones = self._collect_row_phones(row)
            if target in row_phones or any(p.endswith(target[-9:]) or target.endswith(p[-9:]) for p in row_phones if len(p) >= 9 and len(target) >= 9):
                return row
        return None

    def update_lead(self, lead_id: str, updates: Dict[str, Any], persist: bool = True) -> bool:
        """Updates fields for a lead by lead_id and optionally saves atomically."""
        for row in self.leads:
            if row.get("lead_id") == lead_id:
                for k, v in updates.items():
                    if k in MASTER_CSV_COLUMNS and v is not None:
                        row[k] = str(v)
                if persist:
                    self.save()
                return True
        return False

    def get_candidate_phones(self, lead: Dict[str, str]) -> List[str]:
        """Returns ordered unique candidate E.164 phone numbers for verification."""
        ordered: List[str] = []
        seen_digits = set()

        def _add(raw: str):
            val = str(raw or "").strip()
            d = _digits_only(val)
            if len(d) >= 7 and d not in seen_digits:
                seen_digits.add(d)
                ordered.append(val if val.startswith("+") else f"+{d}")

        _add(lead.get("whatsapp_verified_phone", ""))
        _add(lead.get("website_whatsapp_phone", ""))
        for part in str(lead.get("candidate_phones", "") or "").split("|"):
            _add(part)
        _add(lead.get("maps_phone", ""))
        return ordered

    def get_leads_pending_verification(
        self,
        preset: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, str]]:
        out = []
        for row in self.leads:
            if preset and row.get("preset") != preset:
                continue
            if row.get("whatsapp_status", "pending") in ("", "pending", "error"):
                if self.get_candidate_phones(row):
                    out.append(row)
        return out[:limit] if limit else out

    def get_leads_ready_for_outreach(
        self,
        preset: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, str]]:
        out = []
        for row in self.leads:
            if preset and row.get("preset") != preset:
                continue
            if row.get("whatsapp_status") == "verified" and row.get("outreach_status", "pending") in ("", "pending"):
                if row.get("whatsapp_verified_phone"):
                    out.append(row)
        return out[:limit] if limit else out

    def stats(self, preset: Optional[str] = None) -> Dict[str, int]:
        rows = [r for r in self.leads if not preset or r.get("preset") == preset]
        return {
            "total": len(rows),
            "segment_no_website": sum(1 for r in rows if r.get("campaign_segment") == "no_website"),
            "segment_has_website": sum(1 for r in rows if r.get("campaign_segment") == "has_website"),
            "wa_verified": sum(1 for r in rows if r.get("whatsapp_status") == "verified"),
            "wa_not_found": sum(1 for r in rows if r.get("whatsapp_status") == "not_on_whatsapp"),
            "wa_pending": sum(1 for r in rows if r.get("whatsapp_status", "pending") in ("", "pending")),
            "outreach_sent": sum(1 for r in rows if r.get("outreach_status") == "sent"),
            "outreach_pending": sum(
                1 for r in rows
                if r.get("whatsapp_status") == "verified" and r.get("outreach_status", "pending") in ("", "pending")
            ),
            "with_email": sum(1 for r in rows if r.get("email", "").strip()),
            "with_site_wa": sum(1 for r in rows if r.get("website_whatsapp_phone", "").strip()),
        }
