"""Module 8: File Packager.

Organizes outputs into platform-specific delivery packages:
- Adobe Stock: IPTC/XMP-embedded 2:3 print JPEG
- Freepik: 4:5 print JPEG + companion metadata CSV
- Creative Fabrica & Design Bundles: ZIP (5 ratio 300 DPI JPEGs + buyer Print Guide PDF),
  3 interior mockup JPEGs, and listing_details.txt
"""

from __future__ import annotations

import logging
import shutil
import zipfile
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

from modules.seo_copywriter import embed_iptc_metadata, write_freepik_csv, write_listing_details

logger = logging.getLogger("art_engine.file_packager")

ENGINE_ROOT = Path(__file__).resolve().parent.parent
PACKAGES_ROOT = ENGINE_ROOT / "output" / "packages"


def generate_print_guide_pdf(pdf_path: Path, metadata: dict[str, Any]) -> Path:
    """Generate a clean 1-page buyer Print Size & Framing Guide PDF inside the ZIP bundle."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(pdf_path), pagesize=LETTER)
    w, h = LETTER

    c.setFont("Helvetica-Bold", 18)
    c.drawString(56, h - 68, "Printable Wall Art — Size & Printing Guide")

    c.setFont("Helvetica", 11)
    c.drawString(56, h - 94, f"Artwork: {metadata.get('title', 'Fine Art Wall Print')[:82]}")
    c.line(56, h - 108, w - 56, h - 108)

    y = h - 140
    c.setFont("Helvetica-Bold", 13)
    c.drawString(56, y, "Included High-Resolution 300 DPI Files:")
    y -= 24

    rows = [
        ("2:3 Ratio (_2x3.jpg)", "Prints cleanly at 4x6\", 8x12\", 12x18\", 16x24\", 20x30\", and 24x36\"."),
        ("3:4 Ratio (_3x4.jpg)", "Prints cleanly at 6x8\", 9x12\", 12x16\", 15x20\", and 18x24\"."),
        ("4:5 Ratio (_4x5.jpg)", "Prints cleanly at 4x5\", 8x10\", 12x15\", and 16x20\"."),
        ("11x14 Ratio (_11x14.jpg)", "Exact 11x14\" US standard gallery frame size."),
        ("ISO A-Series (_iso_a.jpg)", "Prints A5, A4, A3, A2, and A1 international paper sizes."),
    ]
    c.setFont("Helvetica", 10.5)
    for label, desc in rows:
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(64, y, label)
        c.setFont("Helvetica", 10.5)
        c.drawString(215, y, desc)
        y -= 20

    y -= 18
    c.setFont("Helvetica-Bold", 13)
    c.drawString(56, y, "Recommended Printing Tips:")
    y -= 22

    tips = [
        "- Print on heavyweight matte fine art paper or 250-310gsm archival cotton rag.",
        "- Set printer scaling to 'Actual Size' / '100%' rather than 'Fit to Page'.",
        "- Colors may vary slightly between backlit screens and physical matte paper.",
        "- All files are saved in sRGB at 300 DPI for sharp museum-grade clarity.",
    ]
    c.setFont("Helvetica", 10.5)
    for tip in tips:
        c.drawString(64, y, tip)
        y -= 18

    c.setFont("Helvetica-Oblique", 9)
    c.drawString(56, 52, "Thank you for supporting independent digital art! For personal or approved license use.")
    c.save()
    return pdf_path


def create_bundle_zip(upscaled_dir: Path, zip_path: Path, pdf_guide_path: Path | None = None) -> Path:
    """Bundle all 5 ratio JPEGs + Print Guide PDF into a compressed ZIP archive."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(upscaled_dir.glob("*.jpg")):
            zf.write(file_path, arcname=file_path.name)
        if pdf_guide_path and pdf_guide_path.exists():
            zf.write(pdf_guide_path, arcname=pdf_guide_path.name)
    return zip_path


def package_all(
    upscaled_dir: str | Path,
    mockup_dir: str | Path,
    metadata: dict[str, Any],
    job_id: str,
    packages_root: Path | None = None,
) -> dict[str, Any]:
    """Create platform-ready deliverables in output/packages/{job_id}/."""
    up_dir = Path(upscaled_dir)
    mk_dir = Path(mockup_dir)
    pkg_root = (Path(packages_root) if packages_root else PACKAGES_ROOT) / job_id

    adobe_dir = pkg_root / "adobe"
    freepik_dir = pkg_root / "freepik"
    cf_dir = pkg_root / "review" / "creative_fabrica"
    db_dir = pkg_root / "review" / "design_bundles"
    for d in (adobe_dir, freepik_dir, cf_dir, db_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Adobe Stock package (2:3 flagship JPEG with IPTC/XMP embedded)
    adobe_src = up_dir / f"{job_id}_2x3.jpg"
    if not adobe_src.exists():
        adobe_src = sorted(up_dir.glob("*.jpg"))[0]
    adobe_jpg = adobe_dir / f"{job_id}_adobe.jpg"
    shutil.copy2(adobe_src, adobe_jpg)
    embed_iptc_metadata(adobe_jpg, metadata)

    # 2. Freepik package (4:5 JPEG + CSV)
    freepik_src = up_dir / f"{job_id}_4x5.jpg"
    if not freepik_src.exists():
        freepik_src = adobe_src
    freepik_jpg = freepik_dir / f"{job_id}.jpg"
    shutil.copy2(freepik_src, freepik_jpg)
    embed_iptc_metadata(freepik_jpg, metadata)
    freepik_csv = write_freepik_csv(freepik_dir / f"{job_id}_metadata.csv", freepik_jpg.name, metadata)

    # 3. Print Guide PDF + ZIP bundle for Creative Fabrica & Design Bundles
    pdf_guide = pkg_root / "Print_Size_and_Care_Guide.pdf"
    generate_print_guide_pdf(pdf_guide, metadata)

    cf_zip = cf_dir / f"{job_id}_bundle.zip"
    create_bundle_zip(up_dir, cf_zip, pdf_guide_path=pdf_guide)
    db_zip = db_dir / f"{job_id}_bundle.zip"
    shutil.copy2(cf_zip, db_zip)
    pdf_guide.unlink(missing_ok=True)

    mockup_files = sorted(mk_dir.glob("mockup_*.jpg"))
    for mk in mockup_files:
        shutil.copy2(mk, cf_dir / mk.name)
        shutil.copy2(mk, db_dir / mk.name)

    write_listing_details(cf_dir, metadata)
    write_listing_details(db_dir, metadata)

    logger.info("[%s] Packaged all deliverables -> %s", job_id, pkg_root)
    return {
        "job_id": job_id,
        "package_root": str(pkg_root),
        "adobe": {"jpeg": str(adobe_jpg)},
        "freepik": {"jpeg": str(freepik_jpg), "csv": str(freepik_csv)},
        "creative_fabrica": {"dir": str(cf_dir), "zip": str(cf_zip), "mockups": [str(cf_dir / m.name) for m in mockup_files]},
        "design_bundles": {"dir": str(db_dir), "zip": str(db_zip), "mockups": [str(db_dir / m.name) for m in mockup_files]},
    }
