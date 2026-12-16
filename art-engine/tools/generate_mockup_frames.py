"""Generate 5 high-craft interior frame mockup templates for Module 6.

Creates studio interior wall scenes with mitered picture frames, realistic wall
lighting gradients, subtle foliage/ambient shadows, and exact matboard corner
coordinates saved in assets/mockup_frames/frames_manifest.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ENGINE_ROOT = Path(__file__).resolve().parent.parent
FRAMES_DIR = ENGINE_ROOT / "assets" / "mockup_frames"

CANVAS_W, CANVAS_H = 1800, 1400


def _make_wall_background(
    top_rgb: tuple[int, int, int],
    bottom_rgb: tuple[int, int, int],
    sunbeam_left: bool = True,
    texture_strength: float = 3.2,
    seed: int = 42,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y = np.linspace(0.0, 1.0, CANVAS_H, dtype=np.float32)[:, None, None]
    top = np.array(top_rgb, dtype=np.float32)[None, None, :]
    bottom = np.array(bottom_rgb, dtype=np.float32)[None, None, :]
    wall = top * (1.0 - y) + bottom * y
    wall = np.broadcast_to(wall, (CANVAS_H, CANVAS_W, 3)).copy()

    # Soft directional sunlight wash
    x = np.linspace(0.0, 1.0, CANVAS_W, dtype=np.float32)[None, :]
    yy = np.linspace(0.0, 1.0, CANVAS_H, dtype=np.float32)[:, None]
    if sunbeam_left:
        beam = np.exp(-((0.55 * yy - x + 0.15) ** 2) / 0.18) * 14.0
    else:
        beam = np.exp(-((x - 0.5) ** 2) / 0.12) * (1.0 - yy * 0.65) * 18.0
    wall += beam[:, :, None]

    # Gentle limewash plaster micro-texture
    noise = rng.normal(0.0, texture_strength, size=(CANVAS_H, CANVAS_W, 1)).astype(np.float32)
    noise = cv2.GaussianBlur(noise, (5, 5), 1.2)[:, :, None]
    wall = np.clip(wall + noise, 0, 255).astype(np.uint8)
    return wall


def _add_leaf_shadow(img_rgb: np.ndarray, origin: tuple[int, int], seed: int = 7) -> np.ndarray:
    """Blend subtle botanical sunlight shadow leaves onto the background wall."""
    shadow_layer = Image.new("L", (CANVAS_W, CANVAS_H), 0)
    draw = ImageDraw.Draw(shadow_layer)
    ox, oy = origin
    angles_offsets = [
        (0, 0, 240, 62),
        (55, 85, 210, 54),
        (-35, 115, 195, 52),
        (110, 175, 180, 48),
        (25, 225, 220, 56),
    ]
    for dx, dy, rx, ry in angles_offsets:
        cx, cy = ox + dx, oy + dy
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=22)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=38))
    alpha = np.array(shadow_layer, dtype=np.float32)[:, :, None] / 255.0
    out = img_rgb.astype(np.float32) * (1.0 - alpha * 0.45)
    return np.clip(out, 0, 255).astype(np.uint8)


def _draw_furniture_hint(
    img_rgb: np.ndarray,
    kind: str,
    accent_rgb: tuple[int, int, int],
) -> np.ndarray:
    pil = Image.fromarray(img_rgb)
    draw = ImageDraw.Draw(pil)

    if kind in ("credenza", "desk"):
        y_top = int(CANVAS_H * 0.88)
        # Edge-to-edge architectural sideboard/desk surface with subtle bevel & shadow
        draw.rectangle([0, y_top - 4, CANVAS_W, y_top], fill=(138, 130, 120))
        draw.rectangle([0, y_top, CANVAS_W, CANVAS_H], fill=accent_rgb)
        hi = tuple(min(255, c + 16) for c in accent_rgb)
        draw.rectangle([0, y_top, CANVAS_W, y_top + 8], fill=hi)
        # Minimalist sculptural ceramic vase accent on right side of console
        vx, vy = int(CANVAS_W * 0.84), y_top
        vase_rgb = (176, 126, 98) if sum(accent_rgb) < 420 else (68, 66, 64)
        vase_hi = tuple(min(255, c + 16) for c in vase_rgb)
        draw.ellipse([vx - 44, vy - 118, vx + 44, vy + 4], fill=vase_rgb)
        draw.ellipse([vx - 30, vy - 102, vx + 4, vy - 22], fill=vase_hi)
        draw.rectangle([vx - 16, vy - 144, vx + 16, vy - 105], fill=vase_rgb)
        draw.rectangle([vx - 50, vy, vx + 50, vy + 5], fill=tuple(max(0, c - 28) for c in accent_rgb))
    elif kind == "wainscot":
        y_rail = int(CANVAS_H * 0.84)
        draw.rectangle([0, y_rail, CANVAS_W, y_rail + 14], fill=accent_rgb)
        draw.rectangle([0, y_rail + 14, CANVAS_W, CANVAS_H], fill=tuple(max(0, c - 8) for c in accent_rgb))
    elif kind == "headboard":
        y_top = int(CANVAS_H * 0.88)
        # Edge-to-edge minimalist upholstered headboard silhouette
        draw.rounded_rectangle([80, y_top, CANVAS_W - 80, CANVAS_H + 50], radius=24, fill=accent_rgb)
        draw.line([(80, y_top + 1), (CANVAS_W - 80, y_top + 1)], fill=tuple(min(255, c + 15) for c in accent_rgb), width=3)

    return np.array(pil)


def _render_frame_template(
    filename: str,
    wall_top: tuple[int, int, int],
    wall_bottom: tuple[int, int, int],
    frame_rgb: tuple[int, int, int],
    mat_rgb: tuple[int, int, int],
    furniture_kind: str,
    furniture_rgb: tuple[int, int, int],
    outer_box: tuple[int, int, int, int],
    moulding_px: int,
    mat_px: int,
    seed: int,
    sunbeam_left: bool = True,
) -> dict:
    wall = _make_wall_background(wall_top, wall_bottom, sunbeam_left=sunbeam_left, seed=seed)
    wall = _add_leaf_shadow(wall, origin=(210 if sunbeam_left else CANVAS_W - 240, 170), seed=seed)
    wall = _draw_furniture_hint(wall, furniture_kind, furniture_rgb)

    x1, y1, x2, y2 = outer_box

    # Cast realistic diffused wall drop shadow to the lower-right of the frame
    shadow_img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(shadow_img)
    s_draw.rectangle([x1 + 18, y1 + 26, x2 + 24, y2 + 32], fill=(24, 22, 20, 82))
    shadow_img = shadow_img.filter(ImageFilter.GaussianBlur(radius=24))
    base_rgba = Image.fromarray(wall).convert("RGBA")
    base_rgba = Image.alpha_composite(base_rgba, shadow_img)

    draw = ImageDraw.Draw(base_rgba)

    # Outer moulding rectangle
    draw.rectangle([x1, y1, x2, y2], fill=frame_rgb + (255,))

    # Light highlight on top-left moulding edge & darker shade on bottom-right for 3D bevel
    hi = tuple(min(255, c + 24) for c in frame_rgb) + (255,)
    sh = tuple(max(0, c - 26) for c in frame_rgb) + (255,)
    draw.line([(x1, y1), (x2, y1)], fill=hi, width=3)
    draw.line([(x1, y1), (x1, y2)], fill=hi, width=3)
    draw.line([(x1, y2), (x2, y2)], fill=sh, width=4)
    draw.line([(x2, y1), (x2, y2)], fill=sh, width=4)

    # Inner rabbet + matboard
    mx1, my1 = x1 + moulding_px, y1 + moulding_px
    mx2, my2 = x2 - moulding_px, y2 - moulding_px
    draw.rectangle([mx1, my1, mx2, my2], fill=mat_rgb + (255,))
    draw.rectangle([mx1, my1, mx2, my2], outline=(max(0, mat_rgb[0] - 25),) * 3 + (255,), width=2)

    # Inner mat aperture where artwork is placed
    ax1, ay1 = mx1 + mat_px, my1 + mat_px
    ax2, ay2 = mx2 - mat_px, my2 - mat_px
    # Fill placeholder interior with neutral light tone (will be replaced by OpenCV warp)
    draw.rectangle([ax1, ay1, ax2, ay2], fill=(235, 232, 226, 255))
    # Subtle beveled mat inner lip
    draw.rectangle([ax1 - 2, ay1 - 2, ax2 + 2, ay2 + 2], outline=(212, 208, 200, 255), width=2)

    out_path = FRAMES_DIR / filename
    base_rgba.convert("RGB").save(out_path, "PNG", optimize=True)

    art_w = ax2 - ax1
    art_h = ay2 - ay1
    return {
        "filename": filename,
        "corners": [[ax1, ay1], [ax2, ay1], [ax2, ay2], [ax1, ay2]],
        "art_size": [art_w, art_h],
        "aspect_ratio": round(art_w / art_h, 4),
    }


def generate_all_frames() -> dict:
    """Create all 5 frame mockup templates and write frames_manifest.json."""
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    specs = [
        {
            "key": "living_room",
            "filename": "frame_living_room.png",
            "wall_top": (239, 234, 226),
            "wall_bottom": (222, 215, 204),
            "frame_rgb": (152, 114, 78),      # Warm natural oak
            "mat_rgb": (249, 247, 242),
            "furniture_kind": "credenza",
            "furniture_rgb": (136, 102, 70),
            "outer_box": (535, 145, 1265, 1085),  # Vertical 3:4 / 4:5 friendly
            "moulding_px": 28,
            "mat_px": 62,
            "seed": 11,
            "sunbeam_left": True,
        },
        {
            "key": "bedroom",
            "filename": "frame_bedroom.png",
            "wall_top": (228, 224, 218),
            "wall_bottom": (210, 205, 198),
            "frame_rgb": (38, 38, 40),        # Matte charcoal black
            "mat_rgb": (247, 245, 240),
            "furniture_kind": "headboard",
            "furniture_rgb": (182, 174, 162),
            "outer_box": (545, 155, 1255, 1065),
            "moulding_px": 24,
            "mat_px": 58,
            "seed": 22,
            "sunbeam_left": False,
        },
        {
            "key": "office",
            "filename": "frame_office.png",
            "wall_top": (244, 242, 238),
            "wall_bottom": (231, 228, 222),
            "frame_rgb": (176, 148, 92),      # Brushed warm brass
            "mat_rgb": (251, 250, 246),
            "furniture_kind": "desk",
            "furniture_rgb": (96, 74, 56),
            "outer_box": (555, 140, 1245, 1075),
            "moulding_px": 20,
            "mat_px": 68,
            "seed": 33,
            "sunbeam_left": True,
        },
        {
            "key": "hallway",
            "filename": "frame_hallway.png",
            "wall_top": (214, 218, 211),      # Soft sage plaster
            "wall_bottom": (196, 201, 192),
            "frame_rgb": (78, 56, 42),        # Dark walnut
            "mat_rgb": (248, 246, 240),
            "furniture_kind": "wainscot",
            "furniture_rgb": (236, 234, 228),
            "outer_box": (560, 145, 1240, 1045),
            "moulding_px": 26,
            "mat_px": 56,
            "seed": 44,
            "sunbeam_left": False,
        },
        {
            "key": "gallery_wall",
            "filename": "frame_gallery_wall.png",
            "wall_top": (246, 245, 243),
            "wall_bottom": (234, 232, 228),
            "frame_rgb": (242, 241, 238),     # Clean gallery white
            "mat_rgb": (252, 251, 248),
            "furniture_kind": "wainscot",
            "furniture_rgb": (226, 224, 219),
            "outer_box": (535, 145, 1265, 1075),
            "moulding_px": 28,
            "mat_px": 60,
            "seed": 55,
            "sunbeam_left": True,
        },
    ]

    manifest = {}
    for spec in specs:
        key = spec.pop("key")
        manifest[key] = _render_frame_template(**spec)

    manifest_path = FRAMES_DIR / "frames_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)

    return manifest


if __name__ == "__main__":
    result = generate_all_frames()
    print(f"Generated {len(result)} frame templates in {FRAMES_DIR}")
