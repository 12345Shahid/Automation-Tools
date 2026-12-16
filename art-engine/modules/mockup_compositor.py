"""Module 6: Mockup Compositor.

Composites generated wall art cleanly onto studio interior frame templates using
OpenCV perspective transformation, aspect-safe centre-fitting, inner-mat ambient
shadowing, and subtle lighting blending.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger("art_engine.mockup_compositor")

ENGINE_ROOT = Path(__file__).resolve().parent.parent
FRAMES_DIR = ENGINE_ROOT / "assets" / "mockup_frames"
MOCKUPS_ROOT = ENGINE_ROOT / "output" / "mockups"

DEFAULT_PREFERRED_FRAMES = ["living_room", "bedroom", "office", "hallway", "gallery_wall"]


def _load_manifest() -> dict[str, Any]:
    manifest_path = FRAMES_DIR / "frames_manifest.json"
    if not manifest_path.exists():
        # Auto-generate clean frame templates on first run if missing
        from tools.generate_mockup_frames import generate_all_frames

        return generate_all_frames()

    with open(manifest_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _choose_best_source_art(upscaled_dir: Path, job_id: str, target_ratio: float) -> Path:
    """Pick the ratio JPEG closest to the mockup frame aperture so art never distorts."""
    candidates = [
        (upscaled_dir / f"{job_id}_4x5.jpg", 0.80),
        (upscaled_dir / f"{job_id}_3x4.jpg", 0.75),
        (upscaled_dir / f"{job_id}_11x14.jpg", 0.7857),
        (upscaled_dir / f"{job_id}_iso_a.jpg", 0.7071),
        (upscaled_dir / f"{job_id}_2x3.jpg", 0.6667),
    ]
    existing = [(p, r) for p, r in candidates if p.exists()]
    if not existing:
        any_jpgs = sorted(upscaled_dir.glob("*.jpg"))
        if not any_jpgs:
            raise FileNotFoundError(f"No JPEG artwork found in {upscaled_dir}")
        return any_jpgs[0]
    best_path, _ = min(existing, key=lambda pair: abs(pair[1] - target_ratio))
    return best_path


def _fit_crop_bgr(art_bgr: np.ndarray, dst_corners: list[list[int]]) -> np.ndarray:
    """Centre-crop artwork to exact aspect ratio of target corners before warping."""
    pts = np.array(dst_corners, dtype=np.float32)
    dst_w = float(np.linalg.norm(pts[1] - pts[0]))
    dst_h = float(np.linalg.norm(pts[3] - pts[0]))
    target_ratio = max(0.1, dst_w / max(dst_h, 1.0))

    h, w = art_bgr.shape[:2]
    current_ratio = w / max(h, 1)

    if abs(current_ratio - target_ratio) > 1e-3:
        if current_ratio > target_ratio:
            new_w = max(1, int(round(h * target_ratio)))
            x0 = (w - new_w) // 2
            art_bgr = art_bgr[:, x0 : x0 + new_w]
        else:
            new_h = max(1, int(round(w / target_ratio)))
            y0 = (h - new_h) // 2
            art_bgr = art_bgr[y0 : y0 + new_h, :]

    # Resize down closer to frame dimensions for crisp anti-aliased OpenCV warp
    target_px_w = max(1, int(round(dst_w * 1.5)))
    target_px_h = max(1, int(round(dst_h * 1.5)))
    return cv2.resize(art_bgr, (target_px_w, target_px_h), interpolation=cv2.INTER_AREA)


def composite_mockup(art_path: Path, frame_path: Path, corners: list[list[int]]) -> np.ndarray:
    """Warp artwork cleanly into frame aperture corners and apply subtle inner mat shadow."""
    art = cv2.imread(str(art_path))
    frame = cv2.imread(str(frame_path))
    if art is None or frame is None:
        raise ValueError(f"Could not read art ({art_path}) or frame ({frame_path})")

    art = _fit_crop_bgr(art, corners)
    h, w = art.shape[:2]
    src_pts = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst_pts = np.float32(corners)

    matrix = cv2.getPerspectiveTransform(src_pts, dst_pts)
    warped = cv2.warpPerspective(art, matrix, (frame.shape[1], frame.shape[0]), flags=cv2.INTER_LANCZOS4)

    # Anti-aliased polygon mask + realistic soft bevel shadow from top/left matboard edge
    mask = np.zeros((frame.shape[0], frame.shape[1]), dtype=np.float32)
    cv2.fillPoly(mask, [np.int32(corners)], 1.0, lineType=cv2.LINE_AA)

    # Slight ambient room tone & warm shadow near top-left frame rabbet
    x1, y1 = int(corners[0][0]), int(corners[0][1])
    x2, y2 = int(corners[2][0]), int(corners[2][1])
    shade = np.ones_like(warped, dtype=np.float32)
    shadow_depth = 14
    for offset in range(shadow_depth):
        factor = 0.80 + 0.20 * (offset / shadow_depth)
        if y1 + offset < y2:
            shade[y1 + offset, x1:x2] *= factor
        if x1 + offset < x2:
            shade[y1:y2, x1 + offset] *= factor

    shaded_warped = np.clip(warped.astype(np.float32) * shade, 0, 255)
    mask_3ch = mask[:, :, None]
    composited = frame.astype(np.float32) * (1.0 - mask_3ch) + shaded_warped * mask_3ch
    return np.clip(composited, 0, 255).astype(np.uint8)


def create_mockups(
    upscaled_dir: str | Path,
    job_id: str,
    count: int = 3,
    output_root: Path | None = None,
) -> Path:
    """Create `count` interior mockup JPEGs for `job_id` inside output/mockups/{job_id}/."""
    manifest = _load_manifest()
    src_dir = Path(upscaled_dir)
    out_dir = (Path(output_root) if output_root else MOCKUPS_ROOT) / job_id
    out_dir.mkdir(parents=True, exist_ok=True)

    frame_keys = [k for k in DEFAULT_PREFERRED_FRAMES if k in manifest][: max(1, count)]
    created: list[Path] = []

    for idx, key in enumerate(frame_keys, start=1):
        spec = manifest[key]
        frame_path = FRAMES_DIR / spec["filename"]
        if not frame_path.exists():
            from tools.generate_mockup_frames import generate_all_frames

            manifest = generate_all_frames()
            spec = manifest[key]
            frame_path = FRAMES_DIR / spec["filename"]

        corners = spec["corners"]
        art_w, art_h = spec.get("art_size", [500, 700])
        source_art = _choose_best_source_art(src_dir, job_id, target_ratio=art_w / max(art_h, 1))
        composited_bgr = composite_mockup(source_art, frame_path, corners)

        out_path = out_dir / f"mockup_{idx}.jpg"
        rgb = cv2.cvtColor(composited_bgr, cv2.COLOR_BGR2RGB)
        pil_out = Image.fromarray(rgb)
        pil_out.save(out_path, "JPEG", quality=92, optimize=True)
        pil_out.close()
        created.append(out_path)
        logger.info("[%s] Created mockup (%s) -> %s", job_id, key, out_path.name)

    return out_dir
