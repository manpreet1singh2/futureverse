import argparse, hashlib, json, sys, urllib.request
from . import __version__, config


def get_models():
    """Voice and face-check models only (about 160 MB). The large ComfyUI models are listed, not downloaded."""
    from .comfy import models
    for m in models().values():
        if m["folder"] != "local":
            continue
        dst = config.folder("models") / m["file"]
        if dst.exists():
            print("have", m["file"]); continue
        print("downloading", m["name"], "-", m["licence"])
        tmp = dst.with_suffix(".part")
        urllib.request.urlretrieve(m["source"], tmp); tmp.replace(dst)
        print("  sha256", hashlib.sha256(dst.read_bytes()).hexdigest())
    print("\nPut these in your ComfyUI/models folder yourself:")
    for m in models().values():
        if m["folder"] != "local":
            print(f"  {m['folder']}/{m['file']}  {m['gb']} GB  {m['licence']}  {m['source']}{'  (optional)' if m.get('optional') else ''}")


def character(cid, approve=None):
    from . import comfy, identity, pipeline, stories
    c = stories.characters()[cid]
    d = pipeline.master(cid).parent; d.mkdir(parents=True, exist_ok=True)
    base = {"shot": "medium", "characters": [cid], "expression": "neutral", "weather": "none", "lighting": "soft cold key light, small amber rim light", "action": "", "camera": ""}
    if approve:
        import cv2, shutil
        src = d / f"candidate_{approve}.png"
        if c["human"] and identity.embed(cv2.imread(str(src))) is None:
            raise SystemExit("No clear face in that image. Choose another.")
        shutil.copy(src, d / "master.png")
        views = {"front": "facing the camera, head and shoulders", "profile": "exact side profile, head and shoulders", "full_body": "full body, standing, head to boots visible",
                 "wardrobe": "clothing detail from neck to waist", "expression": "a small, tired smile"}
        if config.settings()["keyframe_mode"] == "edit":
            for i, (k, v) in enumerate(views.items()):
                comfy.keyframe({**base, "visual": f"{v}, plain dark grey studio background"}, d / f"{k}.png", 500 + i, d / "master.png")
                print("made", k)
        print("Master image locked.")
        return
    for i in range(1, 5):
        comfy.keyframe({**base, "visual": "facing the camera, head and shoulders, plain dark grey studio background"}, d / f"candidate_{i}.png", 4242 * i + len(cid))
        print(d / f"candidate_{i}.png")
    print(f"Look at all four, then: python -m futureverse character {cid} --approve N")


def main():
    config.load_env()
    p = argparse.ArgumentParser(prog="futureverse"); s = p.add_subparsers(dest="cmd", required=True)
    for n, h in (("audit", "check this computer"), ("get-models", "download the small free models"), ("dashboard", "open the control room"), ("worker", "run rendering and publishing"),
                 ("simulate", "rehearse publishing safely"), ("youtube-auth", "connect YouTube"), ("check-accounts", "test both connections without posting"),
                 ("cost", "expenditure report"), ("analytics", "fetch statistics"), ("publish-once", "publish one due video per platform")):
        s.add_parser(n, help=h)
    t = s.add_parser("test-videos", help="make private test films"); t.add_argument("-n", type=int, default=3); t.add_argument("--backend", choices=["previz", "comfyui"], default="previz")
    c = s.add_parser("character", help="create or approve a character's face"); c.add_argument("id"); c.add_argument("--approve", type=int, choices=range(1, 5))
    a = p.parse_args()
    from . import analytics, costguard, db, hardware, instagram, pipeline, publisher, simulate, stories, worker, youtube
    if a.cmd == "audit":
        path, d = hardware.write_report(); print(path.read_text()); print("Saved to", path)
    elif a.cmd == "get-models": get_models()
    elif a.cmd == "character": character(a.id, a.approve)
    elif a.cmd == "worker": worker.run()
    elif a.cmd == "dashboard":
        from .dashboard import serve; serve()
    elif a.cmd == "simulate":
        r = simulate.run(config.settings()["posts_per_24h"]); print(json.dumps(r, indent=1))
        db.put("simulation_passed", r["passed"]); sys.exit(not r["passed"])
    elif a.cmd == "test-videos":
        for _ in range(a.n):
            rid = stories.create(is_test=True); q = pipeline.render(rid, a.backend)
            print(rid, q["score"], q["gates"])
    elif a.cmd == "youtube-auth": youtube.authorise()
    elif a.cmd == "check-accounts":
        for n, m in (("instagram", instagram), ("youtube", youtube)):
            try:
                u = m.account()["username"]; print(n, "connected:", u); db.put(f"account:{n}", u)
            except Exception as e:
                print(n, "not connected:", e); db.put(f"account:{n}", None)
    elif a.cmd == "cost": print(json.dumps(costguard.report(), indent=1))
    elif a.cmd == "analytics": print(analytics.collect(), "videos updated")
    elif a.cmd == "publish-once":
        for n, cfg in config.settings()["platforms"].items():
            print(n + ":", publisher.tick(n) if cfg["enabled"] else "switched off")


if __name__ == "__main__":
    main()
