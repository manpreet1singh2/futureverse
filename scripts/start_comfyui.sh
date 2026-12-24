#!/usr/bin/env bash
# Starts ComfyUI on a machine with no graphics card (a GitHub runner) for still photos.
# Everything here is free: public code and openly licensed model files. Nothing is bought and no account is needed.
set -euo pipefail
HOME_DIR="${FUTUREVERSE_HOME:-/tmp/fv}"
APP="$HOME_DIR/comfy"
STORE="$HOME_DIR/comfymodels"          # kept between runs by the workflow's cache
mkdir -p "$APP" "$STORE"

get() {  # get <folder> <file name> <address>
  mkdir -p "$STORE/$1"
  if [ ! -s "$STORE/$1/$2" ]; then
    echo "Downloading $2"
    curl -L --fail --silent --show-error --retry 3 --retry-delay 5 -o "$STORE/$1/$2.part" "$3"
    mv "$STORE/$1/$2.part" "$STORE/$1/$2"
  fi
}
get checkpoints Realistic_Vision_V5.1_fp16-no-ema.safetensors "https://huggingface.co/SG161222/Realistic_Vision_V5.1_noVAE/resolve/main/Realistic_Vision_V5.1_fp16-no-ema.safetensors"
get loras lcm-lora-sdv1-5.safetensors "https://huggingface.co/latent-consistency/lcm-lora-sdv1-5/resolve/main/pytorch_lora_weights.safetensors"
get vae vae-ft-mse-840000-ema-pruned.safetensors "https://huggingface.co/stabilityai/sd-vae-ft-mse-original/resolve/main/vae-ft-mse-840000-ema-pruned.safetensors"

if [ ! -d "$APP/ComfyUI" ]; then
  git clone -q --depth 1 --branch v0.50.0 https://github.com/Comfy-Org/ComfyUI.git "$APP/ComfyUI"
fi
for d in checkpoints loras vae; do
  mkdir -p "$APP/ComfyUI/models/$d"
  ln -sf "$STORE/$d"/*.safetensors "$APP/ComfyUI/models/$d/"
done

if [ ! -x "$APP/venv/bin/python" ]; then
  python -m venv "$APP/venv"
  "$APP/venv/bin/pip" install -q torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
  "$APP/venv/bin/pip" install -q -r "$APP/ComfyUI/requirements.txt"
fi

cd "$APP/ComfyUI"
nohup "$APP/venv/bin/python" main.py --cpu --listen 127.0.0.1 --port 8188 --disable-auto-launch > "$HOME_DIR/comfyui.log" 2>&1 &
for i in $(seq 1 90); do
  if curl -sf http://127.0.0.1:8188/system_stats > /dev/null; then echo "ComfyUI is ready"; exit 0; fi
  sleep 2
done
echo "ComfyUI did not start. Last lines of its log:"; tail -40 "$HOME_DIR/comfyui.log"; exit 1
