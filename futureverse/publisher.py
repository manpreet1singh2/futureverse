"""Publishing state machine.

queued -> uploading -> publishing -> published
Only `publishing` can make something public. If the answer to that step is lost, the row becomes
`uncertain`, the platform stops, and the platform itself is asked what happened. It is never resent blindly.
"""
import hashlib, json, time, uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from . import costguard, db, instagram, scheduler, youtube
from .config import settings
from .net import ApiError

LEASE = 3600


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _set(pid, expect, **kw):
    """Compare-and-set. Returns False if another worker or a recovery changed the row first."""
    kw["updated"] = time.time()
    state, attempt = expect
    return db.run(f"UPDATE publications SET {','.join(k + '=?' for k in kw)} WHERE id=? AND state=? AND attempts=?",
                  *kw.values(), pid, state, attempt) == 1


def claim(platform):
    now = time.time()
    if scheduler.gate(platform, now):
        return None
    with db.tx() as c:
        if c.execute("SELECT 1 FROM publications WHERE platform=? AND state IN('uploading','publishing','uncertain')", (platform,)).fetchone():
            return None
        r = c.execute("""SELECT r.* FROM reels r LEFT JOIN publications p ON p.reel_id=r.id AND p.platform=?
            WHERE r.status='approved' AND r.is_test=0 AND r.backend='comfyui'
              AND (p.id IS NULL OR (p.state='queued' AND p.not_before<=?)) ORDER BY r.episode_no LIMIT 1""", (platform, now)).fetchone()
        if not r:
            return None
        c.execute("""INSERT INTO publications(id,reel_id,platform,state,attempts,created,updated) VALUES(?,?,?,'uploading',1,?,?)
            ON CONFLICT(reel_id,platform) DO UPDATE SET state='uploading',attempts=attempts+1,error=NULL,updated=excluded.updated""",
                  (uuid.uuid4().hex, r["id"], platform, now, now))
        p = c.execute("SELECT * FROM publications WHERE reel_id=? AND platform=?", (r["id"], platform)).fetchone()
        return dict(r), dict(p)


def _retry_or_fail(p, state, err):
    final = p["attempts"] >= 5
    _set(p["id"], (state, p["attempts"]), state="failed" if final else "queued", error=str(err)[:500],
         not_before=time.time() + min(6 * 3600, 300 * 2 ** p["attempts"]))
    db.event("error", p["platform"], f"{'Gave up' if final else 'Will retry'}: {err}")


def _pacific_midnight():
    z = ZoneInfo("America/Los_Angeles")
    n = datetime.now(z)
    return ((n + timedelta(days=1)).replace(hour=0, minute=5, second=0) - n).total_seconds()


def _platform_hold(platform, e):
    err = (e.body or {}).get("error", {})
    text = json.dumps(e.body or {})
    if e.status == 401 or (isinstance(err, dict) and err.get("code") == 190) or "invalid_grant" in text or "not authorised" in str(e):
        scheduler.hold(platform, 365 * 86400, "Access has expired or is missing. Authorise again, then press Clear hold.")
        return True
    if any(k in text for k in ("quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded", "rateLimitExceeded")):
        scheduler.hold(platform, _pacific_midnight(), "YouTube quota is used up. Waiting for the daily reset.")
        return True
    if "2207042" in text or (isinstance(err, dict) and err.get("code") in (4, 9, 17, 32, 613)):
        scheduler.hold(platform, 6 * 3600, "Instagram rate limit reached. Waiting six hours.")
        return True
    return False


def tick(platform):
    """Publish at most one video. Returns a short plain result."""
    recover(platform)
    got = claim(platform)
    if not got:
        return scheduler.gate(platform) or "Nothing ready to publish"
    r, p = got
    state = "uploading"
    try:
        if not Path(r["video_path"]).exists() or sha(r["video_path"]) != r["video_sha"]:
            db.set_reel(r["id"], status="review")
            _set(p["id"], (state, p["attempts"]), state="failed", error="Video file is missing or changed after approval")
            return "Video changed after approval; sent back to review"
        if platform == "instagram":
            used, total = instagram.limit()
            if used >= total:
                raise ApiError("limit", 400, {"error": {"code": 9}}, True)
            remote = instagram.upload(r["video_path"], r["caption"])
            _set(p["id"], (state, p["attempts"]), remote_id=remote)
            instagram.wait_ready(remote)
        else:
            day = db.one("SELECT COUNT(*) n FROM publications WHERE platform='youtube' AND state='published' AND published>?", time.time() - 86400)["n"]
            if day >= settings()["platforms"]["youtube"]["daily_upload_cap"]:
                raise ApiError("cap", 403, {"error": "quotaExceeded"}, True)
            tags = [w[1:] for w in r["caption"].split() if w.startswith("#")]
            remote = youtube.start_session(r["video_path"], r["title"] + " #Shorts", r["caption"], tags)
        if db.get("emergency_stop") or db.get("paused"):
            _set(p["id"], (state, p["attempts"]), state="queued", error="Stopped before publishing")
            return "Stopped before publishing"
        # Saved to disk before the irreversible call, so a crash here can never cause a second post.
        if not _set(p["id"], (state, p["attempts"]), state="publishing", remote_id=remote):
            return "Another worker took over; nothing was published"
        state = "publishing"
        if platform == "instagram":
            media, note = instagram.publish(remote), None
        else:
            media, privacy = youtube.send(remote, r["video_path"])
            want = settings()["platforms"]["youtube"]["visibility"]
            note = f"YouTube set this video to {privacy}, not {want}" if privacy and privacy != want else None
        _done(p, state, media, note)
        return f"Published {r['title']}"
    except (ApiError, costguard.CostBlocked, OSError, KeyError) as e:
        if state == "publishing" and not (isinstance(e, ApiError) and e.definite):
            _set(p["id"], (state, p["attempts"]), state="uncertain", error=str(e)[:500])
            db.event("warning", platform, "Result unknown. Checking with the platform before anything else is posted.")
            return "Result unknown; platform paused until checked"
        if isinstance(e, ApiError) and _platform_hold(platform, e):
            _set(p["id"], (state, p["attempts"]), state="queued", error=str(e)[:500], attempts=p["attempts"] - 1)
            return "Platform on hold"
        _retry_or_fail(p, state, e)
        return "Failed; retry scheduled"


def _done(p, state, media, note=None):
    _set(p["id"], (state, p["attempts"]), state="published", media_id=media, published=time.time(), error=note)
    link = f"https://youtube.com/shorts/{media}" if p["platform"] == "youtube" and media else None
    if p["platform"] == "instagram" and media:
        try:
            link = instagram.permalink(media)
        except (ApiError, costguard.CostBlocked):
            pass
    db.run("UPDATE publications SET permalink=? WHERE id=?", link, p["id"])
    db.event("info", p["platform"], note or "Published")


def recover(platform):
    now = time.time()
    # Upload never went public, so an abandoned one can be repeated.
    db.run("UPDATE publications SET state='queued', error='Upload was interrupted' WHERE platform=? AND state='uploading' AND updated<?", platform, now - LEASE)
    db.run("UPDATE publications SET state='uncertain', error='Interrupted while publishing' WHERE platform=? AND state='publishing' AND updated<?", platform, now - LEASE)
    for p in db.rows("SELECT * FROM publications WHERE platform=? AND state='uncertain'", platform):
        try:
            if platform == "instagram":
                s = instagram.status(p["remote_id"])
                if s == "PUBLISHED":
                    _done(p, "uncertain", None, "Confirmed as published after an interruption")
                elif s in ("ERROR", "EXPIRED") or (s == "FINISHED" and now - p["updated"] > 900):
                    _set(p["id"], ("uncertain", p["attempts"]), state="queued", error=f"Confirmed not published ({s})")
            else:
                r = db.one("SELECT video_path FROM reels WHERE id=?", p["reel_id"])
                res = youtube.session_result(p["remote_id"], Path(r["video_path"]).stat().st_size)
                if res == "incomplete":
                    _set(p["id"], ("uncertain", p["attempts"]), state="queued", error="Confirmed not uploaded")
                elif res:
                    _done(p, "uncertain", res, "Confirmed as uploaded after an interruption")
        except (ApiError, costguard.CostBlocked, OSError) as e:
            db.event("warning", platform, f"Could not confirm yet: {e}")


def resolve(pub_id, was_published):
    """A person checked the account and says what happened."""
    p = db.one("SELECT * FROM publications WHERE id=? AND state='uncertain'", pub_id)
    if not p:
        return False
    if was_published:
        _done(p, "uncertain", None, "Confirmed as published by the admin")
        return True
    return _set(p["id"], ("uncertain", p["attempts"]), state="queued", error="Admin confirmed it was not published")
