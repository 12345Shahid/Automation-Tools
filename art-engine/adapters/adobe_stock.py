"""Adapter A: Adobe Stock Contributor SFTP Uploader."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import paramiko

from modules import gemini_client

logger = logging.getLogger("art_engine.adapter.adobe_stock")


def get_credentials() -> dict[str, Any]:
    """Read Adobe Stock SFTP configuration from environment."""
    return {
        "host": (os.getenv("ADOBE_SFTP_HOST") or "sftp.contributor.adobestock.com").strip(),
        "port": int(os.getenv("ADOBE_SFTP_PORT") or 22),
        "user": (os.getenv("ADOBE_SFTP_USER") or "").strip(),
        "password": (os.getenv("ADOBE_SFTP_PASS") or "").strip(),
    }


def is_configured() -> bool:
    """Return True when real non-placeholder Adobe SFTP credentials are configured."""
    creds = get_credentials()
    return (
        gemini_client.is_real_credential(creds["host"])
        and gemini_client.is_real_credential(creds["user"])
        and gemini_client.is_real_credential(creds["password"])
    )


def upload(package_info: dict[str, Any] | str | Path, dry_run: bool = False) -> dict[str, Any]:
    """Upload the IPTC-embedded JPEG to Adobe Stock via SFTP."""
    local_path = Path(package_info["jpeg"] if isinstance(package_info, dict) else package_info)
    if not local_path.exists():
        raise FileNotFoundError(f"Adobe package JPEG not found: {local_path}")

    creds = get_credentials()
    if dry_run:
        return {
            "platform": "adobe_stock",
            "status": "dry_run",
            "file": str(local_path),
            "host": creds["host"],
        }

    if not is_configured():
        msg = "Placeholder ADOBE_SFTP_USER / ADOBE_SFTP_PASS in .env — file staged locally."
        logger.info("[ADOBE STOCK] Skipped upload: %s (%s)", msg, local_path)
        return {
            "platform": "adobe_stock",
            "status": "skipped_unconfigured",
            "reason": msg,
            "file": str(local_path),
        }

    transport: paramiko.Transport | None = None
    sftp: paramiko.SFTPClient | None = None
    try:
        transport = paramiko.Transport((creds["host"], creds["port"]))
        transport.connect(username=creds["user"], password=creds["password"])
        sftp = paramiko.SFTPClient.from_transport(transport)
        remote_name = local_path.name
        sftp.put(str(local_path), remote_name)
        remote_size = sftp.stat(remote_name).st_size
        local_size = local_path.stat().st_size
        if remote_size != local_size:
            raise IOError(f"Size mismatch after SFTP upload: local={local_size}, remote={remote_size}")

        logger.info("[ADOBE STOCK] Uploaded %s (%d bytes) -> %s", remote_name, remote_size, creds["host"])
        return {
            "platform": "adobe_stock",
            "status": "uploaded",
            "file": str(local_path),
            "remote_name": remote_name,
            "bytes": remote_size,
        }
    finally:
        if sftp is not None:
            sftp.close()
        if transport is not None:
            transport.close()
