# Audit of futureverse/, scripts/, tests/, .github/workflows/, config/ (branch rebuild)

Tests before: 5 failed, 3 errors (67 passed). Cause: no ffmpeg on this Mac, plus the secret scan reading my new .venv-test. After the fixes, with ffmpeg on PATH: 75 passed.
Without ffmpeg on PATH 7 ffmpeg-dependent tests still fail here. They pass on CI, which installs ffmpeg.

## Fixed
1. **Secrets leaked to third-party code** (security). futureverse/voice.py:172 and futureverse/kaggle.py:31 passed the full environment, including IG_ACCESS_TOKEN, GH_TOKEN and the API keys, to the voice-model venv and to the kaggle CLI. A malicious or compromised pip package would have been able to read the Instagram token and post. Fixed: secret and *_API_KEY / *_TOKEN variables are stripped.
2. .github/workflows/post.yml:56,59. The ComfyUI and voice installers (git clone, pip of third-party packages, and a ComfyUI server left running) ran with IG_ACCESS_TOKEN, GH_TOKEN and GROQ_API_KEY in the environment. Fixed with `env -u`.
3. futureverse/config.py:6. SECRET_KEYS (used by mask()) did not list GEMINI/GROQ/OPENROUTER/KAGGLE keys, so those values were not scrubbed from logs or the DB. Fixed.
4. tests/test_studio.py:126 and .gitignore. The secret scan walked .venv-test and .venv-studio and failed on binary noise. Fixed: skips those folders, and .venv-test/ is now gitignored.

## Not fixed (low risk or a design choice)
- futureverse/cloud.py:30 and :115. Duplicate protection checks whether the episode hook appears in recent account captions. If the Instagram media list lags after a publish, or a publish timeout hides a post that did go out, the next hourly run could repost the episode. The 30-minute back-off after a failure reduces this.
- futureverse/cloud.py:124. A Facebook cross-post is attempted only once and is never retried if it fails. Facebook coverage can silently have gaps.
- futureverse/__main__.py:16. get-models uses urlretrieve with no checksum and bypasses the cost guard and the redirect block.
- futureverse/youtube.py:105 (publisher.py). YouTube tags keep trailing punctuation from caption words.
- futureverse/publisher.py:63. _pacific_midnight is off by an hour on DST change days.
- Workflows hardcode `--ref main` (post.yml:64,71, apply/update.yml). They fail if the default branch is renamed.
- futureverse/news.py. ET.fromstring on feed XML has no defusedxml. Expat 2.4 or later limits entity-expansion attacks.
- update.yml and unpack.yml: anyone with push access to futureverse.zip can overwrite any non-workflow file. This is by design, but note it.
