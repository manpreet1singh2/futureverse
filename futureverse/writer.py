"""Writes new episodes on GitHub with GitHub Models: free, rate-limited, no key and no card.

Runs only inside GitHub Actions (it uses the run's own token). Every story must pass the same checks as a
hand-written one and must not resemble any earlier episode, or it is thrown away.
"""
import json, os, pathlib, sys
from collections import Counter
from . import costguard, stories
from .config import ROOT, settings
from .security import mask

AUTO = ROOT / "content/episodes_auto.json"
URL = "https://models.github.ai/inference/chat/completions"


def ask_github_model(prompt, model):
    """Sent with curl exactly as GitHub documents it. The token goes in a private temporary file, never on the command line."""
    import subprocess, tempfile
    costguard.check(URL, "story")
    body = {"model": model, "temperature": 1.0, "max_tokens": 3800, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": "You write original, emotionally precise science-fiction for 40-second films. Reply with one JSON object only."},
                         {"role": "user", "content": prompt}]}
    with tempfile.TemporaryDirectory() as d:
        (h := pathlib.Path(d, "h")).write_text("Authorization: Bearer " + os.environ["GITHUB_TOKEN"] + "\n")
        (b := pathlib.Path(d, "b")).write_text(json.dumps(body))
        h.chmod(0o600)
        out = subprocess.run(["curl", "-sS", "-m", "180", "-X", "POST", URL, "-H", "Content-Type: application/json", "-H", "Accept: application/vnd.github+json",
                              "-H", "X-GitHub-Api-Version: 2022-11-28", "-H", f"@{h}", "--data-binary", f"@{b}", "-w", "\n%{http_code}"],
                             capture_output=True, text=True, timeout=200)
    text, _, status = out.stdout.rpartition("\n")
    try:
        r = json.loads(text)
        return json.loads(r["choices"][0]["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError):
        raise RuntimeError(f"HTTP {status}, unexpected reply: {(text or out.stderr)[:300]}") from None


def problems_with(story, existing):
    if not isinstance(story, dict):
        return ["not a JSON object"]
    errs = stories.validate(story)
    if errs:
        return errs
    if story["hook"] != story["scenes"][0]["lines"][0]["text"]:
        story["hook"] = story["scenes"][0]["lines"][0]["text"]
    if any(story["title"].lower() == e["title"].lower() for e in existing):
        return ["title already used"]
    if any(story["hook"] in e["hook"] or e["hook"] in story["hook"] for e in existing):
        return ["opening line already used"]
    fp = stories.fingerprint(story)
    worst = max((stories.similarity(fp, stories.fingerprint(e)) for e in existing), default=0)
    if worst > 0.55:
        return [f"too similar to an earlier story ({worst:.2f})"]
    return []


def unposted(existing):
    """How many written episodes are not on the account yet. None when the account cannot be read."""
    try:
        from .cloud import account_posts
        posts = account_posts()
    except Exception:
        return None
    return sum(1 for e in existing if not any(e["hook"] in c for _, c in posts))


def write(count):
    s = settings()
    existing = stories.all_episodes()
    stock = unposted(existing)
    if stock is not None and stock >= s["cloud_story_stock"]:
        print(f"{stock} episodes are waiting. Nothing to write."); return 0
    auto = json.loads(AUTO.read_text()) if AUTO.exists() else []
    added = 0
    for _ in range(count):
        seen = Counter(e["category"] for e in existing[-15:])
        category = min(stories.CATEGORIES, key=lambda c: (seen[c], sum(e["category"] == c for e in existing)))
        errs = []
        for attempt in range(3):
            model = s["github_models"][min(attempt, len(s["github_models"]) - 1)]
            try:
                story = ask_github_model(stories.llm_prompt(category, errs, [e["title"] for e in existing]), model)
            except Exception as err:
                errs = [mask(f"{model} did not answer: {err}")[:420]]; continue
            if isinstance(story, dict):
                story["category"] = category
            errs = problems_with(story, existing)
            if not errs:
                story = {k: story[k] for k in stories.FIELDS}
                existing.append(story); auto.append(story); added += 1
                print("Wrote:", story["title"])
                break
        else:
            print("Skipped one story:", "; ".join(errs)[:450])
            if not added and "did not answer" in errs[0]:
                break
    if added:
        AUTO.write_text(json.dumps(auto, ensure_ascii=False, indent=1) + "\n")
    print(f"{added} new episodes; {len(existing)} in total.")
    return 0 if added else 1


if __name__ == "__main__":
    sys.exit(write(int(sys.argv[1]) if len(sys.argv) > 1 else 14))
