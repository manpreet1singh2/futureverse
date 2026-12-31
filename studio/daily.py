#!/usr/bin/env python3
"""Twice-daily posting: `daily.py morning|evening [--dry]`. Publishes (Instagram Reel, then Facebook Page Reel) only when studio/.env has PUBLISH=on."""
import fcntl, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import github

ROOT = Path(__file__).resolve().parent
CONTENT, OUT, WORK = ROOT / "content", ROOT / "out", ROOT / "work"
STATE, ENV = ROOT / "state.json", ROOT / ".env"
SLOTS = {"morning": "am", "evening": "pm"}
SLOT_HOUR = {"morning": 8, "evening": 19}
API = "v26.0"
ENV_KEYS = ("PUBLISH", "IG_USER_ID", "IG_ACCESS_TOKEN", "FB_PAGE_ID", "FB_PAGE_TOKEN")
BUSY = r"next build|next-build|playwright test"


class Fatal(Exception):
    pass


class Rejected(Fatal):
    """The server answered and said no (HTTP 4xx): nothing was published, so it is safe to try again."""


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


def pick(slot, state, platforms=("ig",), fresh=False):
    """fresh: a new day. An episode that already went out somewhere is left behind, so one failing platform never stalls the series."""
    for e in episodes(slot):
        done = [settled(state, e["id"], p) for p in platforms]
        if not (all(done) or fresh and any(done)):
            return e
    return None


def slot_key(slot, now=None):
    """The day this run belongs to: a run long before the slot's hour (a late retry after midnight) counts for the day before."""
    now = now or datetime.now()
    return f"{(now - timedelta(hours=SLOT_HOUR[slot] - 3)).date()}-{slot}"      # up to 3 h early still counts as today


def notify(text):
    """macOS notification, so a problem is seen without reading logs."""
    try:
        subprocess.run(["osascript", "-e", f"display notification {json.dumps(text[:200])} with title \"FutureVerse\""],
                       capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass


def ensure_video(ep):
    video = OUT / f"{ep['id']}.mp4"
    if not video.exists():
        wait_idle()
        print(f"Rendering {ep['id']} ...", flush=True)
        render(ep["id"])
        if not video.exists():
            raise Fatal(f"render did not produce {video}")
    return video


def tidy(state, ep_id, days=7):
    """Keeps the disk from filling: drops a posted episode's working files, and posted videos after a week."""
    shutil.rmtree(WORK / ep_id, ignore_errors=True)
    for f in OUT.glob("*.mp4"):
        if f.stem in state["posted"] and time.time() - f.stat().st_mtime > days * 86400:
            f.unlink()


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


def busy(listing=None):
    """Real build or test processes only. A shell or a search that merely mentions "next build" is not one."""
    if listing is None:
        listing = subprocess.run(["pgrep", "-fl", BUSY], capture_output=True, text=True).stdout
    found = []
    for line in listing.splitlines():
        words = line.split()[1:]
        if words and Path(words[0]).name not in ("sh", "bash", "zsh", "pgrep", "grep", "caffeinate") and "test-server" not in words:
            found.append(line)
    return found


def wait_idle(tries=20, pause=60, sleep=time.sleep):
    for i in range(tries):
        if not busy():
            return
        print(f"heavy job running, waiting ({i + 1}/{tries})", flush=True)
        sleep(pause)
    raise Fatal("heavy job (next build / playwright) still running; giving up for now")


def render(ep_id, python=None):
    venv = ROOT.parent / ".venv-studio/bin/python"
    py = python or (str(venv) if venv.exists() else sys.executable)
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
        kind = Rejected if 400 <= e.code < 500 else Fatal
        raise kind(f"HTTP {e.code} from {url.split('?')[0]}: {e.read()[:300]!r}")
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise Fatal(f"network error for {url.split('?')[0]}: {e}")
    try:
        return json.loads(body or b"{}")
    except ValueError:
        raise Fatal(f"unreadable reply from {url.split('?')[0]}")


class Instagram:
    """Minimal resumable Reels upload, official Graph API."""
    def __init__(self, user, token, h=None):
        self.user, self.token, self.http = user, token, h or http
        self.base = f"https://graph.facebook.com/{API}"

    def _auth(self):
        return {"Authorization": f"Bearer {self.token}"}

    def container(self, cap):
        return self.http("POST", f"{self.base}/{self.user}/media", headers=self._auth(), form={
            "media_type": "REELS", "upload_type": "resumable", "caption": cap, "share_to_feed": "true", "is_ai_generated": "true"})["id"]

    def send(self, box, video):
        data = Path(video).read_bytes()
        r = self.http("POST", f"https://rupload.facebook.com/ig-api-upload/{API}/{box}", data=data, timeout=900, headers={
            "Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(len(data)),
            "Content-Type": "application/octet-stream"})
        if r.get("success") is False:
            raise Fatal(f"Instagram upload failed: {r}")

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
        r = self.http("POST", f"https://rupload.facebook.com/video-upload/{API}/{vid}", data=data, timeout=900, headers={
            **self._auth(), "offset": "0", "file_size": str(len(data)), "Content-Type": "application/octet-stream"})
        if r.get("success") is False:
            raise Fatal(f"Facebook upload failed: {r}")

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
    except Rejected:
        state["uncertain"].pop(ep["id"], None)
        state["pending"].pop(ep["id"], None)
        save_state(state)
        raise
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
    except Rejected:
        f["uncertain"].pop(ep["id"], None)
        f["pending"].pop(ep["id"], None)
        save_state(state)
        raise
    except Exception:
        raise Fatal(f"Facebook publish of {ep['id']} had an unknown outcome; check the Page, then edit state.json")
    f["uncertain"].pop(ep["id"], None)
    f["pending"].pop(ep["id"], None)
    f["posted"][ep["id"]] = {"video_id": vid, "ts": datetime.now().isoformat()}
    save_state(state)
    return vid


def publish_github(ep, video, state):
    """Posts through the repository's workflow. True once both platforms have the episode."""
    need = [p for p in ("ig", "fb") if not settled(state, ep["id"], p)]
    try:
        done = github.publish(ep["id"], video, need) if need else {}
    except Exception as e:
        print(f"ERROR (GitHub): {e}", file=sys.stderr)
        return False
    for p, link in done.items():
        record = state if p == "ig" else state["fb"]
        record["posted"][ep["id"]] = {"url": link, "ts": datetime.now().isoformat()}
        print(f"{p}: posted {ep['id']} {link}")
    save_state(state)
    return set(need) <= set(done)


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
            mode = env.get("PUBLISH", "").lower()
            live = mode in ("on", "github") and "--dry" not in argv
            plats = (["ig", "fb"] if mode == "github" else platforms(env)) if live else []
            if live and not plats:
                raise Fatal("PUBLISH=on but no credentials in studio/.env (IG_USER_ID + IG_ACCESS_TOKEN and/or FB_PAGE_ID + FB_PAGE_TOKEN)")
            key = slot_key(slot)
            day = state.setdefault("days", {}).get(key, {})
            if live and day.get("done"):
                print(f"{key} is already posted.")
                return 0
            # a slot stays on one episode all day, so a retry can never publish a second Reel
            ep = next((e for e in episodes(slot) if e["id"] == day.get("ep")), None) if live else None
            ep = ep or pick(slot, state, plats or ["ig"], fresh=live)
            if not ep:
                raise Fatal(f"No unposted {slot} episode left. Add new ones to studio/content.")
            video = ensure_video(ep)
            if not live:
                print(f"READY FOR REVIEW: {video}\nNot published (set PUBLISH=on in studio/.env to post).")
                notify(f"{ep['id']} is ready but NOT posted: posting is switched off.")
                return 0
            state["days"][key] = {"ep": ep["id"]}
            save_state(state)
            failed = False
            if mode == "github":
                failed = not publish_github(ep, video, state)
                plats_here = []
            else:
                plats_here = plats
            if "ig" in plats_here and not settled(state, ep["id"], "ig"):
                try:
                    print(f"Instagram: posted {ep['id']}, media id {publish_episode(ep, video, env, state)}")
                except Exception as e:      # whatever goes wrong here, Facebook still gets its turn
                    failed = True
                    print(f"ERROR (Instagram): {e}", file=sys.stderr)
            if "fb" in plats_here and not settled(state, ep["id"], "fb"):
                try:
                    fb = Facebook(env["FB_PAGE_ID"], env["FB_PAGE_TOKEN"])
                    print(f"Facebook: posted {ep['id']}, video id {publish_facebook(ep, video, state, fb)}")
                except Exception as e:
                    failed = True
                    print(f"ERROR (Facebook): {e}", file=sys.stderr)
            if failed:
                notify(f"{ep['id']} did not post everywhere. See studio/work/{slot}.log")
                return 1
            state["days"][key]["done"] = True
            save_state(state)
            tidy(state, ep["id"])
            following = pick(slot, state, plats, fresh=True)      # film the next one now, so it goes out on time
            if following and not os.environ.get("GITHUB_ACTIONS"):      # a runner is thrown away afterwards
                ensure_video(following)
            else:
                notify(f"That was the last {slot} episode. Add new ones.")
            return 0
    except Fatal as e:
        print(f"ERROR: {e}", file=sys.stderr)
        notify(str(e))
        return 1
    except subprocess.CalledProcessError as e:
        print(f"ERROR: render failed ({e.returncode})", file=sys.stderr)
        notify(f"{slot} video failed to render; it will be tried again.")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
