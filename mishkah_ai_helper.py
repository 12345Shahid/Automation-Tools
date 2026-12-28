#!/usr/bin/env python3
"""
Mishkah AI — Selective Gemini AI Helper with Zero-Downtime Deterministic Fallback.

Design Principle:
  - Use Gemini AI ONLY where it provides real, measurable value:
      1. Batched Lead Qualification & Tourist-Traffic Scoring (1 call per ~12 leads)
         to reject non-mosque noise (travel blogs, hotels, directories, placeholders)
         and rank high-tourist Malaysia, Thailand, and Maldives mosques first.
      2. Obfuscated Email Extraction ONLY when regex + [dot]/[@] decoding finds 0 emails
         on a confirmed mosque website.
      3. Selective Tourist-Focused Pitch Personalization ONLY for high-tourist priority
         mosques (tourist_score >= 7) in Malaysia, Thailand, and Maldives.
  - Bulletproof Fallback / Circuit Breaker:
      * If GEMINI_API_KEY is missing, rate-limited (429), exhausted, or unreachable,
        the circuit breaker trips immediately and every helper returns its deterministic
        rule-based / multi-variant template fallback in 0ms.
      * The email harvester and scheduler NEVER stall or stop when AI runs out.
"""

import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv

from mishkah_templates import build_localized_pitch

load_dotenv()
logger = logging.getLogger("mishkah_ai_helper")

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-flash-lite-latest",
]

# Priority tourist hubs across Malaysia, Thailand, and Maldives (used for deterministic fallback scoring too)
TOURIST_HUB_SCORES: Dict[str, Tuple[int, str]] = {
    # Malaysia
    "kuala lumpur": (10, "Kuala Lumpur's heavy year-round flow of international Muslim tourists, business travellers, and expats"),
    "putrajaya": (10, "Putrajaya's iconic waterfront mosques visited daily by international Muslim tour groups and visitors"),
    "penang": (9, "Penang's UNESCO heritage and coastal tourism drawing thousands of international Muslim visitors"),
    "george town": (9, "George Town's UNESCO heritage district welcoming international Muslim travellers from across Asia and Europe"),
    "langkawi": (10, "Langkawi's international island tourism welcoming Muslim travellers from the Middle East, Europe, and Asia"),
    "melaka": (9, "Melaka's historic heritage and waterfront tourism visited daily by international Muslim travellers"),
    "malacca": (9, "Melaka's historic heritage and waterfront tourism visited daily by international Muslim travellers"),
    "kota kinabalu": (9, "Kota Kinabalu's booming Sabah tourism welcoming international Muslim visitors and tour groups"),
    "kuching": (8, "Kuching's waterfront and cultural tourism drawing international Muslim travellers to Sarawak"),
    "johor bahru": (8, "Johor Bahru's bustling cross-border visitor and tourist corridor near Singapore"),
    "shah alam": (8, "Shah Alam's iconic state mosque landmarks visited by international tourists and families"),
    "kuala terengganu": (8, "Kuala Terengganu's island gateway and Crystal Mosque tourism attracting visitors worldwide"),
    "ipoh": (7, "Ipoh's growing heritage and culinary tourism welcoming regional and international visitors"),
    "cameron highlands": (8, "Cameron Highlands' highland resort tourism drawing international Muslim families year-round"),
    "genting": (8, "Genting Highlands' high-volume international tourist traffic"),
    "port dickson": (7, "Port Dickson's popular beach resort tourism"),
    "cyberjaya": (8, "Cyberjaya's highly international tech, university, and expat community"),
    "petaling jaya": (7, "Petaling Jaya's diverse expat, university, and traveller community in Greater KL"),
    "subang jaya": (7, "Subang Jaya's international student and traveller hub near Subang Airport"),
    "sepang": (8, "Sepang's KLIA international airport gateway serving global Muslim travellers"),
    "kota bharu": (7, "Kota Bharu's cultural tourism and Perhentian Islands gateway"),
    # Thailand
    "bangkok": (10, "Bangkok's millions of international Muslim tourists, medical travellers, and business visitors"),
    "phuket": (10, "Phuket's world-famous island tourism drawing huge numbers of Muslim travellers from the Gulf, Malaysia, Indonesia, and Europe"),
    "patong": (10, "Patong Beach's massive year-round international Muslim tourist community"),
    "krabi": (10, "Krabi and Ao Nang's booming Muslim-friendly beach tourism welcoming international visitors daily"),
    "ao nang": (10, "Ao Nang's bustling Muslim tourist hub in Krabi"),
    "chiang mai": (9, "Chiang Mai's renowned cultural and halal tourism attracting Muslim visitors from around the world"),
    "pattaya": (9, "Pattaya's heavy international tourism including Middle Eastern, Malaysian, and South Asian Muslim travellers"),
    "koh samui": (9, "Koh Samui's international resort tourism hosting Muslim travellers from across the globe"),
    "surat thani": (8, "Surat Thani's gateway to Koh Samui and Koh Phangan hosting international Muslim travellers"),
    "hat yai": (9, "Hat Yai's busy southern tourism hub welcoming thousands of Malaysian, Singaporean, and international visitors"),
    "songkhla": (8, "Songkhla and Hat Yai's high-volume cross-border Muslim tourism"),
    "phang nga": (9, "Phang Nga and Khao Lak's coastal tourism welcoming international Muslim guests"),
    "hua hin": (8, "Hua Hin's coastal resort tourism welcoming international Muslim families"),
    "prachuap khiri khan": (8, "Prachuap Khiri Khan and Hua Hin's coastal tourism welcoming international Muslim visitors"),
    "satun": (8, "Satun and Koh Lipe's popular island tourism welcoming Malaysian and international Muslim visitors"),
    "chiang rai": (8, "Chiang Rai's northern cultural tourism attracting international visitors"),
    "ayutthaya": (8, "Ayutthaya's UNESCO heritage tourism visited by international travellers from Bangkok"),
    "trang": (7, "Trang's Andaman coast and island tourism"),
    "rayong": (7, "Rayong and Koh Samet's coastal tourism"),
    "phetchaburi": (7, "Phetchaburi and Cha-Am's coastal resort tourism"),
    # Maldives
    "male": (10, "Malé's role as the Maldives' international capital gateway welcoming Muslim tourists from around the world"),
    "malé": (10, "Malé's role as the Maldives' international capital gateway welcoming Muslim tourists from around the world"),
    "hulhumale": (10, "Hulhumalé's beachfront hotels and international airport gateway hosting Muslim tourists every Friday"),
    "hulhumalé": (10, "Hulhumalé's beachfront hotels and international airport gateway hosting Muslim tourists every Friday"),
    "maafushi": (10, "Maafushi's status as the Maldives' #1 local tourist island welcoming international Muslim guests year-round"),
    "dhigurah": (9, "Dhigurah's popular island guesthouses and international tourist visitors"),
    "ukulhas": (9, "Ukulhas's eco-tourism guesthouses welcoming international Muslim travellers"),
    "thulusdhoo": (9, "Thulusdhoo's vibrant island tourism welcoming international guests every week"),
    "rasdhoo": (9, "Rasdhoo's diving and guesthouse tourism drawing international visitors"),
    "gulhi": (8, "Gulhi's popular Kaafu Atoll tourist island welcoming international guests"),
    "dhangethi": (8, "Dhangethi's South Ari Atoll island tourism"),
    "addu city": (8, "Addu City's southern international airport and heritage tourism in the Maldives"),
    "fuvahmulah": (9, "Fuvahmulah's renowned diving and eco-tourism welcoming international visitors"),
    "kulhudhuffushi": (8, "Kulhudhuffushi's northern regional hub and growing visitor traffic"),
    "huraa": (8, "Huraa's North Malé Atoll tourist island near international resorts"),
    "eydhafushi": (8, "Eydhafushi's Baa Atoll UNESCO Biosphere Reserve tourist hub"),
    "maamigili": (8, "Maamigili's South Ari Atoll airport gateway for international tourists"),
    "naifaru": (7, "Naifaru's Lhaviyani Atoll island community and visiting travellers"),
    "fonadhoo": (7, "Laamu Atoll's Fonadhoo island community and resort gateway"),
}

ICONIC_TOURIST_MOSQUE_KEYWORDS = (
    "negara", "putra", "wilayah", "tuanku mizan", "kapitan keling", "selat melaka",
    "bandaraya", "kristal", "crystal", "zahir", "al-bukhary", "albukhary", "jamek",
    "sultan salahuddin", "ubudiah", "al-hana", "al-azim", "asy-syakirin", "klcc",
    "india", "terapung", "floating", "tanjung bungah", "batu ferringhi",
    "bangkok", "tonson", "haroon", "darul aman", "phuket", "patong", "ao nang",
    "krabi", "chiang mai", "ban haw", "pattaya", "samui", "hat yai", "central mosque",
    "islamic centre", "islamic center", "grand friday", "hukuru", "king salman",
    "maafushi", "hulhumale", "dhigurah", "ukulhas", "fuvahmulah", "addu",
    "islamic committee", "majlis agama", "city council", "island council",
)

BAD_NON_MOSQUE_HINTS = (
    "forevervacation", "holidaygogogo", "holidify", "timeout.com", "onpenang",
    "visitselangor", "persee.fr", "goldenpages", "phuket.net", "ffthai.com",
    "lexissuites", "halal-navi", "infaqpay", "masjidpro", "jejakmasjid",
    "needhelp@company.com", "kingsman@evil.com", "test@theearth.com",
    "tripadvisor", "agoda", "booking.com", "klook", "viator", "getyourguide",
    "airbnb", "expedia", "hotels.com", "lonelyplanet", "travel", "hotel",
    "resort", "tour operator", "blog", "magazine", "news",
)

# Runtime circuit breaker state (per-process)
_AI_STATE: Dict[str, Any] = {
    "disabled_until": 0.0,
    "consecutive_failures": 0,
    "calls_made": 0,
    "max_calls_per_run": int(os.getenv("MISHKAH_AI_MAX_CALLS_PER_RUN", "60")),
    "last_call_ts": 0.0,
    "last_error": "",
}


def reset_ai_run_budget(max_calls: Optional[int] = None) -> None:
    """Resets per-run call counter at the start of a fresh harvest cycle (preserves active cooldown if quota was just exhausted)."""
    _AI_STATE["calls_made"] = 0
    if max_calls is not None:
        _AI_STATE["max_calls_per_run"] = max_calls


def get_ai_status() -> Dict[str, Any]:
    """Returns diagnostic status of Gemini AI & circuit breaker."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    now = time.time()
    cooldown_rem = max(0, int(_AI_STATE["disabled_until"] - now))
    return {
        "gemini_configured": bool(key),
        "active": bool(key) and cooldown_rem == 0 and _AI_STATE["calls_made"] < _AI_STATE["max_calls_per_run"],
        "calls_made_this_run": _AI_STATE["calls_made"],
        "max_calls_per_run": _AI_STATE["max_calls_per_run"],
        "cooldown_remaining_sec": cooldown_rem,
        "last_error": _AI_STATE["last_error"],
    }


def _is_ai_available() -> bool:
    if os.getenv("MISHKAH_DISABLE_AI", "").strip().lower() in ("1", "true", "yes"):
        return False
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return False
    now = time.time()
    if now < _AI_STATE["disabled_until"]:
        return False
    if _AI_STATE["calls_made"] >= _AI_STATE["max_calls_per_run"]:
        return False
    return True


def _trip_circuit(reason: str, cooldown_seconds: int = 1800) -> None:
    _AI_STATE["disabled_until"] = time.time() + cooldown_seconds
    _AI_STATE["last_error"] = reason
    logger.warning(f"⚡ [Gemini Circuit-Breaker] {reason}. Switching cleanly to deterministic fallback for {cooldown_seconds // 60}m.")


def _call_gemini_json(
    prompt: str,
    system_prompt: Optional[str] = None,
    temperature: float = 0.25,
    max_tokens: int = 1600,
    timeout: int = 20,
) -> Optional[Dict[str, Any]]:
    """
    Calls Google Gemini API with automatic model failover and instant circuit-breaker fallback.
    NEVER raises; returns None on any error/exhaustion so callers immediately use deterministic fallback.
    """
    if not _is_ai_available():
        return None

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    preferred = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    models = [preferred] + [m for m in DEFAULT_MODEL_CHAIN if m != preferred]

    # Gentle spacing to stay well within free-tier RPM
    elapsed = time.time() - _AI_STATE["last_call_ts"]
    if elapsed < 1.0:
        time.sleep(1.0 - elapsed)

    _AI_STATE["calls_made"] += 1
    _AI_STATE["last_call_ts"] = time.time()

    all_429 = True
    last_err = ""

    for model_name in models:
        url = f"{GEMINI_BASE_URL}/models/{model_name}:generateContent?key={api_key}"
        payload: Dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
                "responseMimeType": "application/json",
            },
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            if resp.status_code == 200:
                data = resp.json()
                cands = data.get("candidates") or []
                if cands:
                    parts = (cands[0].get("content") or {}).get("parts") or []
                    raw_text = "".join(p.get("text", "") for p in parts).strip()
                    if raw_text:
                        cleaned = re.sub(r"^```(?:json)?\s*", "", raw_text, flags=re.I)
                        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
                        try:
                            parsed = json.loads(cleaned)
                            _AI_STATE["consecutive_failures"] = 0
                            return parsed
                        except Exception:
                            m = re.search(r"\{.*\}", cleaned, re.DOTALL)
                            if m:
                                try:
                                    parsed = json.loads(m.group(0))
                                    _AI_STATE["consecutive_failures"] = 0
                                    return parsed
                                except Exception:
                                    pass
                all_429 = False
                last_err = f"{model_name}: unparseable JSON"
            elif resp.status_code == 429:
                last_err = f"{model_name}: HTTP 429 quota/rate limit"
                continue
            elif resp.status_code in (401, 403):
                _trip_circuit(f"Gemini auth/billing error HTTP {resp.status_code}", cooldown_seconds=3600)
                return None
            elif resp.status_code == 404:
                all_429 = False
                last_err = f"{model_name}: HTTP 404 model unavailable"
                continue
            else:
                all_429 = False
                last_err = f"{model_name}: HTTP {resp.status_code}"
        except Exception as e:
            all_429 = False
            last_err = f"{model_name}: {type(e).__name__}"
            continue

    _AI_STATE["consecutive_failures"] += 1
    _AI_STATE["last_error"] = last_err
    if all_429:
        _trip_circuit(f"Gemini quota exhausted across fallback models ({last_err})", cooldown_seconds=1800)
    elif _AI_STATE["consecutive_failures"] >= 3:
        _trip_circuit(f"3 consecutive Gemini errors ({last_err})", cooldown_seconds=900)
    return None


def deterministic_tourist_assessment(cand: Dict[str, Any]) -> Dict[str, Any]:
    """
    100% deterministic, zero-LLM fallback verifier & tourist scorer.
    Always produces clean, safe results if Gemini is exhausted or unavailable.
    """
    name = (cand.get("brand_name") or "").strip()
    city = (cand.get("city") or "").strip()
    country = (cand.get("country") or "").strip()
    dom = (cand.get("website_domain") or "").strip().lower()
    em = (cand.get("best_contact_email") or "").strip().lower()
    snippet = (cand.get("page_snippet") or "").strip().lower()

    blob = f"{name} {dom} {em} {snippet[:300]}".lower()
    for bad in BAD_NON_MOSQUE_HINTS:
        if bad in blob:
            return {
                "is_valid_mosque": False,
                "tourist_score": 0,
                "tourist_hook": "",
                "entity_type": cand.get("entity_type") or "mosque",
                "ai_used": False,
                "reason": f"Blocked non-mosque/junk marker: {bad}",
            }

    score = 5
    hook = ""
    c_low = city.lower()
    co_low = country.lower()

    # Check exact city hub match
    for hub, (h_score, h_desc) in TOURIST_HUB_SCORES.items():
        if hub in c_low or hub in name.lower():
            score = max(score, h_score)
            hook = h_desc
            break

    # Boost iconic tourist mosques / councils in Malaysia, Thailand, Maldives
    if any(k in name.lower() for k in ICONIC_TOURIST_MOSQUE_KEYWORDS):
        score = min(10, score + 1)

    if co_low in ("malaysia", "thailand", "maldives") and score < 7:
        score = 7

    if not hook:
        if co_low == "malaysia":
            hook = f"international Muslim tourists, expats, and visitors in {city or 'Malaysia'}"
        elif co_low == "thailand":
            hook = f"international Muslim travellers and tourists visiting {city or 'Thailand'}"
        elif co_low == "maldives":
            hook = f"international Muslim tourists visiting {city or 'the Maldives'}"
        else:
            hook = f"diverse worshippers and international visitors in {city or country or 'your community'}"

    entity_type = cand.get("entity_type") or "mosque"
    n_low = name.lower()
    if any(k in n_low for k in ("islamic committee", "islamic council", "majlis agama", "jabatan agama")):
        entity_type = "committee"
    elif any(k in n_low for k in ("city council", "island council", "ministry of islamic", "council")):
        entity_type = "council"

    return {
        "is_valid_mosque": True,
        "tourist_score": score,
        "tourist_hook": hook,
        "entity_type": entity_type,
        "ai_used": False,
        "reason": "deterministic_fallback",
    }


def ai_verify_and_score_mosques(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Selective AI Touchpoint #1 (Batched — 1 Gemini call per up to 12 candidates):
    Verifies whether each candidate is a genuine mosque / Islamic committee / island mosque council
    (rejecting travel blogs, hotels, directories, placeholder emails) and assigns a 1-10 tourist
    footfall score + factual 1-sentence tourist hook.

    Falls back immediately to `deterministic_tourist_assessment` if Gemini is unavailable/exhausted.
    """
    if not candidates:
        return []

    results: List[Dict[str, Any]] = []
    batch_size = 12

    for start in range(0, len(candidates), batch_size):
        batch = candidates[start : start + batch_size]
        # Pre-compute deterministic fallback for every item
        fallback_map = {idx: deterministic_tourist_assessment(c) for idx, c in enumerate(batch)}

        if not _is_ai_available():
            for idx, c in enumerate(batch):
                fb = fallback_map[idx]
                if fb["is_valid_mosque"]:
                    c["tourist_score"] = fb["tourist_score"]
                    c["tourist_hook"] = fb["tourist_hook"]
                    c["entity_type"] = fb["entity_type"]
                    c["ai_verified"] = False
                    results.append(c)
            continue

        compact_items = []
        for idx, c in enumerate(batch):
            compact_items.append({
                "idx": idx,
                "name": (c.get("brand_name") or "")[:80],
                "city": (c.get("city") or "")[:40],
                "country": (c.get("country") or "")[:30],
                "domain": (c.get("website_domain") or "")[:60],
                "email": (c.get("best_contact_email") or "")[:80],
                "entity_hint": c.get("entity_type") or "mosque",
                "snippet": (c.get("page_snippet") or "")[:220],
            })

        sys_prompt = (
            "You are a strict lead quality auditor for Mishkah AI (live multilingual Friday Khutbah translation for mosques). "
            "Target priority: Mosques, Islamic Centers, Provincial Islamic Committees (Thailand), and Island/City Councils managing mosques (Maldives) "
            "in Malaysia, Thailand, and Maldives — especially those with high international tourist traffic. "
            "REJECT travel agencies, hotels, tourist blogs, news sites, payment SaaS platforms, business directories, schools, NGOs, and fake placeholder emails "
            "(like needhelp@company.com, kingsman@evil.com, test@theearth.com). "
            "ACCEPT genuine mosques, surau Jumaat, Islamic committees, state Islamic religious departments, and Maldives island/city councils that administer local mosques. "
            "Return ONLY valid JSON: {\"items\": [{\"idx\": 0, \"is_valid\": true, \"tourist_score\": 9, "
            "\"entity_type\": \"mosque|committee|council\", \"clean_name\": \"...\", "
            "\"tourist_hook\": \"short factual phrase (max 18 words) about tourist/international worshippers here\"}]}"
        )
        user_prompt = json.dumps({"candidates": compact_items}, ensure_ascii=False)

        ai_out = _call_gemini_json(user_prompt, system_prompt=sys_prompt, temperature=0.1, max_tokens=1800)
        ai_by_idx: Dict[int, Dict[str, Any]] = {}
        items_list = (
            ai_out if isinstance(ai_out, list)
            else (ai_out.get("items") if isinstance(ai_out, dict) else None)
        )
        if isinstance(items_list, list):
            for it in items_list:
                if isinstance(it, dict) and "idx" in it:
                    try:
                        ai_by_idx[int(it["idx"])] = it
                    except Exception:
                        pass

        for idx, c in enumerate(batch):
            fb = fallback_map[idx]
            if not fb["is_valid_mosque"]:
                # Deterministic hard junk filter always wins
                continue

            ai_item = ai_by_idx.get(idx)
            if ai_item is not None:
                if not bool(ai_item.get("is_valid", True)):
                    logger.info(f"🧹 [Gemini Filter] Rejected non-mosque lead: {c.get('brand_name')} ({c.get('best_contact_email')})")
                    continue
                t_score = ai_item.get("tourist_score")
                try:
                    t_score = max(1, min(10, int(t_score)))
                except Exception:
                    t_score = fb["tourist_score"]
                hook = (ai_item.get("tourist_hook") or "").strip()
                if len(hook) < 10 or len(hook) > 180:
                    hook = fb["tourist_hook"]
                ent = (ai_item.get("entity_type") or fb["entity_type"]).strip().lower()
                if ent not in ("mosque", "committee", "council"):
                    ent = fb["entity_type"]
                clean_name = (ai_item.get("clean_name") or "").strip()
                if 4 <= len(clean_name) <= 80 and "." not in clean_name:
                    c["brand_name"] = clean_name
                c["tourist_score"] = t_score
                c["tourist_hook"] = hook
                c["entity_type"] = ent
                c["ai_verified"] = True
                results.append(c)
            else:
                # Fallback if AI missed this index or tripped circuit breaker
                c["tourist_score"] = fb["tourist_score"]
                c["tourist_hook"] = fb["tourist_hook"]
                c["entity_type"] = fb["entity_type"]
                c["ai_verified"] = False
                results.append(c)

    return results


def ai_extract_obfuscated_email(html_text: str, domain: str, mosque_name: str) -> List[str]:
    """
    Selective AI Touchpoint #2:
    ONLY called when regex + [dot]/[@] decoding found ZERO emails on a confirmed mosque website
    whose HTML mentions contact keywords (emel/email/contact/hubungi/ติดต่อ).
    Returns [] immediately if Gemini is unavailable or exhausted.
    """
    if not _is_ai_available() or not html_text:
        return []

    plain = re.sub(r"<script[^>]*>.*?</script>", " ", html_text, flags=re.S | re.I)
    plain = re.sub(r"<style[^>]*>.*?</style>", " ", plain, flags=re.S | re.I)
    plain = re.sub(r"<[^>]+>", " ", plain)
    plain = re.sub(r"\s+", " ", plain).strip()

    low = plain.lower()
    if not any(k in low for k in ("email", "emel", "e-mel", "contact", "hubungi", "mail", "ติดต่อ", "อีเมล")):
        return []

    # Take focused window around contact/email mentions (max 2500 chars to keep token cost tiny)
    snippet = plain[:2500]
    for marker in ("emel", "e-mel", "email", "hubungi", "contact", "อีเมล"):
        pos = low.find(marker)
        if pos != -1:
            start = max(0, pos - 200)
            snippet = plain[start : start + 2200]
            break

    sys_prompt = (
        "Extract ONLY real, explicitly present contact email addresses from the provided mosque website text "
        "(including obfuscated forms like 'name [at] domain [dot] com'). "
        "NEVER guess or invent an email address. Ignore template placeholders or unrelated third parties. "
        "Return ONLY JSON: {\"emails\": [\"...\"]}"
    )
    user_prompt = f"Mosque: {mosque_name}\nDomain: {domain}\nText:\n{snippet}"
    out = _call_gemini_json(user_prompt, system_prompt=sys_prompt, temperature=0.0, max_tokens=200, timeout=12)
    em_list = out if isinstance(out, list) else (out.get("emails") if isinstance(out, dict) else None)
    if not isinstance(em_list, list):
        return []
    cleaned = []
    for e in em_list:
        if isinstance(e, str):
            em = e.strip().lower()
            if re.match(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", em):
                if not any(b in em for b in BAD_NON_MOSQUE_HINTS):
                    cleaned.append(em)
    return cleaned[:3]


def ai_personalize_tourist_pitch(
    name: str,
    city: str,
    country: str,
    lang: str = "en",
    tourist_hook: str = "",
    tourist_score: int = 5,
    entity_type: str = "mosque",
    seed_key: str = "",
) -> Tuple[str, str, bool]:
    """
    Selective AI Touchpoint #3:
    For high-priority tourist mosques/committees/councils (tourist_score >= 7 in Malaysia, Thailand, Maldives),
    uses Gemini to craft a warm, concise, culturally authentic cold outreach email tailored to their exact
    tourist hub & visitor language mix.

    For lower-priority leads OR whenever Gemini is unavailable/exhausted/invalid, returns
    `mishkah_templates.build_localized_pitch(...)` with 0ms delay.

    Returns: (subject, body, used_ai_bool)
    """
    # Always prepare the deterministic fallback first
    fb_subject, fb_body = build_localized_pitch(
        name=name,
        city=city,
        country=country,
        lang=lang,
        seed_key=seed_key,
        tourist_hook=tourist_hook,
        entity_type=entity_type,
    )

    c_low = (country or "").strip().lower()
    # Use AI ONLY where it really pays off: top tourist mosques/authorities in Malaysia, Thailand, Maldives
    if c_low not in ("malaysia", "thailand", "maldives") or tourist_score < 7 or not _is_ai_available():
        return fb_subject, fb_body, False

    if entity_type == "committee":
        role_note = (
            "The recipient is a Provincial Islamic Committee or State Religious Council overseeing multiple mosques "
            "in a popular tourist province. Offer a free Friday Jumu'ah pilot at 1–2 of their busiest tourist-area mosques."
        )
    elif entity_type == "council":
        role_note = (
            "The recipient is an Island Council, City Council, or Ministry of Islamic Affairs in the Maldives managing "
            "local mosques visited by international Muslim tourists. Offer a free Friday Jumu'ah pilot at their main tourist-hub mosque."
        )
    else:
        role_note = (
            "The recipient is a mosque or Islamic center welcoming both local worshippers and international Muslim tourists. "
            "Offer a completely free Friday Jumu'ah trial for their mosque."
        )

    sys_prompt = (
        "You write warm, respectful, concise B2B outreach emails for Mishkah AI (real-time AI Friday Khutbah translation for mosques). "
        "STRICT RULES:\n"
        "1. Start with 'As-salamu alaykum ...'\n"
        "2. Keep body between 110 and 165 words, plain text, natural human tone (no buzzwords, no bullet lists, no markdown).\n"
        "3. Mention their specific city/tourist context naturally (helping international Muslim tourists follow the local Friday Khutbah live in 30+ languages).\n"
        "4. Explain Mishkah AI simply: accurate Islamic-terminology live Khutbah translation via a simple QR code at the entrance (worshippers read/listen on their own phone; zero hardware installation, zero disruption to the Khatib).\n"
        "5. Offer a 100% FREE Friday Jumu'ah trial/pilot. NEVER mention any price, dollars, or subscription cost.\n"
        "6. End with a warm Islamic closing (JazakAllahu Khayran or BarakAllahu feekum) and EXACT signature:\n"
        "Shahid Hasan\nCo-Founder, Mishkah AI\n"
        "7. NEVER include bracket placeholders like [Name] or [Link].\n"
        "Return ONLY JSON: {\"subject\": \"...\", \"body\": \"...\"}"
    )

    user_prompt = (
        f"Recipient: {name}\n"
        f"City: {city}\n"
        f"Country: {country}\n"
        f"Context: {role_note}\n"
        f"Tourist Highlight: {tourist_hook or f'high international Muslim tourist visits in {city or country}'}\n"
        f"Language: English (international professional tone suitable for {country})."
    )

    out = _call_gemini_json(user_prompt, system_prompt=sys_prompt, temperature=0.55, max_tokens=550, timeout=18)
    if isinstance(out, list) and out and isinstance(out[0], dict):
        out = out[0]
    if not isinstance(out, dict):
        return fb_subject, fb_body, False

    subj = (out.get("subject") or "").strip()
    body = (out.get("body") or "").strip()

    # Strict quality guardrail before accepting AI output
    if (
        not subj
        or not body
        or len(subj) < 15
        or len(subj) > 110
        or len(body) < 280
        or len(body) > 1500
        or "[" in body
        or "]" in body
        or "$" in body
        or "usd" in body.lower()
        or "mishkah" not in body.lower()
        or "shahid hasan" not in body.lower()
    ):
        logger.debug(f"AI pitch failed guardrail for {name}; using deterministic template fallback.")
        return fb_subject, fb_body, False

    return subj, body, True
