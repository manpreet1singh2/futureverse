"""Real moving video from Kaggle's free graphics card. GitHub sends the job, waits, and brings the clips back.
Needs the repository secrets KAGGLE_USERNAME and KAGGLE_KEY. The free allowance is limited each week, so this is for a couple of films a day."""
import hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
from . import photo, stories
from .config import ROOT, SECRET_KEYS, settings

SLUG = "futureverse-video"


def prompt(scene):
    """The whole shot in words: there is no starting picture, the model draws and moves it."""
    people = photo._people(scene)
    who = ", ".join(f"{c['face_lock']}, fully dressed in {c['wardrobe_lock']}" for c in people)
    bits = [f"{scene['shot']} shot", scene["visual"], who, scene["action"], f"camera: {scene['camera']}", scene["lighting"],
            scene["weather"] not in ("", "none") and scene["weather"], "realistic science-fiction film, cold blue and steel grey with small amber lights, natural motion, film grain, sharp detail"]
    return ", ".join(b.strip(". ") for b in bits if b)


def job(episode, only=None):
    v = settings()["kaggle"]
    clips = [{"name": f"scene_{i}", "prompt": prompt(sc), "negative": photo.negative(sc) + ", text, subtitles, watermark, still image, frozen",
              "seed": (int(hashlib.sha256(episode["title"].encode()).hexdigest()[:8], 16) + i) % 2**31, "frames": v["frames"]} for i, sc in enumerate(episode["scenes"])]
    return {**{k: v[k] for k in ("width", "height", "steps", "clip_limit_s", "budget_s")}, "clips": clips[:only] if only else clips}


def _env():
    user, key = os.environ.get("KAGGLE_USERNAME", "").strip(), os.environ.get("KAGGLE_KEY", "").strip()
    if not user or not key or "REPLACE_ME" in (user, key):
        raise RuntimeError("The Kaggle username or key is not set in the repository secrets (they still hold the placeholder).")
    env = {**{k: v for k, v in os.environ.items() if k not in SECRET_KEYS and not k.endswith(("_API_KEY", "_TOKEN"))}, "KAGGLE_USERNAME": user, "KAGGLE_KEY": key}
    if key.startswith("KGAT_"):
        env["KAGGLE_API_TOKEN"] = key           # the newer kind of Kaggle token
    return user, env


def _cli(args, env, check=True):
    r = subprocess.run(["kaggle", *args], env=env, capture_output=True, text=True)
    text = (r.stdout + r.stderr).strip()
    if check and r.returncode:
        raise RuntimeError(f"Kaggle refused ({' '.join(args[:2])}): {text[-500:]}")
    return text


def run(work, out, wait_s=4 * 3600):
    """Send the job, wait for Kaggle to finish, bring back the clips. Returns Kaggle's own report."""
    user, env = _env()
    kid, box = f"{user}/{SLUG}", Path(out) / "push"
    box.mkdir(parents=True, exist_ok=True)
    (box / "fv_video.py").write_text((ROOT / "futureverse/kaggle_kernel.py").read_text().replace("__JOB__", json.dumps(work).replace("'''", "' ' '")))
    (box / "kernel-metadata.json").write_text(json.dumps({"id": kid, "title": SLUG, "code_file": "fv_video.py", "language": "python", "kernel_type": "script", "is_private": True,
                                                          "enable_gpu": True, "enable_internet": True, "dataset_sources": [], "competition_sources": [], "kernel_sources": [], "model_sources": []}))
    print(_cli(["kernels", "push", "-p", str(box)], env)[-400:], flush=True)
    end, state = time.time() + wait_s, ""
    time.sleep(45)
    while time.time() < end:
        text = _cli(["kernels", "status", kid], env, check=False)
        now = (re.search(r"status \"?(?:KernelWorkerStatus\.)?([A-Za-z_]+)", text) or [None, text[-80:]])[1].upper()
        if now != state:
            state = now; print(f"Kaggle: {state}", flush=True)
        if any(w in state for w in ("COMPLETE", "ERROR", "CANCEL")):
            break
        time.sleep(60)
    else:
        raise RuntimeError("Kaggle did not finish in time")
    got = Path(out) / "got"
    got.mkdir(exist_ok=True)
    print(_cli(["kernels", "output", kid, "-p", str(got)], env, check=False)[-300:], flush=True)
    for f in got.rglob("*.log"):
        print("---- end of Kaggle's log ----\n" + f.read_text(errors="replace")[-3500:], flush=True)
    rep = next(iter(got.rglob("report.json")), None)
    report = json.loads(rep.read_text()) if rep else {"clips": {}, "errors": [f"Kaggle ended as {state} without a report"]}
    return report, {p.stem: p for p in got.rglob("*.mp4")}


def test():
    """One clip only, kept in samples/kaggle so it can be looked at. Posts nothing."""
    import cv2
    from .cloud import all_episodes
    from .config import git_identity
    git_identity()
    e = all_episodes()[8]
    work = job(e, only=1)
    out, keep = Path("/tmp/fv/kaggle"), ROOT / "samples/kaggle"
    report, clips = run(work, out)
    keep.mkdir(parents=True, exist_ok=True)
    for old in keep.glob("*"):
        old.unlink()
    (keep / "report.json").write_text(json.dumps({**report, "prompt": work["clips"][0]["prompt"], "size": [work["width"], work["height"]], "steps": work["steps"]}, indent=1))
    for name, p in clips.items():
        (keep / f"{name}.mp4").write_bytes(p.read_bytes())
        cap = cv2.VideoCapture(str(p)); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        for j, at in enumerate((0, n // 3, 2 * n // 3, n - 1)):
            cap.set(cv2.CAP_PROP_POS_FRAMES, at); ok, f = cap.read()
            if ok:
                cv2.imwrite(str(keep / f"{name}_f{j}.jpg"), f, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(json.dumps(report)[:1500])
    return 0 if clips and not report["errors"] else 1


if __name__ == "__main__":
    try:
        sys.exit(test())
    except RuntimeError as err:
        print(f"::error::{err}"); sys.exit(1)
