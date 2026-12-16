#!/usr/bin/env bash
set -euo pipefail

# Optional GPU/Vulkan Real-ESRGAN installer for upscaling.
# On CPU-only VPS hosts without Vulkan hardware, Module 5 automatically uses
# memory-safe CPU LANCZOS + edge-preserving detail upscaling.

INSTALL_DIR="/usr/local/bin/realesrgan"
TMP_ZIP="/tmp/realesrgan-ubuntu.zip"
URL="https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-ubuntu.zip"

mkdir -p "$INSTALL_DIR"
wget -q "$URL" -O "$TMP_ZIP"
unzip -oq "$TMP_ZIP" -d "$INSTALL_DIR"
chmod +x "$INSTALL_DIR/realesrgan-ncnn-vulkan"
rm -f "$TMP_ZIP"

echo "Installed Real-ESRGAN NCNN binary to $INSTALL_DIR"
