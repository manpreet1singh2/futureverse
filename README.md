# FUTUREVERSE: Stories From Tomorrow

A local studio that writes, films, checks and publishes short science-fiction films with one recurring cast. It uses free, commercially usable models and official APIs only.

## What runs where

| Part | Where | What it does |
|---|---|---|
| This repository | GitHub | Stores code. It does not make videos. |
| GitHub Actions | GitHub | Tests every push. Never renders. |
| Worker | Your computer | Renders and publishes. If the computer is off, nothing is made or posted. |
| Database and videos | Your computer, `data/` | Never committed. |
| Instagram and YouTube | Official APIs | Receive finished files directly from your computer. No media hosting is needed. |

## Install (Mac)

```bash
brew install ffmpeg python@3.12 ollama
git clone <your repository> ~/futureverse && cd ~/futureverse
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env && chmod 600 .env     # set FUTUREVERSE_ADMIN_PASSWORD
python -m futureverse audit                # read this before downloading any large model
python -m futureverse get-models           # 160 MB: voice and face check
python -m pytest -q
python -m futureverse simulate             # 3-day publishing rehearsal; must pass
python -m futureverse test-videos          # 3 private storyboard films
```

## Turn on realistic video

1. Install [ComfyUI](https://github.com/comfyanonymous/ComfyUI) and start it on port 8188.
2. `get-models` prints the large files, sizes, licences and folders. Download only what the audit says fits.
3. If the character editing model does not fit, set `"keyframe_mode": "prompt"` in `data/settings.local.json`.
4. Create each face: `python -m futureverse character FV-C01`, look at the four images, then add `--approve N`. Repeat for FV-C02 to FV-C05.
5. `python -m futureverse test-videos -n 1 --backend comfyui`
6. For stories after the first ten: `ollama pull qwen3:8b`.

## What it tells

The narrator is an AI that speaks for itself. Two kinds of Reel take turns: a **prediction**, always in the future tense, and **real AI or robotics news** from the RSS feeds in `futureverse/news.py`, with its source in the caption. News may state only what the feed says; a second check compares every claim with it. The narrator uses your own voice when the repository secret `VOICE_SAMPLE` holds a short recording as base64 text. Never commit the recording: this repository is public.

## Every day

```bash
python -m futureverse dashboard   # http://127.0.0.1:8420
python -m futureverse worker      # renders and publishes
scripts/install_mac_service.sh    # optional: start the worker at login
```

Going live: [Instagram](docs/INSTAGRAM.md), [YouTube](docs/YOUTUBE.md), then `python -m futureverse check-accounts`, then switch each platform on in Settings.

Posting without your computer (storyboard films only): [GitHub posting](docs/CLOUD.md).

More: [recovery](docs/RECOVERY.md), [licences](docs/LICENCES.md), [limits](docs/LIMITATIONS.md), [GitHub and secrets](docs/GITHUB.md).
