"""Module 4: Vision QC Gate.

Scores generated wall art 1-10 using Gemini Vision API (primary) and falls back
to a deterministic OpenCV/Pillow image quality analyzer if Gemini is unconfigured.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from modules import gemini_client

logger = logging.getLogger("art_engine.vision_qc")


def _local_cv_quality_check(image_path: str | Path, min_score: int = 7) -> dict[str, Any]:
    """Deterministic OpenCV fallback checking sharpness, contrast, clipping, and color richness."""
    img = cv2.imread(str(image_path))
    if img is None:
        return {
            "score": 1,
            "pass": False,
            "feedback": "Unreadable or corrupted image file.",
            "source": "local_cv_heuristic",
        }

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast = float(np.std(gray))
    mean_lum = float(np.mean(gray))
    mean_sat = float(np.mean(hsv[:, :, 1]))
    extreme_black = float(np.mean(gray < 5))
    extreme_white = float(np.mean(gray > 252))

    # Reject completely flat, blank, or corrupted images immediately
    if min(w, h) < 512 or contrast < 12.0 or lap_var < 12.0:
        return {
            "score": 3,
            "pass": False,
            "feedback": (
                f"Low visual detail or resolution ({w}x{h}, contrast={contrast:.1f}, "
                f"sharpness={lap_var:.1f})."
            ),
            "source": "local_cv_heuristic",
        }

    score = 6.0
    if lap_var >= 45.0:
        score += 1.5
    elif lap_var >= 20.0:
        score += 0.8

    if 28.0 <= contrast <= 90.0:
        score += 1.2
    elif contrast > 18.0:
        score += 0.6

    if 35.0 <= mean_lum <= 220.0:
        score += 0.8

    if mean_sat >= 18.0:
        score += 0.5

    if extreme_black > 0.35 or extreme_white > 0.35:
        score -= 2.0

    final_score = max(1, min(10, round(score)))
    passed = final_score >= min_score
    return {
        "score": final_score,
        "pass": passed,
        "feedback": (
            f"Local CV QC: {w}x{h}, sharpness={lap_var:.1f}, contrast={contrast:.1f}, "
            f"saturation={mean_sat:.1f} (Gemini Vision pending real API key)."
        ),
        "source": "local_cv_heuristic",
    }


def check_image(
    image_path: str | Path,
    prompt_dict: dict[str, Any],
    min_score: int = 7,
) -> dict[str, Any]:
    """Assess image quality on 1-10 scale. Returns score, pass bool, feedback, source."""
    path = Path(image_path)
    if not path.exists():
        return {"score": 1, "pass": False, "feedback": "Image file does not exist.", "source": "validation"}

    try:
        with Image.open(path) as im:
            im.verify()
    except Exception as exc:
        return {"score": 1, "pass": False, "feedback": f"Invalid JPEG image: {exc}", "source": "validation"}

    qc_prompt = (
        f"You are a senior art director inspecting AI-generated wall art for commercial stock "
        f"marketplaces (Adobe Stock, Freepik, Creative Fabrica).\n\n"
        f"Intended Niche: {prompt_dict.get('niche', '')}\n"
        f"Intended Style: {prompt_dict.get('style', '')}\n\n"
        f"Score this image strictly from 1 to 10 across:\n"
        f"1. Composition balance and focal clarity\n"
        f"2. Color harmony and interior decor appeal\n"
        f"3. Absence of AI glitches, watermarks, text artifacts, or distorted geometry\n"
        f"4. Detail sharpness suitable for large-format wall printing\n"
        f"5. Match to intended niche and painterly/artistic style\n\n"
        f'Reply ONLY with valid JSON: {{"score": <integer 1-10>, "pass": <true if score >= {min_score} else false>, '
        f'"feedback": "<one concise sentence>"}}'
    )

    gemini_result = gemini_client.generate_vision_json(qc_prompt, path)
    if gemini_result and "score" in gemini_result:
        try:
            score = max(1, min(10, int(gemini_result["score"])))
            passed = bool(score >= min_score)
            feedback = str(gemini_result.get("feedback") or "Evaluated by Vision AI.").strip()
            provider_tag = str(gemini_result.get("provider_model") or "gemini_vision")
            return {
                "score": score,
                "pass": passed,
                "feedback": feedback,
                "source": f"vision_ai:{provider_tag}",
            }
        except (TypeError, ValueError) as exc:
            logger.warning("Malformed score from Gemini Vision (%s); falling back to local CV.", exc)

    return _local_cv_quality_check(path, min_score=min_score)
