#!/usr/bin/env bash
# Regenerate every demo artifact and verify it.
# ffmpeg and headless Microsoft Edge are the only external tools.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 demo/build_manifest.py
python3 demo/render.py
bash demo/out/video/encode.sh
python3 demo/render.py --verify
