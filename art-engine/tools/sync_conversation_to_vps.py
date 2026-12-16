#!/usr/bin/env python3
"""
Synchronize conversation transcripts and history from Antigravity local session to the VPS.
Destination paths on VPS (root@187.52.124.4):
- /var/www/automation-tools/data/transcripts/
- /var/www/art-engine/logs/
- /var/www/art-engine/docs/
"""

import os
import sys
import json
import re
import subprocess
from pathlib import Path
from datetime import datetime

CONV_ID = "a07484cf-d546-4de7-bbdc-72762c6b60e9"
LOCAL_BRAIN_DIR = Path(f"/Users/shahidhasan/.gemini/antigravity/brain/{CONV_ID}")
LOCAL_LOGS_DIR = LOCAL_BRAIN_DIR / ".system_generated" / "logs"
TRANSCRIPT_FULL = LOCAL_LOGS_DIR / "transcript_full.jsonl"
TRANSCRIPT_COMPACT = LOCAL_LOGS_DIR / "transcript.jsonl"

VPS_HOST = "root@187.52.124.4"
VPS_AUTOMATION_DIR = "/var/www/automation-tools"
VPS_ART_ENGINE_DIR = "/var/www/art-engine"

def parse_transcript_to_markdown(source_file: Path) -> str:
    """Reads JSONL transcript and converts user and assistant messages to structured markdown."""
    if not source_file.exists():
        raise FileNotFoundError(f"Transcript file not found: {source_file}")

    md_lines = [
        "# Antigravity Session — Complete Conversation History",
        f"**Conversation ID:** `{CONV_ID}`  ",
        f"**Project:** Autonomous Multi-Platform AI Art Automation Engine (`art-engine`)  ",
        f"**Host VPS:** `187.52.124.4` (`/var/www/art-engine`)  ",
        f"**Exported At:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ",
        "\n---\n",
        "## Summary of Conversation Scope",
        "- **Goal:** Build, test, and deploy a fully autonomous AI art engine targeting Adobe Stock (SFTP), Freepik (SFTP 60022), Creative Fabrica, and Design Bundles.",
        "- **Infrastructure:** Bangladesh-compatible payment routing (Payoneer), Dahl free LLM + Replicate FLUX Schnell, GPT-4o-mini Vision QC, and Real-ESRGAN GPU upscaling.",
        "- **Status:** Code deployed, verified, PM2 configured, and test pipelines passed. Awaiting Adobe Stock and Freepik SFTP contributor credentials.",
        "\n---\n",
        "## Transcript Log\n"
    ]

    turn_count = 0
    with open(source_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except Exception:
                continue

            stype = entry.get("type")
            source = entry.get("source")
            content = entry.get("content")
            created_at = entry.get("created_at", "")

            if stype == "USER_INPUT" and source == "USER_EXPLICIT" and content:
                turn_count += 1
                clean_content = re.sub(r"<USER_REQUEST>\s*", "", content)
                clean_content = re.sub(r"\s*</USER_REQUEST>.*", "", clean_content, flags=re.DOTALL)
                clean_content = clean_content.strip()
                md_lines.append(f"### Turn {turn_count} — User (`{created_at}`)\n")
                md_lines.append(f"{clean_content}\n")

            elif stype == "PLANNER_RESPONSE" and source == "MODEL" and content:
                clean_resp = content.strip()
                if clean_resp:
                    md_lines.append(f"#### Assistant Response (`{created_at}`)\n")
                    md_lines.append(f"{clean_resp}\n\n---\n")

    return "\n".join(md_lines)

def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        print(f"Command failed: {' '.join(cmd)}\nStderr: {res.stderr}")
    return res

def main():
    print("1. Parsing conversation transcript to markdown...")
    source_file = TRANSCRIPT_FULL if TRANSCRIPT_FULL.exists() else TRANSCRIPT_COMPACT
    md_content = parse_transcript_to_markdown(source_file)
    
    local_output_dir = Path("/tmp/antigravity_sync")
    local_output_dir.mkdir(parents=True, exist_ok=True)
    
    local_history_md = local_output_dir / "CONVERSATION_HISTORY.md"
    local_history_md.write_text(md_content, encoding="utf-8")
    print(f"Generated {local_history_md} ({len(md_content)} bytes)")

    print("2. Ensuring remote directories exist on VPS...")
    dirs_to_create = [
        f"{VPS_AUTOMATION_DIR}/data/transcripts",
        f"{VPS_ART_ENGINE_DIR}/logs",
        f"{VPS_ART_ENGINE_DIR}/docs",
    ]
    mkdir_cmd = f"mkdir -p {' '.join(dirs_to_create)}"
    run_cmd(["ssh", VPS_HOST, mkdir_cmd])

    print("3. Syncing formatted conversation history to VPS...")
    # Sync to automation-tools transcripts
    run_cmd(["scp", str(local_history_md), f"{VPS_HOST}:{VPS_AUTOMATION_DIR}/data/transcripts/art_engine_conversation_history.md"])
    # Sync to art-engine logs & docs
    run_cmd(["scp", str(local_history_md), f"{VPS_HOST}:{VPS_ART_ENGINE_DIR}/logs/conversation_history.md"])
    run_cmd(["scp", str(local_history_md), f"{VPS_HOST}:{VPS_ART_ENGINE_DIR}/docs/CONVERSATION_HISTORY.md"])

    print("4. Syncing raw JSONL transcript to VPS...")
    if TRANSCRIPT_FULL.exists():
        run_cmd(["scp", str(TRANSCRIPT_FULL), f"{VPS_HOST}:{VPS_ART_ENGINE_DIR}/logs/transcript_full.jsonl"])
        run_cmd(["scp", str(TRANSCRIPT_FULL), f"{VPS_HOST}:{VPS_AUTOMATION_DIR}/data/transcripts/art_engine_transcript_full.jsonl"])
    if TRANSCRIPT_COMPACT.exists():
        run_cmd(["scp", str(TRANSCRIPT_COMPACT), f"{VPS_HOST}:{VPS_ART_ENGINE_DIR}/logs/transcript.jsonl"])
        run_cmd(["scp", str(TRANSCRIPT_COMPACT), f"{VPS_HOST}:{VPS_AUTOMATION_DIR}/data/transcripts/art_engine_transcript.jsonl"])

    print("5. Syncing developer implementation plan & key docs...")
    plan_file = LOCAL_BRAIN_DIR / "DEVELOPER_IMPLEMENTATION_PLAN.md"
    if plan_file.exists():
        run_cmd(["scp", str(plan_file), f"{VPS_HOST}:{VPS_ART_ENGINE_DIR}/docs/DEVELOPER_IMPLEMENTATION_PLAN.md"])
        run_cmd(["scp", str(plan_file), f"{VPS_HOST}:{VPS_AUTOMATION_DIR}/docs/DEVELOPER_IMPLEMENTATION_PLAN.md"])

    report_file = LOCAL_BRAIN_DIR / "etsy_ai_art_autonomous_system_report.md"
    if report_file.exists():
        run_cmd(["scp", str(report_file), f"{VPS_HOST}:{VPS_ART_ENGINE_DIR}/docs/ETSY_AI_ART_AUTONOMOUS_SYSTEM.md"])

    print("6. Verifying synchronized files on VPS...")
    verify_cmd = (
        f"ls -lh {VPS_AUTOMATION_DIR}/data/transcripts; "
        f"ls -lh {VPS_ART_ENGINE_DIR}/logs; "
        f"ls -lh {VPS_ART_ENGINE_DIR}/docs"
    )
    res = run_cmd(["ssh", VPS_HOST, verify_cmd])
    print(res.stdout)
    print("Synchronization complete!")

if __name__ == "__main__":
    main()
