"""Module 7: SEO & Metadata Copywriter.

Generates commercial marketplace titles, descriptions, and 50 SEO keywords via
Gemini API (with deterministic fallback), then embeds IPTC/XMP metadata directly
into JPEG files (exiftool primary + pure-Python JPEG APP13/APP1 fallback) and
writes Freepik CSV + Creative Fabrica/Design Bundles listing_details.txt.
"""

from __future__ import annotations

import csv
import html
import logging
import re
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any

import piexif

from modules import gemini_client

logger = logging.getLogger("art_engine.seo_copywriter")


def _clean_title(title: str, max_len: int = 140) -> str:
    cleaned = re.sub(r"\s+", " ", (title or "").strip())
    if cleaned.isupper():
        cleaned = cleaned.title()
    if len(cleaned) <= max_len:
        return cleaned
    clipped = cleaned[:max_len].rsplit(" ", 1)[0].strip(" ,-|:")
    return clipped or cleaned[:max_len]


def _normalize_keywords(raw_keywords: list[str], niche: str, style: str, target_count: int = 50, tag_ai: bool = True) -> list[str]:
    """Produce exactly `target_count` unique, clean marketplace keywords."""
    seed_pool = [
        niche.lower(),
        style.lower(),
        *[w.lower() for w in re.findall(r"[a-zA-Z]{3,}", f"{niche} {style}")],
        "wall art",
        "printable art",
        "digital download",
        "fine art print",
        "home decor",
        "wall decor",
        "living room art",
        "bedroom decor",
        "gallery wall",
        "modern interior",
        "framed art print",
        "minimalist decor",
        "botanical art",
        "nature landscape",
        "vintage illustration",
        "antique aesthetic",
        "warm tones",
        "muted palette",
        "art poster",
        "instant download",
        "high resolution",
        "300 dpi print",
        "gift idea",
        "housewarming gift",
        "boho decor",
        "rustic charm",
        "cottagecore",
        "scandinavian style",
        "heritage print",
        "museum quality",
        "textured canvas",
        "studio artwork",
        "office wall art",
        "hallway decor",
        "large wall print",
        "vertical poster",
        "statement art",
        "timeless print",
        "peaceful art",
        "serene scenery",
        "collector print",
        "decorative illustration",
        "aesthetic print",
        "printable poster",
        "neutral decor",
        "earthy tones",
        "classic decor",
        "cozy home",
        "organic texture",
        "artistic print",
        "luxury interior",
        "calm atmosphere",
        "contemporary decor",
    ]
    if tag_ai:
        seed_pool.insert(2, "generative ai")
        seed_pool.insert(3, "ai generated")

    seen: set[str] = set()
    final: list[str] = []
    for kw in [*raw_keywords, *seed_pool]:
        cleaned = re.sub(r"[^a-z0-9\s-]", "", str(kw).lower()).strip()
        if not cleaned or len(cleaned) < 2 or cleaned in seen:
            continue
        seen.add(cleaned)
        final.append(cleaned)
        if len(final) >= target_count:
            break

    return final[:target_count]


def generate_metadata(prompt_dict: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Generate SEO title (<=140 chars), description, and 50 keywords via Gemini or fallback."""
    cfg_seo = (config or {}).get("seo", {})
    max_title = int(cfg_seo.get("max_title_length", 140))
    kw_count = int(cfg_seo.get("keyword_count", 50))
    tag_ai = bool(cfg_seo.get("tag_generative_ai", True))

    niche = str(prompt_dict.get("niche") or "Misty Countryside").strip()
    style = str(prompt_dict.get("style") or "antique oil painting").strip()
    job_id = str(prompt_dict.get("job_id") or "artwork")

    prompt = (
        f"You are an ecommerce SEO specialist for Adobe Stock, Freepik, Creative Fabrica, and Design Bundles.\n"
        f"Generate commercial listing metadata for a printable wall art piece:\n"
        f"- Subject / Niche: {niche}\n"
        f"- Art Style: {style}\n\n"
        f"Rules:\n"
        f"1. Title max {max_title} characters, descriptive, natural Title Case, no ALL CAPS, no trademarks.\n"
        f"2. Description 2-3 clear buyer-friendly sentences mentioning 300 DPI print-ready clarity and home decor appeal.\n"
        f"3. Exactly {kw_count} unique single-word or 2-word search keywords.\n\n"
        f"Return ONLY valid JSON:\n"
        f'{{"title": "...", "description": "...", "keywords": ["kw1", "kw2", ...]}}'
    )

    title = ""
    description = ""
    keywords: list[str] = []
    source = "offline_seo_template"

    raw_reply = gemini_client.generate_text(prompt, temperature=0.5, require_json=True)
    if raw_reply:
        try:
            parsed = gemini_client.extract_json_payload(raw_reply)
            if isinstance(parsed, dict) and parsed.get("title"):
                title = _clean_title(str(parsed.get("title", "")), max_title)
                description = str(parsed.get("description", "")).strip()
                raw_kw = parsed.get("keywords") or []
                if isinstance(raw_kw, list):
                    keywords = [str(k) for k in raw_kw]
                source = "gemini"
        except Exception as exc:
            logger.warning("[%s] SEO Gemini parse error (%s); using template SEO.", job_id, exc)

    if not title:
        title = _clean_title(
            f"{niche} {style.title()} Printable Wall Art Fine Art Poster Digital Download",
            max_title,
        )
    if not description:
        description = (
            f"Bring serene character to your space with this {niche.lower()} fine art illustration crafted in a "
            f"classic {style.lower()} aesthetic. Delivered at crisp 300 DPI across 5 versatile print ratios "
            f"(2:3, 3:4, 4:5, 11:14, and ISO A-series) for effortless framing in living rooms, bedrooms, or offices."
        )

    final_keywords = _normalize_keywords(
        keywords, niche=niche, style=style, target_count=kw_count, tag_ai=tag_ai
    )

    return {
        "job_id": job_id,
        "niche": niche,
        "style": style,
        "title": title,
        "description": description,
        "keywords": final_keywords,
        "source": source,
    }


def _iptc_record(dataset_num: int, text: str) -> bytes:
    """Build one IPTC IIM Record 2 dataset entry (tag 0x1C, record 0x02)."""
    data = text.encode("utf-8")[:2000]
    return b"\x1c\x02" + bytes([dataset_num]) + struct.pack(">H", len(data)) + data


def _build_photoshop_app13(title: str, description: str, keywords: list[str]) -> bytes:
    """Build Photoshop IRB (8BIM 0x0404) segment carrying native IPTC IIM tags."""
    # Coded Character Set UTF-8 (1:90)
    iptc_records = [b"\x1c\x01\x5a\x00\x03\x1b%G"]
    iptc_records.append(_iptc_record(5, title[:64]))       # 2:05 Object Name (Title)
    iptc_records.append(_iptc_record(105, title[:128]))   # 2:105 Headline
    iptc_records.append(_iptc_record(120, description))   # 2:120 Caption/Abstract
    for kw in keywords[:50]:
        iptc_records.append(_iptc_record(25, kw[:64]))    # 2:25 Keywords

    iptc_blob = b"".join(iptc_records)
    if len(iptc_blob) % 2 == 1:
        iptc_blob += b"\x00"

    # 8BIM resource ID 0x0404 (IPTC-NAA)
    irb = b"8BIM\x04\x04\x00\x00" + struct.pack(">I", len(iptc_blob)) + iptc_blob
    payload = b"Photoshop 3.0\x00" + irb
    return b"\xff\xed" + struct.pack(">H", len(payload) + 2) + payload


def _build_xmp_app1(title: str, description: str, keywords: list[str]) -> bytes:
    """Build Adobe XMP APP1 packet (dc:title, dc:description, dc:subject)."""
    esc_title = html.escape(title)
    esc_desc = html.escape(description)
    li_items = "".join(f"<rdf:li>{html.escape(k)}</rdf:li>" for k in keywords[:50])
    xmp_xml = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title><rdf:Alt><rdf:li xml:lang='x-default'>{esc_title}</rdf:li></rdf:Alt></dc:title>"
        f"<dc:description><rdf:Alt><rdf:li xml:lang='x-default'>{esc_desc}</rdf:li></rdf:Alt></dc:description>"
        f"<dc:subject><rdf:Bag>{li_items}</rdf:Bag></dc:subject>"
        "</rdf:Description></rdf:RDF></x:xmpmeta>"
        '<?xpacket end="w"?>'
    ).encode("utf-8")
    payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp_xml
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def _inject_jpeg_segments_pure_python(image_path: Path, title: str, description: str, keywords: list[str]) -> None:
    """Embed EXIF + IPTC (APP13) + XMP (APP1) losslessly into an existing JPEG."""
    # First write EXIF ImageDescription & 300 DPI via piexif
    exif_dict = {
        "0th": {
            piexif.ImageIFD.ImageDescription: description.encode("utf-8"),
            piexif.ImageIFD.XPTitle: title.encode("utf-16le"),
            piexif.ImageIFD.XPKeywords: ";".join(keywords[:50]).encode("utf-16le"),
            piexif.ImageIFD.XResolution: (300, 1),
            piexif.ImageIFD.YResolution: (300, 1),
            piexif.ImageIFD.ResolutionUnit: 2,
        }
    }
    piexif.insert(piexif.dump(exif_dict), str(image_path))

    raw = image_path.read_bytes()
    if not raw.startswith(b"\xff\xd8"):
        raise ValueError(f"Not a valid JPEG file: {image_path}")

    # Inject APP13 (IPTC) and APP1 (XMP) immediately after SOI (0xFFD8) without disturbing EXIF
    pos = 2
    segments: list[bytes] = [b"\xff\xd8"]
    # Strip any prior XMP APP1 or Photoshop APP13 to keep injection idempotent
    while pos < len(raw):
        if raw[pos] != 0xFF:
            segments.append(raw[pos:])
            break
        marker = raw[pos + 1]
        if marker in (0xDA, 0xD9):  # SOS or EOI -> append rest of entropy stream verbatim
            segments.append(raw[pos:])
            break
        seg_len = struct.unpack(">H", raw[pos + 2 : pos + 4])[0]
        seg = raw[pos : pos + 2 + seg_len]
        is_old_app13 = marker == 0xED and b"Photoshop 3.0" in seg[:24]
        is_old_xmp = marker == 0xE1 and b"http://ns.adobe.com/xap/1.0/" in seg[:40]
        if not is_old_app13 and not is_old_xmp:
            segments.append(seg)
        pos += 2 + seg_len

    app13 = _build_photoshop_app13(title, description, keywords)
    xmp_app1 = _build_xmp_app1(title, description, keywords)
    final_bytes = segments[0] + xmp_app1 + app13 + b"".join(segments[1:])
    image_path.write_bytes(final_bytes)


def embed_iptc_metadata(image_path: str | Path, metadata: dict[str, Any]) -> str:
    """Embed IPTC + XMP + EXIF Title, Description, and 50 Keywords into JPEG."""
    path = Path(image_path)
    title = str(metadata["title"])
    description = str(metadata["description"])
    keywords = [str(k) for k in metadata.get("keywords", [])[:50]]

    if shutil.which("exiftool"):
        kw_csv = ",".join(keywords)
        cmd = [
            "exiftool",
            "-sep",
            ",",
            f"-IPTC:ObjectName={title[:64]}",
            f"-IPTC:Headline={title[:128]}",
            f"-IPTC:Caption-Abstract={description}",
            f"-IPTC:Keywords={kw_csv}",
            f"-XMP-dc:Title={title}",
            f"-XMP-dc:Description={description}",
            f"-XMP-dc:Subject={kw_csv}",
            f"-EXIF:ImageDescription={description}",
            "-overwrite_original",
            str(path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            logger.info("Embedded IPTC/XMP metadata via exiftool -> %s", path.name)
            return "exiftool"
        logger.warning("exiftool returned %d (%s); using Python IPTC/XMP embed.", proc.returncode, proc.stderr.strip())

    _inject_jpeg_segments_pure_python(path, title, description, keywords)
    logger.info("Embedded IPTC/XMP/EXIF metadata via pure-Python injector -> %s", path.name)
    return "python_iptc"


def embed_metadata(upscaled_dir: str | Path, metadata: dict[str, Any]) -> dict[str, str]:
    """Embed IPTC/XMP metadata across all JPEG files in `upscaled_dir`."""
    results: dict[str, str] = {}
    for jpg in sorted(Path(upscaled_dir).glob("*.jpg")):
        results[jpg.name] = embed_iptc_metadata(jpg, metadata)
    return results


def write_freepik_csv(csv_path: str | Path, asset_filename: str, metadata: dict[str, Any]) -> Path:
    """Write Freepik companion metadata CSV file."""
    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    keywords_str = ",".join(metadata.get("keywords", [])[:50])
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Filename", "Title", "Keywords"])
        writer.writerow([asset_filename, metadata["title"], keywords_str])
    return path


def write_listing_details(output_dir: str | Path, metadata: dict[str, Any]) -> Path:
    """Write copy-paste listing sheet for Creative Fabrica & Design Bundles."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "listing_details.txt"
    job_id = metadata["job_id"]
    tags = ", ".join(metadata.get("keywords", [])[:30])
    lines = [
        f"TITLE:\n{metadata['title']}\n",
        f"SUGGESTED PRICE:\n$4.99 - $7.99\n",
        f"DESCRIPTION:\n{metadata['description']}\n",
        f"TAGS:\n{tags}\n",
        "FILES IN THIS BUNDLE:",
        f"  - {job_id}_2x3.jpg   (16x24 in / 20x30 in / 24x36 in @ 300 DPI)",
        f"  - {job_id}_3x4.jpg   (12x16 in / 15x20 in / 18x24 in @ 300 DPI)",
        f"  - {job_id}_4x5.jpg   (8x10 in / 16x20 in @ 300 DPI)",
        f"  - {job_id}_11x14.jpg (11x14 in @ 300 DPI)",
        f"  - {job_id}_iso_a.jpg (ISO A1-A5 @ 300 DPI)",
        "  - Print_Size_and_Care_Guide.pdf",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
