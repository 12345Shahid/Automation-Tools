# 🎨 Autonomous Multi-Platform AI Art Engine

End-to-end automated art business pipeline generating 300 DPI printable wall art, interior framed mockups, SEO metadata (IPTC/XMP + CSV + listing text), ZIP bundles, and automated SFTP/FTP delivery.

## Platforms Supported
| Platform | Method | Automation | Payout |
|---|---|---|---|
| **Adobe Stock** | SFTP (`sftp.contributor.adobestock.com`) | Automated upload with embedded IPTC/XMP | Payoneer |
| **Freepik** | FTP (`ftp.freepik.com`) | Automated JPEG + companion CSV upload | Payoneer |
| **Creative Fabrica** | Manual Portal | Auto-staged ZIP bundle, 3 mockups, Print Guide PDF & `listing_details.txt` | Payoneer |
| **Design Bundles** | Manual Portal | Auto-staged ZIP bundle, 3 mockups, Print Guide PDF & `listing_details.txt` | Payoneer |

## Setup Credentials (`.env`)
Copy `.env.example` to `.env` (already created with placeholders) and fill in when ready:
1. `DAHL_API_KEY`: Free LLM inference (`https://inference.dahl.global/v1`) for Trends, Prompts, and SEO Copywriting (`$0.00`)
2. `REPLICATE_API_TOKEN`: Replicate token for FLUX Schnell generation, Gemini 2.5 Flash Vision QC, and GPU Real-ESRGAN 4x upscaling (optional — falls back to free Pollinations + OpenCV QC + CPU LANCZOS if omitted)
3. `GEMINI_API_KEY`: Optional direct Google AI Studio key (`https://aistudio.google.com`)
4. `ADOBE_SFTP_USER` / `ADOBE_SFTP_PASS`: From Adobe Stock Contributor Portal (after approval)
5. `FREEPIK_FTP_USER` / `FREEPIK_FTP_PASS`: From Freepik Contributor Portal (after approval)
6. `PAYONEER_ACCOUNT_EMAIL`: Your Payoneer payout email (for reference)

> While any credential remains a placeholder, the engine safely uses offline seasonal trend rotation, deterministic OpenCV Vision QC heuristics, SEO templates, and skips remote SFTP/FTP uploads cleanly while staging all local packages.

## Quick Commands
```bash
# Check configured vs placeholder credentials
python3 pipeline.py --check-creds

# Run 1 listing end-to-end (dry-run skips remote SFTP/FTP)
python3 pipeline.py --count 1 --dry-run

# Run a specific niche
python3 pipeline.py --count 1 --niche "Misty Countryside"

# Run full daily batch (uses daily_count in config.json)
python3 pipeline.py

# Run test suite
python3 -m unittest discover -s tests -p "test_*.py" -v
```
