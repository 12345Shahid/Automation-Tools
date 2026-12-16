"""Adapter C: Creative Fabrica Local Review Bundle Verifier."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from adapters.staging_helper import verify_staged_bundle

PORTAL_URL = "https://www.creativefabrica.com/studio/"


def prepare_creative_fabrica_package(
    job_id: str,
    package_info: dict[str, Any] | None = None,
    packages_root: Path | None = None,
) -> dict[str, Any]:
    """Verify staged Creative Fabrica folder contains ZIP bundle, mockups, and listing details."""
    return verify_staged_bundle(
        platform_key="creative_fabrica",
        platform_label="CREATIVE FABRICA",
        portal_url=PORTAL_URL,
        job_id=job_id,
        package_info=package_info,
        packages_root=packages_root,
    )
