"""Editing engine: timing from real speech, sound mix, subtitles, grade, end card, cover, loudness."""
import json, re
import numpy as np, soundfile as sf
from . import sound, stories, voice
from .config import ROOT, settings
from .media import ff
from .sound import R

LEAD, GAP, TAIL, END = .35, .28, .55, 2.6


def plan(story, folder):
    """Speak every line, then give each scene the time its speech needs."""
    try:
        voice.prepare(story, folder)
    except Exception as err:      # the natural voice is an extra: the standard voice speaks whatever is missing
        print(f"::warning::The natural voice failed, the standard voice is used: {err}"[:300], flush=True)
    scenes, t = [], 0.0
    minimum = max(4.3, (settings()["video"]["min_seconds"] + 1.5 - END) / len(story["scenes"]))
    for i, s in enumerate(story["scenes"]):
        at, lines = LEAD, []
        for j, l in enumerate(s["lines"]):
            p = folder / f"voice_{settings()['audio_language']}_{i}_{j}.wav"
            d = sf.info(p).duration if p.exists() else voice.speak(l["speaker"], l, p, l.get("urgent", False))
            lines.append({**l, "file": p.name, "start": t + at, "end": t + at + d}); at += d + GAP
        dur = max(minimum, at - GAP + TAIL) + (END if i == len(story["scenes"]) - 1 else 0)
        dur = round(dur * 30) / 30
        scenes.append({"start": t, "dur": dur, "lines": lines}); t += dur
    return {"scenes": scenes, "total": t}


def cues(pl):
    """Short readable captions; time is shared by letter count inside each real line."""
    out = []
    for s in pl["scenes"]:
        for l in s["lines"]:
            chunks, cur = [], ""
            for w in l["text"].split():
                if cur and (len(cur) + len(w) > 24 or cur[-1] in ".,!?"):
                    chunks.append(cur); cur = w
                else:
                    cur = f"{cur} {w}".strip()
            chunks.append(cur)
            n, t = sum(map(len, chunks)), l["start"]
            for c in chunks:
                e = t + (l["end"] - l["start"]) * len(c) / n
                out.append({"start": t, "end": e, "text": c, "speaker": l["speaker"]}); t = e
    return out


def _ts(x):
    c = round(x * 100)
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def _safe(t):
    return re.sub(r"[{}\\\r\n]", " ", t)


def ass(pl, story, path):
    cast = stories.characters()
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Sub,Inter,66,&H00FFFFFF,&H00FFFFFF,&H00100A06,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,120,120,500,1
Style: Hook,Inter,96,&H00FFFFFF,&H00FFFFFF,&H00100A06,&H90000000,-1,0,0,0,100,100,0,0,1,7,3,8,90,90,360,1
Style: End,Inter,58,&H00FFFFFF,&H00FFFFFF,&H00100A06,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,130,130,0,1
Style: Brand,Inter,34,&H006BC4FF,&H00FFFFFF,&H00100A06,&H00000000,-1,0,0,0,100,100,14,0,1,0,0,5,100,100,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    first = pl["scenes"][0]      # the hook stands large from the very first frame, so a scrolling thumb has something to stop for
    hook = " ".join(l["text"] for l in first["lines"])
    rows = [f"Dialogue: 0,{_ts(0)},{_ts(first['dur'])},Hook,,0,0,0,,{_safe(hook)}"]
    for c in cues(pl):
        if c["start"] < first["dur"]:
            continue
        h = cast[c["speaker"]]["subtitle_color"].lstrip("#")
        rows.append(f"Dialogue: 0,{_ts(c['start'])},{_ts(c['end'])},Sub,,0,0,0,,{{\\c&H{h[4:6]}{h[2:4]}{h[0:2]}&\\fad(60,40)}}{_safe(c['text'])}")
    a, b = pl["total"] - END + .3, pl["total"]
    rows.append(f"Dialogue: 1,{_ts(a)},{_ts(b)},End,,0,0,0,,{{\\fad(350,200)\\pos(540,900)}}{_safe(story['continuation'])}")
    rows.append(f"Dialogue: 1,{_ts(a + .25)},{_ts(b)},Brand,,0,0,0,,{{\\fad(350,200)\\pos(540,1130)}}FUTUREVERSE")
    path.write_text(head + "\n".join(rows) + "\n", encoding="utf8")


def mix(story, pl, folder, seed):
    """Voice on top, bed ducked beneath it. Stems are kept so clarity can be measured, not guessed."""
    n = int(pl["total"] * R)
    v, bed = np.zeros(n), sound.drone(pl["total"], seed)[:n] * .20
    for i, (s, p) in enumerate(zip(story["scenes"], pl["scenes"])):
        a = int(p["start"] * R)
        fx = sound.effect(s["sfx"], p["dur"], seed + i)[: n - a]
        bed[a:a + len(fx)] += fx * .22
        for l in p["lines"]:
            x, _ = sf.read(folder / l["file"]); x = x / (np.abs(x).max() + 1e-9) * .8
            b = int(l["start"] * R); x = x[: n - b]; v[b:b + len(x)] += x
    for at in (0, pl["total"] - END):
        h = sound.impact(seed); b = int(at * R); h = h[: n - b]; bed[b:b + len(h)] += h * .35
    step = R // 100
    env = np.abs(v[: n // step * step]).reshape(-1, step).max(1)
    active = np.convolve(env > .02, np.ones(31), "same") > 0
    gain = np.convolve(np.where(active, .34, 1.0), np.ones(21) / 21, "same")
    bed *= np.interp(np.arange(n), np.arange(len(gain)) * step, gain)
    sf.write(folder / "voice.wav", v, R); sf.write(folder / "bed.wav", bed, R)
    m = v + bed
    sf.write(folder / "mix.wav", m / max(1, np.abs(m).max() / .97), R)


def _loudnorm(wav):
    pre, base = "acompressor=threshold=-20dB:ratio=3:attack=6:release=180:makeup=2,alimiter=limit=0.7,", "loudnorm=I=-14:TP=-1.5:LRA=11"
    j = json.loads(re.findall(r"\{[^{}]*\}", ff("-i", wav, "-af", pre + base + ":print_format=json", "-f", "null", "-"))[-1])
    return (f"{pre}{base}:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}"
            f":measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true,aresample=48000")


GRADE = "eq=contrast=1.06:saturation=0.88:gamma=0.98,colorbalance=bs=0.05:rh=0.03:gh=0.01,vignette=PI/5.5,noise=alls=4:allf=t"


def assemble(story, pl, clips, folder, out, seed):
    v = settings()["video"]
    mix(story, pl, folder, seed)
    ass(pl, story, folder / "subs.ass")
    # Paths inside a filter need care, so the working folder is chosen by us and holds only safe names.
    (folder / "fonts").mkdir(exist_ok=True)
    for f in (ROOT / "assets/fonts").glob("*.otf"):
        (folder / "fonts" / f.name).write_bytes(f.read_bytes())
    chain, args = [], []
    for i, (c, p) in enumerate(zip(clips, pl["scenes"])):
        args += ["-i", c]
        chain.append(f"[{i}:v]fps={v['fps']},scale={v['width']}:{v['height']}:force_original_aspect_ratio=increase:flags=lanczos,"
                     f"crop={v['width']}:{v['height']},setsar=1,tpad=stop_mode=clone:stop_duration=0.2,trim=duration={p['dur']:.5f},setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
    n, fade = len(clips), pl["total"] - END
    subs = str(folder / "subs.ass").replace("\\", "/").replace(":", "\\:").replace("'", "")
    fonts = str(folder / "fonts").replace("\\", "/").replace(":", "\\:").replace("'", "")
    chain.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,{GRADE},"
                 f"eq=brightness='-0.42*clip((t-{fade:.3f})/0.7,0,1)':eval=frame,ass='{subs}':fontsdir='{fonts}',format=yuv420p[v]")
    chain.append(f"[{n}:a]{_loudnorm(folder / 'mix.wav')},afade=t=out:st={pl['total'] - .5:.3f}:d=0.5[a]")
    ff(*args, "-i", folder / "mix.wav", "-filter_complex", ";".join(chain), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
       "-crf", "19", "-maxrate", "14M", "-bufsize", "28M", "-profile:v", "high", "-g", "60", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
       "-t", f"{pl['total']:.3f}", "-movflags", "+faststart", "-map_metadata", "-1", out)
    cover = out.with_suffix(".jpg")
    best = max(range(n), key=lambda i: (story["scenes"][i]["shot"] == "close", -i))
    ff("-ss", f"{pl['scenes'][best]['start'] + 1.0:.2f}", "-i", out, "-frames:v", "1", "-q:v", "2", cover)
    return out, cover
