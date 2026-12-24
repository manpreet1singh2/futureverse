"""Writes new episodes on GitHub with a free AI service, when you have put a key for one in the repository secrets.

Tried in this order: Google Gemini (GEMINI_API_KEY), Groq (GROQ_API_KEY), OpenRouter free models (OPENROUTER_API_KEY).
Every story must pass the same checks as a hand-written one and must not resemble any earlier episode, or it is thrown away.
Nobody reads a story before it is posted. These services are free only while billing is off on the account that owns the key.
"""
import json, os, re, sys, time
from collections import Counter
from . import stories
from .config import ROOT, settings
from .net import request
from .security import mask

AUTO = ROOT / "content/episodes_auto.json"
PROVIDERS = {  # name: (secret, base URL of its OpenAI-style API, model names to prefer, most-wanted first)
    "gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai", [r"gemini-[\d.]+-flash$", r"flash(?!-lite)", r"flash"]),
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1", [r"gpt-oss-120b", r"llama-3\.3-70b", r"70b"]),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", [r"^openrouter/free$", r":free$"]),
}
AGENT = "futureverse-writer/1.0 (+https://github.com/manpreet1singh2/futureverse)"  # the default Python agent is refused (error 1010)
PAUSE = time.sleep
GAP = {"groq": 62, "gemini": 8, "openrouter": 5}   # seconds between requests, to stay inside the free per-minute allowances
SKIP = re.compile(r"image|tts|audio|live|embed|vision|guard|whisper|native|computer|robot", re.I)


def available():
    return [p for p, (secret, _, _) in PROVIDERS.items() if os.environ.get(secret)]


def version(name):
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", name)[:1]] or [0.0]


def models(provider):
    """Model names this key can use, best first. A list in settings (story_models) wins over the service's own list."""
    fixed = settings().get("story_models", {}).get(provider)
    if fixed:
        return fixed
    secret, base, wanted = PROVIDERS[provider]
    r, _, _ = request("GET", base + "/models", timeout=60, action="story models", headers={"Authorization": "Bearer " + os.environ[secret], "User-Agent": AGENT, "Accept": "application/json"})
    names = [m["id"].removeprefix("models/") for m in r.get("data", []) if not SKIP.search(m["id"])]
    out = []
    for pattern in wanted:
        out += sorted((n for n in names if re.search(pattern, n) and n not in out), key=version, reverse=True)
    return out[:3]


def ask(provider, model, prompt):
    """One request. A free plan that says "slow down" is obeyed: wait as long as it asks (at most 90 seconds) and try once more."""
    secret, base, _ = PROVIDERS[provider]
    body = {"model": model, "temperature": 1.0, "max_tokens": 3000, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": "You write original, emotionally precise science-fiction for 40-second films. Reply with one JSON object only."},
                         {"role": "user", "content": prompt}]}
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"   # otherwise its thinking uses up the answer's token allowance
    head = {"Authorization": "Bearer " + os.environ[secret], "User-Agent": AGENT, "Accept": "application/json"}
    for attempt in range(3):
        try:
            r, status, _ = request("POST", base + "/chat/completions", timeout=240, action="story", headers=head, body=body)
            break
        except Exception as err:
            text = str(err)
            wait = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", text)
            if "429" in text and wait and attempt < 2 and (pause := int(wait.group(1) or 0) * 60 + float(wait.group(2))) <= 90:
                PAUSE(pause + 2); continue
            if "400" in text and body.pop("reasoning_effort", None):
                continue
            raise
    try:
        text = r["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"HTTP {status}, unexpected reply: {json.dumps(r)[:300]}") from None
    try:
        return json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (ValueError, AttributeError):
        return None   # the model answered, but not with one complete JSON object; the caller asks again


def tidy(story):
    """Repair the small slips a model makes, so a good story is not thrown away for them."""
    if isinstance(story, list) and len(story) == 1:
        story = story[0]
    if not isinstance(story, dict) or not isinstance(story.get("scenes"), list):
        return story
    cast, faces = stories.characters(), 0
    for sc in story["scenes"]:
        if not isinstance(sc, dict):
            return story
        for key in stories.SCENE:
            sc.setdefault(key, [] if key in ("characters", "lines") else "")
        seen = [c for c in sc["characters"] if c in cast and cast[c]["face_lock"]] if isinstance(sc["characters"], list) else []
        faces += bool(seen)
        sc["characters"] = seen if faces <= 3 else []          # voice-only and unknown IDs cannot be shown; at most 3 scenes show a face
        if sc["sfx"] not in stories.SOUNDS:
            sc["sfx"] = "tone"
        if sc["shot"] not in stories.SHOTS:
            sc["shot"] = "medium"
    return story


def problems_with(story, existing):
    story = tidy(story)
    if not isinstance(story, dict):
        return ["not a JSON object"]
    errs = stories.validate(story)
    if errs:
        return errs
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
    routes = []
    for p in available():
        try:
            routes += [(p, m) for m in models(p)]
        except Exception as err:
            print(mask(f"{p}: could not list models: {err}")[:300])
    if not routes:
        print("No story service is usable. Put GEMINI_API_KEY, GROQ_API_KEY or OPENROUTER_API_KEY in the repository secrets."); return 0
    existing = stories.all_episodes()
    stock = unposted(existing)
    if stock is not None and stock >= s["cloud_story_stock"]:
        print(f"{stock} episodes are waiting. Nothing to write."); return 0
    auto = json.loads(AUTO.read_text()) if AUTO.exists() else []
    added, dead = 0, set()
    for _ in range(count):
        seen = Counter(e["category"] for e in existing[-15:])
        category = min(stories.CATEGORIES, key=lambda c: (seen[c], sum(e["category"] == c for e in existing)))
        errs = []
        for attempt in range(4):
            live = [r for r in routes if r not in dead]
            if not live:
                break
            provider, model = live[0] if attempt < 3 or len(live) == 1 else live[1]   # three tries on the best model, then the next one
            try:
                story = ask(provider, model, stories.llm_prompt(category, [e for e in errs if "did not answer" not in e], [e["title"] for e in existing]))
            except Exception as err:
                dead.add((provider, model))
                errs = [mask(f"{provider} {model} did not answer: {err}")[:420]]; print(errs[0]); continue
            finally:
                PAUSE(GAP[provider])
            story = tidy(story)
            if isinstance(story, dict):
                story["category"] = category
            errs = problems_with(story, existing)
            if not errs:
                story = {k: story[k] for k in stories.FIELDS}
                existing.append(story); auto.append(story); added += 1
                print(f"Wrote with {provider} {model}: {story['title']}")
                break
            print(f"Rejected ({provider} {model}):", "; ".join(errs)[:300])
        if len(dead) == len(routes):
            break
    if added:
        AUTO.write_text(json.dumps(auto, ensure_ascii=False, indent=1) + "\n")
    print(f"{added} new episodes; {len(existing)} in total.")
    return 0 if added else 1


if __name__ == "__main__":
    sys.exit(write(int(sys.argv[1]) if len(sys.argv) > 1 else 4))
