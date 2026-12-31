"""Renders one episode: Hindi neural voice, English captions, generated scenes + stock clips, motion graphics, music.

    .venv-studio/bin/python studio/render.py d01-am
"""
import asyncio, hashlib, json, math, random, subprocess, sys, time, wave, urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
W, H, FPS, SR = 1080, 1920, 30, 48000
VOICE, RATE, PITCH = "hi-IN-MadhurNeural", "-2%", "-3Hz"
IMAGE_MODEL = "mflux-community/flux2-klein-4b-mflux-q8"
ACCENT = {"calm": (90, 200, 255), "tension": (255, 176, 60), "reveal": (170, 130, 255), "danger": (255, 70, 80)}
STYLE = ", cinematic film still, photorealistic, dramatic volumetric light, shallow depth of field, rich teal and amber grade, no text, no watermark"


def ffmpeg():
    from static_ffmpeg import run
    return run.get_or_fetch_platform_executables_else_raise()[0]


def ff(*args):
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", *map(str, args)], check=True)


def font(size, weight="Bold"):
    return ImageFont.truetype(str(ROOT / f"assets/fonts/Inter-{weight}.otf"), size)


# ---- voice -------------------------------------------------------------
async def _say(text, out):
    import edge_tts
    with open(out, "wb") as f:
        async for chunk in edge_tts.Communicate(text, VOICE, rate=RATE, pitch=PITCH).stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])


def tag(text):
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def speak(text, work, i):
    """48 kHz mono speech with silence trimmed. A failed or empty line stops the render."""
    name = f"v{i:02}-{tag(text)}"      # an edited line gets a new voice file
    mp3, wav, part = work / f"{name}.mp3", work / f"{name}.wav", work / f"{name}.part.wav"
    if not wav.exists():
        for attempt in range(8):      # the voice service drops connections now and then
            try:
                asyncio.run(_say(text, mp3))
                break
            except Exception:
                if attempt == 7:
                    raise
                time.sleep(min(60, 3 * 2 ** attempt))
        trim = "silenceremove=start_periods=1:start_threshold=-50dB"
        ff("-i", mp3, "-af", f"{trim},areverse,{trim},areverse,highpass=f=65,"
           "acompressor=threshold=-18dB:ratio=2.5:attack=8:release=150:makeup=2", "-ar", SR, "-ac", 1, part)
        if len(read_wav(part)) < SR // 2:
            raise RuntimeError(f"voice line {i} is empty")
        part.replace(wav)      # only a complete file is ever cached
    return read_wav(wav)


def read_wav(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


# ---- music and effects (synthesised here, so there is nothing to license) ----
def lowpass(x, cut):
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(spec / (1 + (f / cut) ** 4), len(x)).astype(np.float32)


def noise(n, seed):
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32)


def music(total, spans):
    """Dark pad whose chord and pulse follow the mood of each scene."""
    n = int(total * SR)
    out = np.zeros(n, np.float32)
    chords = {"calm": (110, 164.8, 220, 261.6), "reveal": (87.3, 174.6, 220, 329.6),
              "tension": (98, 146.8, 155.6, 196), "danger": (73.4, 110, 116.5, 155.6)}
    for start, end, mood in spans:
        a, b = int(max(0, start - .4) * SR), min(n, int((end + .4) * SR))
        t = np.arange(b - a) / SR
        pad = sum(np.sin(2 * np.pi * f * t) + .5 * np.sin(2 * np.pi * f * 1.004 * t) for f in chords[mood])
        fade = np.clip(np.minimum(t, t[::-1]) / .8, 0, 1)
        out[a:b] += (pad * fade * (.75 + .25 * np.sin(2 * np.pi * .13 * (t + start)))).astype(np.float32) * .016
        if mood in ("tension", "danger"):
            beat = .55 if mood == "danger" else .75
            for k in np.arange(0, end - start, beat):
                put(out, thump(55, .28), start + k, .16)
    return out


def thump(freq, dur):
    t = np.arange(int(dur * SR)) / SR
    return (np.sin(2 * np.pi * freq * t * (1 - .35 * t / dur)) * np.exp(-t * 14)).astype(np.float32)


def boom():
    t = np.arange(int(1.6 * SR)) / SR
    body = np.sin(2 * np.pi * (48 * t - 9 * t * t)) * np.exp(-t * 2.4)
    return (body + lowpass(noise(len(t), 1), 500) * np.exp(-t * 6) * .8).astype(np.float32)


def whoosh():
    t = np.linspace(0, 1, int(.55 * SR))
    return lowpass(noise(len(t), 2), 1800) * (np.sin(np.pi * t) ** 3).astype(np.float32)


def put(dst, src, at, gain):
    a = max(0, int(at * SR))
    b = min(len(dst), a + len(src))
    if b > a:
        dst[a:b] += src[:b - a] * gain


# ---- pictures ------------------------------------------------------------
def image_path(prompt):
    """Pictures are filed by their prompt, so GitHub (no GPU) finds the ones the Mac made."""
    return HERE / "assets/images" / f"{tag(prompt)}.jpg"


def make_images(jobs):
    """jobs: [(prompt, path, seed)]. One model load for all of them. Without the image model, a saved picture stands in."""
    jobs = [j for j in jobs if not j[1].exists()]
    if not jobs:
        return
    try:
        from mflux.models.common.config.model_config import ModelConfig
        from mflux.models.flux2.variants import Flux2Klein
    except ImportError:
        saved = sorted((HERE / "assets/images").glob("*.jpg"))
        if not saved:
            raise RuntimeError("no pictures saved and no image model here")
        for prompt, path, seed in jobs:
            print(f"::warning::picture missing, a saved one stands in: {prompt[:60]}")
            path.write_bytes(saved[seed % len(saved)].read_bytes())
        return
    model = Flux2Klein(model_config=ModelConfig.flux2_klein_4b(), model_path=IMAGE_MODEL)
    for k, (prompt, path, seed) in enumerate(jobs, 1):
        print(f"image {k}/{len(jobs)}", flush=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part.jpg")
        model.generate_image(seed=seed, prompt=prompt + STYLE, width=768, height=1344, guidance=1.0,
                             num_inference_steps=4, scheduler="flow_match_euler_discrete").image.save(part, quality=90)
        part.replace(path)
    del model
    import gc, mlx.core as mx
    gc.collect()
    mx.clear_cache()


def clip_library():
    """tag -> clip files. A clip that is not on disk is fetched from Mixkit when first used."""
    p = HERE / "assets/clips/index.json"
    lib = {}
    for c in json.loads(p.read_text()) if p.exists() else []:
        lib.setdefault(c["tag"], []).append(HERE / "assets/clips" / c["file"])
    return lib


def fetch_clip(path):
    """True when the footage is on disk."""
    if path.exists():
        return True
    number = path.stem.rsplit("_", 1)[1]
    for size in ("1080", "720"):
        try:
            url = f"https://assets.mixkit.co/videos/{number}/{number}-{size}.mp4"
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=120) as r:
                part = path.with_suffix(".part")
                part.write_bytes(r.read())
                part.replace(path)
            return True
        except OSError:
            pass
    print(f"::warning::clip not available: {path.name}")
    return False


def cover(im, scale=1.0):
    k = max(W / im.width, H / im.height) * scale
    return im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)


class Still:
    """A generated picture with a moving virtual camera."""
    def __init__(self, path, move):
        self.im, self.move = cover(Image.open(path).convert("RGB"), 1.22), move

    def frame(self, p, t):
        e = p * p * (3 - 2 * p) * .6 + p * .4
        z0, z1, dx, dy = [(1.18, 1.0, 0, 0), (1.0, 1.17, 0, -.3), (1.12, 1.12, 1, 0), (1.12, 1.12, -1, 0), (1.02, 1.2, .3, .4)][self.move % 5]
        z = z0 + (z1 - z0) * e
        cw, ch = W * 1.22 / z, H * 1.22 / z
        sx, sy = (self.im.width - cw) / 2, (self.im.height - ch) / 2
        x = sx + sx * dx * (e * 1.6 - .8) + 4 * math.sin(t * 1.7)
        y = sy + sy * dy * (e * 1.6 - .8) + 3 * math.sin(t * 2.3)
        x, y = min(max(x, 0), self.im.width - cw), min(max(y, 0), self.im.height - ch)
        return self.im.transform((W, H), Image.AFFINE, (cw / W, 0, x, 0, ch / H, y), Image.BICUBIC)


class Clip:
    """Real footage, cropped to vertical, decoded frame by frame."""
    def __init__(self, path, seconds):
        self.proc = subprocess.Popen(
            [ffmpeg(), "-loglevel", "error", "-stream_loop", "-1", "-i", str(path), "-t", f"{seconds + 1:.2f}",
             "-vf", f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},eq=contrast=1.08:saturation=1.05",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        self.last = Image.new("RGB", (W, H))

    def frame(self, p, t):
        raw = self.proc.stdout.read(W * H * 3)
        if len(raw) == W * H * 3:
            self.last = Image.frombytes("RGB", (W, H), raw)
        z = 1 + .06 * p
        return self.last.transform((W, H), Image.AFFINE, (1 / z, 0, W * (1 - 1 / z) / 2, 0, 1 / z, H * (1 - 1 / z) / 2), Image.BILINEAR)

    def close(self):
        self.proc.kill()
        self.proc.wait()


# ---- graphics --------------------------------------------------------------
def shade():
    """Vignette plus darkened top and bottom so text always reads."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((x - W / 2) / W, (y - H / 2) / H)
    a = np.clip((r - .32) * 1.5, 0, .6)
    a = np.maximum(a, np.clip((y - H * .56) / (H * .34), 0, 1) * .72)
    a = np.maximum(a, np.clip((H * .16 - y) / (H * .16), 0, 1) * .55)
    layer = Image.new("RGBA", (W, H), (4, 6, 14, 0))
    layer.putalpha(Image.fromarray((a * 255).astype(np.uint8)))
    return layer


def chunks(text, limit=26):
    """Caption pages of at most two lines."""
    lines, cur = [], []
    for w in text.split():
        if cur and len(" ".join(cur + [w])) > limit:
            lines.append(cur)
            cur = []
        cur.append(w)
    lines.append(cur)
    return [lines[i:i + 2] for i in range(0, len(lines), 2)]


def captions(d, text, p, accent):
    """English caption page with the current word highlighted. p: progress through the spoken line."""
    pages = chunks(text)
    words = [w for page in pages for line in page for w in line]
    ends = np.cumsum([len(w) + 2 for w in words])
    now = int(min(np.searchsorted(ends, p * ends[-1], "right"), len(words) - 1))
    f, seen = font(62), 0
    for page in pages:
        count = sum(map(len, page))
        if now < seen + count:
            y = 1420
            for line in page:
                x = (W - d.textlength(" ".join(line), font=f)) / 2
                for w in line:
                    wide = d.textlength(w, font=f)
                    if seen == now:
                        d.rounded_rectangle((x - 10, y - 6, x + wide + 10, y + 78), 14, fill=accent + (235,))
                        d.text((x, y), w, font=f, fill=(8, 10, 20))
                    else:
                        d.text((x, y), w, font=f, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
                    x += wide + d.textlength(" ", font=f)
                    seen += 1
                y += 92
            return
        seen += count


def hud(d, t, mood, label, age, progress, dust):
    accent = ACCENT[mood]
    for x, y, v, s, ph in dust:
        yy = (y - v * t) % H
        a = int(70 + 60 * math.sin(t * 2 + ph))
        d.ellipse((x - s, yy - s, x + s, yy + s), fill=accent + (a,))
    for cx, cy, sx, sy in ((44, 44, 1, 1), (W - 44, 44, -1, 1), (44, H - 44, 1, -1), (W - 44, H - 44, -1, -1)):
        d.line((cx, cy, cx + 70 * sx, cy), fill=accent + (200,), width=4)
        d.line((cx, cy, cx, cy + 70 * sy), fill=accent + (200,), width=4)
    d.ellipse((76, 92, 100, 116), fill=accent + (int(150 + 105 * math.sin(t * 4)),))
    d.text((116, 84), "FUTUREVERSE", font=font(34), fill=(255, 255, 255, 235))
    d.text((116, 126), "AI-GENERATED • A POSSIBLE FUTURE", font=font(21, "SemiBold"), fill=(255, 255, 255, 170))
    d.rectangle((60, 1800, W - 60, 1806), fill=(255, 255, 255, 50))
    d.rectangle((60, 1800, 60 + (W - 120) * progress, 1806), fill=accent + (255,))
    for i in range(40):     # voice-coloured meter
        h = 4 + 16 * abs(math.sin(t * 7 + i * .7) * math.sin(t * 3 + i * .23))
        d.rectangle((340 + i * 10, 1760 - h, 345 + i * 10, 1760 + h), fill=accent + (130,))
    if label:
        grow = min(1, max(0, age) / .35)
        grow = 1 - (1 - grow) ** 3
        f = font(46)
        wide = d.textlength(label, font=f)
        x = 70 - (1 - grow) * 400
        d.rectangle((x, 230, x + (wide + 56) * grow, 306), fill=(6, 8, 18, 210))
        d.rectangle((x, 230, x + 10, 306), fill=accent + (255,))
        if grow > .6:
            d.text((x + 32, 240), label, font=f, fill=(255, 255, 255, int(255 * grow)))


def glitch(im, k, rng):
    a = np.array(im)
    shift = int(36 * k)
    a[..., 0] = np.roll(a[..., 0], shift, 1)
    a[..., 2] = np.roll(a[..., 2], -shift, 1)
    for _ in range(int(9 * k)):
        y, h = rng.randrange(H - 80), rng.randrange(8, 80)
        a[y:y + h] = np.roll(a[y:y + h], rng.randrange(-90, 90), 1)
    return Image.fromarray(a)


# ---- render --------------------------------------------------------------
def render(episode_id):
    ep = json.loads((HERE / f"content/{episode_id}.json").read_text(encoding="utf-8"))
    work, out = HERE / "work" / ep["id"], HERE / "out" / f"{ep['id']}.mp4"
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(exist_ok=True)
    scenes, rng = ep["scenes"], random.Random(ep["id"])

    print("voice", flush=True)
    voices = [speak(s["hi"], work, i) for i, s in enumerate(scenes)]
    spans, t = [], 0.0
    for i, v in enumerate(voices):
        lead = .45 if i == 0 else .14
        tail = 1.6 if i == len(voices) - 1 else .28
        dur = round((lead + len(v) / SR + tail) * FPS) / FPS
        spans.append((t, t + dur, t + lead, t + lead + len(v) / SR))
        t += dur
    total = t

    lib, used, plan = clip_library(), set(), []
    day = ep.get("day", 1) * 2 + (ep.get("slot") == "evening")
    for i, s in enumerate(scenes):
        vis = s["visual"]
        pool = lib.get(vis.get("tag"), []) if vis["type"] == "clip" else []
        fresh = [c for c in pool if c not in used] or pool
        clip = fresh[(day + i) % len(fresh)] if fresh else None
        if clip and fetch_clip(clip):
            used.add(clip)
            plan.append(("clip", clip))
        else:
            plan.append(("image", image_path(vis["prompt"])))
    make_images([(scenes[i]["visual"]["prompt"], path, day * 100 + i) for i, (kind, path) in enumerate(plan) if kind == "image"])

    print("audio", flush=True)
    n = int(total * SR)
    speech, fx = np.zeros(n, np.float32), np.zeros(n, np.float32)
    for i, (start, _, say, _) in enumerate(spans):
        put(speech, voices[i], say, 1.0)
        mood = scenes[i]["mood"]
        if i == 0 or mood in ("reveal", "danger"):
            put(fx, boom(), start, .34)
        if i:
            put(fx, whoosh(), start - .27, .12)
    bed = music(total, [(a, b, scenes[i]["mood"]) for i, (a, b, _, _) in enumerate(spans)])
    level = np.convolve(np.abs(speech[::480]), np.ones(30) / 30, "same")        # duck music under the voice
    duck = np.repeat(1 - .45 * np.clip(level * 12, 0, 1), 480)[:n]
    bed[:len(duck)] *= duck
    mix = speech * .95 + bed + fx
    mix *= np.clip((total - np.arange(n) / SR) / 1.2, 0, 1).astype(np.float32)
    with wave.open(str(work / "mix.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())

    print("video", flush=True)
    overlay = shade()
    dust = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(14, 60), rng.uniform(1, 3.5), rng.uniform(0, 6)) for _ in range(38)]
    partial = out.with_suffix(".part.mp4")
    enc = subprocess.Popen(
        [ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-i", str(work / "mix.wav"), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
         # 720p at 3 Mbps: Instagram refused the 1080p uploads of d01-am and accepted this
         "-vf", "scale=720:1280", "-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-crf", "23",
         "-maxrate", "3M", "-bufsize", "6M", "-pix_fmt", "yuv420p", "-g", "60", "-c:a", "aac", "-b:a", "128k", "-ar", str(SR), "-ac", "2",
         "-movflags", "+faststart", "-map_metadata", "-1", "-shortest", str(partial)], stdin=subprocess.PIPE)
    frame_no, moves = 0, 0
    for i, (start, end, say, said) in enumerate(spans):
        s, (kind, path) = scenes[i], plan[i]
        if kind == "clip":
            src = Clip(path, end - start)
        else:
            src = Still(path, moves)
            moves += 1
        label = s.get("label", "")
        while frame_no < round(end * FPS):
            now = frame_no / FPS
            age = now - start
            im = src.frame(min(1, age / (end - start)), now)
            if i and age < .2:
                if s["mood"] in ("danger", "tension"):
                    im = glitch(im, 1 - age / .2, rng)
                else:
                    im = Image.blend(im, Image.new("RGB", (W, H), ACCENT[s["mood"]]), .55 * (1 - age / .2))
            im = im.convert("RGBA")
            im.alpha_composite(overlay)
            layer = Image.new("RGBA", (W, H))
            d = ImageDraw.Draw(layer)
            hud(d, now, s["mood"], label, age, now / total, dust)
            if now >= say - .05:
                captions(d, s["en"], min(1, (now - say) / (said - say)), ACCENT[s["mood"]])
            if i == 0 and age < 3.2:
                f = font(76)
                for k, line in enumerate(chunks(ep["title"].upper(), 18)[0]):
                    text = " ".join(line)
                    d.text(((W - d.textlength(text, font=f)) / 2, 640 + k * 96), text, font=f,
                           fill=(255, 255, 255, int(255 * min(1, (3.2 - age) * 2))), stroke_width=5, stroke_fill=(0, 0, 0, 200))
            im.alpha_composite(layer)
            im = im.convert("RGB")
            if now > total - .9:
                im = Image.blend(Image.new("RGB", (W, H)), im, max(0, (total - now) / .9))
            enc.stdin.write(im.tobytes())
            frame_no += 1
        if kind == "clip":
            src.close()
        print(f"scene {i + 1}/{len(spans)} ({kind})", flush=True)
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("ffmpeg failed")
    partial.replace(out)
    print(f"done {out} {total:.1f}s")
    return out


if __name__ == "__main__":
    render(sys.argv[1])
