"""Run on the Mac: makes every generated picture the episodes need, once, into studio/assets/images."""
import glob, json
import render

lib, jobs = render.clip_library(), {}
for f in sorted(glob.glob(str(render.HERE / "content/d*.json")), key=lambda p: ("d01-am" in p, p)):
    ep = json.load(open(f))
    for i, s in enumerate(ep["scenes"]):
        v = s["visual"]
        if v["type"] != "clip" or v.get("tag") not in lib:
            jobs[v["prompt"]] = (v["prompt"], render.image_path(v["prompt"]), ep["day"] * 100 + i)
print(len(jobs), "pictures needed", flush=True)
render.make_images(list(jobs.values()))
print("pictures complete", flush=True)
