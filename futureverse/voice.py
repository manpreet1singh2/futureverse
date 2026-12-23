"""Local speech (Kokoro, Apache-2.0) with a fixed voice and effect per character."""
import json, threading
import numpy as np, soundfile as sf
from .config import folder, settings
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
