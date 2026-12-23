"""Rolling 24-hour scheduler. The next slot is always measured from the last successful publication."""
import time
from . import db
from .config import settings

DAY = 86400


def interval():
    s = settings()
    n = s["posts_per_24h"]
    if n not in s["allowed_posts_per_24h"]:
        raise ValueError(f"posts_per_24h must be one of {s['allowed_posts_per_24h']}")
    return DAY / n


def published_24h(platform, now=None):
    now = now or time.time()
    return db.one("SELECT COUNT(*) n FROM publications WHERE platform=? AND state='published' AND published>?", platform, now - DAY)["n"]


def next_time(platform, now=None):
    """Earliest permitted publication time. A missed slot yields one post now, then normal spacing."""
    now = now or time.time()
    last = db.one("SELECT MAX(published) t FROM publications WHERE platform=? AND state='published'", platform)["t"]
    t = max(now, last + interval()) if last else now
    limit = settings()["posts_per_24h"]
    recent = [r["published"] for r in db.rows(
        "SELECT published FROM publications WHERE platform=? AND state='published' AND published>? ORDER BY published", platform, now - DAY)]
    if len(recent) >= limit:
        t = max(t, recent[-limit] + DAY)
    return t


def gate(platform, now=None):
    """Return a plain reason why nothing may be published, or None."""
    now = now or time.time()
    if db.get("emergency_stop"):
        return "Emergency stop is on"
    if db.get("paused"):
        return "Automation is paused"
    if not settings()["platforms"][platform]["enabled"]:
        return "Platform is switched off"
    if not db.get("simulation_passed"):
        return "End-to-end simulation has not passed yet"
    hold = db.get(f"hold:{platform}")
    if hold and hold["until"] > now:
        return hold["reason"]
    if db.one("SELECT 1 x FROM publications WHERE platform=? AND state IN ('publishing','uncertain')", platform):
        return "An earlier upload has an unknown result and must be checked first"
    if next_time(platform, now) > now:
        return "Waiting for the next slot"
    return None


def hold(platform, seconds, reason):
    db.put(f"hold:{platform}", {"until": time.time() + seconds, "reason": reason})
    db.event("warning", platform, reason)


def calendar(platform, count=10):
    q = db.rows("""SELECT r.id,r.title,r.episode_no FROM reels r LEFT JOIN publications p ON p.reel_id=r.id AND p.platform=?
                   WHERE r.status='approved' AND r.is_test=0 AND (p.state IS NULL OR p.state='queued') ORDER BY r.episode_no LIMIT ?""", platform, count)
    t = next_time(platform)
    return [{**r, "at": t + i * interval()} for i, r in enumerate(q)]
