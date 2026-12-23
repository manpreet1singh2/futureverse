"""Control room. Listens on this computer only; password, CSRF token and host check on every action."""
import functools, hmac, json, os, secrets, shutil, subprocess, time
from flask import Flask, abort, jsonify, render_template, request, send_file, session
from .. import analytics, comfy, costguard, db, pipeline, publisher, scheduler, stories
from ..config import ROOT, home, save_local, settings
from ..security import mask

HOSTS = {"127.0.0.1", "localhost"}


def gpu():
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4).stdout
        u, a, b = o.splitlines()[0].split(",")
        return {"use": int(u), "used_gb": round(int(a) / 1024, 1), "total_gb": round(int(b) / 1024, 1)}
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        return None


def comfy_memory():
    try:
        from ..net import request as call
        d = call("GET", settings()["comfyui_url"] + "/system_stats", timeout=2, action="stats")[0]["devices"][0]
        return {"name": d.get("name"), "free_gb": round(d.get("vram_free", 0) / 2**30, 1), "total_gb": round(d.get("vram_total", 0) / 2**30, 1)}
    except Exception:
        return None


def state():
    now, s = time.time(), settings()
    day = now - 86400
    n = lambda q, *a: db.one("SELECT COUNT(*) n FROM " + q, *a)["n"]
    reels = db.rows("SELECT id,episode_no,title,category,status,backend,score,caption,quality,is_test,retries,rendered,video_path IS NOT NULL AS has_video FROM reels ORDER BY episode_no DESC LIMIT 200")
    for r in reels:
        r["quality"] = json.loads(r["quality"]) if r["quality"] else None
        r["scenes_done"] = n("scenes WHERE reel_id=? AND status='done'", r["id"]); r["scenes"] = n("scenes WHERE reel_id=?", r["id"])
    hw = home() / "reports/hardware.json"
    plats = {}
    for p, c in s["platforms"].items():
        plats[p] = {"enabled": c["enabled"], "account": db.get(f"account:{p}"), "blocked": scheduler.gate(p), "next": scheduler.next_time(p),
                    "last_24h": scheduler.published_24h(p), "calendar": scheduler.calendar(p), "hold": (db.get(f"hold:{p}") or {}).get("until", 0) > now,
                    "history": db.rows("SELECT p.id,p.state,p.permalink,p.error,p.attempts,p.published,p.updated,r.title,r.episode_no FROM publications p JOIN reels r ON r.id=p.reel_id WHERE platform=? ORDER BY p.updated DESC LIMIT 40", p)}
    size = lambda d: sum(f.stat().st_size for f in (home() / d).rglob("*") if f.is_file()) / 1e9 if (home() / d).exists() else 0
    du = shutil.disk_usage(home())
    beat = db.get("heartbeat:publisher")
    return {"now": now, "tz": s["timezone"], "paused": bool(db.get("paused")), "stopped": bool(db.get("emergency_stop")), "simulated": bool(db.get("simulation_passed")),
            "worker": bool(beat and now - beat < 180), "capacity": pipeline.capacity(),
            "counts": {"made": n("reels WHERE rendered>?", day), "waiting": n("reels WHERE is_test=0 AND status='review'"), "published": n("publications WHERE state='published' AND published>?", day),
                       "failed": n("reels WHERE status='failed'"), "queue": n("reels WHERE status IN ('draft','generating')"), "ready": n("reels WHERE status='approved'")},
            "reels": reels, "platforms": plats, "settings": {k: s[k] for k in ("audio_language", "posts_per_24h", "require_human_approval", "min_quality_score", "keyframe_mode", "timezone", "reserve_target")},
            "yt_visibility": s["platforms"]["youtube"]["visibility"],
            "hardware": json.loads(hw.read_text()) if hw.exists() else None, "gpu": gpu(), "comfy": comfy_memory(),
            "storage": {"free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1), **{d: round(size(d), 2) for d in ("videos", "review", "work", "models")}},
            "events": db.rows("SELECT ts,level,area,message FROM events ORDER BY id DESC LIMIT 120"), "cost": costguard.report(),
            "ranking": analytics.ranking(), "stats": analytics.latest()}


def act(name, d):
    rid = d.get("id", "")
    if name == "pause": db.put("paused", True)
    elif name == "resume":
        db.put("paused", False); db.put("emergency_stop", False)
    elif name == "stop":
        db.put("emergency_stop", True)
        try:
            from ..net import request as call
            call("POST", settings()["comfyui_url"] + "/interrupt", body={}, timeout=3, action="interrupt")
        except Exception:
            pass
    elif name == "approve": pipeline.approve(rid)
    elif name == "reject": pipeline.reject(rid)
    elif name == "retry": pipeline.retry(rid)
    elif name == "regenerate": pipeline.regenerate(rid)
    elif name == "caption":
        text = str(d.get("text", "")).strip()
        if not 1 <= len(text) <= 2200 or text.count("#") > 30:
            raise ValueError("A caption needs 1 to 2,200 characters and at most 30 hashtags")
        if db.one("SELECT 1 x FROM publications WHERE reel_id=? AND state<>'queued'", rid):
            raise ValueError("This video has already been sent")
        db.set_reel(rid, caption=text)
    elif name == "resolve":
        if not publisher.resolve(rid, d.get("published") is True):
            raise ValueError("Nothing to resolve")
    elif name == "clear_hold" and d.get("platform") in settings()["platforms"]: db.put(f"hold:{d['platform']}", None)
    elif name == "settings":
        k, v = d.get("key"), d.get("value")
        if k == "posts_per_24h" and v in settings()["allowed_posts_per_24h"]: save_local({k: v})
        elif k == "require_human_approval" and isinstance(v, bool): save_local({k: v})
        elif k in ("instagram", "youtube") and isinstance(v, bool): save_local({"platforms": {k: {"enabled": v}}})
        elif k == "yt_visibility" and v in ("private", "unlisted", "public"): save_local({"platforms": {"youtube": {"visibility": v}}})
        else: raise ValueError("Setting not allowed")
    else:
        raise ValueError("Unknown action")
    db.event("info", "admin", f"{name} {rid or d.get('key', '')}".strip())


def create_app():
    pw = os.environ.get("FUTUREVERSE_ADMIN_PASSWORD", "")
    if len(pw) < 12:
        raise SystemExit("Set FUTUREVERSE_ADMIN_PASSWORD (12 or more characters) in .env first.")
    app = Flask(__name__)
    app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict", MAX_CONTENT_LENGTH=64_000)
    fails = []

    @app.before_request
    def guard():
        if request.host.split(":")[0] not in HOSTS:
            abort(403)
        if request.method == "POST" and request.path != "/login" and not hmac.compare_digest(request.headers.get("X-CSRF", ""), session.get("csrf", "-")):
            abort(403)

    @app.after_request
    def headers(r):
        r.headers.update({"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})
        if request.path.startswith("/api"): r.headers["Cache-Control"] = "no-store"
        return r

    def private(f):
        @functools.wraps(f)
        def w(*a, **k):
            return f(*a, **k) if session.get("ok") else (jsonify(error="Sign in first"), 401)
        return w

    @app.get("/")
    def index():
        return render_template("index.html", ok=session.get("ok"), csrf=session.get("csrf", ""))

    @app.post("/login")
    def login():
        now = time.time(); fails[:] = [t for t in fails if now - t < 600]
        if len(fails) >= 8:
            return jsonify(error="Too many attempts. Wait ten minutes."), 429
        if not hmac.compare_digest(str((request.get_json(silent=True) or {}).get("password", "")).encode(), pw.encode()):
            fails.append(now); return jsonify(error="That password is not right."), 401
        session.update(ok=True, csrf=secrets.token_urlsafe(24)); return jsonify(ok=True)

    @app.get("/api/state")
    @private
    def api_state():
        return app.response_class(mask(json.dumps(state())), mimetype="application/json")

    @app.get("/api/universe")
    @private
    def api_universe():
        c = stories.characters()
        return jsonify(universe=stories.universe(), categories=stories.CATEGORIES, characters=[{**x, "locked": pipeline.master(k).exists()} for k, x in c.items()])

    @app.post("/api/<name>")
    @private
    def api_act(name):
        try:
            act(name, request.get_json(silent=True) or {}); return jsonify(ok=True)
        except (ValueError, TypeError) as e:
            return jsonify(error=mask(e)), 400

    @app.get("/media/<rid>.<any(mp4,jpg):kind>")
    @private
    def media(rid, kind):
        r = db.one("SELECT video_path,cover_path FROM reels WHERE id=?", rid)
        p = r and r["video_path" if kind == "mp4" else "cover_path"]
        if not p or not os.path.exists(p): abort(404)
        return send_file(p, conditional=True)

    @app.get("/face/<cid>.png")
    @private
    def face(cid):
        if cid not in stories.characters() or not pipeline.master(cid).exists(): abort(404)
        return send_file(pipeline.master(cid))

    @app.get("/font/<any(Regular,SemiBold,Bold):w>.otf")
    def font(w):
        return send_file(ROOT / f"assets/fonts/Inter-{w}.otf", max_age=86400)
    return app


def serve(port=8420):
    print(f"Control room: http://127.0.0.1:{port}")
    create_app().run("127.0.0.1", port, threaded=True)
