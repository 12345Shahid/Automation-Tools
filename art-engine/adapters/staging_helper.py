"""Shared staging verifier for manual marketplace uploads (Creative Fabrica & Design Bundles)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

ENGINE_ROOT = Path(__file__).resolve().parent.parent


def verify_staged_bundle(
    platform_key: str,
    platform_label: str,
    portal_url: str,
    job_id: str,
    package_info: dict[str, Any] | None = None,
    packages_root: Path | None = None,
) -> dict[str, Any]:
    """Verify ZIP bundle, mockups, and listing_details.txt exist in the review directory."""
    logger = logging.getLogger(f"art_engine.adapter.{platform_key}")

    if package_info and package_info.get("dir"):
        review_dir = Path(package_info["dir"])
    else:
        root = Path(packages_root) if packages_root else (ENGINE_ROOT / "output" / "packages")
        review_dir = root / job_id / "review" / platform_key

    zip_path = review_dir / f"{job_id}_bundle.zip"
    details_path = review_dir / "listing_details.txt"
    mockups = sorted(review_dir.glob("mockup_*.jpg"))

    missing: list[str] = []
    if not zip_path.exists() or zip_path.stat().st_size == 0:
        missing.append(zip_path.name)
    if not details_path.exists() or details_path.stat().st_size == 0:
        missing.append(details_path.name)
    if not mockups:
        missing.append("mockup_*.jpg")

    if missing:
        raise FileNotFoundError(f"[{platform_label}] Missing staged files in {review_dir}: {missing}")

    logger.info("[%s] Package verified & ready for upload -> %s (%s)", platform_label, review_dir, portal_url)
    return {
        "platform": platform_key,
        "status": "ready_for_manual_upload",
        "dir": str(review_dir),
        "zip": str(zip_path),
        "mockups": [str(m) for m in mockups],
        "listing_details": str(details_path),
        "portal_url": portal_url,
    }
