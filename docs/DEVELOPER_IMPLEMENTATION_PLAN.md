# AI Art Business — Full Developer Implementation Plan

> **Project**: Multi-Platform AI Art Automation Engine  
> **Prepared by**: Senior Developer (Antigravity AI)  
> **Prepared for**: Mid-level Developer Implementation  
> **Date**: 2026-11-27  
> **Budget**: \$0 upfront (all free tiers)  
> **Target Platforms**: Adobe Stock, Freepik, Creative Fabrica, Design Bundles  

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture](#2-system-architecture)
3. [Repository Structure](#3-repository-structure)
4. [Environment & Dependencies](#4-environment--dependencies)
5. [Module 1 — Trend Research Engine](#5-module-1--trend-research-engine)
6. [Module 2 — Art Prompt Synthesizer](#6-module-2--art-prompt-synthesizer)
7. [Module 3 — Image Generation Worker](#7-module-3--image-generation-worker)
8. [Module 4 — Vision QC Gate](#8-module-4--vision-qc-gate)
9. [Module 5 — 300 DPI Upscaler + Multi-Ratio Cropper](#9-module-5--300-dpi-upscaler--multi-ratio-cropper)
10. [Module 6 — Mockup Compositor](#10-module-6--mockup-compositor)
11. [Module 7 — SEO & Metadata Copywriter](#11-module-7--seo--metadata-copywriter)
12. [Module 8 — File Packager](#12-module-8--file-packager)
13. [Publishing Adapters](#13-publishing-adapters)
14. [Orchestrator / Pipeline Runner](#14-orchestrator--pipeline-runner)
15. [Configuration & Secrets](#15-configuration--secrets)
16. [Build Order for Developer](#16-build-order-for-developer)
17. [Testing Checklist](#17-testing-checklist)
18. [Deployment on VPS](#18-deployment-on-vps)
19. [Credentials Needed From Owner](#19-credentials-needed-from-owner)

---

## 1. Project Overview

### Goal
Build a fully autonomous AI art business engine that:
- Researches trending art niches daily
- Generates high-quality AI wall art and clip art
- Quality-checks every image automatically
- Upscales to print-ready 300 DPI
- Writes SEO-optimised titles, descriptions, and keywords
- Publishes to Adobe Stock and Freepik automatically via SFTP/FTP
- Packages ready-to-upload bundles for Creative Fabrica and Design Bundles (manual upload by owner)

### Business Model
- Sell AI-generated digital art as instant downloads
- Price range: \$3–\$10 per listing
- One creation → infinite resales (zero COGS after creation)
- Target: generate 5–10 new listings per day
- Build a catalog of 1,000+ listings over 6 months

### Platforms Summary

| Platform | Upload Method | Automation Level | Payout Method |
|---|---|---|---|
| Adobe Stock | SFTP | ✅ 100% Automated | Payoneer |
| Freepik | FTP | ✅ 100% Automated | Payoneer |
| Creative Fabrica | Manual Dashboard | 🔶 Semi (server preps bundle) | Payoneer |
| Design Bundles | Manual Dashboard | 🔶 Semi (server preps bundle) | Payoneer |

---

## 2. System Architecture

### High-Level Flow

```mermaid
flowchart TD
    A["🔍 Module 1\nTrend Research Engine"] --> B["✍️ Module 2\nPrompt Synthesizer"]
    B --> C["🎨 Module 3\nImage Generator\nPollinations.ai FLUX"]
    C --> D{"🔎 Module 4\nVision QC Gate\nGemini Vision API"}
    D -- "Score < 7/10\nREJECT" --> C
    D -- "Score ≥ 7/10\nPASS" --> E["📐 Module 5\nUpscaler + Cropper\nReal-ESRGAN + Pillow"]
    E --> F["🖼️ Module 6\nMockup Compositor\nOpenCV"]
    F --> G["📝 Module 7\nSEO Copywriter\nGemini API"]
    G --> H["📦 Module 8\nFile Packager\nzipfile + ReportLab"]
    H --> I["📤 Adapter A\nAdobe Stock SFTP\nparamiko"]
    H --> J["📤 Adapter B\nFreepik FTP\nftplib"]
    H --> K["📁 Adapter C\nCreative Fabrica\nLocal Folder Prep"]
    H --> L["📁 Adapter D\nDesign Bundles\nLocal Folder Prep"]
```

### Concept: Hub-and-Spoke

The **core engine** (Modules 1–8) is shared and runs once per job. At the publishing stage, it **branches into 4 platform-specific adapters**. Each adapter only knows how to deliver files to its own platform. This keeps the core clean and makes adding new platforms easy in future.

---

## 3. Repository Structure

```
/var/www/art-engine/
│
├── .env                          # All secrets (never commit to git)
├── config.json                   # Niche list, daily count, platform toggles
├── requirements.txt              # Python pip dependencies
├── pipeline.py                   # Main orchestrator — runs the full pipeline
│
├── modules/
│   ├── __init__.py
│   ├── trend_research.py         # Module 1: Trend Research Engine
│   ├── prompt_synthesizer.py     # Module 2: Art Prompt Synthesizer
│   ├── image_generator.py        # Module 3: Image Generation Worker
│   ├── vision_qc.py              # Module 4: Vision QC Gate
│   ├── upscaler.py               # Module 5: Upscaler + Multi-Ratio Cropper
│   ├── mockup_compositor.py      # Module 6: Mockup Compositor
│   ├── seo_copywriter.py         # Module 7: SEO & Metadata Copywriter
│   └── file_packager.py          # Module 8: File Packager
│
├── adapters/
│   ├── __init__.py
│   ├── adobe_stock.py            # Adapter A: Adobe Stock SFTP
│   ├── freepik.py                # Adapter B: Freepik FTP
│   ├── creative_fabrica.py       # Adapter C: Creative Fabrica file prep
│   └── design_bundles.py         # Adapter D: Design Bundles file prep
│
├── assets/
│   └── mockup_frames/            # 5 PNG interior frame templates (provided separately)
│       ├── frame_living_room.png
│       ├── frame_bedroom.png
│       ├── frame_office.png
│       ├── frame_hallway.png
│       └── frame_gallery_wall.png
│
├── output/
│   ├── raw/                      # Raw generated JPEG from API
│   ├── upscaled/                 # Upscaled + cropped files (per job_id folder)
│   ├── mockups/                  # Styled mockup JPEGs (per job_id folder)
│   ├── packages/                 # Final ZIP bundles (per job_id folder)
│   └── review/                   # Creative Fabrica + Design Bundles ready-to-upload folders
│
├── logs/
│   └── pipeline.log              # Daily run logs
│
├── tools/
│   └── install_realesrgan.sh     # One-time setup script for Real-ESRGAN
│
└── ecosystem.config.js           # PM2 config for daemon management
```

---

## 4. Environment & Dependencies

### Python Dependencies (`requirements.txt`)

```
google-generativeai>=0.8.0    # Gemini API (LLM + Vision)
Pillow>=10.0.0                 # Image processing, cropping, resizing
opencv-python-headless>=4.9.0  # Mockup compositing (no GUI needed)
paramiko>=3.4.0                # SFTP for Adobe Stock
piexif>=1.1.3                  # IPTC/EXIF metadata injection into JPEG
reportlab>=4.0.0               # PDF generation for download guides
requests>=2.31.0               # HTTP calls to Pollinations.ai
python-dotenv>=1.0.0           # Load .env secrets
```

### System Dependencies (install once on VPS)

```bash
# Real-ESRGAN (AI upscaler)
pip install basicsr facexlib gfpgan
pip install realesrgan

# Or download the binary:
wget https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-ubuntu.zip
unzip realesrgan-ncnn-vulkan-20220424-ubuntu.zip -d /usr/local/bin/realesrgan

# ExifTool (alternative to piexif for robust IPTC writing)
apt-get install -y libimage-exiftool-perl
```

### Python Version
Requires **Python 3.10+**. VPS already has Python 3.12 — no changes needed.

---

## 5. Module 1 — Trend Research Engine

**File**: `modules/trend_research.py`  
**Purpose**: Identify what art niches are selling right now and return the top 3 niche targets for today's run.

### Inputs
- `config.json` → `niche_pool` (array of 30–50 broad categories)
- Current date (for seasonal logic)

### Outputs
- `List[dict]` — e.g.:
  ```json
  [
    {"niche": "Misty Countryside", "style": "antique oil painting", "season": "winter"},
    {"niche": "Vintage Christmas", "style": "retro illustration", "season": "winter"},
    {"niche": "Japanese Zen Garden", "style": "watercolor", "season": "neutral"}
  ]
  ```

### Logic

1. **Seasonal filter** — Based on current month, filter the niche pool to seasonally relevant categories. Example: November–January → push Christmas, winter, cozy, hygge themes.

2. **Gemini LLM trend query** — Send a prompt to Gemini asking: *"Given today's date is {date}, which 3 art niches from this list are most likely to be in high demand on stock art and digital download platforms right now? List: {niche_pool}"*

3. **Niche rotation** — Track which niches were used in the past 7 days (store in `logs/niche_history.json`). Exclude recently used niches to avoid repetition.

4. **Return** the top 3 niche dicts.

### Gemini API Call Pattern

```python
import google.generativeai as genai
genai.configure(api_key=os.environ["GEMINI_API_KEY"])
model = genai.GenerativeModel("gemini-1.5-flash")

response = model.generate_content(prompt)
result = response.text  # parse as JSON
```

> [!NOTE]  
> Use `gemini-1.5-flash` (free tier, 15 requests/minute, 1 million tokens/day). Do NOT use `gemini-1.5-pro` — it has lower free limits.

---

## 6. Module 2 — Art Prompt Synthesizer

**File**: `modules/prompt_synthesizer.py`  
**Purpose**: Convert a niche dict into a structured, detailed, legally-safe image generation prompt.

### Inputs
- One niche dict from Module 1

### Outputs
- `dict` with prompt components:
  ```json
  {
    "positive_prompt": "Misty English countryside at dawn, antique oil painting style, warm golden tones, rolling hills, old stone farmhouse, soft fog over meadow, detailed brushwork, museum quality, 8k resolution",
    "negative_prompt": "cartoon, anime, watermark, text, logo, blurry, low quality, person, face, Disney, trademark, copyrighted character, living artist style",
    "job_id": "20261127_misty_countryside_001",
    "niche": "Misty Countryside",
    "style": "antique oil painting"
  }
  ```

### Prompt Schema

The developer must ask Gemini to build the prompt using these **required components**:

| Component | Example Value |
|---|---|
| Subject | Misty English countryside at dawn |
| Art Style | Antique oil painting |
| Colour Palette | Warm golden, amber, soft grey |
| Composition | Rule of thirds, wide landscape |
| Mood | Peaceful, nostalgic |
| Technical Quality | 8k, museum quality, detailed brushwork |
| Print Format | Horizontal landscape orientation |

### Negative Prompt (Hard-Coded — Never Remove)

```
cartoon, anime, watermark, text, logo, signature, blurry, low quality, 
pixelated, person, face, human, child, Disney, Marvel, trademark, 
copyrighted character, living artist name, Banksy, Warhol, Basquiat,
violent, explicit, nsfw, weapon
```

> [!IMPORTANT]  
> The negative prompt list is a **legal safety requirement**. Never remove terms related to Disney, trademarks, or living artists. Adobe Stock and Freepik will reject (and may ban) accounts that upload copyrighted-style content.

### Job ID Format

```python
from datetime import datetime
import re

slug = re.sub(r'[^a-z0-9]', '_', niche["niche"].lower())
job_id = f"{datetime.now().strftime('%Y%m%d')}_{slug}_{sequence_number:03d}"
# e.g. "20261127_misty_countryside_001"
```

---

## 7. Module 3 — Image Generation Worker

**File**: `modules/image_generator.py`  
**Purpose**: Call an AI image generation API, download the resulting JPEG, and save to `output/raw/`.

### Primary API: Pollinations.ai FLUX (Free, No Key)

```
GET https://image.pollinations.ai/prompt/{url_encoded_prompt}?width=2048&height=2048&model=flux&nologo=true&seed={random_seed}
```

- **No API key required**
- Returns a JPEG image directly
- Supports `width`, `height`, `model`, `seed` parameters
- Max recommended size: 2048×2048 (we upscale later)

### Fallback API: HuggingFace Inference (Free Tier)

```
POST https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-dev
Headers: Authorization: Bearer {HF_TOKEN}
Body: {"inputs": "{positive_prompt}"}
```

- Requires free HuggingFace account + token
- Rate limited but free
- Use when Pollinations.ai is slow or unresponsive

### Implementation Requirements

```python
def generate_image(prompt_dict: dict) -> str:
    """
    Returns: absolute path to saved JPEG in output/raw/
    Raises: RuntimeError if all attempts fail after 3 retries
    """
```

1. **Retry logic**: Try Pollinations.ai up to 3 times with 10-second waits between attempts
2. **On 3rd failure**: Switch to HuggingFace fallback
3. **On HuggingFace failure**: Log error, raise `RuntimeError`, skip this job
4. **Random seed**: Use `random.randint(1, 999999)` on each attempt for variety
5. **Save path**: `output/raw/{job_id}.jpg`
6. **Validate download**: Check file size > 50 KB before accepting

### Timeout Settings

```python
response = requests.get(url, timeout=60)  # 60 seconds for image generation
```

---

## 8. Module 4 — Vision QC Gate

**File**: `modules/vision_qc.py`  
**Purpose**: Use Gemini Vision API to score the generated image. Reject poor-quality images before spending time on upscaling.

### Inputs
- `image_path`: path to raw JPEG
- `prompt_dict`: the original prompt (for context)

### Outputs
- `dict`:
  ```json
  {
    "score": 8,
    "pass": true,
    "feedback": "Good composition, warm tones, clean brushwork. No artifacts."
  }
  ```

### Gemini Vision API Call

```python
import PIL.Image
image = PIL.Image.open(image_path)

model = genai.GenerativeModel("gemini-1.5-flash")
response = model.generate_content([
    f"""You are a professional art director reviewing AI-generated wall art for a stock marketplace.
    
    Score this image on a scale of 1–10 based on:
    1. Composition quality (rule of thirds, visual balance)
    2. Colour harmony and palette appeal
    3. Absence of visual artifacts, glitches, or distortions
    4. Resolution and detail level
    5. Commercial appeal for home decor buyers
    
    The intended style was: {prompt_dict['style']}
    The intended subject was: {prompt_dict['niche']}
    
    Reply ONLY in this exact JSON format:
    {{"score": <1-10>, "pass": <true if score >= 7>, "feedback": "<one sentence>"}}
    """,
    image
])
```

### Scoring Rules

| Score | Action |
|---|---|
| 1–6 | REJECT → trigger Module 3 again (new seed) |
| 7–10 | PASS → proceed to Module 5 |

### Max Rejection Limit

If an image is rejected **3 times in a row**, log the failure and skip this niche/job entirely. Move to the next niche. Do not loop infinitely.

---

## 9. Module 5 — 300 DPI Upscaler + Multi-Ratio Cropper

**File**: `modules/upscaler.py`  
**Purpose**: Upscale the raw 2048×2048 image to print-ready quality, then crop to 5 standard print ratios.

### Step 1: Upscale with Real-ESRGAN

```python
import subprocess

def upscale_image(input_path: str, output_path: str) -> str:
    cmd = [
        "realesrgan-ncnn-vulkan",
        "-i", input_path,
        "-o", output_path,
        "-n", "realesrgan-x4plus-anime",  # or realesrgan-x4plus for photorealism
        "-s", "4"   # 4x upscale: 2048 → 8192px
    ]
    subprocess.run(cmd, check=True)
    return output_path
```

> [!TIP]  
> If the VPS CPU is too slow for Real-ESRGAN, use the Python `realesrgan` package instead:  
> `pip install realesrgan` — same quality, runs in-process via PyTorch.

### Step 2: Crop to 5 Standard Print Ratios

After upscaling to 8192px, use **Pillow** to centre-crop into 5 ratios:

| Ratio | Print Format | Min Resolution | Output Filename |
|---|---|---|---|
| 2:3 | 20×30", 24×36" | 4800×7200px | `{job_id}_2x3.jpg` |
| 3:4 | 18×24", 12×16" | 3600×4800px | `{job_id}_3x4.jpg` |
| 4:5 | 8×10", 16×20" | 3840×4800px | `{job_id}_4x5.jpg` |
| 11:14 | 11×14" (popular US) | 3300×4200px | `{job_id}_11x14.jpg` |
| 1:1.414 | ISO A-series (A1–A4) | 4961×7016px | `{job_id}_iso_a.jpg` |

```python
from PIL import Image

def centre_crop(img: Image, ratio: tuple) -> Image:
    target_w, target_h = ratio
    img_w, img_h = img.size
    # Fit ratio inside the image
    if img_w / img_h > target_w / target_h:
        new_w = int(img_h * target_w / target_h)
        offset = (img_w - new_w) // 2
        return img.crop((offset, 0, offset + new_w, img_h))
    else:
        new_h = int(img_w * target_h / target_w)
        offset = (img_h - new_h) // 2
        return img.crop((0, offset, img_w, offset + new_h))
```

### DPI Embedding

When saving JPEGs, embed 300 DPI metadata:
```python
cropped.save(output_path, "JPEG", quality=95, dpi=(300, 300))
```

### Output Folder
All 5 files go into `output/upscaled/{job_id}/`

---

## 10. Module 6 — Mockup Compositor

**File**: `modules/mockup_compositor.py`  
**Purpose**: Place the wall art onto pre-made interior photo frames using OpenCV perspective warping. This makes the listings look professional and lifestyle-oriented.

### Pre-made Frame Templates

The developer must create (or source from free CC0 sites) **5 PNG frame templates**:
- Each PNG has a **transparent or green-screen rectangle** where the art goes
- Save to `assets/mockup_frames/`
- Recommended size: 2000×1500px JPEGs with art area clearly defined

**Free sources for frame mockups:**
- Unsplash (free, CC0)
- Pexels
- Mockup World (free tier)

For each template, the developer must **hardcode the 4 corner coordinates** of the art area in pixels:

```python
FRAME_CORNERS = {
    "living_room": [(245, 180), (965, 180), (965, 785), (245, 785)],
    "bedroom":     [(310, 220), (890, 220), (890, 760), (310, 760)],
    # ... etc
}
```

### OpenCV Perspective Warp

```python
import cv2
import numpy as np

def composite_mockup(art_path: str, frame_path: str, corners: list) -> np.ndarray:
    art = cv2.imread(art_path)
    frame = cv2.imread(frame_path)
    
    h, w = art.shape[:2]
    src_pts = np.float32([[0,0],[w,0],[w,h],[0,h]])
    dst_pts = np.float32(corners)
    
    M = cv2.getPerspectiveTransform(src_pts, dst_pts)
    warped = cv2.warpPerspective(art, M, (frame.shape[1], frame.shape[0]))
    
    # Create mask and blend
    mask = np.zeros(frame.shape[:2], dtype=np.uint8)
    cv2.fillPoly(mask, [np.int32(corners)], 255)
    result = frame.copy()
    result[mask == 255] = warped[mask == 255]
    return result
```

### Output
- 3 mockup JPEGs (using the 3 best-looking frame templates) per job
- Save to `output/mockups/{job_id}/mockup_1.jpg`, `mockup_2.jpg`, `mockup_3.jpg`

---

## 11. Module 7 — SEO & Metadata Copywriter

**File**: `modules/seo_copywriter.py`  
**Purpose**: Generate platform-optimised titles, descriptions, and 50 keyword tags using Gemini API. Then embed metadata into files using `piexif`.

### Gemini LLM Call — Generate SEO Content

```python
prompt = f"""
You are an expert SEO copywriter for digital art marketplaces (Adobe Stock, Freepik).

Generate metadata for a wall art print with this information:
- Niche: {niche}
- Art Style: {style}
- Target buyer: someone decorating their home

Return ONLY valid JSON in this exact format:
{{
  "title": "<max 140 characters, keyword-rich, no ALL CAPS>",
  "description": "<2-3 sentences describing the art for buyers, mention print-ready and high resolution>",
  "keywords": ["keyword1", "keyword2", ... <exactly 50 keywords, single words or short 2-word phrases>]
}}
"""
```

### Platform-Specific Metadata Handling

#### Adobe Stock — IPTC Metadata Embedded in JPEG

Adobe Stock reads **IPTC data embedded inside the JPEG file**. Use `piexif` or `exiftool`:

```python
# Using exiftool (most reliable)
import subprocess

def embed_iptc_exiftool(image_path: str, title: str, keywords: list):
    keywords_str = ",".join(keywords[:50])
    subprocess.run([
        "exiftool",
        f"-Title={title}",
        f"-Keywords={keywords_str}",
        f"-Description={title}",
        "-overwrite_original",
        image_path
    ], check=True)
```

**Adobe Stock submission file**: The main JPEG with IPTC embedded. No separate metadata file needed.

#### Freepik — CSV Metadata File

Freepik requires a companion **CSV file** alongside the JPEG:

```python
import csv

def write_freepik_csv(csv_path: str, filename: str, title: str, keywords: list):
    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['Filename', 'Title', 'Keywords'])
        writer.writerow([filename, title, ','.join(keywords[:50])])
```

#### Creative Fabrica & Design Bundles — Text File

```python
def write_listing_details(output_dir: str, metadata: dict):
    path = os.path.join(output_dir, "listing_details.txt")
    with open(path, 'w') as f:
        f.write(f"TITLE:\n{metadata['title']}\n\n")
        f.write(f"DESCRIPTION:\n{metadata['description']}\n\n")
        f.write(f"TAGS:\n{', '.join(metadata['keywords'][:30])}\n")
        f.write("\nFILES IN THIS PACKAGE:\n")
        for ratio in ["2x3", "3x4", "4x5", "11x14", "iso_a"]:
            f.write(f"  - {metadata['job_id']}_{ratio}.jpg\n")
```

---

## 12. Module 8 — File Packager

**File**: `modules/file_packager.py`  
**Purpose**: Bundle all files into the correct format for each platform.

### Output Structure Per Job

```
output/packages/{job_id}/
├── adobe/
│   └── {job_id}_adobe.jpg          # IPTC-embedded, 2:3 ratio (most common)
│
├── freepik/
│   ├── {job_id}.jpg                 # 4:5 ratio
│   └── {job_id}_metadata.csv        # Companion CSV
│
└── review/
    ├── creative_fabrica/
    │   ├── {job_id}_bundle.zip      # ZIP of all 5 ratios
    │   ├── mockup_1.jpg
    │   ├── mockup_2.jpg
    │   ├── mockup_3.jpg
    │   └── listing_details.txt
    └── design_bundles/
        ├── {job_id}_bundle.zip      # Same ZIP
        ├── mockup_1.jpg
        ├── mockup_2.jpg
        └── listing_details.txt
```

### ZIP Creation

```python
import zipfile

def create_bundle_zip(upscaled_dir: str, zip_output_path: str):
    with zipfile.ZipFile(zip_output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for f in os.listdir(upscaled_dir):
            if f.endswith('.jpg'):
                zf.write(os.path.join(upscaled_dir, f), f)
```

> [!NOTE]  
> The PDF download guide mentioned in earlier planning has been **simplified out** — it adds complexity without improving acceptance rate. Use the `listing_details.txt` instead. If the owner wants to add a PDF later, use `reportlab` to generate a simple 1-page print instructions guide.

---

## 13. Publishing Adapters

### Adapter A — Adobe Stock (SFTP via `paramiko`)

**File**: `adapters/adobe_stock.py`

Adobe Stock Contributor SFTP details:
- **Host**: `sftp.contributor.adobestock.com`
- **Port**: `22`
- **Username**: provided by Adobe after account approval
- **Remote path**: `/` (upload directly to root of contributor FTP)

```python
import paramiko

def upload_to_adobe_stock(local_file: str, filename: str):
    transport = paramiko.Transport((ADOBE_SFTP_HOST, 22))
    transport.connect(username=ADOBE_SFTP_USER, password=ADOBE_SFTP_PASS)
    sftp = paramiko.SFTPClient.from_transport(transport)
    sftp.put(local_file, f"/{filename}")
    sftp.close()
    transport.close()
```

**What to upload**: The single IPTC-embedded JPEG from `output/packages/{job_id}/adobe/`

**Adobe Stock processing**: After upload, images appear in the contributor dashboard within a few hours. Adobe auto-processes them. Status changes from "In Review" to "Approved" or "Rejected" within 24–72 hours.

---

### Adapter B — Freepik (FTP via `ftplib`)

**File**: `adapters/freepik.py`

Freepik Contributor FTP details:
- **Host**: provided by Freepik after account approval
- **Port**: `21`
- **Username/Password**: from Freepik contributor dashboard

```python
from ftplib import FTP

def upload_to_freepik(local_jpeg: str, local_csv: str):
    ftp = FTP(FREEPIK_FTP_HOST)
    ftp.login(FREEPIK_FTP_USER, FREEPIK_FTP_PASS)
    
    with open(local_jpeg, 'rb') as f:
        ftp.storbinary(f'STOR {os.path.basename(local_jpeg)}', f)
    
    with open(local_csv, 'rb') as f:
        ftp.storbinary(f'STOR {os.path.basename(local_csv)}', f)
    
    ftp.quit()
```

---

### Adapter C — Creative Fabrica (Local Folder Prep)

**File**: `adapters/creative_fabrica.py`

No API or FTP. This adapter simply confirms the review folder is properly organised and **notifies the owner**.

```python
def prepare_creative_fabrica_package(job_id: str):
    review_path = f"output/packages/{job_id}/review/creative_fabrica/"
    # Verify all required files exist
    required = [f"{job_id}_bundle.zip", "mockup_1.jpg", "listing_details.txt"]
    missing = [f for f in required if not os.path.exists(os.path.join(review_path, f))]
    if missing:
        raise FileNotFoundError(f"Missing files: {missing}")
    
    print(f"[CREATIVE FABRICA] Package ready at: {review_path}")
    print(f"[ACTION REQUIRED] Please upload manually at: https://www.creativefabrica.com/studio/")
    return review_path
```

---

### Adapter D — Design Bundles (Local Folder Prep)

**File**: `adapters/design_bundles.py`

Same pattern as Adapter C.

```python
def prepare_design_bundles_package(job_id: str):
    review_path = f"output/packages/{job_id}/review/design_bundles/"
    # Same verification logic as Creative Fabrica
    print(f"[DESIGN BUNDLES] Package ready at: {review_path}")
    print(f"[ACTION REQUIRED] Upload at: https://www.designbundles.net/sell/upload")
    return review_path
```

---

## 14. Orchestrator / Pipeline Runner

**File**: `pipeline.py`

This is the **main entry point**. It calls each module in order and handles errors gracefully.

### Pipeline Logic

```python
import json
import logging
from modules import (trend_research, prompt_synthesizer, image_generator, 
                     vision_qc, upscaler, mockup_compositor, seo_copywriter, 
                     file_packager)
from adapters import adobe_stock, freepik, creative_fabrica, design_bundles

def run_pipeline():
    config = load_config()
    log = setup_logging()
    
    # Step 1: Get today's niches
    niches = trend_research.get_trending_niches(config)
    
    for niche in niches[:config["daily_count"]]:
        try:
            log.info(f"Starting job for niche: {niche['niche']}")
            
            # Step 2: Build prompt
            prompt = prompt_synthesizer.build_prompt(niche)
            
            # Step 3: Generate image (with retry)
            raw_path = image_generator.generate_image(prompt)
            
            # Step 4: QC check
            qc_result = vision_qc.check_image(raw_path, prompt)
            if not qc_result["pass"]:
                # Retry up to 3 times
                ...
            
            # Step 5: Upscale + crop
            upscaled_dir = upscaler.process(raw_path, prompt["job_id"])
            
            # Step 6: Mockups
            mockup_dir = mockup_compositor.create_mockups(
                upscaled_dir, prompt["job_id"]
            )
            
            # Step 7: SEO metadata
            metadata = seo_copywriter.generate_metadata(prompt)
            seo_copywriter.embed_metadata(upscaled_dir, metadata)
            
            # Step 8: Package files
            packages = file_packager.package_all(
                upscaled_dir, mockup_dir, metadata, prompt["job_id"]
            )
            
            # Publish based on config toggles
            if config["platforms"]["adobe_stock"]:
                adobe_stock.upload(packages["adobe"])
                log.info(f"[ADOBE STOCK] Uploaded: {prompt['job_id']}")
            
            if config["platforms"]["freepik"]:
                freepik.upload(packages["freepik"])
                log.info(f"[FREEPIK] Uploaded: {prompt['job_id']}")
            
            if config["platforms"]["creative_fabrica"]:
                creative_fabrica.prepare_creative_fabrica_package(prompt["job_id"])
            
            if config["platforms"]["design_bundles"]:
                design_bundles.prepare_design_bundles_package(prompt["job_id"])
            
            log.info(f"[DONE] Job {prompt['job_id']} completed successfully")
            
        except Exception as e:
            log.error(f"[FAILED] Job for {niche['niche']}: {e}")
            continue  # Don't stop the whole run for one failure

if __name__ == "__main__":
    run_pipeline()
```

---

## 15. Configuration & Secrets

### `.env` File (Never commit to Git)

```bash
# AI APIs
GEMINI_API_KEY=your_key_from_aistudio.google.com
HUGGINGFACE_TOKEN=your_token_from_huggingface.co

# Adobe Stock SFTP (fill after account approval)
ADOBE_SFTP_HOST=sftp.contributor.adobestock.com
ADOBE_SFTP_USER=
ADOBE_SFTP_PASS=

# Freepik FTP (fill after account approval)
FREEPIK_FTP_HOST=
FREEPIK_FTP_USER=
FREEPIK_FTP_PASS=
```

### `config.json`

```json
{
  "daily_count": 5,
  "max_qc_retries": 3,
  "platforms": {
    "adobe_stock": true,
    "freepik": true,
    "creative_fabrica": true,
    "design_bundles": true
  },
  "niche_pool": [
    "Misty Countryside",
    "Vintage Christmas",
    "Japanese Zen Garden",
    "Boho Wildflowers",
    "Abstract Gold Geometric",
    "Coastal Seascape",
    "Autumn Forest Path",
    "Nordic Minimalist",
    "Victorian Botanical",
    "Celestial Moon Phase",
    "Desert Landscape",
    "Mountain at Sunrise",
    "Tropical Palm Leaf",
    "Vintage World Map",
    "Abstract Fluid Art",
    "Cherry Blossom",
    "Scandinavian Folk Art",
    "Farmhouse Rooster",
    "Rustic Barn Scene",
    "Art Deco Architecture",
    "Watercolour Butterfly",
    "Vintage Mushroom Illustration",
    "Retro Typewriter",
    "Geometric Animal Portrait",
    "Underwater Coral",
    "Night Sky Milky Way",
    "French Countryside Lavender",
    "Ancient Map Illustration",
    "Peony Floral Study",
    "Impressionist Paris Street"
  ]
}
```

---

## 16. Build Order for Developer

> [!IMPORTANT]  
> Build in this exact order. Each phase produces a testable output. Never skip ahead.

### Phase 1 — Image Generation + QC *(Week 1)*

**Goal**: Prove the system can generate and assess one image end-to-end.

1. Create `modules/image_generator.py`
2. Create `modules/vision_qc.py`
3. Write a test script: `test_phase1.py`
   - Hardcode a sample prompt
   - Call `generate_image()` → save to `output/raw/test_001.jpg`
   - Call `check_image()` → print QC score
4. ✅ **Phase 1 complete when**: One image is generated and QC score is printed

---

### Phase 2 — Upscaling + Mockups *(Week 1)*

**Goal**: Prove upscaling and mockup compositing work.

1. Install Real-ESRGAN on VPS (run `tools/install_realesrgan.sh`)
2. Create `modules/upscaler.py`
3. Source and place 5 mockup frame PNGs in `assets/mockup_frames/`
4. Create `modules/mockup_compositor.py` — hardcode corner coordinates for each frame
5. Write `test_phase2.py`
   - Use the Phase 1 raw image
   - Call `upscaler.process()` → check 5 ratio files in `output/upscaled/`
   - Call `mockup_compositor.create_mockups()` → check 3 mockups in `output/mockups/`
6. ✅ **Phase 2 complete when**: 5 ratio files and 3 mockup JPEGs exist and look correct

---

### Phase 3 — Trend + Prompt Generation *(Week 2)*

**Goal**: Prove the AI-driven niche and prompt pipeline works.

1. Create `modules/trend_research.py`
2. Create `modules/prompt_synthesizer.py`
3. Write `test_phase3.py`
   - Call `get_trending_niches()` → print top 3 niches
   - For each niche, call `build_prompt()` → print the full prompt dict
4. ✅ **Phase 3 complete when**: 3 niche dicts with prompts are printed without errors

---

### Phase 4 — Metadata + Packaging *(Week 2)*

**Goal**: Prove all metadata is generated correctly and files are packaged.

1. Create `modules/seo_copywriter.py`
2. Create `modules/file_packager.py`
3. Write `test_phase4.py`
   - Use a real job_id from Phase 1–2
   - Call `generate_metadata()` → print title, description, 50 keywords
   - Call `embed_metadata()` → verify IPTC data with `exiftool -Title {file}`
   - Call `package_all()` → check folder structure in `output/packages/`
4. ✅ **Phase 4 complete when**: IPTC embedded, CSV exists, ZIP bundle created, `listing_details.txt` exists

---

### Phase 5 — Adobe Stock Adapter *(Week 3)*

**Goal**: Successfully push one file to Adobe Stock contributor dashboard.

1. Owner must have an approved Adobe Stock contributor account
2. Owner provides SFTP credentials → add to `.env`
3. Create `adapters/adobe_stock.py`
4. Write `test_phase5.py`
   - Use packaged file from Phase 4
   - Call `upload()` → watch for SFTP success log
5. Owner logs into Adobe Stock contributor portal and confirms file appears
6. ✅ **Phase 5 complete when**: File visible in Adobe Stock contributor dashboard

---

### Phase 6 — Freepik Adapter *(Week 3)*

**Goal**: Successfully push one JPEG + CSV to Freepik contributor dashboard.

1. Owner must have an approved Freepik contributor account
2. Owner provides FTP credentials → add to `.env`
3. Create `adapters/freepik.py`
4. Write `test_phase6.py`
5. Owner confirms file appears in Freepik contributor panel
6. ✅ **Phase 6 complete when**: File + CSV visible in Freepik contributor panel

---

### Phase 7 — Creative Fabrica + Design Bundles Adapters *(Week 3)*

**Goal**: Confirm the review folder is complete and correctly structured.

1. Create `adapters/creative_fabrica.py`
2. Create `adapters/design_bundles.py`
3. Run `test_phase7.py`
   - Call both prepare functions
   - Verify all required files are in the review folders
4. Owner manually reviews the folder and confirms it looks correct
5. ✅ **Phase 7 complete when**: Owner confirms folder structure and files are correct for manual upload

---

### Phase 8 — Full Pipeline + PM2 + Cron *(Week 4)*

**Goal**: One complete automated end-to-end run as a background daemon.

1. Create `pipeline.py` (the full orchestrator)
2. Create `ecosystem.config.js` (PM2 config — see Section 18)
3. Run once manually: `python3 pipeline.py`
4. Confirm all outputs generated for all 5 niches
5. Register with PM2: `pm2 start ecosystem.config.js`
6. Add cron to run daily at 6:00 AM Bangladesh time (UTC+6 = 00:00 UTC):
   ```bash
   0 0 * * * /usr/bin/python3 /var/www/art-engine/pipeline.py >> /var/www/art-engine/logs/pipeline.log 2>&1
   ```
7. ✅ **Phase 8 complete when**: One full daily run completes automatically without manual intervention

---

## 17. Testing Checklist

### Module-Level Tests

| Module | Test | Expected Result |
|---|---|---|
| image_generator | Generate 1 image with sample prompt | File saved to `output/raw/`, size > 50 KB |
| vision_qc | Run QC on a known good image | Score ≥7, `pass: true` |
| vision_qc | Run QC on a deliberately bad/blurry image | Score <7, `pass: false` |
| upscaler | Upscale 1 raw image | 5 ratio files in `output/upscaled/{job_id}/` |
| upscaler | Check DPI of output | `exiftool {file}` → DPI: 300 |
| mockup_compositor | Create mockups | 3 JPEG mockups in `output/mockups/{job_id}/` |
| seo_copywriter | Generate metadata | Valid JSON with title ≤140 chars + 50 keywords |
| seo_copywriter | Embed IPTC | `exiftool {file}` shows Title and Keywords |
| file_packager | Package one job | All folder structure correct per Section 12 |
| adobe_stock | SFTP upload | File appears in Adobe Stock dashboard |
| freepik | FTP upload | File + CSV appear in Freepik dashboard |
| trend_research | Get niches | Returns 3 valid niche dicts |
| prompt_synthesizer | Build prompt | Positive + negative prompts, valid job_id |

### Integration Test

Run `pipeline.py` once with `daily_count: 1` and verify:
- [ ] 1 niche selected
- [ ] 1 prompt built
- [ ] 1 image generated
- [ ] QC passed (or retried up to 3x)
- [ ] 5 ratio files created
- [ ] 3 mockups created
- [ ] Metadata generated and embedded
- [ ] Package folder complete
- [ ] Adobe Stock SFTP upload confirmed
- [ ] Freepik FTP upload confirmed
- [ ] Creative Fabrica review folder ready
- [ ] Design Bundles review folder ready
- [ ] Log entry written to `logs/pipeline.log`

---

## 18. Deployment on VPS

### VPS Details
- **IP**: `187.52.124.4`
- **OS**: Ubuntu Noble (24.04)
- **User**: root
- **Existing services**: PM2 is already running other services

### Installation Steps

```bash
# SSH into VPS
ssh root@187.52.124.4

# Create project directory
mkdir -p /var/www/art-engine
cd /var/www/art-engine

# Clone or init git repo
git init
# ... or scp files from local machine

# Create virtualenv
python3 -m venv venv
source venv/bin/activate

# Install Python dependencies
pip install -r requirements.txt

# Create .env file (fill in secrets)
nano .env

# Create output directories
mkdir -p output/raw output/upscaled output/mockups output/packages logs
mkdir -p assets/mockup_frames

# Install Real-ESRGAN
bash tools/install_realesrgan.sh

# Test once manually
python3 pipeline.py
```

### PM2 Config (`ecosystem.config.js`)

```javascript
module.exports = {
  apps: [{
    name: "art-engine",
    script: "/var/www/art-engine/venv/bin/python3",
    args: "/var/www/art-engine/pipeline.py",
    cwd: "/var/www/art-engine",
    instances: 1,
    autorestart: false,  // Don't auto-restart — it's a one-shot job
    watch: false,
    env: {
      "PYTHONPATH": "/var/www/art-engine"
    }
  }]
};
```

> [!NOTE]  
> `autorestart: false` is intentional. The pipeline is meant to run once per day via cron, not loop forever. PM2 is used here for logging and monitoring only.

### Cron Job

```bash
# Edit crontab
crontab -e

# Add: Run daily at 6:00 AM Bangladesh time (UTC 00:00)
0 0 * * * cd /var/www/art-engine && /var/www/art-engine/venv/bin/python3 pipeline.py >> logs/pipeline.log 2>&1
```

### Manual Review Workflow (for Creative Fabrica + Design Bundles)

After each daily run, the owner should:
1. SSH into VPS or use the existing web-terminal service
2. Navigate to `output/packages/` and find the latest job folders
3. Download the `review/creative_fabrica/` folder contents
4. Upload to Creative Fabrica dashboard manually
5. Repeat for Design Bundles

> [!TIP]  
> To make this easier, the web terminal at `187.52.124.4` already has file download capability. We can later add a simple notification to the owner's email (using the existing email-agent) when new packages are ready for manual upload.

---

## 19. Credentials Needed From Owner

The developer cannot proceed past Phase 4 without these. The owner must collect and provide:

| Credential | Where to Get | Notes |
|---|---|---|
| `GEMINI_API_KEY` | [aistudio.google.com](https://aistudio.google.com) → Get API Key | 100% free, no card required |
| `HUGGINGFACE_TOKEN` | [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) | Free account, create a Read token |
| Adobe Stock SFTP credentials | Adobe Stock Contributor portal after account approval | Only available after account is approved |
| Freepik FTP credentials | Freepik Contributor portal after account approval | Only available after account is approved |
| Payoneer account email | Already required when registering on these platforms | For receiving payments |

### Account Registration Order

1. **Register on Adobe Stock** → [contributor.stock.adobe.com](https://contributor.stock.adobe.com) — sign up with Google/email, no ID verification required initially; just submit 3 test images for review
2. **Register on Freepik** → [contributor.freepik.com](https://contributor.freepik.com) — sign up, same process
3. **Register on Creative Fabrica** → [creativefabrica.com/studio](https://www.creativefabrica.com/studio/) — straightforward email signup
4. **Register on Design Bundles** → [designbundles.net/sell](https://www.designbundles.net/sell) — email signup
5. **Connect Payoneer** to each platform after signup

> [!CAUTION]  
> Do NOT submit AI-generated images for the initial "test submission" on Adobe Stock. Submit 3 high-quality manually curated or legally-sourced images first. Once the account is approved, then start using the automation. Some platforms have become stricter about AI art — do not label images as "AI generated" unless prompted, as policies vary by platform.

---

*End of Implementation Plan — Total Estimated Development Time: 4 weeks for a mid-level Python developer working 2–3 hours/day.*
