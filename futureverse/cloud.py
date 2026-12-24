"""Posting from GitHub Actions, with no computer needed. Storyboard films only.

There is no database here: the Instagram account itself is the record. Each run reads the account's
recent posts, so an episode already posted is never posted again and spacing is measured from the last post.
"""
import json, os, sys, time
from datetime import datetime
from . import instagram
from .config import ROOT, settings
from .net import ApiError
from .security import mask

DAY = 86400


def account_posts():
    uid, _ = instagram.creds()
    data = instagram._call("GET", f"{uid}/media", "list posts", params={"fields": "caption,timestamp", "limit": "100"}).get("data", [])
    return [(datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").timestamp(), m.get("caption") or "") for m in data]


def all_episodes():
    """Read here, not through the story engine: the planning step runs before numpy and the other packages are installed."""
    auto = ROOT / "content/episodes_auto.json"
    return json.loads((ROOT / "content/episodes.json").read_text()) + (json.loads(auto.read_text()) if auto.exists() else [])


def pace():
    """Seconds between cloud posts, and the most allowed in 24 hours."""
    n = settings()["cloud_posts_per_24h"]
    return DAY / n, n


def wait_seconds(now=None):
    """How long the GitHub job should sleep before it starts itself again. 0 means stop: nothing is left to post or posting is off."""
    now = now or time.time()
    if os.environ.get("FUTUREVERSE_CLOUD") != "on":
        return 0
    gap, per_day = pace()
    posts = account_posts()
    if all(any(e["hook"] in c for _, c in posts) for e in all_episodes()):
        return 0
    times = sorted(t for t, _ in posts)
    due = (times[-1] + gap - 300) if times else now  # start five minutes early: rendering takes about that long
    recent = [t for t in times if t > now - DAY]
    if len(recent) >= per_day:
        due = max(due, recent[0] + DAY)
    return int(min(max(due - now, 60), 2 * 3600))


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
    if times and now - max(times) < gap - 900:
        return None, "Too soon after the last post"
    if sum(1 for t in times if t > now - DAY) >= per_day:
        return None, f"Already {per_day} posts in the last 24 hours"
    used, total = instagram.limit()
    if used >= total:
        return None, "Instagram's own publishing limit is reached"
    for e in all_episodes():
        if not any(e["hook"] in c for _, c in posts):
            return e, None
    return None, "Every written episode is already on the account"


def post():
    from . import db, pipeline, stories
    e, why = plan()
    if not e:
        print(why); return 0
    rid = db.add_reel(e, stories.fingerprint(e), stories.caption(e))
    q = pipeline.render(rid, "previz")
    r = pipeline.reel(rid)
    if q["score"] < settings()["min_quality_score"] or q["gates"] != ["Previz footage: private test only"]:
        print("Not posted. Checks failed:", q["score"], q["gates"]); return 1
    if plan()[0] is None or plan()[0]["title"] != e["title"]:
        print("Not posted. The account changed while rendering."); return 0
    box = instagram.upload(r["video_path"], r["caption"])
    instagram.wait_ready(box)
    media = instagram.publish(box)
    print(f"Published: {e['title']} (technical score {q['score']}, media {media})")
    return 0


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["wait"]:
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
