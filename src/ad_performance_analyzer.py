"""
Ad Performance & Creative Flaw Diagnostic Module
Analyzes ad longevity, creative format choices, hook quality, and direct-response flaws.
Generates strategic optimization angles and tailored pitch opportunities.
"""

import json
import logging
import re
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from typing import Any, Dict
from src.ai_provider import call_active_llm

logger = logging.getLogger("ad_performance_analyzer")


def evaluate_longevity_tier(days_running: int) -> Dict[str, str]:
    """Classifies ad based on duration to detect winners vs fatigue."""
    if days_running >= 90:
        return {
            "tier": "Fatigue Danger Zone",
            "risk_level": "High",
            "verdict": f"Running for {days_running} days continuously. This is their historical winning control, but audience burnout and ad fatigue are actively eroding ROAS.",
            "opportunity": "Pitch fresh creative hook variations of their winning angle to reset frequency and drop customer acquisition costs (CAC)."
        }
    elif days_running >= 30:
        return {
            "tier": "Proven Winning Scale",
            "risk_level": "Low",
            "verdict": f"Running for {days_running} days continuously. Verified profitable control creative that is generating the bulk of their revenue.",
            "opportunity": "Pitch high-converting video/retargeting variations to scale budget into new cold audiences."
        }
    elif days_running >= 7:
        return {
            "tier": "Active Mid-Funnel Validation",
            "risk_level": "Medium",
            "verdict": f"Running for {days_running} days. Currently in the optimization phase.",
            "opportunity": "Audit message-match with their landing page and offer split-test creatives."
        }
    else:
        return {
            "tier": "Early Test / Unproven",
            "risk_level": "High",
            "verdict": f"Running for {days_running} days. Brand is testing new offers or early angles.",
            "opportunity": "Identify weaknesses in the initial hook to prevent wasted ad budget before they kill the ad set."
        }


def analyze_ad_creative(ad: Dict[str, Any]) -> Dict[str, Any]:
    """
    Performs full diagnostic audit combining rule-based heuristics and LLM evaluation.
    """
    days = ad.get("days_running", 0)
    longevity = evaluate_longevity_tier(days)
    media_type = ad.get("media_type", "UNKNOWN")
    copy = ad.get("primary_copy", "")
    page_name = ad.get("page_name", "Brand")
    cta = ad.get("cta_text", "Learn More")
    domain = ad.get("destination_domain") or "their site"

    # Rule-based creative format diagnosis
    format_flaws = []
    if media_type == "IMAGE":
        format_flaws.append("Static Image Only: Lacks short-form UGC video proof, which yields 2.5x higher CTR and lower CPMs.")
    if len(copy) > 800:
        format_flaws.append("Wall of Text Copy: Excessive unspaced text on mobile reduces retention and read-through rate.")
    elif len(copy) < 40:
        format_flaws.append("Missing Offer Context: Copy is too sparse to build curiosity or address objections.")

    # Call LLM for deep direct-response diagnosis
    prompt = f"""You are a world-class Direct Response Facebook Ads Creative Director and Media Buyer.
Audit this live Facebook ad for {page_name} and identify its performance bottlenecks and money leaks:

Ad Context:
- Brand: {page_name}
- Destination Domain: {domain}
- Days Active: {days} days ({longevity['tier']})
- Media Format: {media_type}
- CTA Button: {cta}
- Ad Copy:
\"\"\"{copy}\"\"\"

Provide your audit strictly in valid JSON format with these exact keys:
{{
  "hook_score": <number 1 to 10>,
  "hook_critique": "<1-2 sentence critique of the first line hook>",
  "primary_revenue_leak": "<The #1 reason this ad is losing money, burning ad spend, or missing scale>",
  "creative_recommendation": "<Actionable fix: e.g. turn into 35s UGC problem/solution video with kinetic captions>",
  "high_converting_hook_alternative": "<A punchy, viral direct-response alternative hook line specifically for this brand>"
}}
JSON ONLY:"""

    llm_resp = call_active_llm(prompt)
    diagnostic = {}
    try:
        clean_json = llm_resp.strip()
        if "```json" in clean_json:
            clean_json = clean_json.split("```json")[1].split("```")[0].strip()
        elif "```" in clean_json:
            clean_json = clean_json.split("```")[1].split("```")[0].strip()
        
        # Robustly extract JSON object
        json_match = re.search(r"\{.*\}", clean_json, re.DOTALL)
        if json_match:
            clean_json = json_match.group(0)
            
        diagnostic = json.loads(clean_json)
    except Exception as e:
        logger.warning(f"Failed to parse LLM JSON response: {e}. Falling back to default heuristics.")
        diagnostic = {
            "hook_score": 5,
            "hook_critique": "Hook is informative but lacks an emotional pattern interrupt to stop the scroll.",
            "primary_revenue_leak": "Static visual format and feature-first angle instead of customer pain transformation.",
            "creative_recommendation": "Convert the static graphic into a 35s UGC direct-response video with kinetic captions.",
            "high_converting_hook_alternative": f"Stop making this #1 mistake with your {page_name} gear before you buy."
        }

    return {
        "longevity_tier": longevity["tier"],
        "ad_fatigue_verdict": longevity["verdict"],
        "strategic_opportunity": longevity["opportunity"],
        "format_flaws": format_flaws,
        "hook_score": diagnostic.get("hook_score", 6),
        "hook_critique": diagnostic.get("hook_critique", ""),
        "primary_revenue_leak": diagnostic.get("primary_revenue_leak", ""),
        "creative_recommendation": diagnostic.get("creative_recommendation", ""),
        "suggested_new_hook": diagnostic.get("high_converting_hook_alternative", "")
    }


if __name__ == "__main__":
    sample_ad = {
        "page_name": "Nero Clothing",
        "days_running": 4,
        "media_type": "IMAGE",
        "cta_text": "Learn More",
        "destination_domain": "nerofabric.com",
        "primary_copy": "Nero replaces synthetic gym wear with organic cotton and ultra-fine Merino wool for naturally cooler, odor-free training."
    }
    result = analyze_ad_creative(sample_ad)
    print(json.dumps(result, indent=2))
