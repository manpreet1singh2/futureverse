"""Realistic still photos made by ComfyUI on a processor (no graphics card), filmed with slow camera movement.
These are photographs that the camera moves across. Nothing inside the picture moves: this is not generated video."""
import re, subprocess, time
import cv2, numpy as np
from . import comfy, stories
from .previz import BH, BW, FPS, H, W

GATE = "Photo footage without a face check: cloud posting only"
BAD = "blurry, out of focus, low quality, jpeg artifacts, deformed, bad anatomy, extra limbs, painting, drawing, cgi, doll, frame, border"


PEOPLE = re.compile(r"\b(person|people|man|woman|child|girl|boy|figure|silhouette|crowd|hand|hands|crew|family|baby|face|eyes?)\b", re.I)
SAFE = "nsfw, nude, cleavage, bare midriff, crop top, lingerie"
# This image model can draw a bare body where a person or a human-shaped robot is asked for, and Facebook removed reels for that. So no bodies are drawn at all.
BODY = re.compile(r"\b(persons?|people|humans?|humanoid|androids?|man|men|woman|women|lady|child(ren)?|kids?|girl|boy|baby|patients?|figures?|silhouettes?|crowd|crew|family|body|bodies|skin|wrist|hands?|arm in arm|faces?|eyes?|bed)\b", re.I)
NO_BODIES = "(nude:1.5), (naked:1.5), (bare skin:1.4), breasts, nipples, torso, (person:1.4), human, body, woman, man, figure, silhouette, mannequin"
PLACES = ("a dark server room with rows of glowing amber lights", "a futuristic city skyline at night seen from far away", "an empty steel corridor with a closed door",
          "a factory floor full of industrial machines, nobody there", "a satellite above the earth at night", "a close view of a glowing circuit board")


def _people(scene):
    cast = stories.characters()
    return [cast[c] for c in scene["characters"] if cast[c].get("face_lock")]


def _person(c):
    """This model draws a red-haired or freckled man as a woman unless the word is weighted. (word:1.4) is ComfyUI's way to stress a word."""
    lock = c["face_lock"]
    sex = "man" if re.search(r"\bman\b", lock) else "woman" if re.search(r"\bwoman\b", lock) else ""
    if sex:
        lock = re.sub(rf"\b{sex}\b", f"({sex}:1.4)", lock, count=1) + (", (masculine face, short male haircut:1.2)" if sex == "man" else "")
    return f"{lock}, fully dressed in {c['wardrobe_lock']}"


def prompt(scene):
    """Person first, then the place: this small model reads the start of a prompt best and otherwise draws whoever it likes."""
    who = ", ".join(_person(c) for c in _people(scene))
    visual = scene["visual"]
    if not who and BODY.search(visual):
        visual = PLACES[sum(map(ord, visual)) % len(PLACES)]
    bits = [f"RAW photo of {who}" if who else "RAW photo", "science-fiction film still", f"{scene['shot']} shot", visual,
            scene["expression"] and who and f"{scene['expression']} expression", scene["lighting"], scene["weather"] not in ("", "none") and scene["weather"],
            "photorealistic, " + ("natural skin texture, " if who else "") + "cold blue and steel grey with small amber lights, 35mm film grain, highly detailed, sharp focus"]
    return ", ".join(b.strip(". ") for b in bits if b)


def negative(scene):
    """The model leans towards young women whatever is asked. Say plainly who must not appear."""
    locks = " ".join(c["face_lock"] for c in _people(scene))
    men, women = bool(re.search(r"\bman\b", locks)), bool(re.search(r"\bwoman\b", locks))
    wrong = "(woman:1.4), girl, (female:1.3), feminine, breasts, lipstick, makeup, long hair" if men and not women else "man, beard, masculine" if women and not men else "" if locks or PEOPLE.search(scene["visual"]) else "face, portrait, person, astronaut"
    return ", ".join(x for x in (wrong, SAFE, stories.universe()["negative"], BAD, "" if locks else NO_BODIES) if x)


def film(still, out, seconds, move):
    """Move a virtual camera across one photo. The picture is fitted a little larger than the frame so there is room to travel."""
    img = cv2.imread(str(still))
    if img is None:
        raise RuntimeError("The photo could not be read")
    s = max(BW / img.shape[1], BH / img.shape[0])
    big = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_LANCZOS4)
    y, x = (big.shape[0] - BH) // 2, (big.shape[1] - BW) // 2
    big = big[y:y + BH, x:x + BW]
    big = cv2.addWeighted(big, 1.3, cv2.GaussianBlur(big, (0, 0), 2.0), -.3, 0)     # enlarging softens; bring edges back
    n, top = round(seconds * FPS), BW / W
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for i in range(n):
        u = i / max(1, n - 1)
        u = u * u * (3 - 2 * u)                                                      # ease in and out
        if "push" in move or "forward" in move:
            z = 1.02 + (top - 1.03) * u
        elif "pull" in move or "up" in move:
            z = top - .01 - (top - 1.03) * u
        elif "locked" in move:
            z = 1.05 + .03 * u
        else:
            z = 1.12
        dx = (u - .5) * (110 if "right" in move else -110 if "left" in move else 0)
        dy = (u - .5) * (-150 if "up" in move else 150 if "desc" in move or "down" in move else 0)
        k = z / top
        mx, my = (BW * k - W) / 2, (BH * k - H) / 2                                  # how far the camera may travel before an edge shows
        dx, dy = float(np.clip(dx, -mx, mx)), float(np.clip(dy, -my, my))
        m = np.float32([[k, 0, W / 2 - BW / 2 * k + dx], [0, k, H / 2 - BH / 2 * k + dy]])
        p.stdin.write(cv2.warpAffine(big, m, (W, H), flags=cv2.INTER_AREA).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("The photo could not be turned into a clip")
    return out


def render(scene, out, seconds, seed):
    key, t = out.with_name(f"{out.stem}_key.png"), time.time()
    comfy.photo(prompt(scene), negative(scene), key, seed)
    print(f"Photo made in {time.time() - t:.0f} s", flush=True)
    return film(key, out, seconds, scene["camera"])
