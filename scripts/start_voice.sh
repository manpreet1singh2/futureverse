#!/usr/bin/env bash
# Installs the natural voice in its own Python environment on a machine with no graphics card.
# VoxCPM2 (OpenBMB, Apache-2.0) when config/settings.json says "engine": "voxcpm", otherwise Chatterbox Multilingual (MIT).
# Everything here is free: public code and openly licensed models. Nothing is bought and no account or key is needed.
set -euo pipefail
HOME_DIR="${FUTUREVERSE_HOME:-/tmp/fv}"
V="$HOME_DIR/voice"            # kept between runs by the workflow's cache
export HF_HOME="$V/hf"
mkdir -p "$V"
if grep -q '"engine": "voxcpm"' config/settings.json; then
  E="$V/venv_vox"
  if ! "$E/bin/python" -c "import voxcpm, soundfile" 2>/dev/null; then
    rm -rf "$E"
    python -m venv "$E"
    # torch must stay at 2.6.0: VoxCPM2 breaks on the newest torch (no torch.jit.script)
    "$E/bin/pip" install -q "setuptools<81" torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cpu
    "$E/bin/pip" install -q voxcpm soundfile huggingface_hub
  fi
  "$E/bin/python" - <<'PY'
from huggingface_hub import snapshot_download
import torch
where = snapshot_download(repo_id="openbmb/VoxCPM2")
print("Natural voice (VoxCPM2) is installed. PyTorch", torch.__version__, "| model files in", where)
PY
  exit 0
fi
if ! "$V/venv/bin/python" -c "import chatterbox, perth; assert perth.PerthImplicitWatermarker" 2>/dev/null; then
  rm -rf "$V/venv"
  python -m venv "$V/venv"
  "$V/venv/bin/pip" install -q "setuptools<81" torch==2.6.0 torchaudio==2.6.0 --extra-index-url https://download.pytorch.org/whl/cpu
  "$V/venv/bin/pip" install -q chatterbox-tts==0.1.7 --extra-index-url https://download.pytorch.org/whl/cpu
fi
"$V/venv/bin/python" - <<'PY'
from huggingface_hub import snapshot_download
import torch
where = snapshot_download(repo_id="ResembleAI/chatterbox", allow_patterns=["ve.pt", "t3_mtl23ls_v2.safetensors", "s3gen.pt", "grapheme_mtl_merged_expanded_v1.json", "conds.pt", "Cangjie5_TC.json"])
print("Natural voice is installed. PyTorch", torch.__version__, "| model files in", where)
PY
