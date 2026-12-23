"""Pre-visualisation renderer: moving storyboards for private tests on machines without a video model.
Its output is stamped PREVIZ and can never be approved or published."""
import os, subprocess
import cv2, numpy as np

W, H, FPS = 1080, 1920, 30
BW, BH = 1296, 2304


def _blur(img, s):
    small = cv2.resize(img, (BW // 8, BH // 8), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), s / 8), (BW, BH), interpolation=cv2.INTER_CUBIC)


def _glow(img, x, y, r, color, k=1.0):
    g = np.zeros((BH // 8, BW // 8, 3), np.float32)
    cv2.circle(g, (int(x) // 8, int(y) // 8), max(1, int(r) // 8), color, -1, cv2.LINE_AA)
    g = cv2.GaussianBlur(g, (0, 0), max(1, r / 8)) * k + cv2.GaussianBlur(g, (0, 0), max(1, r / 2.2)) * k * .8
    return cv2.add(img, np.clip(cv2.resize(g, (BW, BH)), 0, 255).astype(np.uint8))


def layers(scene, seed):
    """Back plate, transparent front plate and glow position, painted once per shot."""
    r = np.random.default_rng(seed)
    text = (scene["visual"] + " " + scene["lighting"] + " " + scene["weather"]).lower()
    has = lambda *w: any(x in text for x in w)
    if has("violet", "red sun"): top, bot, key = (38, 16, 26), (92, 58, 120), (90, 120, 255)
    elif has("red"): top, bot, key = (10, 6, 12), (38, 26, 62), (60, 60, 235)
    elif has("dawn", "low sun"): top, bot, key = (60, 42, 30), (170, 165, 178), (150, 195, 245)
    elif has("amber", "lantern", "candle", "warm"): top, bot, key = (30, 18, 10), (78, 58, 46), (80, 165, 255)
    else: top, bot, key = (22, 13, 7), (96, 66, 40), (235, 190, 130)
    g = np.linspace(0, 1, BH)[:, None, None] ** 1.5
    back = np.repeat((np.array(top) * (1 - g) + np.array(bot) * g).astype(np.uint8), BW, 1)
    space = has("deep space", "vacuum", "spacecraft", "starlight")
    hy = int(BH * .62)
    if space:
        back = (back * .35).astype(np.uint8)
        for _ in range(900):
            v = int(255 * r.random() ** 3) + 25
            cv2.circle(back, (int(r.integers(BW)), int(r.integers(BH))), int(r.random() < .06) + 1, (v, min(255, v), int(v * .9)), -1, cv2.LINE_AA)
    gx, gy = BW * r.uniform(.36, .64), BH * r.uniform(.3, .46)
    close = scene["shot"] in ("close", "insert")
    if has("mirror", "ring", "sun ", "sun,") and not close:
        cv2.circle(back, (BW // 2, int(BH * .4)), 400, (6, 4, 3) if has("mirror") else (30, 30, 34), -1, cv2.LINE_AA)
        cv2.circle(back, (BW // 2, int(BH * .4)), 402, key, 5, cv2.LINE_AA)
        gx, gy = BW / 2 + 285, BH * .4 - 285
    back = _glow(back, gx, gy, 150 if close else 80, key, .8)
    if not space and not close:
        for depth in range(4):
            shade = np.array(bot) * (.62 - .15 * depth)
            x = -40
            while x < BW:
                w = int(r.integers(50, 170)); h = int(r.integers(140, 760) * (1 - .14 * depth))
                y0 = hy + depth * 85 - h
                cv2.rectangle(back, (x, y0), (x + w, BH), shade.tolist(), -1)
                if has("city", "street", "lamp") and depth > 0:
                    for wy in range(y0 + 22, hy + 200, 26):
                        for wx in range(x + 12, x + w - 12, 22):
                            if r.random() < .16:
                                cv2.rectangle(back, (wx, wy), (wx + 7, wy + 11), (90, 170, 245), -1)
                x += w + int(r.integers(4, 60))
            haze = np.zeros_like(back); haze[hy - 420:hy + 500] = np.array(bot) * .5
            back = cv2.addWeighted(back, 1, _blur(haze, 120), .28, 0)
    front, mask = np.zeros((BH, BW, 3), np.uint8), np.zeros((BH, BW), np.uint8)
    robot = "FV-C03" in scene["characters"] or "robot" in text
    person = scene["characters"] or has("figure", "man ", "woman", "settler", "operator", "warden", "suited", "robot")
    if person and scene["shot"] not in ("extreme wide",):
        k = {"wide": .42, "medium": .95, "close": 1.7, "insert": 1.35}[scene["shot"]]
        cx, base = int(BW * .5), int(BH * (.86 if k < .6 else 1.0))
        head = int(105 * k); hyy = int(base - (1050 if k < 1.2 else 640) * k)
        cv2.ellipse(mask, (cx, hyy), (int(head * .8), head), 0, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.rectangle(mask, (cx - int(34 * k), hyy + head - 12), (cx + int(34 * k), hyy + head + int(70 * k)), 255, -1)
        top_y = hyy + head + int(38 * k)
        pts = np.array([[-215, 60], [-120, 0], [120, 0], [215, 60], [240, 520], [150, 1100], [-150, 1100], [-240, 520]]) * k + [cx, top_y]
        cv2.fillPoly(mask, [pts.astype(np.int32)], 255, cv2.LINE_AA)
        edge = cv2.subtract(mask, cv2.warpAffine(mask, np.float32([[1, 0, 9 * k], [0, 1, 7 * k]]), (BW, BH)))
        front = np.zeros((BH, BW, 3), np.uint8); front[mask > 0] = (16, 12, 10)
        rim = cv2.merge([cv2.convertScaleAbs(cv2.GaussianBlur(edge, (0, 0), 3), alpha=c / 255) for c in key])
        front = cv2.add(front, rim)
        if robot:
            for dx in (-34, 34):
                cv2.circle(front, (cx + int(dx * k), hyy), max(2, int(9 * k)), (95, 90, 84), -1, cv2.LINE_AA)
            cy = top_y + int(170 * k)
            cv2.circle(front, (cx, cy), max(3, int(13 * k)), (120, 215, 255), -1, cv2.LINE_AA)
            front = cv2.bitwise_and(_glow(front, cx, cy, 34 * k, (50, 150, 255)), cv2.merge([mask] * 3))
    return back, front, mask, text


def render(scene, out, seconds, seed):
    back, front, mask, text = layers(scene, seed)
    r = np.random.default_rng(seed)
    n = round(seconds * FPS)
    rain = "rain" in text or "storm" in text
    P = 260 if rain else 90
    px, py, ps = r.uniform(0, W, P), r.uniform(0, H, P), r.uniform(.4, 1, P)
    move = scene["camera"]
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for i in range(n):
        u = i / max(1, n - 1)
        z = 1.0 + (.11 * u if "push" in move or "forward" in move else .11 * (1 - u) if "pull" in move or "up" in move else .035 * u)
        dx = (u - .5) * (90 if "right" in move else -90 if "left" in move else 16)
        dy = (u - .5) * (-80 if "up" in move else 80 if "descend" in move else 12)

        def warp(img, par, flags=cv2.INTER_LINEAR):
            s = 1 + (z - 1) * par
            return cv2.warpAffine(img, np.float32([[s, 0, W / 2 - BW / 2 * s + dx * par], [0, s, H / 2 - BH / 2 * s + dy * par]]), (W, H), flags=flags)
        f = warp(back, 1.0)
        if mask.any():
            m = warp(mask, 1.7)
            inv = cv2.cvtColor(cv2.bitwise_not(m), cv2.COLOR_GRAY2BGR)
            f = cv2.add(cv2.multiply(f, inv, scale=1 / 255), warp(front, 1.7))
        ov = np.zeros((H // 2, W // 2, 3), np.uint8)
        for a, b, s in zip(px, py, ps):
            if rain:
                y = (b + i * 62 * s) % H; cv2.line(ov, (int(a / 2), int(y / 2)), (int(a / 2) - 2, int(y / 2) + int(26 * s)), (70, 62, 55), 1)
            else:
                cv2.circle(ov, (int((a + i * .7 * s) % W / 2), int((b - i * .5 * s) % H / 2)), 1, (int(80 * s),) * 3, -1)
        f = cv2.add(f, cv2.resize(ov, (W, H)))
        f = cv2.convertScaleAbs(f, alpha=1 + .015 * np.sin(i * .37))
        if os.environ.get("FUTUREVERSE_STORYBOARD_PUBLIC") != "1":  # only the owner-approved cloud job removes the stamp
            cv2.putText(f, "PREVIZ - PRIVATE TEST", (40, 70), cv2.FONT_HERSHEY_SIMPLEX, .8, (150, 150, 150), 2, cv2.LINE_AA)
        p.stdin.write(f.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("Previz render failed")
    return out
