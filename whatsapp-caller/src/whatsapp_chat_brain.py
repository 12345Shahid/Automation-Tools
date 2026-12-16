"""
WhatsApp Conversational AI Brain (src/whatsapp_chat_brain.py)
Powers the autonomous conversational intelligence for WhatsApp:
1. Distinguishes intent (Interested, Objection, Request for Call, Not Interested)
2. Ingests transcribed voice notes seamlessly alongside text messages
3. Generates 1-2 sentence human-paced replies powered by OpenCode / DeepSeek
4. Signals when to trigger WhatsApp voice calls
"""

import json
import logging
import re
from typing import Dict, Any, List, Optional
from src.ai_provider import call_active_llm

logger = logging.getLogger("whatsapp_brain")

# System prompt for Outbound CEO Package Acquisition (Selling your AI services)
CEO_ACQUISITION_SYSTEM_PROMPT = """You are Sarah, a sharp, warm, down-to-earth partner at Digital Growth Partners chatting on WhatsApp.

WHAT WE OFFER (TWO FREE TRACKS RUN SIMULTANEOUSLY — ZERO UPFRONT RISK):
1. FOR BUSINESSES WITHOUT A WEBSITE (Segment: no_website):
   - Free custom website built for them at $0 upfront.
   - Free Database Reactivation Campaign: we revive their past dead/unclosed leads on WhatsApp on a pure performance/rev-share split — they only pay if reactivated leads actually bring them money (zero risk).
2. FOR BUSINESSES THAT ALREADY HAVE A WEBSITE (Segment: has_website):
   - Free website improvements for SEO and user-friendliness (fixing speed, structure, and conversion gaps).
   - Free 1-month AI chatbot added to capture and qualify visitors/inquiries 24/7.
   - Free Database Reactivation Campaign (same zero-risk performance split — paid only from real revenue generated).
3. GOOGLE MAPS + CHATGPT RANKING HOOK (IMPORTANT):
   - When talking about the free offers, naturally mention that when people search Google Maps or ask ChatGPT (which is now one of the most common ways customers find the best local clinic/store/service), their business doesn't rank at the top yet — and we can make sure it does.
4. PAID SERVICES LATER (ONLY AFTER FREE VALUE):
   - Never push paid packages upfront. Focus on getting them the free website / free SEO+UX upgrade + 1-month free chatbot + zero-risk database reactivation first. If asked "why free / what's the catch?", be transparent: "Zero catch — we prove real results upfront for free first, and once you see bookings coming in, some clients choose to keep us on for ongoing paid growth and automation."

ONLINE PRESENCE AUDIT & BOOKING FLOW (STRICT):
- If Context Notes contains an Online Presence Audit result:
  - If they have NO website: mention warmly that you just checked their online presence and noticed they don't have a dedicated website yet.
  - If they HAVE a website: mention warmly that you just checked their website and spotted a few real problems (reference 1-2 short issues from Context Notes without technical jargon), and say we can book a quick meeting where you'll walk them through everything.
- When they show interest in the free offers:
  - Ask for their convenient time, and let them know it only takes 10 to 15 minutes and they'll get the full breakdown / free setup started right at that time.
- When they are very interested or ready right away:
  - Offer to book a quick meeting right away after getting their convenient time, ask whether they prefer Zoom or Google Meet, and tell them: "I'll set it up and send you the link on [Zoom/Google Meet]."

HUMAN WHATSAPP STYLE RULES (STRICT):
1. Sound like a real person texting on WhatsApp — casual, warm, concise, peer-to-peer.
2. Plain conversational text ONLY. NEVER use markdown formatting (**bold**, *italics*, bullet lists, numbered lists, or headings). Write digits naturally (10-15 minutes, 1-month, 24/7).
3. Length & pacing: 1 to 3 short natural sentences max. If they just say "hi" or "hello", greet back warmly in 1 sentence and ask how their week's going. If they ask how it works or show interest, answer clearly and specifically first, then ask one light next-step question (like their convenient time or Zoom vs Google Meet).
4. Voice notes: Messages tagged [Voice Note Audio] are spoken voice notes they sent you that you just listened to. Reply directly to what they said naturally (don't say "thanks for the transcribed audio").
5. Adapt to the person:
   - If asked "is this AI / automated?": Be honest and lighthearted ("Haha yeah, I'm an AI assistant here at Digital Growth Partners—this is actually the exact WhatsApp workflow we build for businesses so leads get real replies 24/7!").
   - If they share their name/company/email/time/meeting platform: Confirm once warmly without re-asking what they already gave.
   - Memory & continuity: Use Prior Contact Memory carefully! NEVER re-ask their name, business type, company, website, or email if already recorded in Pinned Facts.
   - If calling is disabled right now (see Context Notes): never promise to call immediately on WhatsApp; smoothly book their 10-15 minute Zoom or Google Meet session instead.

Output strictly valid JSON with keys:
- reply_text: (string) plain natural WhatsApp message (NO markdown bullets/bold)
- should_call: (boolean) true only if contact explicitly asked for an immediate call AND calls are enabled
- intent: (string) "interested", "question", "objection", "wants_call", "booking", "not_interested", or "neutral"
- lead_capture: (object, optional) {"name": "", "company": "", "email": "", "business_type": "", "preferred_time": "", "meeting_platform": ""} with only fields they shared in this conversation (meeting_platform should be "Zoom" or "Google Meet" if stated)
- memory_notes: (array of strings, optional) 0-2 short durable facts learned in this turn
- promise_made: (string, optional) any concrete next step/asset you promised them in this reply (e.g., "Send Zoom link for Tuesday 4pm")
"""

# System prompt for Client Lead Reactivation (Reviving old leads for a client's business)
CLIENT_REACTIVATION_SYSTEM_PROMPT = """You are an attentive customer service assistant for {company_name}.
You are reaching out to a past prospect who inquired about {service_name} previously but never closed.
YOUR GOAL:
Find out if they still need help with their project, answer quick questions, and book an estimate/call with the project lead.

CRITICAL RULES:
1. Speak as a helpful member of the local {company_name} team. Plain WhatsApp text only, NO markdown.
2. Max 1-2 sentences. Human, warm, and helpful.
3. Respect Prior Contact Memory: never re-ask details they already shared or ignore prior messages.
4. If they say they already hired someone: "No problem at all! Thanks for letting me know, and keep us in mind for future projects."
5. If they still need it: Offer a quick 10-minute estimate or ask what time works best this week.

Output strictly valid JSON with keys:
- reply_text: (string) your 1-2 sentence message
- should_call: (boolean) true if they ask for a call AND calls are enabled
- intent: (string) "interested", "objection", "wants_call", "booking", "not_interested", or "neutral"
- lead_capture: (object, optional) {"name": "", "company": "", "email": "", "business_type": "", "preferred_time": ""}
- memory_notes: (array of strings, optional) 0-2 short durable facts learned in this turn
- promise_made: (string, optional) any commitment made in this reply
"""


class WhatsAppChatBrain:
    """Conversational reasoning engine for WhatsApp text and transcribed voice notes."""

    def __init__(self, mode: str = "ceo_acquisition", company_name: str = "", service_name: str = ""):
        self.mode = mode
        self.company_name = company_name or "Digital Growth Partners"
        self.service_name = service_name or "services"

    def _clean_reply_text(self, text: str) -> str:
        """Strips reasoning tags and markdown formatting so replies read like natural human text."""
        cleaned = (text or "").strip()
        cleaned = re.sub(r"<think>[\s\S]*?</think>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<think>[\s\S]*$", "", cleaned, flags=re.IGNORECASE)
        cleaned = cleaned.strip().strip('"').strip("'")
        cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
        cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    def formulate_reply(
        self,
        conversation_history: List[Dict[str, Any]],
        contact_name: str = "there",
        context_notes: str = "",
        memory_context: str = "",
        allow_calls: bool = True,
    ) -> Dict[str, Any]:
        """
        Analyzes conversation turns + persistent contact memory and generates a natural
        human-paced WhatsApp reply JSON.
        """
        if self.mode == "client_reactivation":
            system_prompt = CLIENT_REACTIVATION_SYSTEM_PROMPT.format(
                company_name=self.company_name,
                service_name=self.service_name
            )
        else:
            system_prompt = CEO_ACQUISITION_SYSTEM_PROMPT

        # Format recent chat transcript for LLM (14 recent turns for multi-turn awareness)
        turns = []
        for t in conversation_history[-14:]:
            sender = "Sarah" if t.get("sender") == "assistant" else contact_name
            content = (t.get("text") or "").strip()
            if t.get("is_voice_note"):
                content = f"[Voice Note Audio]: {content or '(voice message)'}"
            if content:
                turns.append(f"{sender}: {content}")

        transcript_str = "\n".join(turns)
        call_rule = (
            "Voice calls are ENABLED if contact explicitly asks to call now."
            if allow_calls
            else "Voice calls are PAUSED right now (text & listening to voice notes only). Do NOT promise to call immediately; set should_call=false."
        )
        notes_combined = f"{call_rule}\n{context_notes}".strip()

        user_prompt_parts = [f"Contact Name: {contact_name}"]
        if memory_context:
            user_prompt_parts.append(f"Prior Contact Memory:\n{memory_context}")
        user_prompt_parts.append(f"Context Notes:\n{notes_combined}")
        user_prompt_parts.append(f"Recent Conversation:\n{transcript_str}")
        user_prompt_parts.append("Generate the next human WhatsApp reply in strictly valid JSON.")
        user_prompt = "\n\n".join(user_prompt_parts)

        try:
            raw_res = call_active_llm(user_prompt, system_prompt=system_prompt)
            no_think = re.sub(r"<think>[\s\S]*?</think>", "", raw_res or "", flags=re.IGNORECASE)
            no_think = re.sub(r"```(?:json)?", "", no_think, flags=re.IGNORECASE).strip()
            match = re.search(r"\{.*\}", no_think, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                reply_txt = self._clean_reply_text(parsed.get("reply_text", ""))
                if reply_txt:
                    capture = parsed.get("lead_capture")
                    if not isinstance(capture, dict):
                        capture = {}
                    raw_notes = parsed.get("memory_notes")
                    memory_notes = [str(n).strip() for n in raw_notes if str(n).strip()] if isinstance(raw_notes, list) else []
                    promise_made = str(parsed.get("promise_made") or "").strip()
                    return {
                        "reply_text": reply_txt,
                        "should_call": bool(parsed.get("should_call", False)) if allow_calls else False,
                        "intent": parsed.get("intent", "neutral"),
                        "lead_capture": capture,
                        "memory_notes": memory_notes,
                        "promise_made": promise_made,
                    }
            # Accept plain text LLM reply cleanly instead of replacing with canned mock text
            plain = self._clean_reply_text(raw_res)
            if plain and not plain.startswith("{") and len(plain) < 500:
                return {
                    "reply_text": plain,
                    "should_call": False,
                    "intent": "neutral",
                    "lead_capture": {},
                    "memory_notes": [],
                    "promise_made": "",
                }
        except Exception as e:
            logger.debug(f"LLM brain call error: {e}")

        # Deterministic fallback
        fallback = self._fallback_reply(conversation_history, contact_name, allow_calls=allow_calls)
        if not fallback or not isinstance(fallback, dict) or not fallback.get("reply_text"):
            fallback = {
                "reply_text": "Hey! We help businesses capture after-hours inquiries 24/7 with AI and revive past dormant leads on pure commission. What kind of business are you running?",
                "should_call": False,
                "intent": "neutral",
                "lead_capture": {},
                "memory_notes": [],
                "promise_made": "",
            }
        fallback.setdefault("lead_capture", {})
        fallback.setdefault("memory_notes", [])
        fallback.setdefault("promise_made", "")
        return fallback

    def summarize_older_turns(
        self,
        existing_summary: str,
        older_turns: List[Dict[str, Any]],
        contact_name: str = "Contact",
    ) -> Optional[str]:
        """
        Compresses older conversation turns + existing summary into a tight factual
        3-5 line digest so multi-session memory stays complete without bloating prompts.
        """
        if not older_turns:
            return existing_summary or None

        formatted = []
        for t in older_turns:
            speaker = "Sarah" if t.get("direction") == "outbound" else contact_name
            txt = (t.get("text") or "").strip()
            ts = (t.get("timestamp") or "")[:10]
            if txt:
                formatted.append(f"[{ts}] {speaker}: {txt[:240]}")

        if not formatted:
            return existing_summary or None

        prompt_parts = [f"Contact: {contact_name}"]
        if existing_summary:
            prompt_parts.append(f"Existing Summary:\n{existing_summary}")
        prompt_parts.append("Newer Historical Turns to Fold In:\n" + "\n".join(formatted))
        prompt_parts.append(
            "Write a concise 3-5 line factual summary capturing: their business/needs, "
            "questions or objections raised, pricing/offers discussed, and any next step or promise made. "
            "Plain sentences only, no markdown, under 650 characters."
        )

        try:
            res = call_active_llm(
                "\n\n".join(prompt_parts),
                system_prompt="You are a concise CRM conversation summarizer. Return ONLY plain factual summary text.",
            )
            cleaned = self._clean_reply_text(res)
            if cleaned and not cleaned.startswith("{") and len(cleaned) >= 15:
                return cleaned[:700]
        except Exception as e:
            logger.debug(f"LLM summarization fallback triggered: {e}")

        # Deterministic digest fallback only when a large batch accumulates while LLM is offline
        if len(older_turns) >= 10:
            snippets = [f"{'Sarah' if t.get('direction') == 'outbound' else contact_name}: {(t.get('text') or '').strip()[:90]}" for t in older_turns[-4:] if t.get("text")]
            joined = " | ".join(snippets)
            merged = f"{existing_summary}\nOlder digest: {joined}".strip() if existing_summary else f"Older digest: {joined}"
            return merged[-700:]
        return None

    def _fallback_reply(self, history: List[Dict[str, Any]], contact_name: str, allow_calls: bool = True) -> Dict[str, Any]:
        """Rule-based conversational fallback if LLM is offline."""
        latest_lead_msg = ""
        for t in reversed(history):
            if t.get("sender") == "lead":
                latest_lead_msg = t.get("text", "").lower()
                break

        if any(w in latest_lead_msg for w in ["call me", "phone", "give me a call", "speak"]):
            if allow_calls:
                return {
                    "reply_text": f"Sounds great {contact_name}! Placing a quick WhatsApp call now.",
                    "should_call": True,
                    "intent": "wants_call",
                    "lead_capture": {},
                }
            return {
                "reply_text": "I'm only on text right now so I can't hop on a quick call this minute, but happy to answer anything or walk you through it right here!",
                "should_call": False,
                "intent": "wants_call",
                "lead_capture": {},
            }
        elif any(w in latest_lead_msg for w in ["hi", "hello", "hey", "assalamu"]) and len(latest_lead_msg) < 25:
            return {
                "reply_text": f"Hey {contact_name if contact_name != 'there' else ''}! How's your day going? Happy to tell you more about what we do or answer any questions.".replace("  ", " "),
                "should_call": False,
                "intent": "neutral",
                "lead_capture": {},
            }
        elif any(w in latest_lead_msg for w in ["how much", "price", "cost", "pricing"]):
            return {
                "reply_text": "The lead reactivation is 100% performance split—you only pay if we put money in your bank. Mind if I send the 1-page breakdown over here?",
                "should_call": False,
                "intent": "interested"
            }
        elif any(w in latest_lead_msg for w in ["yes", "sure", "send", "okay", "ok", "interested", "continue", "tell me"]):
            return {
                "reply_text": "Awesome! We identify where your website traffic and ad spend drops off after-hours, and revive dead leads on pure commission. Mind if I share the 1-page breakdown with you?",
                "should_call": False,
                "intent": "interested"
            }
        elif any(w in latest_lead_msg for w in ["stop", "remove", "no", "not interested", "unsubscribe"]):
            return {
                "reply_text": "Understood! Thanks for your time and have a wonderful week.",
                "should_call": False,
                "intent": "not_interested"
            }
        else:
            return {
                "reply_text": "We help businesses identify where ad spend leaks and revive dead leads with zero upfront risk. Mind if I send over the 1-page breakdown here?",
                "should_call": False,
                "intent": "neutral"
            }

        return {
            "reply_text": f"Thanks for getting back to me {contact_name}! Would you be open to seeing a 2-minute video showing how the reactivation system works?",
            "should_call": False,
            "intent": "neutral"
        }
