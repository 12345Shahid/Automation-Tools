"""
Ad Pitch & Outreach Synthesis Module
Generates high-converting, personalized cold email and WhatsApp messages.
Implements the proven 'Free First UGC Video Offer' (Diptimai Sahoo Playbook)
specifically tailored to e-commerce & DTC brands running active Meta ads.
"""

import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict
from src.ai_provider import call_active_llm

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logger = logging.getLogger("ad_outreach_generator")

DEFAULT_PORTFOLIO_URL = "https://drive.google.com/drive/folders/1ugc-portfolio-samples"


def generate_free_ugc_pitch(
    ad: Dict[str, Any],
    firmographics: Dict[str, Any],
    portfolio_url: str = DEFAULT_PORTFOLIO_URL
) -> Dict[str, Any]:
    """
    Synthesizes the 'Free First UGC Video' pitch based on Diptimai Sahoo's $900/72h challenge.
    """
    company = firmographics.get("company_name") or ad.get("page_name") or "your brand"
    product = ad.get("product_name") or f"{company} product"
    contact = firmographics.get("primary_contact", {})
    
    first_name = "there"
    if contact.get("name"):
        parts = contact["name"].split()
        if parts:
            first_name = parts[0]
            
    media_type = ad.get("media_type", "IMAGE")
    ad_id = ad.get("ad_id", "")

    # Template version (100% reliable fallback)
    default_email_subject = f"Quick video idea for {company}'s {product}"
    default_email_body = f"""Hi {first_name},

Came across your active Facebook ad for the {product} (ID: {ad_id}) and really loved the product presentation.

Noticed you are currently running {media_type.lower()} creatives. For e-commerce brands, high-energy UGC (User Generated Content) video ads consistently deliver 2.5x higher click-through rates and significantly cheaper customer acquisition costs.

We specialize in producing high-converting 15-30s product UGC video ads. Here is a quick folder of our recent portfolio samples:
👉 {portfolio_url}

We would love to create 1 custom product UGC video for {company} completely for FREE. 

If you love the quality, we can discuss ongoing packages. If not, you keep the video with zero strings attached.

Would it be okay if I put together a quick draft concept for {company} this week?

Best,
Shahid"""

    default_whatsapp = f"Hey {first_name}, loved your active {company} ad on Meta! We specialize in high-converting product UGC video ads and would love to make 1 custom 15s UGC video for {company} completely for FREE (portfolio: {portfolio_url}). Mind if I send over a quick draft?"

    sender_name = os.getenv("SENDER_NAME", "Shahid Hasan")
    # Use LLM for enhanced organic flow
    prompt = f"""You are a high-converting B2B outreach specialist offering AI UGC Product Video Ads to e-commerce brands.
Sender Name: {sender_name}

Write a personalized 'Free First Video' cold email and a 2-sentence WhatsApp message to:
- Brand Name: {company}
- Product Featured: {product}
- Recipient Name: {first_name}
- Live Ad Format: {media_type}
- Portfolio Link: {portfolio_url}
- Sign Off Name: {sender_name}

Core Offer:
We will make 1 custom UGC product video for them 100% for FREE. If they love it, we can discuss ongoing monthly packages. If not, they keep the free video with zero obligation.

Format strictly as JSON:
{{
  "subject_line": "Quick video idea for {company}'s {product}",
  "cold_email_body": "<complete email text with linebreaks, signed with {sender_name}>",
  "whatsapp_message": "<complete 2-sentence WhatsApp message>"
}}
JSON ONLY:"""

    try:
        raw = call_active_llm(prompt)
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            data = json.loads(m.group(0))
            return {
                "subject_line": data.get("subject_line", default_email_subject),
                "cold_email_body": data.get("cold_email_body", default_email_body),
                "whatsapp_message": data.get("whatsapp_message", default_whatsapp)
            }
    except Exception as e:
        logger.debug(f"LLM pitch generation fallback: {e}")

    return {
        "subject_line": default_email_subject,
        "cold_email_body": default_email_body,
        "whatsapp_message": default_whatsapp
    }


if __name__ == "__main__":
    sample_ad = {
        "page_name": "Taruj Skincare",
        "product_name": "Turmeric Face Cream",
        "ad_id": "1832261218051652",
        "media_type": "IMAGE"
    }
    sample_firmo = {
        "company_name": "Taruj Skincare",
        "primary_contact": {"name": "Taruj"}
    }
    res = generate_free_ugc_pitch(sample_ad, sample_firmo)
    print("Subject:", res["subject_line"])
    print("\nBody:\n", res["cold_email_body"])
