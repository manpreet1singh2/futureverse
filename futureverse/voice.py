"""Local speech with a fixed voice and effect per character.
Kokoro (Apache-2.0) always works. The natural voice (Chatterbox Multilingual, MIT) is used on top when it is switched on and installed."""
import base64, difflib, hashlib, json, os, re, subprocess, sys, threading, time
from pathlib import Path
import numpy as np, soundfile as sf
from .config import ROOT, SECRET_KEYS, folder, settings
from .media import ff
from .stories import characters

_engine, _lock = None, threading.Lock()
EFFECTS = {
    None: "highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=8:release=120:makeup=2",
    "robot": "highpass=f=90,asplit=2[a][b];[b]adelay=11,volume=0.55[c];[a][c]amix=inputs=2:normalize=0,flanger=delay=3:depth=1:speed=0.25,equalizer=f=1800:t=q:w=1:g=3,acompressor=threshold=-20dB:ratio=3",
    "radio": "highpass=f=320,lowpass=f=3400,acompressor=threshold=-24dB:ratio=6:makeup=3,aecho=0.8:0.5:35:0.18",
    "announcer": "highpass=f=400,lowpass=f=4200,acompressor=threshold=-22dB:ratio=6:makeup=3,aecho=0.8:0.6:120|240:0.3|0.15"}


def engine():
    global _engine
    with _lock:
        if _engine is None:
            from kokoro_onnx import Kokoro
            m = folder("models")
            files = m / "kokoro-v1.0.int8.onnx", m / "voices-v1.0.bin"
            if not all(f.exists() for f in files):
                raise RuntimeError("Voice model is missing. Run: python -m futureverse get-models")
            _engine = Kokoro(*map(str, files))
        return _engine


LANGS = {"a": "en-us", "b": "en-gb", "h": "hi"}


def spoken(line):
    """The words that are spoken. Subtitles always use line["text"]."""
    lang = settings()["audio_language"]
    return line.get(lang) or line["text"] if lang != "en" else line["text"]


def speak(speaker, line, out, urgent=False):
    """Write a 48 kHz mono line and return its length in seconds."""
    c, lang = characters()[speaker], settings()["audio_language"]
    v = c["voice_" + lang] if lang != "en" and line.get(lang) and c.get("voice_" + lang) else c["voice"]
    text = line.get(lang) if v is not c["voice"] else line["text"]
    audio, rate = engine().create(text, voice=v["name"], speed=v["speed"], lang=LANGS[v["name"][0]])
    loud = np.flatnonzero(np.abs(audio) > 0.01)
    audio = audio[max(0, loud[0] - 600): loud[-1] + 2400] if len(loud) else audio
    raw = out.with_suffix(".raw.wav")
    sf.write(raw, audio, rate)
    ff("-i", raw, "-filter_complex", EFFECTS["announcer" if urgent else c["voice"]["effect"]] + ",aresample=48000", "-ac", "1", out)
    raw.unlink()
    return sf.info(out).duration


# ---- natural voice
SCRIPT = ROOT / "scripts/natural_voice.py"
SCRIPT_VOX = ROOT / "scripts/voxcpm_voice.py"
SAMPLE = {"hi": "उस रात हवा बिल्कुल शांत थी. दूर कहीं एक दरवाज़ा धीरे से खुला, और किसी ने मेरा नाम लिया. मैंने पीछे मुड़कर देखा, पर वहाँ कोई नहीं था.",
          "en": "That night the air was completely still. Somewhere far away a door opened slowly, and someone said my name. I turned around, but nobody was there."}


def _voice_engine(cfg=None):
    """Which natural voice is switched on: voxcpm (VoxCPM2) or chatterbox. Each lives in its own environment."""
    return (cfg or settings().get("natural_voice") or {}).get("engine", "chatterbox")


def _python():
    """The separate Python that holds the natural voice. scripts/start_voice.sh installs it."""
    return folder("voice") / ("venv_vox" if _voice_engine() == "voxcpm" else "venv") / "bin/python"


def _design(speaker, line):
    """A written description of the speaker for VoxCPM2: a man or woman by the character's Hindi voice, a hushed suspense storyteller, tenser when the line is urgent."""
    c = characters()[speaker]
    woman = (c.get("voice_hi") or c["voice"])["name"][1] == "f"
    who = "A woman, warm and low, natural and unhurried" if woman else "A deep calm man, natural and unhurried"
    if speaker == "FV-C00":
        return "A young woman with a clear, clean, bright voice, warm and confident, talking naturally like a real person" + (", excited and urgent" if line.get("urgent") else ", with lively expression")
    return who + (", breathless and urgent" if line.get("urgent") else ", speaking softly with small spooky pauses")


def own_voice(where):
    """The owner's own voice for the narrator, from the VOICE_SAMPLE secret (a short recording as base64 text). Kept out of the repository, which is public.
    Returns the sample as a WAV file, or None when there is no usable sample. The natural voice (VoxCPM2) then speaks every narrator line in that voice."""
    text = re.sub(r"\s+", "", os.environ.get("VOICE_SAMPLE", ""))
    if not text:
        return None
    raw, out = where / "own_voice.in", where / "vox_ref_FV-C00.wav"
    try:
        raw.write_bytes(base64.b64decode(text, validate=True))
        ff("-i", raw, "-ac", "1", "-ar", "24000", out)
        if not 3 <= sf.info(out).duration <= 60:
            raise ValueError("the sample must be 3 to 60 seconds long")
        return out
    except Exception as err:
        out.unlink(missing_ok=True)
        print(f"::warning::The voice sample could not be used ({type(err).__name__}). The designed voice speaks instead.", flush=True)
        return None
    finally:
        raw.unlink(missing_ok=True)


def _reference(speaker, where, lang):
    """A few seconds of the character's own standard voice. The natural voice copies the speaker and the accent from it, then speaks with its own, human rhythm."""
    c = characters()[speaker]
    v = c.get("voice_" + lang) or c["voice"]
    p = where / f"ref_{speaker}.wav"
    if not p.exists():
        audio, rate = engine().create(SAMPLE.get(lang, SAMPLE["en"]) if v is not c["voice"] else SAMPLE["en"], voice=v["name"], speed=.92, lang=LANGS[v["name"][0]])
        sf.write(p, audio, rate)
    return p


def _sound(text, seconds):
    """Speech of a believable length for its text. A model that drifts off makes a line far too long or too short."""
    n = len(re.sub(r"[\W_]", "", text))
    return n > 0 and .035 * n <= seconds <= .24 * n + 2.2


def _match(x, lang):
    """How much of the line a speech-recognition model hears back, 0 to 1. None when it cannot be checked (no key, or the service is busy)."""
    try:
        got = heard(x["out"], lang)
    except Exception as err:
        print(f"Word check not available: {err}"[:160], flush=True)
        return None
    flat = lambda t: re.sub(r"[\W_]", "", t)
    return None if got is None else round(difflib.SequenceMatcher(None, flat(x["text"]), flat(got)).ratio(), 2)


def prepare(story, where, variant=None, keep=False):
    """Speak every missing line with the natural voice in one go. Returns how many lines it made.
    A line is accepted only if its length fits its text and, when a Groq key is present, a speech-recognition model hears the right words. A failed line is tried again.
    It is all or nothing: if one line still fails, nothing is kept and the standard voice speaks the whole film, so one film never mixes two voices. (keep=True is for the test: keep what was made.)"""
    cfg = {**(settings().get("natural_voice") or {}), **(variant or {})}
    lang = settings()["audio_language"]
    if not cfg.get("on") or not _python().is_file():
        return 0
    jobs = []
    for i, s in enumerate(story["scenes"]):
        for j, l in enumerate(s["lines"]):
            p = where / f"voice_{lang}_{i}_{j}.wav"
            if not p.exists():
                c, hi = characters()[l["speaker"]], lang != "en" and bool(l.get(lang))
                jobs.append({"final": p, "effect": "announcer" if l.get("urgent") else c["voice"]["effect"], "text": (l[lang] if hi else l["text"]).replace("।", "."),
                             "language": lang if hi else "en", "out": str(p.with_suffix(".nat.wav")), "tries": 0, "match": None, "good": False,
                             "ref": str(_reference(l["speaker"], where, lang)) if cfg["reference"] == "kokoro" else None,
                             "exaggeration": min(1.0, cfg["exaggeration"] + (.2 if l.get("urgent") else 0)),
                             "speaker": l["speaker"], "design": _design(l["speaker"], l), "sample": ". ".join(SAMPLE.get(lang, SAMPLE["en"]).split(". ")[:2])})
    if not jobs:
        return 0
    if _voice_engine(cfg) == "voxcpm" and cfg.get("own_voice") and own_voice(where):
        for x in jobs:
            if x["speaker"] == "FV-C00":                    # the sample decides who speaks; the words only guide the mood
                x["design"] = "Loud, clear and confident, full of energy and suspense"
        print("The narrator speaks in the owner's own voice.", flush=True)
    vox, nos = _voice_engine(cfg) == "voxcpm", sorted({x["speaker"] for x in jobs})
    for x in jobs:
        x["ref_file"], x["speaker_no"] = str(where / f"vox_ref_{x['speaker']}.wav"), nos.index(x["speaker"])
        x["voice_seed"] = 2024 if x["speaker"] == "FV-C00" else None      # the narrator is the same woman in every film
    job, report, end = where / "voice_job.json", where / "voice_report.json", time.time() + cfg["timeout_s"]
    for attempt in range(cfg.get("tries", 3)):
        todo = [x for x in jobs if not x["good"]]
        if not todo or time.time() > end:
            break
        for x in todo:                          # each new try is a little calmer and sticks closer to the text
            Path(x["out"]).unlink(missing_ok=True)
            x.update(tries=attempt + 1, temperature=max(.5, cfg["temperature"] - .12 * attempt), cfg=min(.5, cfg["cfg"] + .1 * attempt))
        job.write_text(json.dumps({"lines": [{k: x[k] for k in ("text", "language", "out", "ref", "exaggeration", "cfg", "temperature", "speaker", "design", "sample", "ref_file", "speaker_no", "voice_seed")} for x in todo], "threads": os.cpu_count() or 4,
                                   "attempt": attempt, "seed": int(hashlib.sha256(story["title"].encode()).hexdigest()[:6], 16), "report": str(report)}, ensure_ascii=False), encoding="utf-8")
        try:
            subprocess.run([str(_python()), str(SCRIPT_VOX if vox else SCRIPT), str(job)], timeout=max(60, end - time.time()), env={**{k: v for k, v in os.environ.items() if k not in SECRET_KEYS and not k.endswith(("_API_KEY", "_TOKEN"))}, "HF_HOME": str(folder("voice") / "hf"), "TQDM_DISABLE": "1"})
        except subprocess.TimeoutExpired:
            print("::warning::The natural voice took too long.", flush=True)
        for x in todo:
            x["seconds"] = round(sf.info(x["out"]).duration, 2) if Path(x["out"]).exists() else 0
            fits = bool(x["seconds"]) and _sound(x["text"], x["seconds"])
            x["match"] = _match(x, x["language"]) if fits and cfg.get("check_words", True) else None
            x["good"] = fits and (x["match"] is None or x["match"] >= cfg.get("min_match", .75))
            print(f"Try {attempt + 1}: {x['seconds']} s, fits its text: {fits}, words heard: {x['match']} -> {'accepted' if x['good'] else 'rejected'}", flush=True)
    report.write_text(json.dumps([{k: x[k] for k in ("text", "tries", "match", "good")} | {"seconds": x.get("seconds", 0)} for x in jobs], ensure_ascii=False), encoding="utf-8")
    bad = [x for x in jobs if not x["good"]]
    if bad and not keep:
        for x in jobs:
            Path(x["out"]).unlink(missing_ok=True)
        print(f"::warning::The natural voice could not speak {len(bad)} of {len(jobs)} lines well. The standard voice speaks this film.", flush=True)
        return 0
    for x in jobs:
        if not Path(x["out"]).exists():
            continue
        audio, rate = sf.read(x["out"])
        loud = np.flatnonzero(np.abs(audio) > 0.01)
        audio = audio[max(0, loud[0] - int(.025 * rate)): loud[-1] + int(.1 * rate)] if len(loud) else audio
        sf.write(x["out"], audio, rate)
        ff("-i", x["out"], "-filter_complex", EFFECTS[x["effect"]] + ",aresample=48000", "-ac", "1", x["final"])
        Path(x["out"]).unlink()
    return len(jobs) - len(bad)


def heard(audio, lang):
    """What a speech-recognition model (Whisper on Groq's free tier) hears in a recording. Used only by the voice test, to check the words objectively."""
    from .net import request
    key = os.environ.get("GROQ_API_KEY", "")
    if not key:
        return None
    b = "fv" + os.urandom(8).hex()
    body = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in
                    {"model": "whisper-large-v3", "language": lang, "response_format": "json", "temperature": "0"}.items())
    body += f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a{Path(audio).suffix}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + Path(audio).read_bytes() + f"\r\n--{b}--\r\n".encode()
    r = request("POST", "https://api.groq.com/openai/v1/audio/transcriptions", data=body, timeout=180, action="transcribe",
                headers={"Authorization": "Bearer " + key, "Content-Type": "multipart/form-data; boundary=" + b, "User-Agent": "futureverse-voice-test/1.0"})[0]
    return r.get("text", "")


def test(index=8):
    """Speak one episode three ways and keep the recordings in samples/voice, to be listened to and compared. Posts nothing."""
    from .cloud import all_episodes
    from .config import git_identity
    git_identity()
    e, lang, keep = all_episodes()[index], settings()["audio_language"], ROOT / "samples/voice"
    keep.mkdir(parents=True, exist_ok=True)
    for old in keep.glob("*"):
        old.unlink()
    lines = [(i, j, l) for i, s in enumerate(e["scenes"]) for j, l in enumerate(s["lines"])]
    said = " ".join(spoken(l) for _, _, l in lines)
    flat = lambda t: re.sub(r"[\W_]", "", t)
    ways = {"A_standard_voice": None, "B_natural_voice_one_builtin_speaker": {"on": True, "reference": "builtin"}, "C_natural_voice_own_speaker_per_character": {"on": True, "reference": "kokoro"}}
    if _voice_engine() == "voxcpm":                    # only the installed engine can be heard: the standard voice and VoxCPM2 as it runs in the hourly job
        ways = {"A_standard_voice": None, "D_voxcpm2_voice_per_character": {"on": True, "engine": "voxcpm", "reference": "kokoro"}}
    out = [f"# Voice test\n\nEpisode: {e['title']} ({len(lines)} lines). The same words, three voices. Listen and compare.\n"]
    for name, variant in ways.items():
        where, t = folder("work") / ("voicetest_" + name), time.time()
        where.mkdir(parents=True, exist_ok=True)
        for f in where.glob("*"):
            f.unlink()
        files = [where / f"voice_{lang}_{i}_{j}.wav" for i, j, _ in lines]
        if variant is None:
            for (_, _, l), p in zip(lines, files):
                speak(l["speaker"], l, p, l.get("urgent", False))
            detail = ""
        else:
            prepare(e, where, variant, keep=True)
            rep = json.loads((where / "voice_report.json").read_text(encoding="utf-8")) if (where / "voice_report.json").exists() else []
            detail = "- Lines accepted: " + f"{sum(r['good'] for r in rep)} of {len(lines)}" + "\n" + "".join(
                f"  - line {n + 1}: {r['seconds']} s, tries {r['tries']}, words heard {r['match']}, {'accepted' if r['good'] else 'REJECTED'}\n" for n, r in enumerate(rep))
        took, have = time.time() - t, [f for f in files if f.exists()]
        if not have:
            out.append(f"## {name}\n\nFAILED: this voice made no line at all (see the run's log).\n"); print(out[-1], flush=True); continue
        gap = np.zeros(int(.3 * 48000))
        audio = np.concatenate([np.concatenate([sf.read(f)[0], gap]) for f in have])
        sf.write(where / "all.wav", audio, 48000)
        ff("-i", where / "all.wav", "-c:a", "libmp3lame", "-b:a", "128k", keep / (name + ".mp3"))
        try:
            got = heard(keep / (name + ".mp3"), lang)
            check = "not checked (no GROQ_API_KEY)" if got is None else f"{100 * difflib.SequenceMatcher(None, flat(said), flat(got)).ratio():.0f}% of the letters match what a speech-recognition model heard"
        except Exception as err:
            check, got = f"check not available: {err}"[:200], None
        out.append(f"## {name}\n\n- File: {name}.mp3, {len(audio) / 48000:.0f} s of speech, {len(have)} of {len(lines)} lines\n- Made in {took:.0f} s on a processor\n- Whole recording: {check}\n{detail}" + (f"- Heard: {got}\n" if got else ""))
        print(out[-1], flush=True)
    out.append(f"## The words that should be spoken\n\n{said}\n\nThe word check says only whether the words are right. It cannot say how natural or human a voice sounds; that needs ears.\n")
    (keep / "README.md").write_text("\n".join(out), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(test(int(sys.argv[1]) if len(sys.argv) > 1 else 8))

