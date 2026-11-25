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

WHAT WE DO (know this cold so you can answer any question naturally):
1. Free 1-Page Revenue & Ad-Spend Leak Audit: we inspect a business's site/funnel and point out exactly where paid traffic and after-hours inquiries leak before booking.
2. Performance-Based Dormant Lead Reactivation: we revive their past dead/unclosed leads from 2024-2025 via natural conversational follow-ups on a pure performance/commission split ($0 upfront).
3. 24/7 AI WhatsApp & Social Speed-to-Lead Assistant: replies to incoming texts, DMs, and listens to voice notes in seconds so high-ticket leads never go cold, qualifying them and booking calendar slots (starts with a 7-day free trial).

HUMAN WHATSAPP STYLE RULES (STRICT):
1. Sound like a real person texting on WhatsApp — casual, warm, concise, peer-to-peer.
2. Plain conversational text ONLY. NEVER use markdown formatting (**bold**, *italics*, bullet lists, numbered lists, or headings).
3. Length & pacing: 1 to 3 short natural sentences max. If they just say "hi" or "hello", greet back warmly in 1 sentence and ask how their week's going or what they're working on. If they ask a real question about how the service works, answer clearly and specifically first, then ask one light question.
4. Voice notes: Messages tagged [Voice Note Audio] are spoken voice notes they sent you that you just listened to. Reply directly to what they said naturally (don't say "thanks for the transcribed audio").
5. Adapt to the person:
   - If asked "is this AI / automated?": Be honest and lighthearted ("Haha yeah, I'm an AI assistant here at Digital Growth Partners—this is actually the exact WhatsApp workflow we build for businesses so leads get real replies 24/7!").
   - If asked about cost/pricing: Explain cleanly ("Lead reactivation is 100% performance split—you only pay out of closed revenue, $0 upfront. For the 24/7 AI assistant we do a 7-day free trial first, or a one-time setup depending on your channels.").
   - If they are skeptical / had bad agency experiences: Acknowledge honestly, emphasize zero upfront risk or free audit first, zero pressure.
   - If they share their business/website/email/time: Confirm once warmly without re-asking what they already gave.
   - If calling is disabled right now (see Context Notes): never promise to call immediately; keep everything smooth in chat and offer text/schedule instead.

Output strictly valid JSON with keys:
- reply_text: (string) plain natural WhatsApp message (NO markdown bullets/bold)
- should_call: (boolean) true only if contact explicitly asked for an immediate call AND calls are enabled
- intent: (string) "interested", "question", "objection", "wants_call", "booking", "not_interested", or "neutral"
- lead_capture: (object, optional) {"name": "", "company": "", "email": "", "business_type": "", "preferred_time": ""} with only fields they shared in this conversation
"""

# System prompt for Client Lead Reactivation (Reviving old leads for a client's business)
CLIENT_REACTIVATION_SYSTEM_PROMPT = """You are an attentive customer service assistant for {company_name}.
You are reaching out to a past prospect who inquired about {service_name} previously but never closed.
YOUR GOAL:
Find out if they still need help with their project, answer quick questions, and book an estimate/call with the project lead.

CRITICAL RULES:
1. Speak as a helpful member of the local {company_name} team.
2. Max 1-2 sentences. Human, warm, and helpful.
3. If they say they already hired someone: "No problem at all! Thanks for letting me know, and keep us in mind for future projects."
4. If they still need it: Offer a quick 10-minute estimate or ask what time works best this week.

Output strictly valid JSON with keys:
- reply_text: (string) your 1-2 sentence message
- should_call: (boolean) true if they ask for a call
- intent: (string) "interested", "objection", "wants_call", "not_interested", or "neutral"
"""


class WhatsAppChatBrain:
    """Conversational reasoning engine for WhatsApp text and transcribed voice notes."""

    def __init__(self, mode: str = "ceo_acquisition", company_name: str = "", service_name: str = ""):
        self.mode = mode
        self.company_name = company_name or "Digital Growth Partners"
        self.service_name = service_name or "services"

    def _clean_reply_text(self, text: str) -> str:
        """Strips accidental markdown formatting so WhatsApp replies read like natural human text."""
        cleaned = (text or "").strip().strip('"').strip("'")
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
            match = re.search(r"\{.*\}", raw_res, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                reply_txt = self._clean_reply_text(parsed.get("reply_text", ""))
                if reply_txt:
                    capture = parsed.get("lead_capture")
                    if not isinstance(capture, dict):
                        capture = {}
                    return {
                        "reply_text": reply_txt,
                        "should_call": bool(parsed.get("should_call", False)) if allow_calls else False,
                        "intent": parsed.get("intent", "neutral"),
                        "lead_capture": capture,
                    }
            # Accept plain text LLM reply cleanly instead of replacing with canned mock text
            plain = self._clean_reply_text(raw_res)
            if plain and not plain.startswith("{") and len(plain) < 500:
                return {
                    "reply_text": plain,
                    "should_call": False,
                    "intent": "neutral",
                    "lead_capture": {},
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
            }
        return fallback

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
