"""ComfyUI on this computer: keyframe -> image-to-video. Handles out-of-memory, missing nodes and missing models."""
import json, time, uuid
from pathlib import Path
from . import stories
from .config import ROOT, settings
from .media import ff
from .net import ApiError, request

FPS, MAX_FRAMES = 24, 121


class OutOfMemory(RuntimeError):
    pass


def models():
    return {k: v for k, v in json.loads((ROOT / "config/models.json").read_text()).items() if not k.startswith("_")}


def _url(p):
    return settings()["comfyui_url"].rstrip("/") + p


def graph(name, **values):
    """Fill placeholders on parsed JSON, so story text can never change the graph itself."""
    values = {**{k: v["file"] for k, v in models().items()}, **values}
    g = json.loads((ROOT / "workflows/comfyui" / name).read_text())
    for node in g.values():
        for k, v in node["inputs"].items():
            if isinstance(v, str) and v.startswith("{{"):
                node["inputs"][k] = values[v.strip("{}")]
    return g


def preflight(names):
    """List what is missing before spending hours on a render."""
    info = request("GET", _url("/object_info"), action="preflight", timeout=30)[0]
    missing = set()
    for name in names:
        for node in graph(name, prompt="", negative="", seed=0, image="", frames=5).values():
            t = node["class_type"]
            if t not in info:
                missing.add(f"ComfyUI node {t} (update ComfyUI)"); continue
            req = info[t]["input"].get("required", {})
            for k, v in node["inputs"].items():
                spec = req.get(k)
                if k in ("unet_name", "clip_name", "vae_name", "ckpt_name", "lora_name") and spec:
                    options = spec[0] if isinstance(spec[0], list) else (spec[1] or {}).get("options", [])
                    if v not in options:
                        missing.add(f"model file {v}")
    return sorted(missing)


def upload_image(path):
    b, name = uuid.uuid4().hex, f"fv_{uuid.uuid4().hex}.png"
    body = (f'--{b}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: image/png\r\n\r\n').encode() + Path(path).read_bytes() + f"\r\n--{b}--\r\n".encode()
    return request("POST", _url("/upload/image"), data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"}, action="upload")[0]["name"]


def execute(g, out, timeout=6 * 3600):
    try:
        pid = request("POST", _url("/prompt"), body={"prompt": g}, action="generate")[0]["prompt_id"]
    except ApiError as e:
        raise RuntimeError(f"ComfyUI refused the job: {e}") from None
    end = time.time() + timeout
    while time.time() < end:
        h = request("GET", _url(f"/history/{pid}"), action="poll")[0].get(pid)
        if h:
            st = h.get("status", {})
            if st.get("status_str") == "error":
                msg = json.dumps(st.get("messages", []))[-1500:]
                if "out of memory" in msg.lower() or "outofmemory" in msg.lower() or "allocate" in msg.lower():
                    request("POST", _url("/free"), body={"unload_models": True, "free_memory": True}, action="free")
                    raise OutOfMemory("The graphics memory ran out")
                raise RuntimeError("ComfyUI error: " + msg[-400:])
            for node in h.get("outputs", {}).values():
                for items in node.values():
                    for f in items if isinstance(items, list) else []:
                        if isinstance(f, dict) and f.get("filename") and f.get("type") == "output":
                            data = request("GET", _url("/view"), params={k: f.get(k, "") for k in ("filename", "subfolder", "type")}, action="fetch", raw=True, timeout=300)[0]
                            Path(out).write_bytes(data)
                            return out
            raise RuntimeError("ComfyUI finished without an output file")
        time.sleep(2)
    raise RuntimeError("ComfyUI took too long")


def workflows_needed():
    return ["keyframe_zimage.json", "video_wan22_5b.json"] + (["keyframe_qwen_edit.json"] if settings()["keyframe_mode"] == "edit" else [])


def keyframe(scene, out, seed, master=None):
    if scene["characters"] and master and settings()["keyframe_mode"] == "edit":
        p = "Place the exact same person from image 1 in a new scene. Keep the face, hair, skin, age and clothing identical. " + stories.shot_prompt(scene)
        return execute(graph("keyframe_qwen_edit.json", prompt=p, negative=stories.universe()["negative"], seed=seed, image=upload_image(master)), out)
    return execute(graph("keyframe_zimage.json", prompt=stories.shot_prompt(scene), seed=seed), out)


def photo(prompt, negative, out, seed):
    """One still photo from the small model that runs on a processor. Minutes, not hours."""
    return execute(graph("keyframe_cpu.json", prompt=prompt, negative=negative, seed=seed), out, timeout=1800)


def animate(scene, key, out, seconds, seed):
    """Clips over five seconds continue from the last frame. On low memory the clip gets shorter pieces, never lower quality silently."""
    parts, start, left, cap, n = [], Path(key), int(seconds * FPS) + 1, MAX_FRAMES, 0
    out = Path(out)
    while left > 0:
        frames = min(cap, max(25, (left + 2) // 4 * 4 + 1))
        part = out.with_name(f"{out.stem}_p{n}.mp4")
        try:
            execute(graph("video_wan22_5b.json", prompt=stories.motion_prompt(scene), negative=stories.universe()["negative"], seed=seed + n,
                          image=upload_image(start), frames=frames), part)
        except OutOfMemory:
            if cap <= 49:
                raise
            cap = 81 if cap > 81 else 49
            continue
        parts.append(part); left -= frames; n += 1
        if left > 0:
            start = out.with_name(f"{out.stem}_last{n}.png")
            ff("-sseof", "-0.2", "-i", part, "-update", "1", start)
    if len(parts) == 1:
        parts[0].replace(out)
    else:
        lst = out.with_suffix(".txt"); lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
        ff("-f", "concat", "-i", lst, "-c", "copy", out)
    return out
