#!/usr/bin/env bash
# Installs the natural voice (Chatterbox Multilingual, MIT licence) in its own Python environment on a machine with no graphics card.
# Everything here is free: public code and an openly licensed model. Nothing is bought and no account or key is needed.
set -euo pipefail
HOME_DIR="${FUTUREVERSE_HOME:-/tmp/fv}"
V="$HOME_DIR/voice"            # kept between runs by the workflow's cache
export HF_HOME="$V/hf"
mkdir -p "$V"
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
