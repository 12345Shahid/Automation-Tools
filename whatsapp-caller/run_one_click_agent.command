#!/bin/zsh
# One-Click Launcher for the Scheduled / Continuous Dual-Track WhatsApp Agent
# Double-click in Finder or run from Terminal: ./run_one_click_agent.command [extra flags]

set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "⚡ Launching Dual-Track WhatsApp Agent (Safe-Zone Batch)..."
echo "   Target: UAE Dental & Aesthetic Clinics (Dubai / Abu Dhabi / Sharjah)"
echo "   Tracks: Dual-Track Simultaneous (no_website + has_website)"
echo "   Master CSV: $SCRIPT_DIR/data/master_leads.csv"
echo ""

uv run python one_click_agent.py --max-send 50 --headless "$@"
