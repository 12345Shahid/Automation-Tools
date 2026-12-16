"""Lightweight Replicate REST API v1 client (no external SDK required).

Powers:
- Image Generation: black-forest-labs/flux-schnell (~$0.003/image, watermark-free)
- Multimodal Vision QC: google/gemini-2.5-flash (fallback openai/gpt-4o-mini)
- 4x GPU Upscaling: nightmareai/real-esrgan
"""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import time
from pathlib import Path
from typing import Any, Optional

import requests

from modules import gemini_client

logger = logging.getLogger("art_engine.replicate")

API_BASE = "https://api.replicate.com/v1"
REAL_ESRGAN_DEFAULT_VERSION = "b3ef194191d13140337468c916c2c5b96dd0cb06dffc032a022a31807f6a5ea8"
_VERSION_CACHE: dict[str, str] = {}


def is_replicate_configured() -> bool:
    """Return True if REPLICATE_API_TOKEN is set and not a placeholder."""
    return gemini_client.is_real_credential(os.getenv("REPLICATE_API_TOKEN"))


def _auth_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    token = (os.getenv("REPLICATE_API_TOKEN") or "").strip()
    if not token:
        raise RuntimeError("REPLICATE_API_TOKEN is missing")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    if extra:
        headers.update(extra)
    return headers


def file_to_data_uri(image_path: str | Path) -> str:
    """Encode local image file as base64 Data URI accepted by Replicate."""
    path = Path(image_path)
    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "image/jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _resolve_latest_version(model_slug: str) -> str:
    if model_slug in _VERSION_CACHE:
        return _VERSION_CACHE[model_slug]
    if model_slug == "nightmareai/real-esrgan":
        # Known verified version hash avoids an extra lookup, while still upgradeable dynamically
        _VERSION_CACHE[model_slug] = REAL_ESRGAN_DEFAULT_VERSION
        return REAL_ESRGAN_DEFAULT_VERSION

    resp = requests.get(f"{API_BASE}/models/{model_slug}", headers=_auth_headers(), timeout=20)
    resp.raise_for_status()
    vid = ((resp.json().get("latest_version") or {}).get("id") or "").strip()
    if not vid:
        raise RuntimeError(f"No latest_version id found for Replicate model {model_slug}")
    _VERSION_CACHE[model_slug] = vid
    return vid


def run_prediction(
    model_slug: str,
    input_payload: dict[str, Any],
    use_version_endpoint: bool = False,
    timeout: int = 120,
) -> Any:
    """Create a Replicate prediction (with Prefer: wait) and poll until completion."""
    if use_version_endpoint:
        url = f"{API_BASE}/predictions"
        body = {"version": _resolve_latest_version(model_slug), "input": input_payload}
    else:
        url = f"{API_BASE}/models/{model_slug}/predictions"
        body = {"input": input_payload}

    headers = _auth_headers({"Prefer": f"wait={min(60, max(10, timeout))}"})
    resp = requests.post(url, headers=headers, json=body, timeout=min(75, timeout + 10))
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Replicate {model_slug} HTTP {resp.status_code}: {resp.text[:300]}")

    pred = resp.json()
    deadline = time.time() + timeout
    while pred.get("status") in ("starting", "processing") and time.time() < deadline:
        poll_url = (pred.get("urls") or {}).get("get")
        if not poll_url:
            break
        time.sleep(2.0)
        poll_resp = requests.get(poll_url, headers=_auth_headers(), timeout=20)
        poll_resp.raise_for_status()
        pred = poll_resp.json()

    status = pred.get("status")
    if status != "succeeded":
        raise RuntimeError(
            f"Replicate {model_slug} ended with status={status}: {pred.get('error') or 'timeout'}"
        )
    return pred.get("output")


def _extract_text_output(output: Any) -> str:
    if isinstance(output, str):
        return output.strip()
    if isinstance(output, list):
        return "".join(str(part) for part in output).strip()
    return str(output).strip()


def _download_output_bytes(output: Any, timeout: int = 60) -> bytes:
    url = output[0] if isinstance(output, list) and output else output
    if not isinstance(url, str) or not url.startswith("http"):
        raise RuntimeError(f"Unexpected Replicate output URL: {output!r}")
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    return resp.content


def generate_flux_image(
    prompt: str,
    orientation: str = "portrait",
    seed: int | None = None,
    model_slug: str = "black-forest-labs/flux-schnell",
) -> bytes:
    """Generate a high-craft watermark-free image using Replicate FLUX."""
    aspect_ratio = "5:4" if orientation == "landscape" else "4:5"
    payload: dict[str, Any] = {
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "output_format": "jpg",
        "output_quality": 95,
        "megapixels": "1",
        "num_outputs": 1,
        "go_fast": True,
    }
    if seed is not None:
        payload["seed"] = int(seed)
    output = run_prediction(model_slug, payload, use_version_endpoint=False, timeout=90)
    return _download_output_bytes(output, timeout=60)


def run_text_prompt(prompt: str, temperature: float = 0.6) -> Optional[str]:
    """Run text generation via Replicate openai/gpt-4o-mini fallback."""
    if not is_replicate_configured():
        return None
    try:
        output = run_prediction(
            "openai/gpt-4o-mini",
            {
                "prompt": prompt,
                "temperature": temperature,
                "max_completion_tokens": 2048,
            },
            use_version_endpoint=False,
            timeout=60,
        )
        return _extract_text_output(output)
    except Exception as exc:
        logger.warning("Replicate text fallback failed: %s", exc)
        return None


def run_vision_json(prompt: str, image_path: str | Path) -> Optional[dict]:
    """Run multimodal Vision inspection via Replicate openai/gpt-4o-mini (fallback llava-13b)."""
    if not is_replicate_configured():
        return None

    data_uri = file_to_data_uri(image_path)
    try:
        output = run_prediction(
            "openai/gpt-4o-mini",
            {
                "prompt": prompt,
                "image_input": [data_uri],
                "temperature": 0.2,
                "max_completion_tokens": 512,
            },
            use_version_endpoint=False,
            timeout=60,
        )
        text = _extract_text_output(output)
        parsed = gemini_client.extract_json_payload(text)
        if isinstance(parsed, dict):
            parsed.setdefault("provider_model", "openai/gpt-4o-mini")
            return parsed
    except Exception as exc:
        logger.warning("Replicate Vision (openai/gpt-4o-mini) failed: %s", exc)

    try:
        output = run_prediction(
            "yorickvp/llava-13b",
            {
                "prompt": prompt,
                "image": data_uri,
                "temperature": 0.2,
                "max_tokens": 512,
            },
            use_version_endpoint=True,
            timeout=90,
        )
        text = _extract_text_output(output)
        parsed = gemini_client.extract_json_payload(text)
        if isinstance(parsed, dict):
            parsed.setdefault("provider_model", "yorickvp/llava-13b")
            return parsed
    except Exception as exc:
        logger.warning("Replicate Vision (llava-13b) failed: %s", exc)

    return None


def upscale_with_realesrgan(image_path: str | Path, scale: int = 4) -> bytes:
    """Run 4x GPU neural upscaling via Replicate nightmareai/real-esrgan."""
    data_uri = file_to_data_uri(image_path)
    output = run_prediction(
        "nightmareai/real-esrgan",
        {
            "image": data_uri,
            "scale": scale,
            "face_enhance": False,
        },
        use_version_endpoint=True,
        timeout=120,
    )
    return _download_output_bytes(output, timeout=90)
