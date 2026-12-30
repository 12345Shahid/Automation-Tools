"""
Production-Grade Email Cleaner & Real-Time DNS MX Verification Engine
Ensures zero-bounce email campaigns by:
1. Stripping trailing scraped sentence fragments (.we, phone, or, punctuation).
2. Verifying live DNS MX mail server records before sending.
3. Filtering dead, malformed, or unreachable email addresses.
"""

import logging
import re
from typing import Optional, Tuple
import dns.resolver

logger = logging.getLogger("email_verifier")

COMMON_TLDS = [
    r"co\.uk", r"org\.uk", r"gov\.uk", r"ac\.uk", r"com\.au", r"org\.au",
    r"org\.nz", r"co\.nz", r"kiwi\.nz", r"org\.za", r"co\.za", r"gov\.sg", r"org\.sg",
    r"gov\.my", r"com\.my", r"com\.br", r"co\.jp", r"co\.in",
    r"com", r"org", r"net", r"store", r"shop", r"io", r"ca", r"au", r"nz", r"za", r"sg", r"my",
    r"de", r"fr", r"it", r"es", r"nl", r"be", r"se", r"no", r"at", r"ch", r"ie", r"eu",
    r"ai", r"co", r"online", r"beauty", r"me", r"uk", r"us", r"health", r"life", r"club"
]

DISPOSABLE_DOMAINS = {
    "mailinator.com", "tempmail.com", "10minutemail.com", "guerrillamail.com",
    "throwawaymail.com", "yopmail.com", "trashmail.com", "dominio.com", "example.com",
    "fakestore.com", "giftnote.com", "yourstore.com", "mystore.com", "test.com",
    "domain.com", "email.com", "shopify.com", "klaviyo.com", "squarespace.com",
    "wix.com", "wixpress.com", "sentry.io", "urlgeni.us", "hoyoverse.com",
    "levanta.io", "lvnta.com", "kueez.com"
}

PLACEHOLDER_EMAILS = {
    "your@email.com", "your-email@dominio.com", "test@test.com", "example@example.com",
    "info@example.com", "email@email.com", "user@domain.com", "admin@domain.com",
    "support@fakestore.com", "recipient@giftnote.com", "support@gmail.com",
    "info@gmail.com", "contact@gmail.com", "hello@gmail.com", "admin@gmail.com"
}

BLOCKED_PREFIXES = ("your@", "your-email@", "recipient@", "noreply@", "no-reply@", "donotreply@", "mailer-daemon@")


def clean_scraped_email(email_raw: str) -> str:
    """
    Cleans raw scraped email strings by removing trailing punctuation,
    spaces, and accidentally appended sentence words (e.g. '.com.we', '.comphone', '.comor').
    Protects multi-part TLDs like .co.uk and .org.uk from accidental truncation.
    """
    if not email_raw:
        return ""

    email = email_raw.strip().lower().rstrip(".,;:!?)'\"<>[]")
    # Strip JSON/HTML escaped bracket prefixes (e.g. u003ejohn@... -> john@...)
    email = re.sub(r"^(?:u003[ec]|x3[ec]|20)+", "", email)

    # If the email already cleanly ends with a recognized TLD, do not truncate
    for tld in COMMON_TLDS:
        if re.search(r"\." + tld + r"$", email):
            return email

    # Repair accidental sentence concatenations after common TLDs
    for tld in COMMON_TLDS:
        pattern = r"^(.*@[a-z0-9.-]+\." + tld + r")(?:[a-z]{2,8}|\.[a-z]{2,8})$"
        m = re.match(pattern, email)
        if m:
            email = m.group(1)
            break

    # Strip any remaining trailing dots or punctuation
    return email.rstrip(".,;:!?)'\"<>[]")


def check_mx_record(domain: str, timeout: float = 3.0) -> Tuple[bool, str]:
    """
    Performs a live DNS MX lookup to ensure the domain has active mail servers.
    Returns (True, primary_mx_host) if active, or (False, error_reason).
    """
    if not domain or "." not in domain:
        return False, "Invalid domain format"

    clean_dom = domain.strip().lower().rstrip(".")
    if clean_dom in DISPOSABLE_DOMAINS:
        return False, "Disposable email domain rejected"

    resolver = dns.resolver.Resolver()
    resolver.timeout = timeout
    resolver.lifetime = timeout

    try:
        answers = resolver.resolve(clean_dom, "MX")
        mx_hosts = sorted(
            [(int(r.preference), str(r.exchange).strip().lower().rstrip(".")) for r in answers],
            key=lambda x: x[0],
        )
        for _, mx_host in mx_hosts[:3]:
            if not mx_host or mx_host in (".", "localhost") or any(
                p in mx_host for p in ("sedoparking", "parkingcrew", "bodis.com", "above.com", "rookdns", "parklogic", "0.0.0.0", "127.0.0.1")
            ):
                continue
            for rtype in ("A", "AAAA"):
                try:
                    ip_ans = resolver.resolve(mx_host, rtype)
                    if ip_ans and len(ip_ans) > 0:
                        return True, mx_host
                except Exception:
                    continue
        return False, "Null, parked, or unresolvable MX record"
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers):
        return False, "No MX records found (domain cannot receive email)"
    except dns.resolver.Timeout:
        return False, "DNS MX lookup timed out"
    except Exception as e:
        return False, f"DNS error: {str(e)}"

    return False, "No reachable mail server"


def verify_email(raw_email: str) -> Tuple[bool, str, str]:
    """
    Complete end-to-end email verification gate:
    1. Syntax & accidental scraping word cleanup.
    2. Format validation.
    3. Live DNS MX verification.

    Returns:
        (is_valid: bool, status_reason: str, cleaned_email: str)
    """
    if not raw_email or "@" not in raw_email:
        return False, "Empty or missing '@'", raw_email or ""

    cleaned = clean_scraped_email(raw_email)

    if cleaned in PLACEHOLDER_EMAILS or any(cleaned.startswith(p) for p in BLOCKED_PREFIXES):
        return False, "Placeholder or non-reply email rejected", cleaned

    # Basic regex validation
    if not re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", cleaned):
        return False, f"Malformed email syntax: {cleaned}", cleaned

    domain = cleaned.split("@")[-1]
    has_mx, mx_info = check_mx_record(domain)

    if not has_mx:
        return False, f"Failed MX Check: {mx_info}", cleaned

    return True, f"Verified MX: {mx_info}", cleaned


if __name__ == "__main__":
    test_list = [
        "support@tkhotpick.com.we",
        "info@elitebeautysociety.comor",
        "support@effortlessswimming.comphone",
        "customercare@111skin.com",
        "dr@twr.adrval.online",
        "fake@nonexistent1230491823.net"
    ]
    for em in test_list:
        valid, reason, clean = verify_email(em)
        status = "✅ PASS" if valid else "❌ FAIL"
        print(f"{status} | Original: {em} ➡️ Clean: {clean} | {reason}")
