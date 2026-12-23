"""Official statistics only. Categories are ranked only after enough videos exist to compare."""
import json, time
from . import costguard, db, instagram, youtube
from .net import ApiError

MIN_VIDEOS = 3


def collect():
    n = 0
    for p in db.rows("SELECT * FROM publications WHERE state='published' AND media_id IS NOT NULL AND published>?", time.time() - 30 * 86400):
        try:
            data = (instagram if p["platform"] == "instagram" else youtube).insights(p["media_id"])
        except (ApiError, costguard.CostBlocked, KeyError, IndexError) as e:
            db.event("warning", "analytics", f"No statistics for one video: {e}"); continue
        if data:
            db.run("INSERT INTO metrics VALUES(?,?,?,?)", p["reel_id"], p["platform"], time.time(), json.dumps(data)); n += 1
    db.put("category_weights", weights())
    return n


def latest():
    return [{**r, "data": json.loads(r["data"])} for r in db.rows("""SELECT m.*, r.title, r.category FROM metrics m JOIN reels r ON r.id=m.reel_id
        WHERE m.ts=(SELECT MAX(ts) FROM metrics x WHERE x.reel_id=m.reel_id AND x.platform=m.platform)""")]


def engagement(d):
    v = d.get("views") or 0
    return (d.get("likes", 0) + 2 * d.get("comments", 0) + 3 * d.get("shares", 0)) / v if v else None


def ranking():
    g = {}
    for r in latest():
        e = engagement(r["data"])
        if e is not None:
            g.setdefault(r["category"], []).append((e, r["data"]["views"]))
    return sorted(({"category": c, "videos": len(x), "engagement": sum(a for a, _ in x) / len(x), "views": sum(b for _, b in x) / len(x)}
                   for c, x in g.items() if len(x) >= MIN_VIDEOS), key=lambda x: -x["engagement"])


def weights():
    r = ranking()
    if len(r) < 2:
        return {}
    avg = sum(x["engagement"] for x in r) / len(r) or 1
    return {x["category"]: min(2.0, max(.5, x["engagement"] / avg)) for x in r}
