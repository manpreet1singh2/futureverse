"""Posting from GitHub Actions, with no computer needed. Storyboard films only.

There is no database here: the Instagram account itself is the record. Each run reads the account's
recent posts, so an episode already posted is never posted again and spacing is measured from the last post.
"""
import json, os, sys, time
from datetime import datetime
from . import facebook, instagram
from .config import ROOT, settings
from .net import ApiError
from .security import mask

DAY = 86400
NEWS_MARK = "\nSource: "       # only the caption of a news film has this line


def account_posts(pages=4):
    """The newest 400 posts (about sixteen days at one an hour), so an older episode is not taken for a new one."""
    uid, _ = instagram.creds()
    out, after = [], None
    for _ in range(pages):
        r = instagram._call("GET", f"{uid}/media", "list posts", params={"fields": "caption,timestamp", "limit": "100", **({"after": after} if after else {})})
        out += r.get("data", [])
        after = ((r.get("paging") or {}).get("cursors") or {}).get("after")
        if not after or not (r.get("paging") or {}).get("next"):
            break
    return [(datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").timestamp(), m.get("caption") or "") for m in out]


def all_episodes():
    """Read here, not through the story engine: the planning step runs before numpy and the other packages are installed."""
    files = [ROOT / "content" / n for n in ("episodes.json", "episodes_future.json", "episodes_auto.json")]
    return [e for f in files if f.exists() for e in json.loads(f.read_text())]


FRESH = {"news": 3 * DAY, "future": 14 * DAY}      # news goes stale quickly; the older stories told as the past have no format and are never posted


RULES = 2                      # version of the writer's checks; an episode that passed only older, weaker checks is never posted
SEEDED = 1798527600            # the hand-written predictions in episodes_future.json


def ready(posts, now=None):
    """Episodes that may go out now, best first: news and predictions in turn, the newest of each first."""
    now = now or time.time()
    fresh = [e for e in reversed(all_episodes()) if e.get("format") in FRESH and (e.get("rules") == RULES or e["written"] == SEEDED) and now - e["written"] < FRESH[e["format"]] and not any(e["hook"] in c for _, c in posts)]
    last = max(posts)[1] if posts else ""
    first = "future" if NEWS_MARK in last else "news"
    return sorted(fresh, key=lambda e: e["format"] != first)


def pace():
    """Seconds between cloud posts, and the most allowed in 24 hours."""
    n = settings()["cloud_posts_per_24h"]
    return DAY / n, n


def lead():
    """Seconds to allow for making a film before its posting time. Photos on a processor take 18 to 35 minutes; the storyboard takes about five."""
    voice = (settings().get("natural_voice") or {})
    return (2400 if settings().get("cloud_backend") == "photo" else 300) + (voice.get("lead_s", 600) if voice.get("on") else 0)


def wait_seconds(now=None):
    """How long the GitHub job should sleep before it starts itself again. 0 means stop: posting is off."""
    now = now or time.time()
    if os.environ.get("FUTUREVERSE_CLOUD") != "on":
        return 0
    gap, per_day = pace()
    posts = account_posts()
    times = sorted(t for t, _ in posts)
    due = (times[-1] + gap - lead()) if times else now  # start early by the time a film takes to make
    recent = [t for t in times if t > now - DAY]
    if len(recent) >= per_day:
        due = max(due, recent[0] + DAY)
    return int(min(max(due - now, 60 if ready(posts, now) else 1800), 2 * 3600))      # nothing written yet: give the writer time and look again


def plan(now=None):
    """Return (episode, None) when a post is due, else (None, plain reason)."""
    now = now or time.time()
    if os.environ.get("FUTUREVERSE_CLOUD") != "on":
        return None, "Cloud posting is switched off"
    if not (os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN")):
        return None, "The Instagram token or account ID is not set in the repository"
    gap, per_day = pace()
    posts = account_posts()
    times = [t for t, _ in posts]
    if times and now - max(times) < gap - 600 - lead():
        return None, "Too soon after the last post"
    if sum(1 for t in times if t > now - DAY) >= per_day:
        return None, f"Already {per_day} posts in the last 24 hours"
    used, total = instagram.limit()
    if used >= total:
        return None, "Instagram's own publishing limit is reached"
    found = ready(posts, now)
    return (found[0], None) if found else (None, "No fresh episode is waiting; the writer is making new ones")


GATES = {"previz": "Previz footage: private test only", "photo": "Photo footage without a face check: cloud posting only"}


def render(rid):
    """Real photos when that is switched on and ComfyUI is up. If the photos fail for any reason the storyboard film is made instead, so the hour is not lost."""
    from . import pipeline
    backend = settings().get("cloud_backend", "previz")
    if backend == "photo":
        try:
            return pipeline.render(rid, "photo"), "photo"
        except Exception as err:
            print(mask(f"::warning::Photos failed, making the storyboard film instead: {err}")[:500], flush=True)
    return pipeline.render(rid, "previz"), "previz"


def sample(index):
    """Make one film from real photos without posting it, and keep the photos where they can be looked at."""
    import shutil
    import cv2
    from . import db, pipeline, stories
    from .config import git_identity
    from .media import ff
    git_identity()
    e = all_episodes()[index]
    rid = db.add_reel(e, stories.fingerprint(e), stories.caption(e), is_test=True)
    t = time.time()
    q = pipeline.render(rid, "photo")
    r, out = pipeline.reel(rid), ROOT / "samples"
    shutil.rmtree(out, ignore_errors=True); out.mkdir()
    keys = sorted((pipeline.folder("work") / rid).glob("scene_*_key.png"))
    for k in keys:
        cv2.imwrite(str(out / (k.stem.replace("_key", "") + ".jpg")), cv2.imread(str(k)), [cv2.IMWRITE_JPEG_QUALITY, 88])
    ff("-i", r["video_path"], "-vf", "scale=540:960", "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", "-c:a", "aac", "-b:a", "64k", out / "sample.mp4")
    (out / "README.md").write_text(f"# Photo test\n\nEpisode: {e['title']}\n\n{len(keys)} photos, whole film made in {time.time() - t:.0f} seconds on a processor, no graphics card.\n\n"
                                   f"Technical score {q['score']}. Checks: {q['gates']}.\n\nThese are still photos with camera movement, not generated video. Faces are not checked against the character sheets.\n")
    print((out / "README.md").read_text())


def post():
    from . import db, pipeline, stories
    e, why = plan()
    if not e:
        print(why); return 0
    rid = db.add_reel(e, stories.fingerprint(e), stories.caption(e))
    q, backend = render(rid)
    r = pipeline.reel(rid)
    if q["score"] < settings()["min_quality_score"] or q["gates"] != [GATES[backend]]:
        print("Not posted. Checks failed:", q["score"], q["gates"]); return 1
    again, why = plan()                       # something may have been posted while the film was being made
    if again is None or e["title"] not in [x["title"] for x in ready(account_posts())]:
        print("Not posted.", why or "This episode is already on the account."); return 0
    times = [t for t, _ in account_posts()]
    hold = (max(times) + pace()[0] - time.time()) if times else 0
    if 0 < hold <= 3000:                      # the film was ready early: keep the posts one full gap apart
        print(f"Ready early. Waiting {hold:.0f} s so posts stay evenly spaced.", flush=True); time.sleep(hold)
    box = instagram.deliver(r["video_path"], r["caption"])
    media = instagram.publish(box)
    print(f"Published: {e['title']} (technical score {q['score']}, media {media})")
    facebook.cross_post(r["video_path"], r["caption"])
    return 0


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["sample"]:
            sample(int(sys.argv[2]) if len(sys.argv) > 2 else 8)
        elif sys.argv[1:] == ["wait"]:
            print(wait_seconds())
        elif sys.argv[1:] == ["plan"]:
            e, why = plan()
            print(f"post={'true' if e else 'false'}")
            print(mask(e["title"] if e else why), file=sys.stderr)
        else:
            sys.exit(post())
    except ApiError as err:
        print(mask(f"Instagram refused: {err}"), file=sys.stderr)
        if sys.argv[1:] == ["plan"]:
            print("post=false")
        if sys.argv[1:] == ["wait"]:
            print(900); sys.exit(0)
        sys.exit(1)
