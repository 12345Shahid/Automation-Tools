import email
from email.header import decode_header
from email.message import Message
import imaplib
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SENDERS_FILE = DATA_DIR / "smtp_senders.json"


def decode_header_str(header_val: Optional[str]) -> str:
    """Decode RFC 2047 encoded email header to Unicode string."""
    if not header_val:
        return ""
    try:
        decoded_parts = decode_header(header_val)
        result = []
        for part, encoding in decoded_parts:
            if isinstance(part, bytes):
                encoding = encoding or "utf-8"
                try:
                    result.append(part.decode(encoding, errors="replace"))
                except Exception:
                    result.append(part.decode("utf-8", errors="replace"))
            else:
                result.append(str(part))
        return "".join(result)
    except Exception:
        return str(header_val)


def clean_html_to_text(html_content: str) -> str:
    """Basic HTML tag stripping and formatting for email bodies."""
    text = re.sub(r"<(script|style).*?</\1>", "", html_content, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join([line for line in lines if line])


class EmailReader:
    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        password: Optional[str] = None
    ):
        self.accounts = self._load_accounts()

        # If explicit credentials provided, override
        if user and password:
            self.accounts = [{
                "email": user,
                "password": password.replace(" ", ""),
                "imap_host": host or "imap.gmail.com",
                "imap_port": int(port or 993),
                "active": True
            }]

        default_acc = self.accounts[0] if self.accounts else {}
        self.host = host or default_acc.get("imap_host", os.getenv("IMAP_HOST", "imap.gmail.com"))
        self.port = int(port or default_acc.get("imap_port", os.getenv("IMAP_PORT", 993)))
        self.user = user or default_acc.get("email", os.getenv("SMTP_USER", ""))
        self.password = (password or default_acc.get("password", os.getenv("SMTP_PASSWORD", ""))).replace(" ", "")

    def _load_accounts(self) -> List[Dict[str, Any]]:
        """Load email accounts pool from smtp_senders.json, fallback to .env."""
        if SENDERS_FILE.exists():
            try:
                with open(SENDERS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list) and len(data) > 0:
                        accounts = []
                        for acc in data:
                            if acc.get("active", True):
                                accounts.append({
                                    "email": acc.get("email", ""),
                                    "password": acc.get("password", "").replace(" ", ""),
                                    "imap_host": acc.get("imap_host", "imap.gmail.com"),
                                    "imap_port": int(acc.get("imap_port", 993)),
                                    "name": acc.get("name", "Shahid Hasan"),
                                    "active": True
                                })
                        if accounts:
                            return accounts
            except Exception:
                pass

        env_user = os.getenv("SMTP_USER", "")
        env_pass = os.getenv("SMTP_PASSWORD", "").replace(" ", "")
        if env_user and env_pass:
            return [{
                "email": env_user,
                "password": env_pass,
                "imap_host": os.getenv("IMAP_HOST", "imap.gmail.com"),
                "imap_port": int(os.getenv("IMAP_PORT", 993)),
                "name": os.getenv("SENDER_NAME", "Shahid Hasan"),
                "active": True
            }]
        return []

    def _connect_account(self, account: Dict[str, Any]) -> imaplib.IMAP4_SSL:
        """Establish SSL connection and log in for a specific account."""
        email_addr = account.get("email", "")
        pwd = account.get("password", "")
        host = account.get("imap_host", "imap.gmail.com")
        port = int(account.get("imap_port", 993))

        if not email_addr or not pwd:
            raise ValueError(f"Credentials missing for account {email_addr}")

        mail = imaplib.IMAP4_SSL(host, port)
        mail.login(email_addr, pwd)
        return mail

    def _connect(self) -> imaplib.IMAP4_SSL:
        """Default connect using primary account."""
        if self.accounts:
            return self._connect_account(self.accounts[0])
        return self._connect_account({
            "email": self.user,
            "password": self.password,
            "imap_host": self.host,
            "imap_port": self.port
        })

    def _extract_body_and_snippet(self, msg: Message) -> tuple[str, str]:
        """Extract plain text body and a clean short snippet from an email message."""
        body_text = ""
        body_html = ""

        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                content_disposition = str(part.get("Content-Disposition", ""))

                if "attachment" in content_disposition:
                    continue

                try:
                    payload = part.get_payload(decode=True)
                    if not payload:
                        continue
                    charset = part.get_content_charset() or "utf-8"
                    decoded_text = payload.decode(charset, errors="replace")

                    if content_type == "text/plain":
                        body_text += decoded_text + "\n"
                    elif content_type == "text/html":
                        body_html += decoded_text + "\n"
                except Exception:
                    continue
        else:
            try:
                payload = msg.get_payload(decode=True)
                charset = msg.get_content_charset() or "utf-8"
                if payload:
                    body_text = payload.decode(charset, errors="replace")
            except Exception:
                body_text = str(msg.get_payload())

        final_text = body_text.strip() if body_text.strip() else clean_html_to_text(body_html)
        snippet = re.sub(r"\s+", " ", final_text).strip()[:180]
        if len(final_text) > 180:
            snippet += "..."

        return final_text, snippet

    def fetch_recent_emails(
        self,
        limit: int = 10,
        folder: str = "INBOX",
        account_email: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Fetch the most recent N emails.
        If account_email is specified, fetches from that account.
        Otherwise, aggregates recent emails across all active inboxes.
        """
        target_accounts = self.accounts
        if account_email:
            target_accounts = [a for a in self.accounts if a["email"].lower() == account_email.lower()]

        if not target_accounts:
            return []

        all_results = []
        per_account_limit = max(3, limit // max(1, len(target_accounts)) + 2) if len(target_accounts) > 1 else limit

        for acc in target_accounts:
            try:
                mail = self._connect_account(acc)
                try:
                    mail.select(folder, readonly=True)
                    status, data = mail.search(None, "ALL")
                    if status != "OK" or not data or not data[0]:
                        continue

                    mail_ids = data[0].split()
                    recent_ids = mail_ids[-per_account_limit:][::-1]

                    for m_id in recent_ids:
                        status, msg_data = mail.fetch(m_id, "(RFC822)")
                        if status != "OK" or not msg_data:
                            continue

                        for response_part in msg_data:
                            if isinstance(response_part, tuple):
                                raw_msg = email.message_from_bytes(response_part[1])
                                subject = decode_header_str(raw_msg.get("Subject", "(No Subject)"))
                                from_hdr = decode_header_str(raw_msg.get("From", ""))
                                to_hdr = decode_header_str(raw_msg.get("To", ""))
                                date_hdr = raw_msg.get("Date", "")
                                body, snippet = self._extract_body_and_snippet(raw_msg)

                                email_match = re.search(r"[\w\.-]+@[\w\.-]+", from_hdr)
                                sender_email = email_match.group(0) if email_match else from_hdr

                                all_results.append({
                                    "id": m_id.decode("utf-8") if isinstance(m_id, bytes) else str(m_id),
                                    "inbox": acc["email"],
                                    "subject": subject,
                                    "from": from_hdr,
                                    "from_email": sender_email,
                                    "to": to_hdr,
                                    "date": date_hdr,
                                    "snippet": snippet,
                                    "body": body[:2000]
                                })
                finally:
                    try:
                        mail.close()
                        mail.logout()
                    except Exception:
                        pass
            except Exception as e:
                print(f"[EmailReader] Error reading {acc['email']}: {e}")

        # Return up to limit
        return all_results[:limit]

    def search_emails(
        self,
        query: Optional[str] = None,
        from_address: Optional[str] = None,
        subject_keyword: Optional[str] = None,
        body_keyword: Optional[str] = None,
        limit: int = 10,
        account_email: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Search emails using IMAP search criteria across active inboxes.
        """
        target_accounts = self.accounts
        if account_email:
            target_accounts = [a for a in self.accounts if a["email"].lower() == account_email.lower()]

        if not target_accounts:
            return []

        all_matches = []
        for acc in target_accounts:
            try:
                mail = self._connect_account(acc)
                try:
                    mail.select("INBOX", readonly=True)

                    search_criteria = []
                    if from_address:
                        search_criteria.append(f'FROM "{from_address}"')
                    if subject_keyword:
                        search_criteria.append(f'SUBJECT "{subject_keyword}"')
                    if body_keyword:
                        search_criteria.append(f'BODY "{body_keyword}"')
                    if query and not (from_address or subject_keyword or body_keyword):
                        search_criteria.append(f'TEXT "{query}"')

                    imap_query = " ".join(search_criteria) if search_criteria else "ALL"

                    status, data = mail.search(None, imap_query)
                    if status != "OK" or not data or not data[0]:
                        status, data = mail.search(None, "ALL")
                        fallback_local = True
                    else:
                        fallback_local = False

                    if not data or not data[0]:
                        continue

                    mail_ids = data[0].split()
                    if fallback_local:
                        mail_ids = mail_ids[-30:]

                    target_ids = mail_ids[::-1]

                    for m_id in target_ids:
                        if len(all_matches) >= limit:
                            break

                        status, msg_data = mail.fetch(m_id, "(RFC822)")
                        if status != "OK" or not msg_data:
                            continue

                        for response_part in msg_data:
                            if isinstance(response_part, tuple):
                                raw_msg = email.message_from_bytes(response_part[1])
                                subject = decode_header_str(raw_msg.get("Subject", "(No Subject)"))
                                from_hdr = decode_header_str(raw_msg.get("From", ""))
                                to_hdr = decode_header_str(raw_msg.get("To", ""))
                                date_hdr = raw_msg.get("Date", "")
                                body, snippet = self._extract_body_and_snippet(raw_msg)

                                email_match = re.search(r"[\w\.-]+@[\w\.-]+", from_hdr)
                                sender_email = email_match.group(0) if email_match else from_hdr

                                q_lower = (query or "").lower()
                                from_lower = (from_address or "").lower()
                                subj_lower = (subject_keyword or "").lower()
                                body_lower = (body_keyword or "").lower()

                                matched = True
                                if from_lower and from_lower not in from_hdr.lower():
                                    matched = False
                                if subj_lower and subj_lower not in subject.lower():
                                    matched = False
                                if body_lower and body_lower not in body.lower():
                                    matched = False
                                if q_lower and fallback_local:
                                    if q_lower not in subject.lower() and q_lower not in body.lower() and q_lower not in from_hdr.lower():
                                        matched = False

                                if matched:
                                    all_matches.append({
                                        "id": m_id.decode("utf-8") if isinstance(m_id, bytes) else str(m_id),
                                        "inbox": acc["email"],
                                        "subject": subject,
                                        "from": from_hdr,
                                        "from_email": sender_email,
                                        "to": to_hdr,
                                        "date": date_hdr,
                                        "snippet": snippet,
                                        "body": body[:2000]
                                    })
                finally:
                    try:
                        mail.close()
                        mail.logout()
                    except Exception:
                        pass
            except Exception as e:
                print(f"[EmailReader] Search error for {acc['email']}: {e}")

        return all_matches[:limit]

    def summarize_emails(self, emails: List[Dict[str, Any]]) -> str:
        """Create a clean, human-readable summary of a list of emails."""
        if not emails:
            return "No emails found to summarize."

        summary_lines = [f"Found {len(emails)} email(s) across your inboxes:"]
        for i, em in enumerate(emails, 1):
            sender = em.get("from_email") or em.get("from")
            subject = em.get("subject", "(No Subject)")
            inbox = em.get("inbox", "")
            date = em.get("date", "").split(" +")[0].split(" -")[0]
            snippet = em.get("snippet", "").strip()

            summary_lines.append(f"\n{i}. **{subject}** (inbox: `{inbox}`)")
            summary_lines.append(f"   • **From:** {sender}")
            if date:
                summary_lines.append(f"   • **Date:** {date}")
            if snippet:
                summary_lines.append(f"   • **Summary:** {snippet}")

        return "\n".join(summary_lines)
