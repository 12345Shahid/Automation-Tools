"""
Ad Pitch & Outreach Synthesis Module
Generates high-converting, personalized cold email and WhatsApp/Instagram messages.
Implements the exact 'Free First UGC Video Offer' (Diptimai Sahoo Playbook)
with the user's active Google Drive portfolio folder.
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

DEFAULT_PORTFOLIO_URL = "https://drive.google.com/drive/folders/1rMVB4Kl3ezgsrIUoAt7JjZQDHTnpveVA?usp=drive_link"


def generate_free_ugc_pitch(
    ad: Dict[str, Any],
    firmographics: Dict[str, Any],
    portfolio_url: str = DEFAULT_PORTFOLIO_URL
) -> Dict[str, Any]:
    """
    Synthesizes the exact Diptimai Sahoo 'Free First UGC Video' pitch with the verified Drive portfolio link.
    """
    company = firmographics.get("company_name") or ad.get("page_name") or "your brand"
    product = ad.get("product_name") or f"{company} products"
    contact = firmographics.get("primary_contact", {})
    
    first_name = "Team"
    if contact.get("name"):
        parts = contact["name"].split()
        if parts:
            first_name = parts[0]
            
    sender_name = os.getenv("SENDER_NAME", "Shahid Hasan")

    # The exact Diptimai Sahoo high-converting email template
    subject_line = f"Quick video idea for {company}'s {product}"
    email_body = f"""Hi {company} Team,

We create AI-powered UGC video ads that help brands showcase their products through engaging, realistic content.

Here's a sample of our work:
👉 {portfolio_url}

We'd love to create one AI UGC video for your brand completely free. If you like the final result, you can pay for it — no upfront commitment.

Would you be open to trying this for your brand?

Looking forward to hearing from you!

Best regards,
{sender_name}
AI UGC Video Creator"""

    # The exact Diptimai Sahoo Instagram DM template
    instagram_message = f"""Hey! 👋 We create AI-powered UGC ads for brands to showcase their products through engaging, realistic videos.

Here’s a sample of our work: {portfolio_url}

We’d love to create one video for your brand for FREE. If you like the final result, you can pay us for it — no upfront commitment!

Would you be open to trying one? 😊"""

    return {
        "subject_line": subject_line,
        "cold_email_body": email_body,
        "instagram_message": instagram_message,
        "whatsapp_message": instagram_message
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
    print("\nInstagram DM:\n", res["instagram_message"])
