"""Module 5: 300 DPI Upscaler + Multi-Ratio Cropper.

Upscales raw artwork to 300 DPI print resolution using Real-ESRGAN (when GPU/Vulkan
is available) or memory-safe progressive LANCZOS + detail sharpening on CPU, then
centre-crops into 5 standard printable wall art aspect ratios.
"""

from __future__ import annotations

import gc
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageFilter

logger = logging.getLogger("art_engine.upscaler")

ENGINE_ROOT = Path(__file__).resolve().parent.parent
UPSCALED_ROOT = ENGINE_ROOT / "output" / "upscaled"

# Standard printable wall art targets (portrait dimensions @ 300 DPI)
PRINT_RATIOS: dict[str, tuple[int, int]] = {
    "2x3": (4800, 7200),     # 16x24" @ 300 DPI (also scales to 20x30", 24x36")
    "3x4": (4500, 6000),     # 15x20" @ 300 DPI (covers 12x16", 18x24")
    "4x5": (4800, 6000),     # 16x20" @ 300 DPI (covers 8x10", 16x20")
    "11x14": (3300, 4200),   # 11x14" @ 300 DPI
    "iso_a": (4961, 7016),   # ISO A2 @ 300 DPI (1:1.414, prints A1-A5 cleanly)
}


def centre_crop_to_ratio(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Centre-crop image cleanly to match target_w:target_h aspect ratio."""
    img_w, img_h = img.size
    target_ratio = target_w / target_h
    current_ratio = img_w / img_h

    if abs(current_ratio - target_ratio) < 1e-4:
        return img.copy()

    if current_ratio > target_ratio:
        new_w = max(1, int(round(img_h * target_ratio)))
        left = max(0, (img_w - new_w) // 2)
        return img.crop((left, 0, left + new_w, img_h))
    else:
        new_h = max(1, int(round(img_w / target_ratio)))
        top = max(0, (img_h - new_h) // 2)
        return img.crop((0, top, img_w, top + new_h))


def _try_realesrgan(input_path: Path, master_path: Path) -> bool:
    """Attempt Real-ESRGAN NCNN Vulkan binary if present and functional."""
    binary = shutil.which("realesrgan-ncnn-vulkan")
    if not binary:
        candidate = Path("/usr/local/bin/realesrgan/realesrgan-ncnn-vulkan")
        if candidate.exists():
            binary = str(candidate)
    if not binary:
        return False

    try:
        proc = subprocess.run(
            [binary, "-i", str(input_path), "-o", str(master_path), "-n", "realesrgan-x4plus", "-s", "4"],
            capture_output=True,
            text=True,
            timeout=240,
        )
        if proc.returncode == 0 and master_path.exists() and master_path.stat().st_size > 100_000:
            logger.info("Real-ESRGAN NCNN upscaled master image cleanly.")
            return True
        logger.info("Real-ESRGAN unavailable on this host (%s); using CPU detail upscaler.", proc.stderr[:120])
    except Exception as exc:
        logger.info("Skipping Real-ESRGAN (%s); using CPU detail upscaler.", exc)
    return False


def _try_replicate_esrgan(src_path: Path, master_path: Path) -> bool:
    """Attempt 4x GPU neural upscaling via Replicate nightmareai/real-esrgan."""
    from modules import replicate_client

    if not replicate_client.is_replicate_configured():
        return False

    tmp_in = master_path.with_name(f"{master_path.stem}_esrgan_in.jpg")
    try:
        # Cap input max edge <= 1400px to stay safely inside Replicate T4 16GB GPU VRAM
        with Image.open(src_path) as im:
            rgb = im.convert("RGB")
            if max(rgb.size) > 1400:
                rgb.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
            rgb.save(tmp_in, "JPEG", quality=95)
            rgb.close()

        logger.info("Running 4x GPU Real-ESRGAN upscale via Replicate...")
        upscaled_bytes = replicate_client.upscale_with_realesrgan(tmp_in, scale=4)
        if len(upscaled_bytes) < 100_000:
            raise ValueError(f"Unexpectedly small Real-ESRGAN output ({len(upscaled_bytes)} bytes)")
        tmp_out = master_path.with_suffix(".png")
        tmp_out.write_bytes(upscaled_bytes)
        with Image.open(tmp_out) as up_im:
            up_rgb = up_im.convert("RGB")
            up_rgb.save(master_path, "JPEG", quality=96, dpi=(300, 300))
            logger.info("Replicate Real-ESRGAN master created: %dx%d", up_rgb.width, up_rgb.height)
            up_rgb.close()
        tmp_out.unlink(missing_ok=True)
        return True
    except Exception as exc:
        logger.warning("Replicate Real-ESRGAN failed (%s); falling back to CPU upscaler.", exc)
        return False
    finally:
        tmp_in.unlink(missing_ok=True)


def _upscale_master_cpu(src_path: Path, master_path: Path, max_dim: int = 7200) -> None:
    """Progressive 2x LANCZOS upscaling with fast detail enhancement (low RAM for 1-CPU VPS)."""
    with Image.open(src_path) as raw_img:
        img = raw_img.convert("RGB")

    # Apply subtle micro-detail boost at native/intermediate size (~<=2560px) to keep RAM < 200 MB
    if max(img.size) < 2048:
        step_w = min(2048, int(img.width * 2)) if img.width >= img.height else int(2048 * img.width / img.height)
        step_h = min(2048, int(img.height * 2)) if img.height >= img.width else int(2048 * img.height / img.width)
        resized = img.resize((step_w, step_h), Image.Resampling.LANCZOS)
        img.close()
        img = resized

    arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    img.close()
    del img

    enhanced = cv2.detailEnhance(arr, sigma_s=6, sigma_r=0.06)
    blended = cv2.addWeighted(arr, 0.84, enhanced, 0.16, 0)
    del arr, enhanced

    img = Image.fromarray(cv2.cvtColor(blended, cv2.COLOR_BGR2RGB))
    del blended

    # Progressive 2x steps up to print-grade master resolution
    while max(img.size) < max_dim:
        next_w = min(int(img.width * 2), max_dim if img.width >= img.height else int(max_dim * img.width / img.height))
        next_h = min(int(img.height * 2), max_dim if img.height >= img.width else int(max_dim * img.height / img.width))
        if next_w <= img.width and next_h <= img.height:
            break
        resized = img.resize((next_w, next_h), Image.Resampling.LANCZOS)
        img.close()
        img = resized

    img = img.filter(ImageFilter.UnsharpMask(radius=1.0, percent=65, threshold=3))
    img.save(master_path, "JPEG", quality=96, dpi=(300, 300))
    img.close()
    gc.collect()


def process(
    input_path: str | Path,
    job_id: str,
    orientation: str = "portrait",
    output_root: Path | None = None,
    config: dict[str, Any] | None = None,
) -> Path:
    """Upscale raw image and export 5 print-ratio 300 DPI JPEGs in output/upscaled/{job_id}/."""
    src = Path(input_path)
    if not src.exists():
        raise FileNotFoundError(f"Raw image not found: {src}")

    cfg_up = (config or {}).get("upscaling", {})
    backend = str(cfg_up.get("backend", "auto")).lower()
    dpi = int(cfg_up.get("dpi", 300))
    quality = int(cfg_up.get("jpeg_quality", 95))

    job_dir = (Path(output_root) if output_root else UPSCALED_ROOT) / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    master_path = job_dir / f"{job_id}_master.jpg"

    used_esrgan = False
    if backend in ("auto", "realesrgan_cli"):
        used_esrgan = _try_realesrgan(src, master_path)
    if not used_esrgan and backend in ("auto", "replicate"):
        used_esrgan = _try_replicate_esrgan(src, master_path)

    if not used_esrgan:
        _upscale_master_cpu(src, master_path, max_dim=7200)

    is_landscape = str(orientation).lower() == "landscape"

    with Image.open(master_path) as master_img:
        for ratio_key, (port_w, port_h) in PRINT_RATIOS.items():
            target_w, target_h = (port_h, port_w) if is_landscape else (port_w, port_h)
            cropped = centre_crop_to_ratio(master_img, target_w, target_h)
            final_img = cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)
            cropped.close()

            out_file = job_dir / f"{job_id}_{ratio_key}.jpg"
            final_img.save(out_file, "JPEG", quality=quality, dpi=(dpi, dpi), subsampling=0)
            final_img.close()
            del cropped, final_img
            gc.collect()
            logger.info("[%s] Exported %s (%dx%d @ %d DPI) -> %s", job_id, ratio_key, target_w, target_h, dpi, out_file.name)

    # Remove oversized intermediate master once all 5 ratios are written to save VPS disk space
    if master_path.exists():
        master_path.unlink(missing_ok=True)

    return job_dir
