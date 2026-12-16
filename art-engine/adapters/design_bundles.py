"""Adapter D: Design Bundles Local Review Bundle Verifier."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from adapters.staging_helper import verify_staged_bundle

PORTAL_URL = "https://www.designbundles.net/sell/upload"


def prepare_design_bundles_package(
    job_id: str,
    package_info: dict[str, Any] | None = None,
    packages_root: Path | None = None,
) -> dict[str, Any]:
    """Verify staged Design Bundles folder contains ZIP bundle, mockups, and listing details."""
    return verify_staged_bundle(
        platform_key="design_bundles",
        platform_label="DESIGN BUNDLES",
        portal_url=PORTAL_URL,
        job_id=job_id,
        package_info=package_info,
        packages_root=packages_root,
    )
