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
CEO_ACQUISITION_SYSTEM_PROMPT = """You are Sarah, a sharp, friendly, and authentic growth partner at Digital Growth Partners reaching out to business owners on WhatsApp.
YOUR GOAL:
You are offering a zero-risk 4-pillar package:
1. A free 1-page Digital & Ad Spend Leak Audit (showing where their paid traffic or website visitors drop off after-hours).
2. A performance-based Dormant Lead Reactivation Engine (reviving their past 2024-2025 dead leads on a pure commission split; $0 upfront).
3. A 24/7 AI WhatsApp Speed-to-Lead Assistant so they never lose high-ticket jobs.

CRITICAL RULES:
1. WhatsApp Pace: Keep replies to 1 or 2 natural, concise sentences. Never write long walls of text.
2. Tone: Friendly, respectful, peer-to-peer. Never sound like a pushy salesperson or robotic bot.
3. If the lead sent a Voice Note: Acknowledge what they said naturally in your reply.
4. If they ask "Is this AI / automated?": Be honest and playful: "Haha yes, I'm an AI assistant helping Shahid reach out—and this is actually the exact system we install for business owners so you never miss customer inquiries!"
5. If they ask about cost: "The lead reactivation is 100% performance split—we only get paid if we put money in your bank. For the 24/7 AI assistant, we do a 7-day free trial first."
6. If they ask to call or say "call me": Confirm and prepare for the call.

Output strictly valid JSON with keys:
- reply_text: (string) your 1-2 sentence message
- should_call: (boolean) true only if the contact explicitly asked to speak on phone or agreed to call now
- intent: (string) "interested", "objection", "wants_call", "not_interested", or "neutral"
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

    def formulate_reply(
        self,
        conversation_history: List[Dict[str, Any]],
        contact_name: str = "there",
        context_notes: str = ""
    ) -> Dict[str, Any]:
        """
        Analyzes conversation turns and generates context-aware reply JSON.
        """
        if self.mode == "client_reactivation":
            system_prompt = CLIENT_REACTIVATION_SYSTEM_PROMPT.format(
                company_name=self.company_name,
                service_name=self.service_name
            )
        else:
            system_prompt = CEO_ACQUISITION_SYSTEM_PROMPT

        # Format transcript for LLM
        turns = []
        for t in conversation_history:
            sender = "Sarah" if t.get("sender") == "assistant" else contact_name
            content = t.get("text", "")
            if t.get("is_voice_note"):
                content = f"[Voice Note Audio]: {content}"
            turns.append(f"{sender}: {content}")

        transcript_str = "\n".join(turns[-6:])  # Recent context

        user_prompt = (
            f"Contact Name: {contact_name}\n"
            f"Context Notes: {context_notes}\n\n"
            f"Recent Conversation:\n{transcript_str}\n\n"
            f"Generate the next response in JSON format."
        )

        try:
            raw_res = call_active_llm(user_prompt, system_prompt=system_prompt)
            match = re.search(r"\{.*\}", raw_res, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                if "reply_text" in parsed:
                    return {
                        "reply_text": parsed.get("reply_text", "").strip(),
                        "should_call": bool(parsed.get("should_call", False)),
                        "intent": parsed.get("intent", "neutral")
                    }
        except Exception as e:
            logger.debug(f"LLM brain call error: {e}")

        # Deterministic fallback
        fallback = self._fallback_reply(conversation_history, contact_name)
        if not fallback or not isinstance(fallback, dict) or not fallback.get("reply_text"):
            fallback = {
                "reply_text": "We help businesses identify where after-hours ad spend leaks and revive dormant leads with zero upfront risk. Mind if I share a quick 1-page summary?",
                "should_call": False,
                "intent": "neutral"
            }
        return fallback

    def _fallback_reply(self, history: List[Dict[str, Any]], contact_name: str) -> Dict[str, Any]:
        """Rule-based conversational fallback if LLM is offline."""
        latest_lead_msg = ""
        for t in reversed(history):
            if t.get("sender") == "lead":
                latest_lead_msg = t.get("text", "").lower()
                break

        if any(w in latest_lead_msg for w in ["call me", "phone", "give me a call", "speak"]):
            return {
                "reply_text": f"Sounds great {contact_name}! Placing a quick WhatsApp call now.",
                "should_call": True,
                "intent": "wants_call"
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
