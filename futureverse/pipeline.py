"""Production line. Each finished scene is saved, so a crash or restart continues where it stopped."""
import json, os, random, shutil, time
from contextlib import contextmanager
from . import comfy, db, editing, identity, photo, previz, quality, stories
from .config import folder, home, settings
from .media import probe
from .publisher import sha
from .security import logger


class Busy(RuntimeError):
    pass


@contextmanager
def one_render():
    """Only one render at a time on this computer. The lock disappears if the process dies."""
    f = open(home() / "render.lock", "a+")
    try:
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            import msvcrt
            f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        raise Busy("Another render is running") from None
    try:
        yield
    finally:
        f.close()


def free_gb():
    home().mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(home()).free / 1e9


def master(cid):
    return folder("characters") / cid / "master.png"


def reel(rid):
    r = db.one("SELECT * FROM reels WHERE id=?", rid)
    if r:
        r["story"] = json.loads(r["story"])
    return r


def _faces(scene, cast):
    return [c for c in scene["characters"] if cast[c]["human"]] if scene["shot"] in ("close", "medium") else []


def _make_scene(row, scene, out, seconds, backend, cast):
    """Returns (scene used, identity result). A face that will not stay consistent is replaced, not published."""
    if backend == "previz":
        previz.render(scene, out, seconds, row["seed"])
        return scene, None
    if backend == "photo":
        photo.render(scene, out, seconds, row["seed"])
        return scene, None
    who = _faces(scene, cast)
    if who and not master(who[0]).exists():
        raise RuntimeError(f"{cast[who[0]]['name']} has no approved master image. Create one: python -m futureverse character {who[0]}")
    ref = next((master(c) for c in scene["characters"] if master(c).exists()), None)
    tries = settings()["max_scene_attempts"]
    for a in range(tries if who else 1):
        key = out.with_name(f"{out.stem}_key.png")
        seed = row["seed"] + a * 1000
        comfy.keyframe(scene, key, seed, ref)
        if who:  # check the cheap still before spending an hour animating it
            import cv2
            e, m = identity.embed(cv2.imread(str(key))), identity.embed(cv2.imread(str(ref)))
            if e is None or m is None or identity.cosine(e, m) < settings()["identity_threshold"]:
                db.event("warning", "identity", f"{cast[who[0]]['name']}: still {a + 1} rejected"); continue
        comfy.animate(scene, key, out, seconds, seed)
        if not who:
            return scene, None
        res = identity.check(out, ref)
        if res["ok"]:
            return scene, res
        db.event("warning", "identity", f"{cast[who[0]]['name']}: clip {a + 1} rejected ({res['min']})")
    alt = {**scene, "characters": [], "shot": "wide", "expression": "",
           "visual": f"distant silhouette of one adult seen from behind, face not visible, in the same place: {scene['lighting']}, {scene['weather']}"}
    key = out.with_name(f"{out.stem}_key.png")
    comfy.keyframe(alt, key, row["seed"] + 9000)
    comfy.animate(alt, key, out, seconds, row["seed"] + 9000)
    db.event("info", "identity", "Face shot replaced with a silhouette")
    return alt, None


def render(rid, backend=None):
    backend = backend or settings()["backend"]
    with one_render():
        r = reel(rid)
        if r["status"] not in ("draft", "generating", "failed", "rejected"):
            raise RuntimeError(f"This video is already {r['status']}")
        if db.one("SELECT 1 x FROM publications WHERE reel_id=? AND state NOT IN ('failed')", rid):
            raise RuntimeError("This video already has a publishing record and cannot be changed")
        if free_gb() < settings()["min_free_disk_gb"]:
            raise RuntimeError(f"Only {free_gb():.0f} GB free; rendering needs {settings()['min_free_disk_gb']} GB")
        if backend == "comfyui" and (miss := comfy.preflight(comfy.workflows_needed())):
            raise RuntimeError("ComfyUI is missing: " + "; ".join(miss))
        if backend == "photo" and (miss := comfy.preflight(["keyframe_cpu.json"])):
            raise RuntimeError("ComfyUI is missing: " + "; ".join(miss))
        if r["backend"] and r["backend"] != backend:
            db.run("UPDATE scenes SET status='pending' WHERE reel_id=?", rid)
        db.set_reel(rid, status="generating", backend=backend)
        r["backend"], work, cast, t0 = backend, folder("work") / rid, stories.characters(), time.time()
        work.mkdir(exist_ok=True)
        try:
            pl = editing.plan(r["story"], work)
            clips, worst, needed = [], None, False
            for i, (scene, p) in enumerate(zip(r["story"]["scenes"], pl["scenes"])):
                clip = work / f"scene_{i}.mp4"
                row = db.one("SELECT * FROM scenes WHERE reel_id=? AND idx=?", rid, i)
                stale = clip.exists() and row["status"] == "done" and probe(clip)["duration"] < p["dur"] - 0.25  # speech got longer
                if row["status"] != "done" or not clip.exists() or stale:
                    if (db.get("emergency_stop")):
                        raise RuntimeError("Emergency stop")
                    row["seed"] = row["seed"] or random.randrange(1, 2**31)
                    db.run("UPDATE scenes SET seed=?,attempts=attempts+1,status='working' WHERE reel_id=? AND idx=?", row["seed"], rid, i)
                    used, res = _make_scene(row, scene, clip, p["dur"], backend, cast)
                    db.run("UPDATE scenes SET spec=?,clip_path=?,identity=?,clip_sha=?,status='done' WHERE reel_id=? AND idx=?",
                           json.dumps(used), str(clip), res and res["min"], sha(clip), rid, i)
                row = db.one("SELECT * FROM scenes WHERE reel_id=? AND idx=?", rid, i)
                if backend == "comfyui" and _faces(json.loads(row["spec"]), cast):
                    needed = True
                    worst = row["identity"] if worst is None else min(worst, row["identity"] or 0)
                clips.append(clip)
            out = folder("videos") / f"{rid}.mp4"
            tmp = work / "final.mp4"
            _, cover = editing.assemble(r["story"], pl, clips, work, tmp, abs(r["episode_no"]))
            q = quality.evaluate(r, pl, work, tmp, {"needed": needed, "worst": worst})
            q["render_seconds"] = round(time.time() - t0)
            good = q["passed"] or (backend in ("previz", "photo") and len(q["gates"]) == 1 and q["score"] >= settings()["min_quality_score"])
            if not good:
                out = folder("review") / f"{rid}.mp4"
            os.replace(tmp, out); os.replace(cover, out.with_suffix(".jpg"))
            auto = q["passed"] and not settings()["require_human_approval"]
            db.set_reel(rid, status="approved" if auto else "review" if good else "failed", video_path=str(out), cover_path=str(out.with_suffix(".jpg")),
                        video_sha=sha(out), score=q["score"], quality=json.dumps(q), rendered=time.time())
            db.event("info" if good else "warning", "render", f"Episode {r['episode_no']} scored {q['score']}" + ("" if good else ": " + "; ".join(q["gates"] or ["score too low"])))
            return q
        except Exception as e:
            db.set_reel(rid, status="failed", retries=r["retries"] + 1)
            db.event("error", "render", f"Episode {r['episode_no']}: {e}")
            raise


def approve(rid):
    r = reel(rid)
    q = json.loads(r["quality"] or "{}")
    if r["status"] != "review" or not q.get("passed"):
        raise ValueError("Only a video that passed every check can be approved")
    db.set_reel(rid, status="approved")


def reject(rid):
    if db.one("SELECT 1 x FROM publications WHERE reel_id=? AND state IN ('uploading','publishing','uncertain','published')", rid):
        raise ValueError("This video is already being published")
    if db.run("UPDATE reels SET status='rejected' WHERE id=? AND status IN ('review','approved','failed')", rid) != 1:
        raise ValueError("This video cannot be rejected now")


def regenerate(rid):
    """Fresh seeds for every scene. The render worker picks it up."""
    r = reel(rid)
    if r["status"] not in ("failed", "rejected", "review") or db.one("SELECT 1 x FROM publications WHERE reel_id=? AND state<>'failed'", rid):
        raise ValueError("This video cannot be regenerated now")
    db.run("UPDATE scenes SET status='pending',seed=NULL WHERE reel_id=?", rid)
    db.set_reel(rid, status="draft", retries=0)


def retry(rid):
    if db.run("UPDATE reels SET status='draft',retries=0 WHERE id=? AND status='failed'", rid) != 1:
        raise ValueError("Only a failed video can be retried")


def produce_next():
    """One unit of work for the background worker: resume, else start something new if the reserve is short."""
    r = db.one("""SELECT id FROM reels WHERE is_test=0 AND (status IN ('draft','generating') OR (status='failed' AND retries BETWEEN 1 AND 2 AND updated<?))
                  ORDER BY status='generating' DESC, episode_no LIMIT 1""", time.time() - 1800)
    if not r:
        ready = db.one("SELECT COUNT(*) n FROM reels WHERE is_test=0 AND status IN ('review','approved') AND id NOT IN (SELECT reel_id FROM publications WHERE state='published')")["n"]
        if ready >= settings()["reserve_target"]:
            return "Reserve is full"
        r = {"id": stories.create(weights=db.get("category_weights"))}
    render(r["id"])
    return r["id"]


def capacity():
    """Real throughput from finished renders, or None before there is any."""
    q = [json.loads(x["quality"]).get("render_seconds") for x in db.rows("SELECT quality FROM reels WHERE backend='comfyui' AND quality IS NOT NULL ORDER BY rendered DESC LIMIT 20")]
    q = [x for x in q if x]
    return round(86400 / (sum(q) / len(q)), 1) if q else None
