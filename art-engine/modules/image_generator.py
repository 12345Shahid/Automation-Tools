"""Module 3: Image Generation Worker.

Generates high-resolution artwork using Pollinations.ai (primary, $0 free) with
smart 45s rate-limit tracking, 503 retry backoff + prompt compaction, optional
authenticated gen.pollinations.ai support, and HuggingFace Inference fallback.
"""

from __future__ import annotations

import logging
import os
import random
import time
import urllib.parse
from pathlib import Path
from typing import Any

import requests
from PIL import Image

from modules import gemini_client

logger = logging.getLogger("art_engine.image_generator")

ENGINE_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ENGINE_ROOT / "output" / "raw"

# Updated ONLY on 200 OK or explicit 402 FREE_LIMIT so 503 retries use short Retry-After
_LAST_SUCCESS_OR_LIMIT_TS: float = 0.0
_DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)


def _respect_pollinations_cooldown(cooldown_seconds: float) -> None:
    if _LAST_SUCCESS_OR_LIMIT_TS <= 0 or cooldown_seconds <= 0:
        return
    elapsed = time.time() - _LAST_SUCCESS_OR_LIMIT_TS
    remaining = cooldown_seconds - elapsed
    if remaining > 0:
        logger.info("Pollinations rate-limit spacing: waiting %.1fs...", remaining)
        time.sleep(remaining)


def _compact_prompt(prompt: str, max_len: int = 240) -> str:
    if len(prompt) <= max_len:
        return prompt
    clipped = prompt[:max_len].rsplit(",", 1)[0].strip()
    return clipped if len(clipped) >= 60 else prompt[:max_len].rsplit(" ", 1)[0].strip()


def _save_and_verify_jpeg(
    raw_bytes: bytes,
    dest_path: Path,
    min_bytes: int = 15_000,
    trim_bottom_pct: float = 0.0,
) -> str:
    if len(raw_bytes) < min_bytes:
        raise ValueError(f"Image payload too small ({len(raw_bytes)} bytes < {min_bytes})")

    temp_path = dest_path.with_suffix(".tmp")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(temp_path, "wb") as fh:
        fh.write(raw_bytes)

    try:
        with Image.open(temp_path) as img:
            img.verify()
        with Image.open(temp_path) as img:
            width, height = img.size
            if min(width, height) < 512:
                raise ValueError(f"Generated image resolution too small: {width}x{height}")
            rgb = img.convert("RGB")
            if trim_bottom_pct > 0.0:
                crop_h = int(round(height * (1.0 - trim_bottom_pct)))
                if crop_h >= 480:
                    trimmed = rgb.crop((0, 0, width, crop_h))
                    rgb.close()
                    rgb = trimmed
            rgb.save(dest_path, "JPEG", quality=95)
            rgb.close()
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)

    return str(dest_path)


def _generate_via_replicate(
    prompt_dict: dict[str, Any],
    dest_path: Path,
    model_slug: str,
    seed: int | None = None,
) -> str:
    from modules import replicate_client

    job_id = prompt_dict["job_id"]
    orientation = str(prompt_dict.get("orientation") or "portrait").lower()
    use_seed = seed if seed is not None else random.randint(1000, 999999)
    logger.info(
        "[%s] Generating watermark-free art via Replicate (%s, %s, seed=%d)...",
        job_id,
        model_slug,
        orientation,
        use_seed,
    )
    img_bytes = replicate_client.generate_flux_image(
        prompt=prompt_dict["positive_prompt"],
        orientation=orientation,
        seed=use_seed,
        model_slug=model_slug,
    )
    saved = _save_and_verify_jpeg(img_bytes, dest_path, trim_bottom_pct=0.0)
    logger.info("[%s] Saved Replicate artwork -> %s (%d bytes)", job_id, saved, len(img_bytes))
    return saved


def _call_pollinations(
    prompt: str,
    width: int,
    height: int,
    model: str | None,
    seed: int,
    timeout: int,
    cooldown_seconds: float,
) -> tuple[bytes, int, dict[str, str]]:
    global _LAST_SUCCESS_OR_LIMIT_TS

    _respect_pollinations_cooldown(cooldown_seconds)
    encoded = urllib.parse.quote(prompt, safe="")
    api_key = (os.getenv("POLLINATIONS_API_KEY") or "").strip()
    has_key = gemini_client.is_real_credential(api_key)

    params = [f"width={width}", f"height={height}", f"seed={seed}", "nologo=true"]
    if model:
        params.append(f"model={urllib.parse.quote(model)}")

    base = "https://gen.pollinations.ai/image" if has_key else "https://image.pollinations.ai/prompt"
    url = f"{base}/{encoded}?{'&'.join(params)}"

    headers = {"User-Agent": _DEFAULT_UA}
    if has_key:
        headers["Authorization"] = f"Bearer {api_key}"

    resp = requests.get(url, headers=headers, timeout=timeout)
    if resp.status_code in (200, 402):
        _LAST_SUCCESS_OR_LIMIT_TS = time.time()
    return resp.content, resp.status_code, dict(resp.headers)


def _call_huggingface(prompt: str, timeout: int = 90) -> bytes:
    token = (os.getenv("HUGGINGFACE_TOKEN") or "").strip()
    if not gemini_client.is_real_credential(token):
        raise RuntimeError("HUGGINGFACE_TOKEN is not configured")

    endpoints = [
        "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-dev",
        "https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-dev",
    ]
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {"inputs": prompt}
    last_err: Exception | None = None
    for endpoint in endpoints:
        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=timeout)
            if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image/"):
                return resp.content
            last_err = RuntimeError(f"HF HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"HuggingFace inference failed: {last_err}")


def generate_image(
    prompt_dict: dict[str, Any],
    output_dir: Path | None = None,
    config: dict[str, Any] | None = None,
    seed: int | None = None,
) -> str:
    """Generate and validate a raw JPEG image for `prompt_dict`, saving to output/raw/."""
    cfg_gen = (config or {}).get("image_generation", {})
    orientation = str(prompt_dict.get("orientation") or "portrait").lower()

    if orientation == "landscape":
        width = int(cfg_gen.get("raw_width_landscape", 1280))
        height = int(cfg_gen.get("raw_height_landscape", 1024))
    else:
        width = int(cfg_gen.get("raw_width_portrait", 1024))
        height = int(cfg_gen.get("raw_height_portrait", 1280))

    configured_model = str(cfg_gen.get("pollinations_model", "flux"))
    cooldown = float(cfg_gen.get("pollinations_cooldown_seconds", 46))
    timeout = int(cfg_gen.get("timeout_seconds", 75))
    has_poll_key = gemini_client.is_real_credential(os.getenv("POLLINATIONS_API_KEY"))
    if has_poll_key:
        cooldown = 1.0
    # Unauthenticated Pollinations Classic API appends a ~4% bottom-right logo badge; trim bottom 7.5% cleanly.
    trim_pct = 0.0 if has_poll_key else 0.075

    job_id = prompt_dict["job_id"]
    out_dir = Path(output_dir) if output_dir else RAW_DIR
    dest_path = out_dir / f"{job_id}.jpg"
    primary_provider = str(cfg_gen.get("primary_provider", "auto")).lower()
    replicate_model = str(cfg_gen.get("replicate_model", "black-forest-labs/flux-schnell"))

    # Prefer Replicate FLUX when configured & primary is auto/replicate (crisp, zero-watermark, reliable)
    from modules import replicate_client

    if primary_provider in ("auto", "replicate") and replicate_client.is_replicate_configured():
        try:
            return _generate_via_replicate(prompt_dict, dest_path, model_slug=replicate_model, seed=seed)
        except Exception as rep_exc:
            logger.warning("[%s] Replicate image generation failed (%s); falling back to Pollinations...", job_id, rep_exc)

    full_prompt = prompt_dict["positive_prompt"]
    short_prompt = _compact_prompt(full_prompt, max_len=240)

    # Attempt ladder: configured model -> Pollinations auto-routed -> sana -> turbo
    attempt_plan: list[tuple[str, str | None]] = [
        (full_prompt, configured_model),
        (short_prompt, None),
        (short_prompt, "sana"),
        (short_prompt, "turbo"),
    ]

    last_error: Exception | None = None
    for idx, (prompt_variant, model_variant) in enumerate(attempt_plan, start=1):
        attempt_seed = seed if (seed is not None and idx == 1) else random.randint(1000, 999999)
        try:
            logger.info(
                "[%s] Generating image via Pollinations (model=%s, %dx%d, attempt %d/%d, seed=%d)...",
                job_id,
                model_variant or "auto",
                width,
                height,
                idx,
                len(attempt_plan),
                attempt_seed,
            )
            content, status, resp_headers = _call_pollinations(
                prompt=prompt_variant,
                width=width,
                height=height,
                model=model_variant,
                seed=attempt_seed,
                timeout=timeout,
                cooldown_seconds=cooldown,
            )
            ctype = resp_headers.get("Content-Type", resp_headers.get("content-type", "")).lower()

            if status in (402, 429, 503):
                retry_after = float(
                    resp_headers.get("Retry-After")
                    or resp_headers.get("retry-after")
                    or (46 if status == 402 else 11)
                )
                wait_for = min(max(retry_after + 1.5, 10.0), 60.0)
                logger.warning(
                    "[%s] Pollinations HTTP %d. Waiting %.1fs before retry...",
                    job_id,
                    status,
                    wait_for,
                )
                last_error = RuntimeError(f"Pollinations HTTP {status}")
                if idx < len(attempt_plan):
                    time.sleep(wait_for)
                continue

            if status != 200 or ("json" in ctype or "html" in ctype or "text" in ctype):
                snippet = content[:200].decode("utf-8", errors="ignore")
                last_error = RuntimeError(f"Pollinations error HTTP {status} ({ctype}): {snippet}")
                logger.warning("[%s] %s", job_id, last_error)
                if idx < len(attempt_plan):
                    time.sleep(10)
                continue

            saved = _save_and_verify_jpeg(content, dest_path, trim_bottom_pct=trim_pct)
            logger.info("[%s] Saved raw artwork -> %s (%d bytes)", job_id, saved, len(content))
            return saved

        except Exception as exc:
            last_error = exc
            logger.warning("[%s] Pollinations attempt %d failed: %s", job_id, idx, exc)
            if idx < len(attempt_plan):
                time.sleep(10)

    if gemini_client.is_real_credential(os.getenv("HUGGINGFACE_TOKEN")):
        try:
            logger.info("[%s] Switching to HuggingFace FLUX fallback...", job_id)
            hf_bytes = _call_huggingface(full_prompt, timeout=max(timeout, 90))
            saved = _save_and_verify_jpeg(hf_bytes, dest_path)
            logger.info("[%s] Saved fallback artwork -> %s", job_id, saved)
            return saved
        except Exception as hf_exc:
            last_error = hf_exc
            logger.error("[%s] HuggingFace fallback failed: %s", job_id, hf_exc)

    raise RuntimeError(f"Image generation failed for {job_id} after all retries: {last_error}")
