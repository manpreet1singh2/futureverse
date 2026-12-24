"""Quality control. Only things that were really measured earn points.

What software here cannot judge (realism, hands, acting, whether the story lands) is listed for a person and never scored.
"""
import re
import cv2, numpy as np, soundfile as sf
from . import comfy, db, editing, stories
from .config import settings
from .media import ff, probe

HUMAN = ["Looks like live action, not generated", "Hands, eyes and faces are natural", "Movement and camera are steady",
         "Story makes sense without other episodes", "Hook is strong and the ending lands", "No real person, brand or existing film is recognisable"]


def _frames(video, every=3):
    cap, prev, diffs, luma, i = cv2.VideoCapture(str(video)), None, [], [], 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if i % every == 0:
            g = cv2.cvtColor(cv2.resize(cap.retrieve()[1], (108, 192), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            luma.append(float(g.mean()))
            if prev is not None:
                diffs.append(float(cv2.absdiff(g, prev).mean()))
            prev = g
        i += 1
    cap.release()
    return np.array(diffs), np.array(luma)


def evaluate(reel, pl, folder, video, identity):
    s, story = settings(), reel["story"]
    checks, gates = [], []

    def add(name, weight, value, detail, gate=False):
        """value: 0..1 measured, or None when the check does not apply to this video."""
        checks.append({"name": name, "weight": weight, "value": None if value is None else round(float(value), 3), "detail": detail})
        if gate and value is not None and value < 1:
            gates.append(f"{name}: {detail}")

    try:
        p = probe(video)
    except RuntimeError as e:
        return {"score": 0.0, "gates": [str(e)], "checks": [], "human": HUMAN, "passed": False}
    v, a, want = p["video"], p["audio"], s["video"]
    ok = bool(v and a and (v["w"], v["h"]) == (want["width"], want["height"]) and abs(v["fps"] - want["fps"]) < .01
              and v["codec"] == "h264" and v["pix"] == "yuv420p" and a["codec"] == "aac")
    add("Format", 15, ok, f"{v and (v['w'], v['h'], v['fps'], v['codec'])}, audio {a and a['codec']}", True)
    add("Length", 5, want["min_seconds"] <= p["duration"] <= want["max_seconds"], f"{p['duration']:.1f} s", True)

    log = ff("-i", video, "-af", "ebur128=peak=true", "-vf", "blackdetect=d=0.5:pix_th=0.04,freezedetect=n=0.0008:d=1.0", "-f", "null", "-")
    lufs = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])
    peak = float((re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", log) or ["-99"])[-1].replace("-inf", "-99"))
    add("Loudness", 10, max(0, 1 - max(0, abs(lufs + 14) - 1.5) / 4) * (peak <= -.5), f"{lufs:.1f} LUFS, peak {peak:.1f} dB")

    voice, _ = sf.read(folder / "voice.wav"); bed, _ = sf.read(folder / "bed.wav")
    spoken = np.zeros(len(voice), bool)
    for sc in pl["scenes"]:
        for l in sc["lines"]:
            spoken[int(l["start"] * 48000):int(l["end"] * 48000)] = True
    db_gap = 20 * np.log10((np.sqrt(np.mean(voice[spoken] ** 2)) + 1e-9) / (np.sqrt(np.mean(bed[spoken] ** 2)) + 1e-9))
    add("Voice clarity", 10, np.clip((db_gap - 3) / 9, 0, 1), f"voice is {db_gap:.1f} dB above the background")

    errs = []
    for sc in pl["scenes"]:
        for l in sc["lines"]:
            i = int(l["start"] * 48000)
            on = np.flatnonzero(np.abs(voice[i:i + 48000]) > .03)
            errs.append(on[0] / 48000 if len(on) else 1.0)
    add("Subtitle sync", 10, np.clip(1 - (max(errs) - .15) / .5, 0, 1), f"worst start error {max(errs) * 1000:.0f} ms")

    cs = editing.cues(pl)
    same = " ".join(c["text"] for c in cs).split() == " ".join(l["text"] for sc in story["scenes"] for l in sc["lines"]).split()
    order = all(x["end"] <= y["start"] + .011 for x, y in zip(cs, cs[1:]))
    cps = max(len(c["text"]) / (c["end"] - c["start"]) for c in cs)
    add("Subtitle text", 10, (same and order) * np.clip(1 - (cps - 24) / 12, 0, 1), f"matches script: {same}; fastest {cps:.0f} letters/s")

    diffs, luma = _frames(video)
    froze = sum(float(x) for x in re.findall(r"freeze_duration: ([\d.]+)", log))
    black = sum(float(d) for t, d in re.findall(r"black_start:([\d.]+).*?black_duration:([\d.]+)", log)
                if float(t) < pl["total"] - editing.END)  # the end card is meant to be dark
    add("Frozen frames", 10, np.clip(1 - froze / 3, 0, 1), f"{froze:.1f} s frozen")
    add("Black frames", 5, np.clip(1 - max(0, black - .5) / 2, 0, 1), f"{black:.1f} s black")
    d2 = np.abs(np.diff(luma, 2)) if len(luma) > 2 else np.zeros(1)
    cuts = diffs[1:] > 12 if len(diffs) > 1 else np.zeros(1, bool)
    m = min(len(d2), len(cuts)); flick = float(np.mean((d2[:m] > 4) & ~cuts[:m]))
    add("Flicker", 5, np.clip(1 - flick * 12, 0, 1), f"{flick * 100:.1f}% of frames flicker")

    if identity["needed"]:
        worst = identity["worst"]
        add("Character match", 10, 0 if worst is None else float(worst >= s["identity_threshold"]),
            "face could not be measured" if worst is None else f"lowest match {worst:.2f}, needs {s['identity_threshold']}", True)
    else:
        add("Character match", 10, None, "no human character's face in this film")

    nov = stories.novelty(story, reel["id"])
    add("Originality", 10, np.clip(nov / .45, 0, 1), f"{nov:.2f} against every earlier story")

    dup = db.rows("SELECT DISTINCT b.reel_id FROM scenes a JOIN scenes b ON a.clip_sha=b.clip_sha AND a.reel_id<>b.reel_id WHERE a.reel_id=?", reel["id"])
    if dup:
        gates.append("Footage was already used in another film")
    if any(not m["commercial"] for m in comfy.models().values()):
        gates.append("A model without commercial rights is configured")
    if reel["backend"] == "photo":
        gates.append("Photo footage without a face check: cloud posting only")
    elif reel["backend"] != "comfyui":
        gates.append("Previz footage: private test only")
    used = [c for c in checks if c["value"] is not None]
    score = sum(c["weight"] * c["value"] for c in used) / sum(c["weight"] for c in used) * 100
    return {"score": round(score, 1), "gates": gates, "checks": checks, "human": HUMAN,
            "passed": not gates and score >= s["min_quality_score"]}
