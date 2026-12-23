"""Original sound design, synthesised from scratch. No samples, no music licences."""
import numpy as np

R = 48000
rng = np.random.default_rng


def _noise(n, lo, hi, seed):
    f = np.fft.rfftfreq(n, 1 / R)
    s = np.fft.rfft(rng(seed).standard_normal(n))
    s *= 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 4)
    x = np.fft.irfft(s, n)
    return x / (np.abs(x).max() + 1e-9)


def _t(sec):
    return np.arange(int(sec * R)) / R


def _hit(freq, sec, decay):
    t = _t(sec)
    return np.sin(2 * np.pi * freq * t * (1 + .6 * np.exp(-t * 14)) ) * np.exp(-t * decay)


def drone(sec, seed):
    """Slow evolving bed under the whole film."""
    t, r = _t(sec), rng(seed)
    root = r.choice([36.7, 41.2, 43.7, 49.0])
    x = sum(a * np.sin(2 * np.pi * root * m * t + r.uniform(0, 6)) * (0.65 + 0.35 * np.sin(2 * np.pi * r.uniform(.03, .11) * t + r.uniform(0, 6)))
            for m, a in ((1, 1), (1.003, .8), (1.5, .45), (2, .4), (3.01, .16), (4, .1)))
    x += 1.2 * _noise(len(t), 60, 420, seed) * (0.5 + 0.5 * np.linspace(0, 1, len(t)))
    x /= np.abs(x).max()
    return x * np.minimum(1, t / 1.2) * np.minimum(1, (sec - t) / 1.5).clip(0)


def effect(name, sec, seed):
    n, t, r = int(sec * R), _t(sec), rng(seed)
    out = np.zeros(n)

    def put(x, at, g=1.0):
        i = int(at * R); x = x[:max(0, n - i)]; out[i:i + len(x)] += x * g
    gust = 0.55 + 0.45 * np.sin(2 * np.pi * 0.23 * t + r.uniform(0, 6))
    if name in ("rain", "water", "wind", "leaves", "breath", "voices", "static", "ice"):
        lo, hi = {"rain": (900, 9000), "water": (120, 1500), "wind": (90, 700), "leaves": (1800, 8000), "breath": (300, 1800), "voices": (220, 1300), "static": (1200, 6000), "ice": (2500, 11000)}[name]
        g = gust if name in ("wind", "water", "leaves") else np.clip(np.sin(2 * np.pi * .28 * t), 0, 1) if name == "breath" else (0.6 + 0.4 * np.sin(2 * np.pi * 3.1 * t) * np.sin(2 * np.pi * 1.7 * t)) if name == "voices" else 1
        out += .5 * _noise(n, lo, hi, seed) * g
    elif name == "thunder":
        put(_noise(int(3 * R), 25, 240, seed) * np.exp(-_t(3) * 1.3), .4); out += .3 * _noise(n, 900, 9000, seed + 1)
    elif name == "heartbeat":
        for b in np.arange(.3, sec, .95):
            put(_hit(52, .3, 16), b); put(_hit(46, .3, 18), b + .24, .7)
    elif name in ("alarm",):
        out += .3 * np.sin(2 * np.pi * np.where((t * 1.6) % 1 < .5, 620, 466) * t) * ((t * 1.6) % 1 < .82)
    elif name in ("power down", "power up", "rise"):
        d = min(2.2, sec); u = _t(d) / d
        f = 420 * np.exp(-3.2 * u) if name == "power down" else 60 * np.exp(2.2 * u)
        put(np.sin(2 * np.pi * np.cumsum(f) / R) * np.sin(np.pi * np.clip(u, 0, 1)) ** .5, .1, .7)
    elif name in ("glass", "tone", "whale"):
        base = {"glass": 1244, "tone": 294, "whale": 110}[name]
        for i, m in enumerate((1, 1.5, 2.01, 2.76)):
            put(np.sin(2 * np.pi * base * m * t + (1.5 * np.sin(2 * np.pi * .4 * t) if name == "whale" else 0)) * np.exp(-t * (1.1 + i * .5)) * np.minimum(1, t * (60 if name == "glass" else 3)), .15, .35 / (i + 1))
    elif name in ("servo", "metal", "footsteps", "knock", "spark"):
        for b in {"servo": (.2, 1.4), "metal": (.4, 2.1), "footsteps": np.arange(.2, sec, .62), "knock": (.5, .82, 1.5), "spark": np.sort(r.uniform(0, sec, 9))}[name]:
            if name == "servo":
                u = _t(.42); x = np.sin(2 * np.pi * (330 * u + 260 * u ** 2)) * np.sin(np.pi * u / .42) * .3
            else:
                f, k = {"metal": (740, 7), "footsteps": (95, 38), "knock": (150, 26), "spark": (3300, 60)}[name]
                x = _hit(f, .5, k) * .6 + _noise(R // 2, 500, 5000, int(b * 1e3)) * np.exp(-_t(.5) * k * 1.6) * .35
            put(x, b)
    elif name in ("radio", "hum", "engine", "room", "drone"):
        f = {"radio": 180, "hum": 100, "engine": 55, "room": 60, "drone": 45}[name]
        out += .3 * sum(np.sin(2 * np.pi * f * m * t) / m for m in (1, 2, 3)) * gust
        out += {"radio": .22, "engine": .35}.get(name, .05) * _noise(n, 300, 3000 if name == "radio" else 900, seed)
    elif name != "silence":
        raise ValueError(f"unknown sound {name}")
    p = np.abs(out).max()
    fade = np.minimum(1, np.minimum(t / .08, (sec - t) / .25)).clip(0)
    return (out / p if p > 1 else out) * fade


NAMES = ("rain water wind leaves breath voices static ice thunder heartbeat alarm glass tone whale servo metal footsteps knock spark radio hum engine room drone silence rise".split() + ["power down", "power up"])


def impact(seed=0):
    return _hit(38, 1.8, 2.4) * .9 + _noise(int(1.8 * R), 40, 900, seed) * np.exp(-_t(1.8) * 5) * .4
