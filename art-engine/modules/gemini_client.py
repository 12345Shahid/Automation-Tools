"""Unified LLM & Vision client supporting Gemini, Dahl Inference (free), and Replicate.

Text Priority (minimizes spend, $0 first):
1. Google AI Studio GEMINI_API_KEY (if real key configured)
2. Dahl Inference DAHL_API_KEY (free OpenAI-compatible DeepSeek-V4 / MiniMax / GLM)
3. Replicate REPLICATE_API_TOKEN (google/gemini-2.5-flash text fallback)

Vision Priority:
1. Google AI Studio GEMINI_API_KEY (if real key configured)
2. Replicate REPLICATE_API_TOKEN (google/gemini-2.5-flash -> openai/gpt-4o-mini)
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv

logger = logging.getLogger("art_engine.gemini")

ENGINE_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ENGINE_ROOT / ".env"

PLACEHOLDER_FRAGMENTS = (
    "your_",
    "placeholder",
    "changeme",
    "@example.com",
    "replace_me",
)

DEFAULT_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
]

DAHL_DEFAULT_MODELS = [
    "deepseek-ai/DeepSeek-V4-Flash-0731",
    "MiniMaxAI/MiniMax-M2.7",
    "zai-org/GLM-5.3-Flash",
]


def load_engine_env() -> None:
    """Load art-engine/.env first, falling back to repository root .env."""
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=False)
    root_env = ENGINE_ROOT.parent / ".env"
    if root_env.exists():
        load_dotenv(root_env, override=False)


load_engine_env()


def is_real_credential(value: Optional[str]) -> bool:
    """Return True if a credential value is present and not a placeholder."""
    if not value:
        return False
    cleaned = value.strip()
    if not cleaned or len(cleaned) < 4:
        return False
    lowered = cleaned.lower()
    return not any(frag in lowered for frag in PLACEHOLDER_FRAGMENTS)


def is_gemini_configured() -> bool:
    """Return True if GEMINI_API_KEY is configured with a non-placeholder value."""
    return is_real_credential(os.getenv("GEMINI_API_KEY"))


def is_dahl_configured() -> bool:
    """Return True if DAHL_API_KEY is configured with a non-placeholder value."""
    return is_real_credential(os.getenv("DAHL_API_KEY"))


def get_gemini_models() -> list[str]:
    """Return ordered list of Gemini Flash models to try."""
    configured = (os.getenv("GEMINI_MODEL") or "").strip()
    models = []
    if configured:
        models.append(configured)
    for m in DEFAULT_MODELS:
        if m not in models:
            models.append(m)
    return models


def _strip_think_blocks(raw_text: str) -> str:
    text = re.sub(r"<think>[\s\S]*?</think>", "", raw_text or "", flags=re.IGNORECASE).strip()
    if "<think>" in text.lower():
        # Handle unclosed <think> if model spent budget before closing
        idx_obj = text.find("{")
        idx_arr = text.find("[")
        candidates = [i for i in (idx_obj, idx_arr) if i != -1]
        if candidates:
            text = text[min(candidates) :]
    return text.strip()


def extract_json_payload(raw_text: str) -> Any:
    """Parse JSON object or array from an LLM response, stripping markdown & <think> blocks."""
    text = _strip_think_blocks(raw_text)
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    obj_start = text.find("{")
    arr_start = text.find("[")
    starts = [idx for idx in (obj_start, arr_start) if idx != -1]
    if starts:
        start = min(starts)
        opener = text[start]
        closer = "}" if opener == "{" else "]"
        end = text.rfind(closer)
        if end > start:
            return json.loads(text[start : end + 1])

    raise ValueError(f"Could not extract valid JSON from LLM response: {text[:240]}")


def _call_dahl_text(prompt: str, temperature: float = 0.7, require_json: bool = False) -> Optional[str]:
    """Call free Dahl OpenAI-compatible inference API with fast timeout & JSON validation."""
    if not is_dahl_configured():
        return None

    base_url = (os.getenv("DAHL_BASE_URL") or "https://inference.dahl.global/v1").strip().rstrip("/")
    api_key = os.getenv("DAHL_API_KEY", "").strip()
    configured_model = (os.getenv("DAHL_MODEL") or "deepseek-ai/DeepSeek-V4-Flash-0731").strip()

    # Keep failover tight (primary + 1 fallback at 14s) so congested endpoints fail over quickly
    models_to_try = [configured_model]
    if configured_model != "zai-org/GLM-5.3-Flash":
        models_to_try.append("zai-org/GLM-5.3-Flash")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    for model_name in models_to_try:
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": "Respond concisely with exact requested output. No <think> commentary."},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": 2200,
            "thinking": {"type": "disabled"},
        }
        try:
            resp = requests.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=14)
            if resp.status_code == 200:
                data = resp.json()
                choices = data.get("choices") or []
                if choices:
                    content = _strip_think_blocks(((choices[0].get("message") or {}).get("content") or ""))
                    if content:
                        if require_json:
                            try:
                                extract_json_payload(content)
                            except ValueError:
                                logger.debug("Dahl LLM (%s) returned incomplete JSON; failing over.", model_name)
                                continue
                        logger.debug("Dahl LLM (%s) succeeded (%d chars).", model_name, len(content))
                        return content
            logger.debug("Dahl LLM %s HTTP %s: %s", model_name, resp.status_code, resp.text[:160])
        except Exception as exc:
            logger.debug("Dahl LLM %s error: %s", model_name, exc)

    logger.info("Dahl text unavailable or non-JSON; failing over to Replicate/template fallback.")
    return None


def _call_gemini_text(prompt: str, temperature: float = 0.7) -> Optional[str]:
    if not is_gemini_configured():
        return None

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        logger.warning("google-genai package not installed: %s", exc)
        return None

    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", "").strip())
    last_error: Optional[Exception] = None

    for model_name in get_gemini_models():
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=temperature),
            )
            if response and response.text:
                return response.text.strip()
        except Exception as exc:
            last_error = exc
            logger.debug("Gemini text call failed for %s: %s", model_name, exc)

    if last_error:
        logger.warning("All Gemini text models failed (%s); falling back.", last_error)
    return None


def generate_text(prompt: str, temperature: float = 0.7, require_json: bool = False) -> Optional[str]:
    """Generate text via Gemini direct -> Dahl (free) -> Replicate fallback."""
    reply = _call_gemini_text(prompt, temperature=temperature)
    if reply:
        if not require_json:
            return reply
        try:
            extract_json_payload(reply)
            return reply
        except ValueError:
            logger.debug("Gemini text returned non-JSON; trying fallback.")

    reply = _call_dahl_text(prompt, temperature=temperature, require_json=require_json)
    if reply:
        return reply

    from modules import replicate_client

    return replicate_client.run_text_prompt(prompt, temperature=temperature)


def generate_vision_json(prompt: str, image_path: str | Path) -> Optional[dict]:
    """Analyze image + prompt via Gemini Vision direct or Replicate Vision fallback."""
    if is_gemini_configured():
        try:
            from google import genai
            from PIL import Image

            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", "").strip())
            with Image.open(image_path) as img:
                img_copy = img.copy()

            try:
                for model_name in get_gemini_models():
                    try:
                        response = client.models.generate_content(
                            model=model_name,
                            contents=[prompt, img_copy],
                        )
                        if response and response.text:
                            parsed = extract_json_payload(response.text)
                            if isinstance(parsed, dict):
                                parsed.setdefault("provider_model", model_name)
                                return parsed
                    except Exception as exc:
                        logger.debug("Gemini vision call failed for %s: %s", model_name, exc)
            finally:
                img_copy.close()
        except Exception as exc:
            logger.warning("Gemini Vision failed (%s); trying Replicate Vision.", exc)

    from modules import replicate_client

    return replicate_client.run_vision_json(prompt, image_path)
