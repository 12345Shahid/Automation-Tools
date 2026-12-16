"""Adapter B: Freepik Contributor SFTP (port 60022) / FTP Uploader."""

from __future__ import annotations

import logging
import os
from ftplib import FTP, FTP_TLS
from pathlib import Path
from typing import Any

import paramiko

from modules import gemini_client

logger = logging.getLogger("art_engine.adapter.freepik")


def get_credentials() -> dict[str, Any]:
    """Read Freepik SFTP/FTP configuration from environment."""
    host = (os.getenv("FREEPIK_FTP_HOST") or "uploads.magnific.com").strip()
    port = int(os.getenv("FREEPIK_FTP_PORT") or 60022)
    protocol = (os.getenv("FREEPIK_PROTOCOL") or ("sftp" if port in (22, 60022) else "ftp")).strip().lower()
    return {
        "host": host,
        "port": port,
        "protocol": protocol,
        "user": (os.getenv("FREEPIK_FTP_USER") or "").strip(),
        "password": (os.getenv("FREEPIK_FTP_PASS") or "").strip(),
        "use_tls": (os.getenv("FREEPIK_USE_TLS") or "false").strip().lower() == "true",
    }


def is_configured() -> bool:
    """Return True when real non-placeholder Freepik credentials are configured."""
    creds = get_credentials()
    return (
        gemini_client.is_real_credential(creds["host"])
        and gemini_client.is_real_credential(creds["user"])
        and gemini_client.is_real_credential(creds["password"])
    )


def _upload_via_sftp(creds: dict[str, Any], files: tuple[Path, ...]) -> None:
    transport: paramiko.Transport | None = None
    sftp: paramiko.SFTPClient | None = None
    try:
        transport = paramiko.Transport((creds["host"], creds["port"]))
        transport.connect(username=creds["user"], password=creds["password"])
        sftp = paramiko.SFTPClient.from_transport(transport)
        for local_file in files:
            sftp.put(str(local_file), local_file.name)
            logger.info("[FREEPIK] Uploaded via SFTP %s -> %s:%d", local_file.name, creds["host"], creds["port"])
    finally:
        if sftp is not None:
            sftp.close()
        if transport is not None:
            transport.close()


def _upload_via_ftp(creds: dict[str, Any], files: tuple[Path, ...]) -> None:
    ftp_cls = FTP_TLS if creds["use_tls"] else FTP
    ftp = ftp_cls()
    try:
        ftp.connect(creds["host"], creds["port"], timeout=60)
        ftp.login(creds["user"], creds["password"])
        if creds["use_tls"] and isinstance(ftp, FTP_TLS):
            ftp.prot_p()
        ftp.set_pasv(True)
        for local_file in files:
            with open(local_file, "rb") as fh:
                ftp.storbinary(f"STOR {local_file.name}", fh)
            logger.info("[FREEPIK] Uploaded via FTP %s -> %s:%d", local_file.name, creds["host"], creds["port"])
    finally:
        try:
            ftp.quit()
        except Exception:
            pass


def upload(package_info: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    """Upload the artwork JPEG and companion CSV metadata file to Freepik via SFTP or FTP."""
    jpeg_path = Path(package_info["jpeg"])
    csv_path = Path(package_info["csv"])
    if not jpeg_path.exists():
        raise FileNotFoundError(f"Freepik package JPEG not found: {jpeg_path}")
    if not csv_path.exists():
        raise FileNotFoundError(f"Freepik package CSV not found: {csv_path}")

    creds = get_credentials()
    if dry_run:
        return {
            "platform": "freepik",
            "status": "dry_run",
            "protocol": creds["protocol"],
            "jpeg": str(jpeg_path),
            "csv": str(csv_path),
            "host": creds["host"],
            "port": creds["port"],
        }

    if not is_configured():
        msg = "Placeholder FREEPIK_FTP_USER / FREEPIK_FTP_PASS in .env — files staged locally."
        logger.info("[FREEPIK] Skipped upload: %s (%s)", msg, jpeg_path)
        return {
            "platform": "freepik",
            "status": "skipped_unconfigured",
            "reason": msg,
            "jpeg": str(jpeg_path),
            "csv": str(csv_path),
        }

    if creds["protocol"] == "sftp":
        _upload_via_sftp(creds, (jpeg_path, csv_path))
    else:
        _upload_via_ftp(creds, (jpeg_path, csv_path))

    return {
        "platform": "freepik",
        "status": "uploaded",
        "protocol": creds["protocol"],
        "jpeg": str(jpeg_path),
        "csv": str(csv_path),
    }
