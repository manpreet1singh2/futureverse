#!/usr/bin/env python3
"""Keeps the studio supplied with episodes on GitHub: `ci_write.py [--min 8] [--days 4]`. Standard library only.
When fewer than --min episodes are unposted (state.json comes from the `studio-state` branch), asks a free LLM
(GEMINI_API_KEY, then GROQ_API_KEY, then OPENROUTER_API_KEY) for new days, validates them strictly and writes
studio/content/dNN-am.json and dNN-pm.json. Only existing "clip" footage tags can be used. Invalid output is discarded."""
import json, os, re, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT, STATE, CLIPS = ROOT / "content", ROOT / "state.json", ROOT / "assets/clips/index.json"
UA = "futureverse-studio-writer/1.0"
PROVIDERS = [  # (secret, OpenAI-style base URL, models to try)
    ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai", ["gemini-2.5-flash", "gemini-2.0-flash"]),
    ("GROQ_API_KEY", "https://api.groq.com/openai/v1", ["llama-3.3-70b-versatile", "openai/gpt-oss-120b"]),
    ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", ["openrouter/free"]),
]
DISCLAIMER = "This video is AI-generated (voice, visuals and script). Predictions are possibilities, not facts."
MOODS = {"calm", "tension", "danger", "reveal"}
MAX_WORDS, MIN_SCENES, MAX_SCENES = 190, 11, 13
BANNED = re.compile(r"\b(openai|chatgpt|gpt-?\d|google|gemini|microsoft|apple|amazon|meta|facebook|instagram|tesla|nvidia|spacex|anthropic|claude|"
                    r"elon|musk|modi|trump|biden|putin|gates|zuckerberg|bezos|altman|netflix|youtube|tiktok|samsung|coca|nike|iphone|"
                    r"isro|nasa|bjp|congress)\b|ओपनएआई|गूगल|माइक्रोसॉफ्ट|टेस्ला|एलन|मस्क|मोदी|ट्रंप|बाइडेन|पुतिन|एप्पल|अमेज़न|अमेजन|फेसबुक|इंस्टाग्राम|यूट्यूब|नासा|इसरो", re.I)
FEMALE = re.compile(r"(ती|रही|गई|चुकी|थी)\s*(हूँ|हूं)|मैं\s+\S+\s*(ती|ई)\s+हूँ")
CERTAIN = re.compile(r"\b(will definitely|guaranteed|100%|for certain)\b|निश्चित रूप से होगा|पक्का होगा|गारंटी", re.I)
DEVA = re.compile(r"[\u0900-\u097F]")


def words(ep):
    return sum(len(s["hi"].split()) for s in ep["scenes"])


def norm(text):
    return re.sub(r"[\W_]+", "", text.lower())


def load_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def existing():
    return [json.loads(p.read_text()) for p in sorted(CONTENT.glob("d*-*.json"))]


def unposted(eps, state):
    gone = set(state.get("posted", {})) | set(state.get("uncertain", {}))
    return [e for e in eps if e["id"] not in gone]


def tags():
    return sorted({c["tag"] for c in load_json(CLIPS, [])})


def validate(ep, tagset, seen_hooks):
    """Returns a list of problems; empty means the episode is clean. ep: title, post_caption, hashtags, scenes."""
    if not isinstance(ep, dict):
        return ["not an object"]
    bad = []
    title, cap, hs, sc = ep.get("title"), ep.get("post_caption"), ep.get("hashtags"), ep.get("scenes")
    if not (isinstance(title, str) and 3 <= len(title) <= 60):
        bad.append("title")
    if not (isinstance(cap, str) and 20 <= len(cap) <= 600):
        bad.append("post_caption")
    if not (isinstance(hs, list) and 3 <= len(hs) <= 12 and all(isinstance(h, str) and re.fullmatch(r"#?\w+", h) for h in hs)):
        bad.append("hashtags")
    if not isinstance(sc, list) or not MIN_SCENES <= len(sc) <= MAX_SCENES:
        return bad + [f"scene count must be {MIN_SCENES}-{MAX_SCENES}"]
    for i, s in enumerate(sc):
        if not isinstance(s, dict):
            return bad + [f"scene {i} not an object"]
        hi, en, v = s.get("hi"), s.get("en"), s.get("visual")
        if not (isinstance(hi, str) and 8 <= len(hi) <= 220 and len(DEVA.findall(hi)) >= 0.6 * len(re.sub(r"[\W\d_]", "", hi))):
            bad.append(f"scene {i} hi not Devanagari")
        elif FEMALE.search(hi):
            bad.append(f"scene {i} feminine grammar")
        if not (isinstance(en, str) and 5 <= len(en) <= 260):
            bad.append(f"scene {i} en")
        if s.get("mood") not in MOODS:
            bad.append(f"scene {i} mood")
        if not isinstance(s.get("label", ""), str) or len(s.get("label", "")) > 24:
            bad.append(f"scene {i} label")
        if not (isinstance(v, dict) and v.get("type") == "clip" and v.get("tag") in tagset and isinstance(v.get("prompt"), str) and len(v["prompt"]) >= 10):
            bad.append(f"scene {i} visual must be a clip with a known tag")
    if bad:
        return bad
    if words(ep) > MAX_WORDS:
        bad.append(f"{words(ep)} Hindi words")
    blob = json.dumps(ep, ensure_ascii=False)
    if BANNED.search(blob):
        bad.append("real person or brand")
    if CERTAIN.search(blob):
        bad.append("states a certainty")
    hook = norm(sc[0]["hi"])
    if hook in seen_hooks:
        bad.append("duplicate hook")
    return bad


def clean(ep, ep_id, day, slot):
    caption = ep["post_caption"].strip()
    if DISCLAIMER not in caption:
        caption += "\n" + DISCLAIMER
    hs = ["#" + h.lstrip("#") for h in ep["hashtags"]]
    for must in ("#AIGenerated", "#FutureVerse"):
        if must not in hs:
            hs.append(must)
    scenes = [{"hi": s["hi"].strip(), "en": s["en"].strip(), "mood": s["mood"], "label": s.get("label", "").strip(),
               "visual": {"type": "clip", "tag": s["visual"]["tag"], "prompt": s["visual"]["prompt"].strip()}} for s in ep["scenes"]]
    return {"id": ep_id, "day": day, "slot": slot, "title": ep["title"].strip(), "post_caption": caption, "hashtags": hs, "scenes": scenes}


def prompt(n, tagset, recent, problems):
    shape = {"episodes": [{"title": "2-6 words", "post_caption": "1-2 sentences in English", "hashtags": ["#AI", "#FutureVerse"],
                           "scenes": [{"hi": "one spoken Hindi line in Devanagari", "en": "English meaning", "mood": "calm|tension|danger|reveal",
                                       "label": "optional 1-2 word on-screen label or empty", "tag": "one footage tag", "prompt": "describes the footage"}]}]}
    return "\n".join(x for x in [
        f"Write {n} short Hindi narration scripts for 40-second Instagram Reels about possible futures of AI and technology.",
        f"Each has {MIN_SCENES} to {MAX_SCENES} scenes and at most {MAX_WORDS} Hindi words in total. Scene 1 is a striking hook, the last scene a calm, hopeful closing line.",
        "The narrator is a male AI: use male grammar for himself (मैं आया हूँ, मैं देखता हूँ, मैंने देखा), never feminine forms (करती हूँ, गई).",
        "Write only in Devanagari Hindi, simple everyday words. Present everything as a POSSIBILITY (सकता है, शायद, संभव है), never as certain fact. Include one practical, useful tip.",
        "Name no real person, company, product or brand. No politics or religion.",
        "Each scene's footage tag must be exactly one of: " + ", ".join(tagset),
        "The hooks (scene 1) must all differ from each other and from these used ones: " + " | ".join(recent),
        "Reply with one JSON object only, exactly this shape: " + json.dumps(shape, ensure_ascii=False),
        ("Your last attempt had these problems: " + "; ".join(problems[:8])) if problems else ""] if x)


def http_ask(secret, base, model, text):
    body = {"model": model, "temperature": 0.9, "max_tokens": 8000, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": "You write short, original Hindi scripts. Reply with one JSON object only."},
                         {"role": "user", "content": text}]}
    req = urllib.request.Request(base + "/chat/completions", json.dumps(body).encode(), {
        "Authorization": "Bearer " + os.environ[secret], "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=240) as r:
        return json.load(r)["choices"][0]["message"]["content"]


def providers():
    """Callables ask(text) -> str, one per configured free provider and model, in priority order."""
    return [(lambda t, s=s, b=b, m=m: http_ask(s, b, m, t)) for s, b, models in PROVIDERS if os.environ.get(s) for m in models]


def parse(text):
    try:
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (ValueError, AttributeError):
        return []
    eps = data.get("episodes") if isinstance(data, dict) else data
    return eps if isinstance(eps, list) else []


def flatten(ep):
    """Model scenes carry tag/prompt at top level; the stored schema nests them in visual."""
    if isinstance(ep, dict) and isinstance(ep.get("scenes"), list):
        ep = dict(ep, scenes=[dict(s, visual={"type": "clip", "tag": s.get("tag"), "prompt": s.get("prompt")}) if isinstance(s, dict) and "visual" not in s else s for s in ep["scenes"]])
    return ep


def generate(asks, days, attempts=3):
    """Returns valid episodes (list of cleaned dicts without ids), at most days*2. asks: callables; the first that gives anything valid wins."""
    tagset, eps = tags(), existing()
    hooks = {norm(e["scenes"][0]["hi"]) for e in eps if e.get("scenes")}
    recent = [e["scenes"][0]["hi"] for e in eps[-20:] if e.get("scenes")]
    want, good = days * 2, []
    for ask in asks:
        problems = []
        for _ in range(attempts):
            try:
                raw = parse(ask(prompt(want - len(good), tagset, recent, problems)))
            except Exception as err:
                print(f"::warning::provider failed: {type(err).__name__}", flush=True)
                break
            problems = []
            for ep in raw:
                ep = flatten(ep)
                p = validate(ep, tagset, hooks)
                if p:
                    problems += p
                    continue
                hooks.add(norm(ep["scenes"][0]["hi"]))
                good.append(ep)
                if len(good) >= want:
                    break
            if len(good) >= want or not problems:
                break
        if good:
            break
    return good


def write(good):
    """Stores episodes as consecutive days: morning (am) then evening (pm). A leftover odd one waits out."""
    day = max([e["day"] for e in existing()] + [0])
    ids = []
    for i in range(0, len(good) - len(good) % 2, 2):
        day += 1
        for ep, (slot, suf) in zip(good[i:i + 2], (("morning", "am"), ("evening", "pm"))):
            ep_id = f"d{day:02d}-{suf}"
            (CONTENT / f"{ep_id}.json").write_text(json.dumps(clean(ep, ep_id, day, slot), ensure_ascii=False, indent=1) + "\n")
            ids.append(ep_id)
    return ids


def main(argv):
    low = int(argv[argv.index("--min") + 1]) if "--min" in argv else 8
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 4
    left = len(unposted(existing(), load_json(STATE, {})))
    print(f"{left} unposted episodes left.")
    if left >= low:
        return 0
    asks = providers()
    if not asks:
        print("::warning::No GEMINI_API_KEY, GROQ_API_KEY or OPENROUTER_API_KEY set.")
        return 0
    ids = write(generate(asks, days))
    print(f"Wrote {len(ids)} episodes: {', '.join(ids)}" if ids else "::warning::No valid episodes this time; nothing written.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
