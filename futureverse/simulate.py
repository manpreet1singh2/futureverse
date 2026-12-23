"""End-to-end publishing rehearsal: 3 simulated days, fake platforms, injected failures, nothing leaves this computer."""
import json, os, random, tempfile, time
from pathlib import Path
from unittest import mock
from . import db, instagram, publisher, scheduler, stories, youtube
from .config import save_local
from .net import ApiError


def run(per_day=10, days=3, seed=7):
    rnd, clock = random.Random(seed), [1_800_000_000.0]
    ig_live, yt_live, boxes, faults = [], [], {}, {"timeout after post": 0, "timeout before post": 0, "refused": 0, "worker killed": 0, "computer off": 0}

    def ig_upload(v, c):
        i = f"c{len(boxes)}"; boxes[i] = {"s": "FINISHED", "cap": c}; return i

    def ig_publish(i):
        x = rnd.random()
        if x < .06:
            faults["refused"] += 1; raise ApiError("refused", 400, {}, True)
        if x < .12:
            faults["timeout before post"] += 1; raise ApiError("lost")
        boxes[i]["s"] = "PUBLISHED"; ig_live.append((clock[0], boxes[i]["cap"]))
        if x < .22:
            faults["timeout after post"] += 1; raise ApiError("lost")
        if x < .27:
            faults["worker killed"] += 1; raise KeyboardInterrupt
        return "m" + i

    def yt_send(s, v):
        if rnd.random() < .1:
            faults["timeout before post"] += 1; raise ApiError("lost")
        yt_live.append((clock[0], v)); boxes[s] = "v" + s
        if rnd.random() < .1:
            faults["timeout after post"] += 1; raise ApiError("lost")
        return "v" + s, "public"

    def yt_start(*a):
        i = f"s{len(boxes)}"; boxes[i] = "incomplete"; return i

    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"FUTUREVERSE_HOME": tmp}), mock.patch("time.time", lambda: clock[0]), \
            mock.patch.multiple(instagram, limit=lambda: (0, 50), upload=ig_upload, wait_ready=lambda *a: None, publish=ig_publish, status=lambda i: boxes[i]["s"], permalink=lambda m: None), \
            mock.patch.multiple(youtube, start_session=yt_start, send=yt_send, session_result=lambda s, n: boxes[s]):
        save_local({"posts_per_24h": per_day, "platforms": {"instagram": {"enabled": True}, "youtube": {"enabled": True, "visibility": "public"}}})
        db.put("simulation_passed", True)
        for i in range(per_day * (days + 1)):
            f = Path(tmp) / f"{i}.mp4"; f.write_bytes(f"video {i}".encode())
            rid = db.add_reel({"title": f"Sim {i}", "category": "A", "scenes": []}, [{}, []], f"caption {i}")
            db.set_reel(rid, status="approved", backend="comfyui", video_path=str(f), video_sha=publisher.sha(f))
        end, off = clock[0] + days * 86400, clock[0] + 86400 * 1.2
        while clock[0] < end:
            if off and clock[0] > off:
                clock[0] += 9 * 3600; off = None; faults["computer off"] += 1
            for p in ("instagram", "youtube"):
                try:
                    publisher.tick(p)
                except KeyboardInterrupt:
                    pass  # process died mid-publish; state on disk must be enough
            clock[0] += 60
        states = {r["state"]: r["n"] for r in db.rows("SELECT state,COUNT(*) n FROM publications GROUP BY state")}
    res = {"posts": {"instagram": len(ig_live), "youtube": len(yt_live)}, "faults": faults, "states": states}
    probs = []
    for name, live in (("instagram", ig_live), ("youtube", yt_live)):
        if len({c for _, c in live}) != len(live):
            probs.append(f"{name}: duplicate post")
        t = [x for x, _ in live]
        peak = max((sum(1 for y in t if x <= y < x + 86400) for x in t), default=0)
        gap = min((b - a for a, b in zip(t, t[1:])), default=1e9)
        res[name] = {"most in any 24 h": peak, "smallest gap minutes": round(gap / 60, 1)}
        if peak > per_day: probs.append(f"{name}: {peak} posts in 24 h")
        if gap < 86400 / per_day - 61: probs.append(f"{name}: gap too short")
        if len(t) < per_day * days * .5: probs.append(f"{name}: too few posts")
    res["problems"], res["passed"] = probs, not probs
    return res
