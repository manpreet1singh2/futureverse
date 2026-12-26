"""Writes new episodes on GitHub with a free AI service, when you have put a key for one in the repository secrets.

Tried in this order: Google Gemini (GEMINI_API_KEY), Groq (GROQ_API_KEY), OpenRouter free models (OPENROUTER_API_KEY).
Every story must pass the same checks as a hand-written one and must not resemble any earlier episode, or it is thrown away.
Nobody reads a story before it is posted. These services are free only while billing is off on the account that owns the key.
"""
import json, os, random, re, sys, time
from collections import Counter
from . import stories, trends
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
BUDGET_S = 17 * 60      # the workflow stops at 25 minutes and would lose everything written; stop starting new stories well before that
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


def ask(provider, model, prompt, temperature=1.0, system="You write original, emotionally precise science-fiction for 40-second films. Reply with one JSON object only."):
    """One request. A free plan that says "slow down" is obeyed: wait as long as it asks (at most 90 seconds) and try once more."""
    secret, base, _ = PROVIDERS[provider]
    body = {"model": model, "temperature": temperature, "max_tokens": 3000, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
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


PLACES = ["a ferry between two sea-floor cities", "a seed vault under arctic ice", "a night market on an orbital ring", "a flooded railway station", "a wind farm in a dust storm",
          "a hospital ward run by one old machine", "a school on a slow starship", "a lighthouse keeper's kitchen", "a repair bay full of sleeping robots", "a rooftop garden above the clouds",
          "a mine on a quiet moon", "a border post between two settlements", "a radio shack on a mountain", "a greenhouse on a red planet", "a library boat on a canal", "a desert well at noon"]
THINGS = ["a child's drawing", "a broken watch", "a jar of real soil", "a recorded laugh", "a single spare bolt", "a paper letter", "an unfinished song", "a key with no lock", "a bowl of rice",
          "a pair of worn boots", "a candle", "a chess piece", "a blanket", "a photograph with one face missing", "a toy boat", "a seed"]
TURNS = ["a kindness nobody asked for", "a promise kept too late", "a lie told out of love", "a machine that chooses to wait", "a stranger who turns out to be family", "a rule broken for the right reason",
         "a goodbye that becomes a beginning", "a gift returned after many years", "a mistake that saves everyone", "a question a machine cannot answer"]


def spark():
    """A different starting point every time, so the stories do not all circle the same idea."""
    return f"Build it around: {random.choice(PLACES)}; {random.choice(THINGS)}; {random.choice(TURNS)}."


def story_prompt(category, problems, existing, trend=None):
    """English only. The Hindi is a separate, careful step: asking for both at once gave broken Hindi."""
    u, cast = stories.universe(), stories.characters()
    example = json.loads(json.dumps(existing[0]))
    for sc in example["scenes"]:
        for line in sc["lines"]:
            line.pop("hi", None)
    common = Counter(w for e in existing[-40:] for w in re.findall(r"[A-Za-z]{4,}", e["title"])).most_common(12)
    return "\n".join([
        f"World: {u['history']}", "Places: " + "; ".join(u["locations"]),
        "Cast (use these IDs; characters without a look can only speak): " + json.dumps({k: [c["name"], c["role"], c["personality"], "has a look" if c["face_lock"] else "voice only"] for k, c in cast.items()}),
        f"Write one new episode in category {category} ({stories.CATEGORIES[category]}). {spark()}",
        (f"Today's trending idea, to use only as a spark: \"{trend}\". Invent a fictional future consequence of it. Never name real people, brands or products, and never state it as fact.") if trend else "",
        "Rules: 7 scenes, one or two lines each. 55 to 80 spoken words in total (short films are watched to the end more often). One clear conflict, one real surprise, an ending that stands alone.",
        "Make it impossible to scroll past. Line 1 is the hook: at most 9 words, a STATEMENT (never a question) that gives a shocking concrete fact or a danger. "
        "Strong: 'The last human just stopped answering.' 'Forty minutes of air left. Four people aboard.' 'The robot refused its first order.' "
        "Forbidden: any opening line that is a question or starts with Who, What, Why, How, When, Where, Did, Is, Imagine. "
        "Open one question in scene 1 that is answered only in the last scene. Every scene raises the stakes. The twist lands in scene 6. "
        "The very last line must echo or flip the first line, so the film loops and people watch it again. Include one dilemma or one line a viewer would want to send to a friend.",
        "The narrator (FV-C00) describes; every other character speaks in the first person, as real dialogue, never describing their own actions. Short spoken sentences. No jargon.",
        "Fiction only: never state an invented fact as real science. No real people, brands, films or existing characters. At most 3 scenes list a character in 'characters'.",
        "Most episodes are small human stories that do NOT mention LATTICE, relics or the Mirror. Do not use these words in the title: " + ", ".join(w for w, _ in common) + ".",
        f"shot must be one of {list(stories.SHOTS)}. sfx must be one of {stories.SOUNDS}.",
        "Ideas already used, write something clearly different: " + " | ".join(e["premise"] for e in existing[-25:]),
        "Return exactly this JSON shape, with new content: " + json.dumps(example),
        ("Your last attempt was rejected: " + "; ".join(problems)) if problems else ""])


NAMES_HI = "Mira = मीरा, Idris = इदरीस, ORRIN-7 = ओरिन सेवन, Saanvi = सान्वी, Kael = केल, LATTICE = लैटिस, Kestrel = केस्ट्रेल, Teegarden = टीगार्डन, Europa = यूरोपा"


def add_hindi(provider, model, story):
    """Second step: every spoken line into plain spoken Hindi. Returns a list of problems; empty means every line now has its Hindi."""
    lines = [line for sc in story["scenes"] for line in sc["lines"]]
    cast = stories.characters()
    numbered = "\n".join(f"{i + 1}. [{cast.get(line.get('speaker'), {}).get('name', 'Narrator')}] {line.get('text', '')}" for i, line in enumerate(lines))
    prompt = "\n".join([
        "Translate these lines of a short film into Hindi for a voice actor to speak. Story: " + str(story.get("premise", "")),
        "Use simple, natural, everyday spoken Hindi, the way people in Delhi actually talk. Correct grammar and gender. Devanagari script only: no English letters and no digits; write numbers as Hindi words.",
        "Translate the meaning, not word for word. Keep each line about as short as the English. Names: " + NAMES_HI + ".",
        f'Return JSON: {{"hi": [...]}} with exactly {len(lines)} strings, in the same order.', numbered])
    reply = ask(provider, model, prompt, temperature=0.2, system="You are a professional Hindi dubbing translator. Reply with one JSON object only.")
    hi = reply.get("hi") if isinstance(reply, dict) else None
    if not isinstance(hi, list) or len(hi) != len(lines) or not all(isinstance(x, str) for x in hi):
        return ["the Hindi translation did not come back as one line per English line"]
    for line, text in zip(lines, hi):
        text = text.strip()
        if re.search(r"[A-Za-z0-9\u0966-\u096F]", text) or not re.search(r"[\u0900-\u097F]{2}", text):
            return ["a Hindi line contains English letters or digits"]
        if not 0.4 <= len(text) / max(1, len(line.get("text", ""))) <= 2.5:
            return ["a Hindi line is far longer or shorter than its English line"]
        line["hi"] = text
    return []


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
    if stories.weak_hook(story["hook"]):
        return [f"weak opening line (a hook must be a short statement of about 9 words, not a question: no Who/What/Why/How/When/Where/Did/Is/Imagine): {story['hook']}"]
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


def prune_weak(auto):
    """Drop written episodes that are not on the account yet and whose opening line is a vague question. They were written before the hook rules.
    Returns (episodes to keep, how many were dropped). Nothing is dropped when the account cannot be read, so a posted episode can never be mistaken for an unposted one."""
    try:
        from .cloud import account_posts
        posts = account_posts()
    except Exception:
        return auto, 0
    keep = [e for e in auto if not stories.weak_hook(e["hook"]) or any(e["hook"] in c for _, c in posts)]
    return keep, len(auto) - len(keep)


def write(count):
    from .config import git_identity
    git_identity()
    s = settings()
    routes = []
    for p in available():
        try:
            routes += [(p, m) for m in models(p)]
        except Exception as err:
            print(mask(f"{p}: could not list models: {err}")[:300])
    if not routes:
        print("No story service is usable. Put GEMINI_API_KEY, GROQ_API_KEY or OPENROUTER_API_KEY in the repository secrets."); return 0
    print("Models:", ", ".join(f"{p} {m}" for p, m in routes))
    auto = json.loads(AUTO.read_text()) if AUTO.exists() else []
    auto, pruned = prune_weak(auto)
    if pruned:
        print(f"Removed {pruned} waiting episodes with a weak opening line; the new rules write better ones.")
        AUTO.write_text(json.dumps(auto, ensure_ascii=False, indent=1) + "\n")
    existing = stories.all_episodes()
    stock = unposted(existing)
    if stock is not None and stock >= s["cloud_story_stock"]:
        print(f"{stock} episodes are waiting. Nothing to write."); return 0
    added, dead, deadline = 0, set(), time.time() + BUDGET_S
    for _ in range(count):
        if time.time() > deadline:
            print("The time budget for this run is used up; keeping what was written."); break
        seen = Counter(e["category"] for e in existing[-15:])
        category = min(stories.CATEGORIES, key=lambda c: (seen[c], sum(e["category"] == c for e in existing)))
        errs, trend = [], trends.pick()
        if trend:
            print(f"Trending idea for this story: {trend}")
        for attempt in range(4):
            live = [r for r in routes if r not in dead]
            if not live:
                break
            provider, model = live[0] if attempt < 3 or len(live) == 1 else live[1]   # three tries on the best model, then the next one
            try:
                story = tidy(ask(provider, model, story_prompt(category, [e for e in errs if "did not answer" not in e], existing, trend)))
                PAUSE(GAP[provider])
                if isinstance(story, dict):
                    story["category"] = category
                errs = [e for e in problems_with(story, existing) if "Hindi" not in e]      # the English story must be sound before it is translated
                if not errs:
                    hp, hm = next((r for r in live if re.search(s["hindi_model"], r[1])), (provider, model))
                    errs = add_hindi(hp, hm, story) or problems_with(story, existing)
            except Exception as err:
                dead.add((provider, model))
                errs = [mask(f"{provider} {model} did not answer: {err}")[:420]]; print(errs[0]); continue
            finally:
                PAUSE(GAP[provider])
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
