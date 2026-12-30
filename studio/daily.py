#!/usr/bin/env python3
"""Twice-daily posting: `daily.py morning|evening [--dry]`. Publishes (Instagram Reel, then Facebook Page Reel) only when studio/.env has PUBLISH=on."""
import fcntl, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT, OUT, WORK = ROOT / "content", ROOT / "out", ROOT / "work"
STATE, ENV = ROOT / "state.json", ROOT / ".env"
SLOTS = {"morning": "am", "evening": "pm"}
API = "v26.0"
ENV_KEYS = ("PUBLISH", "IG_USER_ID", "IG_ACCESS_TOKEN", "FB_PAGE_ID", "FB_PAGE_TOKEN")
BUSY = r"next build|next-build|playwright test"


class Fatal(Exception):
    pass


def load_env(path=None):
    path = Path(path or ENV)
    env = {}
    if path.exists():
        for line in path.read_text().splitlines():
            m = re.match(r"\s*([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
            if m and not line.lstrip().startswith("#"):
                env[m[1]] = m[2].strip("'\"")
    return env


def load_state():
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    for k in ("posted", "pending", "uncertain"):
        s.setdefault(k, {})
    return s


def save_state(s):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2))
    tmp.replace(STATE)


def episodes(slot):
    suffix = SLOTS[slot]
    return [json.loads(p.read_text()) for p in sorted(CONTENT.glob(f"d*-{suffix}.json"))]


def settled(state, ep_id, platform):
    """True when this platform already posted the episode or its outcome is unknown (never retried)."""
    if platform == "ig":
        d = state
    else:
        d = state.setdefault(platform, {})
        for k in ("posted", "pending", "uncertain"):
            d.setdefault(k, {})
    return ep_id in d["posted"] or ep_id in d["uncertain"]


def pick(slot, state, platforms=("ig",)):
    for e in episodes(slot):
        if not all(settled(state, e["id"], p) for p in platforms):
            return e
    return None


MAX_TAGS = 5  # Instagram allows up to 5 hashtags per post/Reel since Dec 2025
BROAD = {"ai", "technology", "tech", "future", "robots", "robotics", "innovation"}
DISCLOSURE = "AI-generated video: script, voice and visuals. Predictions are possibilities, not facts."
CTA = "Follow for a new look at tomorrow every morning and evening. Which part surprised you? Tell us in the comments."


def hashtags(ep, limit=MAX_TAGS):
    """Up to `limit` tags from the episode's own topic tags: broad ones for discovery, niche ones for relevance."""
    seen, tags = set(), []
    for t in ep.get("hashtags", []):
        t = "#" + re.sub(r"\W", "", str(t))
        if len(t) > 1 and t.lower() not in seen:
            seen.add(t.lower())
            tags.append(t)
    broad = [t for t in tags if t[1:].lower() in BROAD]
    niche = [t for t in tags if t not in broad]
    chosen = broad[:2] + niche[:limit - len(broad[:2])]
    chosen += [t for t in broad[2:] if len(chosen) < limit]
    return chosen[:limit]


def caption(ep):
    scenes = ep.get("scenes") or []
    hook = (scenes[0].get("en") if scenes else "") or ep.get("title", "")
    desc = ""
    for line in ep.get("post_caption", "").splitlines():
        if line.strip() and "ai-generated" not in line.lower() and "ai generated" not in line.lower():
            desc = line.strip()
            break
    if desc.strip().lower() == hook.strip().lower():
        desc = ""
    tags = " ".join(hashtags(ep))
    parts = [hook.strip(), desc, CTA, DISCLOSURE, tags]
    text = "\n\n".join(p for p in parts if p)
    if len(text) > 2200:
        text = "\n\n".join(p for p in [hook.strip(), CTA, DISCLOSURE, tags] if p)
    return text[:2200]


@contextmanager
def lock(path=None):
    WORK.mkdir(exist_ok=True)
    f = open(path or WORK / "render.lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        raise Fatal("another daily/render run holds the lock; not starting a second")
    try:
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


def busy():
    r = subprocess.run(["pgrep", "-fl", BUSY], capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if l.strip() and "pgrep" not in l]


def wait_idle(tries=20, pause=60, sleep=time.sleep):
    for i in range(tries):
        if not busy():
            return
        print(f"heavy job running, waiting ({i + 1}/{tries})", flush=True)
        sleep(pause)
    raise Fatal("heavy job (next build / playwright) still running; giving up for now")


def render(ep_id, python=None):
    py = python or str(ROOT.parent / ".venv-studio/bin/python")
    subprocess.run([py, str(ROOT / "render.py"), ep_id], check=True)


def http(method, url, headers=None, data=None, form=None, params=None, timeout=300):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        raise Fatal(f"HTTP {e.code} from {url.split('?')[0]}: {e.read()[:300]!r}")
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise Fatal(f"network error for {url.split('?')[0]}: {e}")
    return json.loads(body or b"{}")


class Instagram:
    """Minimal resumable Reels upload, official Graph API."""
    def __init__(self, user, token, h=None):
        self.user, self.token, self.http = user, token, h or http
        self.base = f"https://graph.facebook.com/{API}"

    def _auth(self):
        return {"Authorization": f"Bearer {self.token}"}

    def container(self, cap):
        return self.http("POST", f"{self.base}/{self.user}/media", headers=self._auth(), form={
            "media_type": "REELS", "upload_type": "resumable", "caption": cap, "share_to_feed": "true"})["id"]

    def send(self, box, video):
        data = Path(video).read_bytes()
        self.http("POST", f"https://rupload.facebook.com/ig-api-upload/{API}/{box}", data=data, timeout=900, headers={
            "Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(len(data)),
            "Content-Type": "application/octet-stream"})

    def wait_ready(self, box, tries=20, pause=15, sleep=time.sleep):
        for _ in range(tries):
            d = self.http("GET", f"{self.base}/{box}", headers=self._auth(), params={"fields": "status_code,status"})
            if d.get("status_code") == "FINISHED":
                return
            if d.get("status_code") in ("ERROR", "EXPIRED"):
                raise Fatal(f"Instagram could not process the video: {d}")
            sleep(pause)
        raise Fatal("Instagram still processing; container kept in state, rerun to resume")

    def publish(self, box):
        return self.http("POST", f"{self.base}/{self.user}/media_publish", headers=self._auth(),
                         form={"creation_id": box}, timeout=180)["id"]


class Facebook:
    """Page Reel upload via the official video_reels flow (start, upload, finish)."""
    def __init__(self, page, token, h=None):
        self.page, self.token, self.http = page, token, h or http
        self.base = f"https://graph.facebook.com/{API}"

    def _auth(self):
        return {"Authorization": f"OAuth {self.token}"}

    def start(self):
        return self.http("POST", f"{self.base}/{self.page}/video_reels", headers=self._auth(),
                         form={"upload_phase": "start"})["video_id"]

    def send(self, vid, video):
        data = Path(video).read_bytes()
        self.http("POST", f"https://rupload.facebook.com/video-upload/{API}/{vid}", data=data, timeout=900, headers={
            **self._auth(), "offset": "0", "file_size": str(len(data)), "Content-Type": "application/octet-stream"})

    def finish(self, vid, cap):
        r = self.http("POST", f"{self.base}/{self.page}/video_reels", headers=self._auth(), timeout=180, form={
            "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": cap})
        if r.get("success") is False:
            raise Fatal(f"Facebook refused the Reel: {r}")
        return vid


def publish_episode(ep, video, env, state, ig=None, sleep=time.sleep):
    """Double-post guard: state is saved before and after the irreversible publish call."""
    if ep["id"] in state["posted"] or ep["id"] in state["uncertain"]:
        raise Fatal(f"{ep['id']} already posted or in unknown state; refusing")
    ig = ig or Instagram(env["IG_USER_ID"], env["IG_ACCESS_TOKEN"])
    box = state["pending"].get(ep["id"])
    if not box:
        box = ig.container(caption(ep))
        ig.send(box, video)      # remembered only once the upload is complete, so a failed upload starts afresh
        state["pending"][ep["id"]] = box
        save_state(state)
    try:
        ig.wait_ready(box, sleep=sleep)
    except Fatal as e:
        if "could not process" in str(e):      # a dead container is never reused
            state["pending"].pop(ep["id"], None)
            save_state(state)
        raise
    state["uncertain"][ep["id"]] = {"container": box, "ts": datetime.now().isoformat()}
    save_state(state)
    try:
        media = ig.publish(box)
    except Exception:
        raise Fatal(f"publish of {ep['id']} had an unknown outcome; check Instagram, then edit state.json")
    state["uncertain"].pop(ep["id"], None)
    state["pending"].pop(ep["id"], None)
    state["posted"][ep["id"]] = {"media_id": media, "ts": datetime.now().isoformat()}
    save_state(state)
    return media


def publish_facebook(ep, video, state, fb):
    """Same guard as Instagram, tracked under state['fb']; finish is the irreversible call."""
    f = state.setdefault("fb", {})
    for k in ("posted", "pending", "uncertain"):
        f.setdefault(k, {})
    if ep["id"] in f["posted"] or ep["id"] in f["uncertain"]:
        raise Fatal(f"{ep['id']} already on Facebook or in unknown state; refusing")
    vid = f["pending"].get(ep["id"])
    if not vid:
        vid = fb.start()
        f["pending"][ep["id"]] = vid
        save_state(state)
    fb.send(vid, video)
    f["uncertain"][ep["id"]] = {"video_id": vid, "ts": datetime.now().isoformat()}
    save_state(state)
    try:
        fb.finish(vid, caption(ep))
    except Exception:
        raise Fatal(f"Facebook publish of {ep['id']} had an unknown outcome; check the Page, then edit state.json")
    f["uncertain"].pop(ep["id"], None)
    f["pending"].pop(ep["id"], None)
    f["posted"][ep["id"]] = {"video_id": vid, "ts": datetime.now().isoformat()}
    save_state(state)
    return vid


def platforms(env):
    """Enabled platforms from credentials; a half-set pair is an error, not a silent skip."""
    out = []
    for name, keys in (("ig", ("IG_USER_ID", "IG_ACCESS_TOKEN")), ("fb", ("FB_PAGE_ID", "FB_PAGE_TOKEN"))):
        have = [bool(env.get(k)) for k in keys]
        if all(have):
            out.append(name)
        elif any(have):
            raise Fatal(f"{' and '.join(keys)} must both be set in studio/.env")
    return out


def main(argv):
    if not argv or argv[0] not in SLOTS:
        print(__doc__)
        return 2
    slot = argv[0]
    try:
        with lock():
            state = load_state()
            env = {**load_env(), **{k: v for k, v in os.environ.items() if k in ENV_KEYS}}
            plats = platforms(env) if env.get("PUBLISH", "").lower() == "on" else ["ig"]
            ep = pick(slot, state, plats or ["ig"])
            if not ep:
                print(f"No unposted {slot} episode left.")
                return 0
            video = OUT / f"{ep['id']}.mp4"
            if not video.exists():
                wait_idle()
                print(f"Rendering {ep['id']} ...", flush=True)
                render(ep["id"])
                if not video.exists():
                    raise Fatal(f"render did not produce {video}")
            if env.get("PUBLISH", "").lower() != "on" or "--dry" in argv:
                print(f"READY FOR REVIEW: {video}\nNot published (set PUBLISH=on in studio/.env to post).")
                return 0
            if not plats:
                raise Fatal("PUBLISH=on but no credentials in studio/.env (IG_USER_ID + IG_ACCESS_TOKEN and/or FB_PAGE_ID + FB_PAGE_TOKEN)")
            failed = False
            if "ig" in plats and not settled(state, ep["id"], "ig"):
                try:
                    print(f"Instagram: posted {ep['id']}, media id {publish_episode(ep, video, env, state)}")
                except Fatal as e:
                    failed = True
                    print(f"ERROR (Instagram): {e}", file=sys.stderr)
            if "fb" in plats and not settled(state, ep["id"], "fb"):
                try:
                    fb = Facebook(env["FB_PAGE_ID"], env["FB_PAGE_TOKEN"])
                    print(f"Facebook: posted {ep['id']}, video id {publish_facebook(ep, video, state, fb)}")
                except Fatal as e:
                    failed = True
                    print(f"ERROR (Facebook): {e}", file=sys.stderr)
            return 1 if failed else 0
    except Fatal as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print(f"ERROR: render failed ({e.returncode})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
