#!/usr/bin/env python3
"""Main Orchestrator & CLI for the Multi-Platform AI Art Automation Engine."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# Ensure module imports work regardless of current working directory
ENGINE_ROOT = Path(__file__).resolve().parent
if str(ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT))

from adapters import adobe_stock, creative_fabrica, design_bundles, freepik
from modules import (
    file_packager,
    gemini_client,
    image_generator,
    mockup_compositor,
    prompt_synthesizer,
    replicate_client,
    seo_copywriter,
    trend_research,
    upscaler,
    vision_qc,
)

CONFIG_PATH = ENGINE_ROOT / "config.json"
LOG_PATH = ENGINE_ROOT / "logs" / "pipeline.log"
JOB_HISTORY_PATH = ENGINE_ROOT / "logs" / "job_history.json"


def setup_logging(verbose: bool = False) -> logging.Logger:
    """Configure console and rotating-style file logging inside logs/pipeline.log."""
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if verbose else logging.INFO

    root_logger = logging.getLogger("art_engine")
    root_logger.setLevel(level)
    root_logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(fmt)

    sh = logging.StreamHandler(sys.stdout)
    sh.setLevel(level)
    sh.setFormatter(fmt)

    root_logger.addHandler(fh)
    root_logger.addHandler(sh)
    return root_logger


def load_config(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Load pipeline settings from config.json."""
    with open(config_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def check_credentials_status() -> dict[str, Any]:
    """Check which credentials in .env are real vs placeholders (without exposing values)."""
    return {
        "dahl_api_key": gemini_client.is_dahl_configured(),
        "replicate_api_token": replicate_client.is_replicate_configured(),
        "gemini_api_key": gemini_client.is_gemini_configured(),
        "huggingface_token": gemini_client.is_real_credential(os.getenv("HUGGINGFACE_TOKEN")),
        "pollinations_api_key": gemini_client.is_real_credential(os.getenv("POLLINATIONS_API_KEY")),
        "adobe_stock_sftp": adobe_stock.is_configured(),
        "freepik_ftp": freepik.is_configured(),
        "payoneer_email": gemini_client.is_real_credential(os.getenv("PAYONEER_ACCOUNT_EMAIL")),
        "env_file": str(gemini_client.ENV_PATH),
    }


def _append_job_history(record: dict[str, Any], history_path: Path = JOB_HISTORY_PATH) -> None:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history: list[dict[str, Any]] = []
    if history_path.exists():
        try:
            data = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                history = data
        except Exception:
            history = []
    history.append(record)
    history = history[-500:]
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")


def process_single_niche(
    niche_dict: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool = False,
    existing_raw_path: Path | None = None,
) -> dict[str, Any]:
    """Run all 8 modules + 4 platform adapters for one artwork job."""
    log = logging.getLogger("art_engine.pipeline")
    max_qc_retries = int(config.get("max_qc_retries", 3))
    min_qc_score = int(config.get("min_qc_score", 7))
    platforms_cfg = config.get("platforms", {})

    prompt_dict = prompt_synthesizer.build_prompt(niche_dict)
    job_id = prompt_dict["job_id"]
    log.info("=== Starting Job %s | Niche: '%s' | Style: '%s' ===", job_id, niche_dict["niche"], niche_dict["style"])

    qc_result: dict[str, Any] = {}
    raw_path = ""

    if existing_raw_path is not None:
        raw_path = str(existing_raw_path)
        qc_result = vision_qc.check_image(raw_path, prompt_dict, min_score=min_qc_score)
        log.info("[%s] Reprocessed raw image QC -> score=%s pass=%s", job_id, qc_result["score"], qc_result["pass"])
    else:
        for attempt in range(1, max_qc_retries + 1):
            raw_path = image_generator.generate_image(prompt_dict, config=config)
            qc_result = vision_qc.check_image(raw_path, prompt_dict, min_score=min_qc_score)
            log.info(
                "[%s] QC Attempt %d/%d -> score=%s pass=%s (%s)",
                job_id,
                attempt,
                max_qc_retries,
                qc_result["score"],
                qc_result["pass"],
                qc_result["feedback"],
            )
            if qc_result["pass"]:
                break
            if attempt == max_qc_retries:
                raise RuntimeError(
                    f"Image failed QC {max_qc_retries} consecutive times (last score={qc_result['score']})"
                )

    upscaled_dir = upscaler.process(
        raw_path,
        job_id=job_id,
        orientation=prompt_dict["orientation"],
        config=config,
    )
    mockup_dir = mockup_compositor.create_mockups(upscaled_dir, job_id=job_id, count=3)

    metadata = seo_copywriter.generate_metadata(prompt_dict, config=config)
    seo_copywriter.embed_metadata(upscaled_dir, metadata)

    packages = file_packager.package_all(
        upscaled_dir=upscaled_dir,
        mockup_dir=mockup_dir,
        metadata=metadata,
        job_id=job_id,
    )

    publish_results: dict[str, Any] = {}
    if platforms_cfg.get("adobe_stock", True):
        publish_results["adobe_stock"] = adobe_stock.upload(packages["adobe"], dry_run=dry_run)
    if platforms_cfg.get("freepik", True):
        publish_results["freepik"] = freepik.upload(packages["freepik"], dry_run=dry_run)
    if platforms_cfg.get("creative_fabrica", True):
        publish_results["creative_fabrica"] = creative_fabrica.prepare_creative_fabrica_package(
            job_id, package_info=packages["creative_fabrica"]
        )
    if platforms_cfg.get("design_bundles", True):
        publish_results["design_bundles"] = design_bundles.prepare_design_bundles_package(
            job_id, package_info=packages["design_bundles"]
        )

    trend_research.record_niche_usage([niche_dict])
    summary = {
        "job_id": job_id,
        "status": "completed",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "niche": niche_dict["niche"],
        "style": niche_dict["style"],
        "qc": qc_result,
        "title": metadata["title"],
        "keyword_count": len(metadata["keywords"]),
        "packages": packages,
        "publishing": publish_results,
    }
    _append_job_history(summary)
    log.info("[DONE] Job %s finished -> %s", job_id, packages["package_root"])
    return summary


def run_pipeline(
    count_override: int | None = None,
    niche_override: str | None = None,
    dry_run: bool = False,
    existing_raw_path: Path | None = None,
) -> dict[str, Any]:
    """Run the full autonomous art business pipeline for today's batch."""
    log = setup_logging()
    config = load_config()
    daily_count = int(count_override if count_override is not None else config.get("daily_count", 5))

    creds = check_credentials_status()
    log.info(
        "Credential check: dahl=%s, replicate=%s, gemini=%s, adobe_sftp=%s, freepik_ftp=%s, payoneer=%s",
        creds["dahl_api_key"],
        creds["replicate_api_token"],
        creds["gemini_api_key"],
        creds["adobe_stock_sftp"],
        creds["freepik_ftp"],
        creds["payoneer_email"],
    )

    if niche_override:
        niches = [
            {
                "niche": niche_override.strip(),
                "style": trend_research.DEFAULT_STYLE_MAP.get(niche_override.strip(), "antique oil painting"),
                "season": "custom",
                "orientation": config.get("default_orientation", "portrait"),
                "source": "cli_override",
            }
        ]
    else:
        niches = trend_research.get_trending_niches(config, count=daily_count)

    completed: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for niche_dict in niches[:daily_count]:
        try:
            result = process_single_niche(
                niche_dict=niche_dict,
                config=config,
                dry_run=dry_run,
                existing_raw_path=existing_raw_path if niche_dict == niches[0] else None,
            )
            completed.append(result)
        except Exception as exc:
            log.exception("[FAILED] Job for niche '%s': %s", niche_dict.get("niche"), exc)
            failed.append({"niche": niche_dict.get("niche"), "error": str(exc)})

    report = {
        "completed_count": len(completed),
        "failed_count": len(failed),
        "completed": completed,
        "failed": failed,
    }
    log.info("Pipeline run summary: %d completed, %d failed.", len(completed), len(failed))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-Platform AI Art Automation Engine")
    parser.add_argument("--count", type=int, default=None, help="Override daily listing count")
    parser.add_argument("--niche", type=str, default=None, help="Run a specific niche instead of trend scan")
    parser.add_argument("--dry-run", action="store_true", help="Run full pipeline but skip remote SFTP/FTP uploads")
    parser.add_argument("--reprocess-raw", type=str, default=None, help="Reprocess an existing raw JPEG file")
    parser.add_argument("--check-creds", action="store_true", help="Print credential placeholder/configured status")
    args = parser.parse_args()

    if args.check_creds:
        print(json.dumps(check_credentials_status(), indent=2))
        return 0

    raw_override = Path(args.reprocess_raw) if args.reprocess_raw else None
    report = run_pipeline(
        count_override=args.count,
        niche_override=args.niche,
        dry_run=args.dry_run,
        existing_raw_path=raw_override,
    )
    print(json.dumps({"completed_count": report["completed_count"], "failed_count": report["failed_count"]}, indent=2))
    return 0 if report["failed_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
