"""Story engine: hand-written seed episodes first, then a free local language model.

There is deliberately no fill-in-the-blanks generator: swapping names in a template would break the
"no repeated stories" rule. If no seed is left and the local model is not running, it says so.
"""
import json, random, re
from collections import Counter
from . import db
from .config import ROOT, settings
from .sound import NAMES as SOUNDS

CATEGORIES = {"A": "AI and humanity", "B": "Robot survival", "C": "Earth after civilization", "D": "Future cities", "E": "Space exploration",
              "F": "Alien contact", "G": "Time travel", "H": "Artificial intelligence rebellion", "I": "Human-machine friendship", "J": "Future disasters",
              "K": "Parallel dimensions", "L": "Unknown planets", "M": "Deep-space mysteries", "N": "Future technology", "O": "Survival missions"}
FIELDS = ("title", "category", "premise", "hook", "conflict", "stakes", "twist", "ending", "continuation", "tags", "scenes")
SCENE = ("shot", "visual", "camera", "action", "lighting", "weather", "expression", "sfx", "characters", "lines")
SHOTS = {"extreme wide": ("18mm", "deep focus"), "wide": ("24mm", "deep focus"), "medium": ("40mm", "soft background"),
         "close": ("85mm", "shallow focus"), "insert": ("100mm macro", "very shallow focus")}
STOP = set("the a an and or of to in on at is was it he she they his her its for with that this then from be by as not one has had have were are will them who into".split())


def characters():
    return {c["id"]: c for c in (json.loads(p.read_text()) for p in sorted((ROOT / "content/characters").glob("*.json")))}


def universe():
    return json.loads((ROOT / "content/universe.json").read_text())


def all_episodes():
    """Hand-written episodes first, then the ones the cloud writer added."""
    files = [ROOT / "content" / n for n in ("episodes.json", "episodes_future.json", "episodes_auto.json")]
    return [e for f in files if f.exists() for e in json.loads(f.read_text())]


def words(story):
    t = " ".join([story["premise"], story["twist"], story["ending"]] + [l["text"] for s in story["scenes"] for l in s["lines"]])
    return [w for w in re.findall(r"[a-z]+", t.lower()) if w not in STOP and len(w) > 2]


def fingerprint(story):
    """Content words with character names removed, so renaming a character does not look original."""
    names = {w for c in characters().values() for w in re.findall(r"[a-z]+", c["name"].lower())}
    w = [x for x in words(story) if x not in names]
    return dict(Counter(w)), sorted({" ".join(w[i:i + 3]) for i in range(len(w) - 2)})


def similarity(a, b):
    ca, sa = a; cb, sb = b
    dot = sum(v * cb.get(k, 0) for k, v in ca.items())
    norm = (sum(v * v for v in ca.values()) * sum(v * v for v in cb.values())) ** .5 or 1
    tri = len(set(sa) & set(sb)) / max(1, min(len(set(sa)), len(set(sb))))
    return max(dot / norm, tri)


def novelty(story, exclude=None):
    """0..1 against everything ever made. 1 means nothing similar exists."""
    fp = fingerprint(story)
    sims = [similarity(fp, json.loads(r["fingerprint"])) for r in db.rows("SELECT id,fingerprint FROM reels WHERE is_test=0") if r["id"] != exclude]
    return 1 - max(sims, default=0)


def validate(story):
    errs, cast = [], characters()
    errs += [f"missing {f}" for f in FIELDS if not story.get(f)]
    if errs:
        return errs
    if story["category"] not in CATEGORIES:
        errs.append("unknown category")
    if not 6 <= len(story["scenes"]) <= 9:
        errs.append("needs 6 to 9 scenes")
    total = 0
    for i, s in enumerate(story["scenes"], 1):
        errs += [f"scene {i}: missing {f}" for f in SCENE if f not in s]
        if s.get("shot") not in SHOTS:
            errs.append(f"scene {i}: unknown shot type")
        if s.get("sfx") not in SOUNDS:
            errs.append(f"scene {i}: unknown sound {s.get('sfx')}")
        errs += [f"scene {i}: unknown character {c}" for c in s.get("characters", []) if c not in cast or not cast[c]["face_lock"]]
        for l in s.get("lines", []):
            n = len(l.get("text", "").split())
            total += n
            if l.get("speaker") not in cast:
                errs.append(f"scene {i}: unknown speaker")
            if not 0 < n <= 20:
                errs.append(f"scene {i}: a line must have 1 to 20 words")
            if settings()["audio_language"] == "hi" and not re.search(r"[\u0900-\u097F]{2}", l.get("hi") or ""):
                errs.append(f"scene {i}: a line is missing its spoken Hindi (hi) in Devanagari")
    if not 45 <= total <= 120:
        errs.append(f"{total} spoken words; needs 45 to 120")
    if story["scenes"][0].get("lines") and len(story["scenes"][0]["lines"][0].get("text", "").split()) > 12:
        errs.append("the opening line must be 12 words or fewer")
    return errs


def seed_candidates(is_test=False):
    used = {r["title"] for r in db.rows("SELECT title FROM reels WHERE is_test=?", int(is_test))}
    return [e for e in all_episodes() if e["title"] not in used]


def pick_category(weights=None):
    recent = [r["category"] for r in db.rows("SELECT category FROM reels ORDER BY episode_no DESC LIMIT 8")]
    pool = [c for c in CATEGORIES if c not in recent] or list(CATEGORIES)
    w = weights or {}
    return random.choices(pool, [w.get(c, 1.0) for c in pool])[0]


def ask_local_model(prompt):
    """Ollama on this computer only. No cloud model, no key, no charge."""
    s = settings()
    from .net import request
    r, _, _ = request("POST", s["ollama_url"] + "/api/chat", timeout=900, action="story", body={
        "model": s["ollama_model"], "stream": False, "format": "json", "options": {"temperature": 0.95, "num_ctx": 12000},
        "messages": [{"role": "system", "content": "You write original, emotionally precise science-fiction for 40-second films. Reply with JSON only."},
                     {"role": "user", "content": prompt}]})
    return json.loads(r["message"]["content"])


def llm_prompt(category, problems=(), made=None):
    u, cast = universe(), characters()
    made = made if made is not None else [r["title"] for r in db.rows("SELECT title FROM reels ORDER BY episode_no DESC LIMIT 60")]
    example = json.loads((ROOT / "content/episodes.json").read_text())[0]
    return "\n".join([
        f"World: {u['history']}", "Timeline: " + json.dumps(u["timeline"]), "Places: " + "; ".join(u["locations"]), "Open mysteries: " + "; ".join(u["mysteries"]),
        "Cast (use these IDs; characters without a look can only speak): " + json.dumps({k: [c["name"], c["role"], c["personality"], "has a look" if c["face_lock"] else "voice only"] for k, c in cast.items()}),
        f"Write one new episode in category {category} ({CATEGORIES[category]}).",
        "Rules: 7 scenes. 55 to 95 spoken words in total. First line at most 12 words and it raises a question. One clear conflict, one real surprise, an ending that stands alone but opens a new question.",
        "Every line has two versions: text is the English subtitle, hi is the same line as natural spoken Hindi in Devanagari script, with numbers written as Hindi words. Short spoken sentences. No jargon. Fiction only: never state an invented fact as real science. No real people, brands, films or existing characters. At most 3 scenes show a face.",
        f"shot must be one of {list(SHOTS)}. sfx must be one of {SOUNDS}. Titles already used, choose different ideas too: {made}.",
        "Return exactly this JSON shape, with new content: " + json.dumps(example),
        ("Your last attempt was rejected: " + "; ".join(problems)) if problems else ""])


WEAK_HOOK = re.compile(r"^\W*(who|whom|whose|what|why|how|when|where|which|did|do|does|is|are|was|were|can|could|would|will|have|has|should|imagine)\b", re.I)
SEND = ["Send this to someone who still believes in the future.", "Would you have made the same choice? Tell me below.", "Send this to a friend who loves sci-fi."]


def weak_hook(hook):
    """A hook must stop the scroll in three seconds: a short statement, not a vague question. Our own stories that opened with 'Why did…?' or 'Who kept…?' read as filler."""
    return len(hook.split()) > 12 or bool(WEAK_HOOK.search(hook))


SEND_NEWS = ["Send this to someone who has not heard yet.", "Is this good news or bad news? Tell me below.", "Follow. I will tell you what comes next."]
SEND_FUTURE = ["Send this to someone who is not ready.", "Will I be right? Tell me below.", "Save this, and check whether I am right.", "Follow. I will tell you what comes next."]


def caption(story):
    """The hook stays first (the account is checked for it). Instagram's ranking rewards sends most, so the caption asks for one. Five tags at most.
    A prediction says that it is one, and news names its source: viewers must be able to tell the two apart."""
    kind, pick = story.get("format"), sum(map(ord, story["title"]))
    own = ["#" + "".join(w[:1].upper() + w[1:] for w in re.findall(r"\w+", t)) for t in story["tags"][:2]]
    if kind == "news":
        n = story["news"]
        note = f"Source: {n['source']}, \"{n['title']}\"\n{n['url']}\n\nReal news, told by an AI. The pictures are AI illustrations and the last part is my prediction."
        return f"{story['hook']}\n\n{story['premise']}\n\n{SEND_NEWS[pick % len(SEND_NEWS)]}\n\n{note}\n\n{' '.join(dict.fromkeys(['#AINews', '#Robotics', '#FUTUREVERSE'] + own))}"
    if kind == "future":
        return (f"{story['hook']}\n\n{story['premise']}\n\n{SEND_FUTURE[pick % len(SEND_FUTURE)]}\n\nA prediction imagined and told by an AI character, not a fact. Made with AI.\n\n"
                f"{' '.join(dict.fromkeys(['#FUTUREVERSE', '#FutureOfAI', '#Robots'] + own))}")
    tags = ["#FUTUREVERSE", "#SciFi", "#ShortFilm"] + own
    return f"{story['hook']}\n\n{story['premise']}\n\n{SEND[pick % len(SEND)]}\n\nA fictional story made with AI.\n\n{' '.join(tags)}"


def create(category=None, weights=None, is_test=False, min_novelty=0.45):
    """Save one new original story and return its reel ID."""
    problems = []
    seeds = seed_candidates(is_test)
    for s in seeds:
        if (category and s["category"] != category) or validate(s) or novelty(s) < min_novelty:
            continue
        return db.add_reel(s, fingerprint(s), caption(s), is_test)
    category = category or pick_category(weights)
    for _ in range(4):
        try:
            s = ask_local_model(llm_prompt(category, problems))
        except Exception as e:
            raise RuntimeError(f"No unused seed story fits and the local story model did not answer ({e}). Start Ollama and try again.") from None
        if not isinstance(s, dict):
            problems = ["not a JSON object"]; continue
        s["category"] = category
        problems = validate(s)
        if not problems and db.one("SELECT 1 x FROM reels WHERE is_test=0 AND title=?", s["title"]):
            problems = ["title already used"]
        if not problems and (n := novelty(s)) < min_novelty:
            problems = [f"too similar to an earlier story (originality {n:.2f})"]
        if not problems:
            return db.add_reel(s, fingerprint(s), caption(s), is_test)
    raise RuntimeError("The local model could not write a valid original story: " + "; ".join(problems))


def shot_prompt(scene):
    """Full director's prompt. Locked character text is inserted word for word."""
    cast, (lens, dof) = characters(), SHOTS[scene["shot"]]
    who = " ".join(f"{cast[c]['name']} is {cast[c]['face_lock']}, wearing {cast[c]['wardrobe_lock']}." for c in scene["characters"])
    bits = [f"{scene['shot']} shot, {lens} lens, {dof}", scene["visual"], who, scene["expression"] and f"expression: {scene['expression']}",
            f"lighting: {scene['lighting']}", scene["weather"] not in ("", "none") and f"atmosphere: {scene['weather']}", universe()["style"], "vertical 9:16 frame"]
    return ". ".join(b.strip(". ") for b in bits if b) + "."


def motion_prompt(scene):
    return f"{shot_prompt(scene)} Camera: {scene['camera']}, smooth and steady. Movement: {scene['action']}, natural speed."
