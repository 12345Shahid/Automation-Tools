"""Module 2: Art Prompt Synthesizer.

Builds structured, print-ready, legally safe image generation prompts and
deterministic job IDs from a niche target.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from modules import gemini_client

logger = logging.getLogger("art_engine.prompt_synthesizer")

ENGINE_ROOT = Path(__file__).resolve().parent.parent

# Mandatory legal & policy safety blocklist — never relax or remove
HARDCODED_NEGATIVE_PROMPT = (
    "cartoon, anime, watermark, text, typography, words, letters, logo, signature, "
    "blurry, low quality, pixelated, distorted frame, mockup border, human, person, "
    "face, child, Disney, Pixar, Marvel, DC, Pokemon, Nintendo, Studio Ghibli, "
    "trademark, copyrighted character, living artist style, Banksy, Andy Warhol, "
    "Basquiat, Jeff Koons, Damien Hirst, violent, explicit, nsfw, weapon"
)

FORBIDDEN_TERMS_RE = re.compile(
    r"\b(disney|pixar|marvel|dc comics|pokemon|nintendo|ghibli|banksy|warhol|"
    r"basquiat|koons|hirst|picasso|dali|kaws|nike|adidas|coca-cola|barbie|"
    r"mickey|harry potter|star wars|trending on artstation)\b",
    re.IGNORECASE,
)

OFFLINE_PROMPT_TEMPLATES = {
    "Misty Countryside": {
        "subject": "Tranquil misty countryside valley at dawn with winding stone brook, distant rustic stone cottage and ancient oak trees",
        "palette": "warm golden ochre, soft dove grey mist, sage meadow green, burnt umber",
        "composition": "rule of thirds landscape focal vista, balanced atmospheric depth foreground to horizon",
        "mood": "peaceful, timeless, nostalgic heirloom serenity",
        "technical_quality": "museum-grade visible oil impasto brushwork, subtle linen canvas texture, rich chiaroscuro lighting, full-bleed unframed artwork",
    },
    "Vintage Christmas": {
        "subject": "Snow-blanketed evergreen pine woodland at twilight glowing warmly beside a lantern-lit timber cabin",
        "palette": "deep pine forest green, antique crimson berry, warm candle amber, soft ivory snow",
        "composition": "symmetrical layered depth with snow-laden pine boughs framing warm lantern glow",
        "mood": "cozy holiday warmth, classic storybook nostalgia",
        "technical_quality": "archival vintage oil painting finish, soft oil glaze texture, fine painterly detail, full-bleed borderless print",
    },
    "Japanese Zen Garden": {
        "subject": "Serene kyoto mossy stone garden with raked sand ripples, weathered lantern and cascading maple branches over still koi pond",
        "palette": "moss jade, warm mineral taupe, soft mist ivory, muted autumn vermilion accent",
        "composition": "minimalist asymmetric ma negative space harmony",
        "mood": "meditative, calm, contemplative elegance",
        "technical_quality": "traditional sumi-e ink wash and mineral watercolor on cold-press washi paper grain, museum fine art",
    },
}


def next_job_id(
    niche_name: str,
    raw_dir: Path | None = None,
    now: datetime | None = None,
    sequence_override: int | None = None,
) -> str:
    """Create unique job_id: YYYYMMDD_{slug}_{seq:03d}."""
    now = now or datetime.now()
    raw_dir = raw_dir or (ENGINE_ROOT / "output" / "raw")
    slug = re.sub(r"[^a-z0-9]+", "_", niche_name.lower()).strip("_") or "artwork"
    prefix = f"{now.strftime('%Y%m%d')}_{slug}_"

    if sequence_override is not None:
        return f"{prefix}{sequence_override:03d}"

    seq = 1
    if raw_dir.exists():
        existing = []
        for path in raw_dir.glob(f"{prefix}*.jpg"):
            tail = path.stem.replace(prefix, "", 1)
            if tail.isdigit():
                existing.append(int(tail))
        if existing:
            seq = max(existing) + 1
    return f"{prefix}{seq:03d}"


def _sanitize_prompt_text(text: str) -> str:
    cleaned = FORBIDDEN_TERMS_RE.sub("", text or "")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.")
    return cleaned


def _build_offline_components(niche: str, style: str, orientation: str) -> dict[str, str]:
    preset = OFFLINE_PROMPT_TEMPLATES.get(niche)
    if preset:
        comp = dict(preset)
    else:
        comp = {
            "subject": f"Fine art decorative wall print depicting {niche.lower()}, rich natural focal detail and serene atmosphere",
            "palette": "refined muted earth tones, warm antique ivory, sage olive, subtle amber highlights",
            "composition": f"{orientation} gallery wall art composition, clean rule of thirds balance with generous breathing room",
            "mood": "calm, upscale interior elegance, timeless collector appeal",
            "technical_quality": f"authentic {style} execution, gallery archival surface texture, crisp tonal depth, edge-to-edge full-bleed art without frame",
        }
    comp["art_style"] = style
    comp["print_format"] = f"{orientation} fine art wall print, no border, no frame, no wall mockup"
    return comp


def build_prompt(
    niche_dict: dict[str, Any],
    raw_dir: Path | None = None,
    sequence_override: int | None = None,
) -> dict[str, Any]:
    """Convert a niche dict into a complete structured generation prompt dict."""
    niche = str(niche_dict.get("niche") or "Misty Countryside").strip()
    style = str(niche_dict.get("style") or "antique oil painting").strip()
    orientation = str(niche_dict.get("orientation") or "portrait").strip().lower()
    if orientation not in ("portrait", "landscape"):
        orientation = "portrait"

    job_id = next_job_id(niche, raw_dir=raw_dir, sequence_override=sequence_override)

    llm_prompt = (
        f"You are an expert fine art director designing printable wall art that sells on Adobe Stock, Freepik, and Creative Fabrica.\n"
        f"Create a richly detailed text-to-image prompt for:\n"
        f"- Niche: {niche}\n"
        f"- Art Style: {style}\n"
        f"- Print Orientation: {orientation} (full-bleed edge-to-edge art; NO picture frame, NO wall mockup, NO text, NO people/faces)\n\n"
        f"LEGAL SAFETY: NEVER mention Disney, Pixar, Marvel, trademarks, brands, or any living artist's name.\n\n"
        f"Reply ONLY as valid JSON with these exact keys:\n"
        f'{{\n'
        f'  "subject": "<detailed concrete scene description>",\n'
        f'  "art_style": "{style}",\n'
        f'  "palette": "<3-4 specific harmonious colors>",\n'
        f'  "composition": "<framing & focal structure for {orientation} wall print>",\n'
        f'  "mood": "<emotional tone>",\n'
        f'  "technical_quality": "<medium texture, brushwork/paper grain, lighting, edge-to-edge unframed fine art>",\n'
        f'  "print_format": "{orientation} full-bleed wall art print"\n'
        f'}}'
    )

    components: dict[str, str] | None = None
    raw_reply = gemini_client.generate_text(llm_prompt, temperature=0.75, require_json=True)
    if raw_reply:
        try:
            parsed = gemini_client.extract_json_payload(raw_reply)
            if isinstance(parsed, dict) and parsed.get("subject"):
                components = {
                    "subject": _sanitize_prompt_text(str(parsed.get("subject", ""))),
                    "art_style": _sanitize_prompt_text(str(parsed.get("art_style") or style)),
                    "palette": _sanitize_prompt_text(str(parsed.get("palette", "warm muted gallery tones"))),
                    "composition": _sanitize_prompt_text(str(parsed.get("composition", f"{orientation} rule of thirds"))),
                    "mood": _sanitize_prompt_text(str(parsed.get("mood", "calm refined atmosphere"))),
                    "technical_quality": _sanitize_prompt_text(
                        str(parsed.get("technical_quality", "museum fine art texture, full-bleed unframed artwork"))
                    ),
                    "print_format": f"{orientation} full-bleed fine art wall print, no frame, no border",
                }
        except Exception as exc:
            logger.warning("Prompt synthesizer Gemini parse error (%s); using offline template.", exc)

    if not components or not components.get("subject"):
        components = _build_offline_components(niche, style, orientation)

    positive_prompt = _sanitize_prompt_text(
        f"{components['subject']}, {components['art_style']}, "
        f"color palette of {components['palette']}, "
        f"{components['composition']}, {components['mood']} mood, "
        f"{components['technical_quality']}, edge to edge borderless illustration"
    )

    return {
        "job_id": job_id,
        "niche": niche,
        "style": style,
        "orientation": orientation,
        "components": components,
        "positive_prompt": positive_prompt,
        "negative_prompt": HARDCODED_NEGATIVE_PROMPT,
    }
