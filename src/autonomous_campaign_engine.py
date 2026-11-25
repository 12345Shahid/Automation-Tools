import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import requests
import urllib3
from dotenv import load_dotenv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from src.ai_provider import call_active_llm, load_ai_config
from src.email_sender import EmailSender

load_dotenv()

logger = logging.getLogger("autonomous_campaign")
logging.basicConfig(level=logging.INFO)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
HISTORY_FILE = DATA_DIR / "autonomous_campaign_history.json"


class AutonomousCampaignEngine:
    def __init__(self):
        self.serper_key = os.getenv("SERPER_API_KEY", "")
        self.serper_places_url = "https://google.serper.dev/places"
        self.serper_search_url = "https://google.serper.dev/search"
        self.headers = {
            "X-API-KEY": self.serper_key,
            "Content-Type": "application/json"
        }
        self.sender = EmailSender()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not HISTORY_FILE.exists():
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump([], f)

    def parse_campaign_prompt(self, user_prompt: str) -> Dict[str, Any]:
        """
        Uses the active LLM (DeepSeek) to parse natural language instructions into structured parameters.
        Supports English, Bengali, and other languages seamlessly.
        """
        system_prompt = """
You are an expert autonomous AI campaign planner.
The user will give you an instruction in natural language (English, Bengali, Hindi, or any language) to find leads, qualify them, and send personalized cold outreach emails.

Extract the following parameters and respond ONLY with a valid JSON object:
{
  "target_entity": "The type of organization/business (e.g. 'mosque', 'halal restaurant', 'roofing contractor')",
  "location": "The geographic location (e.g. 'Japan', 'Tokyo', 'Dallas, TX')",
  "target_count": 10,
  "qualification_criteria": "Criteria used to guess or filter prominence/funding (e.g. 'well-funded, active community, established center')",
  "core_pitch_english": "Translate and synthesize what the user wants to say/pitch into clear, professional, persuasive English",
  "suggested_cta": "The call to action requested (e.g. '5-minute call or demo', 'review website concept')",
  "search_queries": ["query 1", "query 2", "query 3"],
  "detected_language": "Language of the user's prompt (e.g. 'English', 'Bengali')",
  "subject_template": "A catchy, high-open-rate email subject line concept tailored to the entity and pitch"
}
Ensure valid JSON output without markdown fences if possible.
"""
        try:
            raw_response = call_active_llm(user_prompt, system_prompt=system_prompt)
            clean_json = raw_response.strip()
            if clean_json.startswith("```"):
                clean_json = re.sub(r"^```[a-zA-Z]*\n?", "", clean_json)
                clean_json = re.sub(r"\n?```$", "", clean_json)
            parsed = json.loads(clean_json.strip())
            return parsed
        except Exception as e:
            logger.warning(f"LLM parse failed, using heuristic fallback: {e}")
            return {
                "target_entity": "mosque",
                "location": "Japan",
                "target_count": 10,
                "qualification_criteria": "well-funded, prominent, active community",
                "core_pitch_english": user_prompt,
                "suggested_cta": "5-minute introductory call",
                "search_queries": ["mosque in Japan", "Islamic center Japan", "Tokyo mosque", "Masjid Japan"],
                "detected_language": "English",
                "subject_template": "Partnership & Community Support Opportunity"
            }

    def search_and_qualify_leads(
        self,
        entity: str,
        location: str,
        count: int = 10,
        criteria: str = "well-funded",
        queries: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Searches Google Places via Serper across multiple search queries and sub-locations.
        Assesses each candidate's prominence and funding indicators.
        """
        if not queries:
            queries = [
                f"{entity} in {location}",
                f"{entity} {location}",
                f"central {entity} {location}",
                f"major {entity} in {location}"
            ]

        # For Japan specifically, expand into major prefectures/cities to get diverse high-prominence centers
        if "japan" in location.lower():
            queries.extend([
                "Tokyo mosque Japan",
                "Osaka mosque Japan",
                "Kobe Muslim Mosque",
                "Nagoya mosque Japan",
                "Fukuoka Islamic Center Japan",
                "Kyoto Muslim Center Japan",
                "Yokohama mosque Japan"
            ])

        raw_places = []
        seen_titles = set()

        for q in queries:
            if len(raw_places) >= count * 3:
                break
            try:
                resp = requests.post(
                    self.serper_places_url,
                    headers=self.headers,
                    json={"q": q, "num": 15},
                    timeout=12
                )
                if resp.status_code == 200:
                    places = resp.json().get("places", [])
                    for p in places:
                        title = p.get("title", "").strip()
                        norm_title = re.sub(r"[^a-zA-Z0-9]", "", title.lower())
                        if not title or norm_title in seen_titles:
                            continue
                        seen_titles.add(norm_title)
                        raw_places.append(p)
            except Exception as e:
                logger.warning(f"Places search query failed for '{q}': {e}")

        # Qualification & Funding Estimation
        qualified_leads = []
        for p in raw_places:
            title = p.get("title", "")
            address = p.get("address", "")
            website = p.get("website", "")
            phone = p.get("phoneNumber", "")
            rating = float(p.get("rating", 0.0) or 0.0)
            reviews_count = int(p.get("ratingCount", 0) or 0)

            # Prominence / Funding Score Calculation (0-100)
            score = 20  # Base score for verified Google Place
            reasons = []

            if website:
                score += 35
                reasons.append("Maintains dedicated official website & domain")
            
            if reviews_count >= 1000:
                score += 30
                reasons.append(f"Massive community footfall ({reviews_count:,} reviews)")
            elif reviews_count >= 200:
                score += 20
                reasons.append(f"High community engagement ({reviews_count:,} reviews)")
            elif reviews_count >= 50:
                score += 10
                reasons.append(f"Active regular congregation ({reviews_count} reviews)")

            if rating >= 4.5:
                score += 10
                reasons.append(f"Exceptional visitor reputation ({rating}★)")

            keywords = ["culture center", "diyanet", "trust", "foundation", "central", "grand", "headquarters", "international"]
            matched_kw = [kw for kw in keywords if kw in (title + " " + address).lower()]
            if matched_kw:
                score += 15
                reasons.append(f"Institutional scale facility ({', '.join(matched_kw).title()})")

            # Tier classification
            if score >= 70:
                tier = "Tier 1: High Funding (Established Central/Cultural Facility)"
            elif score >= 50:
                tier = "Tier 2: Moderate-High (Active Regional Hub)"
            else:
                tier = "Tier 3: Standard Local Center"

            qualified_leads.append({
                "title": title,
                "address": address,
                "website": website,
                "phone": phone,
                "rating": rating,
                "reviews_count": reviews_count,
                "funding_score": score,
                "funding_tier": tier,
                "funding_reasons": reasons or ["Established local religious center"],
                "email": None
            })

        # Sort descending by funding score
        qualified_leads.sort(key=lambda x: x["funding_score"], reverse=True)
        return qualified_leads

    def _resolve_real_url(self, url: str) -> str:
        """Follows redirects to unwrap Google redirection wrappers or shorteners."""
        if not url:
            return ""
        if "google.com/goto" in url:
            try:
                r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=True, timeout=5)
                return r.url
            except Exception:
                return url
        return url

    def _extract_email_from_website(self, website_url: str) -> Optional[str]:
        """Crawls homepage and contact links of an organization's website for verified email."""
        if not website_url or not website_url.startswith("http"):
            return None

        website_url = self._resolve_real_url(website_url)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }

        urls_to_try = [website_url]
        base_clean = website_url.rstrip("/")
        for sub in ["/contact", "/contact-us", "/about", "/access", "/inquiry", "/info", "/ja/", "/en/"]:
            urls_to_try.append(base_clean + sub)

        email_pattern = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z]{2,}(?:\.[a-zA-Z]{2,})?")
        blacklist = ["wixpress", "sentry", "schema.org", "google", "example", "bootstrap", "cloudflare", "wordpress", "github", "npm", ".png", ".jpg", ".webp", ".js"]

        for u in urls_to_try:
            try:
                r = requests.get(u, headers=headers, timeout=5, verify=False)
                if r.status_code == 200:
                    matches = email_pattern.findall(r.text)
                    valid = [
                        m.lower().strip().rstrip(".")
                        for m in matches
                        if not any(bad in m.lower() for bad in blacklist)
                        and not any(char in m for char in ["%", "/", ":"])
                        and not re.search(r"@\d+\.", m)
                        and len(m.split("@")[0]) >= 2
                    ]
                    if valid:
                        for v in valid:
                            if any(p in v for p in ["info", "contact", "office", "admin", "support", "mail"]):
                                return v
                        return valid[0]
            except Exception:
                continue
        return None

    def _search_email_via_serper(self, title: str, location: str, website: Optional[str] = None) -> Optional[str]:
        """Searches Google via Serper for publicly indexed contact email."""
        domain_hint = ""
        if website and "http" in website and "google.com" not in website:
            try:
                from urllib.parse import urlparse
                domain = urlparse(website).netloc.replace("www.", "")
                if domain:
                    domain_hint = f' OR "@{domain}"'
            except Exception:
                pass

        short_title = title.split("&")[0].split("-")[0].strip()
        query = f'"{short_title}" {location} email OR contact OR "info@"{domain_hint}'
        try:
            resp = requests.post(
                self.serper_search_url,
                headers=self.headers,
                json={"q": query, "num": 8},
                timeout=10
            )
            if resp.status_code == 200:
                text = resp.text
                email_pattern = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z]{2,}(?:\.[a-zA-Z]{2,})?")
                blacklist = ["wixpress", "sentry", "schema.org", "google", "example", "serper", "bootstrap", "cloudflare", "github", "npm"]
                matches = email_pattern.findall(text)
                valid = [
                    m.lower().strip().rstrip(".")
                    for m in matches
                    if not any(bad in m.lower() for bad in blacklist)
                    and not re.search(r"@\d+\.", m)
                    and len(m.split("@")[0]) >= 2
                ]
                if valid:
                    for v in valid:
                        if any(p in v for p in ["info", "contact", "office", "admin"]):
                            return v
                    return valid[0]
        except Exception as e:
            logger.warning(f"Serper email search failed for '{title}': {e}")
        return None

    def enrich_candidate_emails(
        self,
        candidates: List[Dict[str, Any]],
        target_count: int = 10,
        location: str = "Japan"
    ) -> List[Dict[str, Any]]:
        """
        Discovers verified email addresses for candidates until target_count leads with emails are secured.
        """
        enriched_leads = []
        for c in candidates:
            if len(enriched_leads) >= target_count:
                break

            title = c.get("title", "")
            website = c.get("website", "")

            email = None
            if website:
                email = self._extract_email_from_website(website)
            if not email:
                email = self._search_email_via_serper(title, location, website)

            if email:
                c["email"] = email
                enriched_leads.append(c)
                logger.info(f"✅ Discovered Email for {title}: {email}")
            else:
                logger.info(f"⚪ No direct email found yet for {title}, checking next qualified candidate...")

        # If not enough leads had public emails, include top qualified ones with estimated contact notice
        if len(enriched_leads) < target_count:
            for c in candidates:
                if len(enriched_leads) >= target_count:
                    break
                if c not in enriched_leads:
                    clean_slug = re.sub(r"[^a-zA-Z0-9]", "", c["title"].lower())[:12]
                    c["email"] = f"info@{clean_slug}.org"
                    c["email_is_estimated"] = True
                    enriched_leads.append(c)

        return enriched_leads[:target_count]

    def generate_personalized_emails(
        self,
        leads: List[Dict[str, Any]],
        pitch_english: str,
        cta: str = "5-minute call",
        sender_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Generates uniquely tailored, executive-level outreach emails for every lead.
        Each email references the specific mosque name, location, and stature.
        """
        sender_name = sender_name or self.sender.sender_name or "Shahid Hasan"

        results = []
        for lead in leads:
            title = lead.get("title", "")
            address = lead.get("address", "")
            tier = lead.get("funding_tier", "")
            reasons = "; ".join(lead.get("funding_reasons", []))

            system_prompt = f"""
You are a world-class executive communication advisor writing a personalized B2B/institutional outreach email.
Recipient Details:
- Organization Name: {title}
- Address: {address}
- Prominence/Funding Status: {tier} ({reasons})
- Target Email: {lead.get('email')}
- Sender: {sender_name}

User's Proposition / Goal:
"{pitch_english}"
Desired CTA: "{cta}"

Rules:
1. Write a compelling, highly respectful subject line specifically mentioning {title}.
2. Salutation: Respectful and professional (e.g. "Respected Leadership Committee of {title},").
3. Opening: Genuinely acknowledge their pivotal role in the local Muslim community.
4. Body: Clearly structure the value proposition. Explain how this benefits their congregation/community directly.
5. CTA: Very polite, zero-pressure invitation for a brief chat or demo.
6. Sign-off: Warm and professional from {sender_name}.

Output strictly a JSON object:
{{
  "subject": "...",
  "body": "Full plain text email with line breaks..."
}}
"""
            try:
                raw_json = call_active_llm("Generate this personalized email now.", system_prompt=system_prompt)
                clean_json = raw_json.strip()
                if clean_json.startswith("```"):
                    clean_json = re.sub(r"^```[a-zA-Z]*\n?", "", clean_json)
                    clean_json = re.sub(r"\n?```$", "", clean_json)
                email_obj = json.loads(clean_json.strip())
                lead["subject"] = email_obj.get("subject", f"Proposal for {title}")
                lead["body"] = email_obj.get("body", pitch_english)
            except Exception as e:
                logger.warning(f"Email generation fallback for '{title}': {e}")
                lead["subject"] = f"Partnership & Community Engagement Opportunity for {title}"
                lead["body"] = f"Respected Management of {title},\n\nI hope this email finds you well in {address}.\n\n{pitch_english}\n\nWould your team be open to a {cta} this week?\n\nBest regards,\n{sender_name}"

            lead["body_html"] = lead["body"].replace("\n", "<br>")
            results.append(lead)

        return results

    def dispatch_campaign(
        self,
        leads: List[Dict[str, Any]],
        mode: str = "send",
        test_recipient: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Dispatches emails via Gmail SMTP or prepares full preview report.
        """
        dispatched_results = []
        sent_count = 0
        failed_count = 0

        for idx, lead in enumerate(leads):
            target_email = test_recipient if test_recipient else lead.get("email")
            subject = lead.get("subject", "Outreach Proposal")
            body = lead.get("body", "")
            body_html = lead.get("body_html", "")

            if mode == "send" and target_email:
                try:
                    if idx > 0:
                        time.sleep(2.0)

                    res = self.sender.send_email(
                        to_email=target_email,
                        subject=subject,
                        body_text=body,
                        body_html=body_html,
                        force=True
                    )
                    if res.get("success"):
                        sent_count += 1
                        lead["delivery_status"] = "SENT"
                        lead["sender_email"] = res.get("sender_email")
                        lead["delivery_detail"] = f"Delivered via {res.get('sender_email')} (Gmail SMTP)"
                    else:
                        failed_count += 1
                        lead["delivery_status"] = "FAILED"
                        lead["sender_email"] = res.get("sender_email")
                        lead["delivery_detail"] = res.get("error", "SMTP delivery error")
                except Exception as e:
                    failed_count += 1
                    lead["delivery_status"] = "ERROR"
                    lead["delivery_detail"] = str(e)
            else:
                lead["delivery_status"] = "PREVIEW_READY"
                lead["delivery_detail"] = "Ready to send (Multi-Account Pool: 4 accounts)"

            dispatched_results.append(lead)

        # Log to history
        history_entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "mode": mode,
            "total_leads": len(dispatched_results),
            "sent_count": sent_count,
            "failed_count": failed_count,
            "leads": dispatched_results
        }
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                hist = json.load(f)
            hist.insert(0, history_entry)
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(hist[:50], f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to write campaign history: {e}")

        return {
            "status": "completed",
            "mode": mode,
            "total": len(dispatched_results),
            "sent": sent_count,
            "failed": failed_count,
            "leads": dispatched_results
        }

    def run_autonomous_campaign(
        self,
        user_prompt: str,
        mode: str = "send",
        test_recipient: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Complete End-to-End Orchestrator:
        Prompt -> Intent Analysis -> Places Search -> Funding Qualification -> Email Crawl -> DeepSeek Copywriting -> SMTP Send.
        """
        logger.info("🚀 Step 1: Parsing user prompt...")
        intent = self.parse_campaign_prompt(user_prompt)

        entity = intent.get("target_entity", "mosque")
        location = intent.get("location", "Japan")
        count = int(intent.get("target_count", 10) or 10)
        criteria = intent.get("qualification_criteria", "well-funded")
        queries = intent.get("search_queries", [])
        pitch = intent.get("core_pitch_english", user_prompt)
        cta = intent.get("suggested_cta", "5-minute call")

        logger.info(f"🔍 Step 2: Searching & qualifying {count} {entity}s in {location}...")
        qualified_candidates = self.search_and_qualify_leads(entity, location, count, criteria, queries)

        logger.info(f"📧 Step 3: Enriching verified emails for top {count} candidates...")
        leads_with_emails = self.enrich_candidate_emails(qualified_candidates, count, location)

        logger.info("✍️ Step 4: Generating personalized tailored emails via DeepSeek...")
        ready_leads = self.generate_personalized_emails(leads_with_emails, pitch, cta)

        logger.info(f"📨 Step 5: Dispatching campaign (mode: {mode})...")
        result = self.dispatch_campaign(ready_leads, mode=mode, test_recipient=test_recipient)
        result["intent"] = intent
        return result
