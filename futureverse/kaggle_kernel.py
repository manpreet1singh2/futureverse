# This file runs on Kaggle's free graphics card, not on GitHub. The GitHub job sends it there with the list of clips to make.
# It installs ComfyUI, downloads the openly licensed Wan 2.2 (5B) video model, makes each clip and leaves the clips in /kaggle/working/out.
# It holds no passwords, keys or tokens.
import glob, json, os, subprocess, time, urllib.request

JOB = json.loads(r'''__JOB__''')
T0, ROOT, OUT = time.time(), "/tmp/fv", "/kaggle/working/out"
HF = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/"
MODELS = {"diffusion_models/wan2.2_ti2v_5B_fp16.safetensors": HF + "diffusion_models/wan2.2_ti2v_5B_fp16.safetensors",
          "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors": HF + "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
          "vae/wan2.2_vae.safetensors": HF + "vae/wan2.2_vae.safetensors"}
report = {"clips": {}, "errors": [], "gpu": ""}


def log(msg):
    print(f"[{time.time() - T0:6.0f}s] {msg}", flush=True)


def sh(cmd):
    log("$ " + cmd)
    subprocess.run(cmd, shell=True, check=True)


def call(path, body=None):
    req = urllib.request.Request("http://127.0.0.1:8188" + path, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def graph(c, prefix):
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": c["prompt"], "clip": ["2", 0]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": c["negative"], "clip": ["2", 0]}},
        "7": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 8}},
        "8": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["3", 0], "width": JOB["width"], "height": JOB["height"], "length": c["frames"], "batch_size": 1}},
        "9": {"class_type": "KSampler", "inputs": {"model": ["7", 0], "seed": c["seed"], "steps": JOB["steps"], "cfg": 5, "sampler_name": "uni_pc", "scheduler": "simple",
                                                   "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["8", 0], "denoise": 1}},
        "10": {"class_type": "VAEDecode", "inputs": {"samples": ["9", 0], "vae": ["3", 0]}},
        "11": {"class_type": "SaveImage", "inputs": {"images": ["10", 0], "filename_prefix": prefix}}}


def make(c):
    t, prefix = time.time(), "fv_" + c["name"]
    pid = call("/prompt", {"prompt": graph(c, prefix)})["prompt_id"]
    while True:
        h = call("/history/" + pid).get(pid)
        if h:
            st = h.get("status", {})
            if st.get("status_str") == "error":
                raise RuntimeError(json.dumps(st.get("messages", []))[-700:])
            break
        if time.time() - t > JOB["clip_limit_s"]:
            call("/interrupt", {})
            raise RuntimeError("took too long")
        time.sleep(5)
    frames = sorted(glob.glob(f"{ROOT}/output/{prefix}_*.png"))
    if len(frames) < 8:
        raise RuntimeError(f"only {len(frames)} frames came out")
    sh(f"ffmpeg -v error -y -framerate 24 -pattern_type glob -i '{ROOT}/output/{prefix}_*.png' -c:v libx264 -crf 15 -pix_fmt yuv420p {OUT}/{c['name']}.mp4")
    for f in frames:
        os.remove(f)
    report["clips"][c["name"]] = {"seconds": round(time.time() - t), "frames": len(frames)}
    log(f"clip {c['name']} done in {time.time() - t:.0f} s, {len(frames)} frames")


try:
    os.makedirs(OUT, exist_ok=True); os.makedirs(ROOT + "/output", exist_ok=True)
    report["gpu"] = subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader", shell=True, capture_output=True, text=True).stdout.strip()
    log("GPU: " + (report["gpu"] or "NONE"))
    if not report["gpu"]:
        raise RuntimeError("Kaggle gave no graphics card. Is the phone number verified, and is GPU time left this week?")
    sh(f"git clone -q --depth 1 --branch v0.50.0 https://github.com/Comfy-Org/ComfyUI.git {ROOT}/ComfyUI")
    sh(f"grep -v -i -E '^(torch|torchvision|torchaudio)([<>=~! ]|$)' {ROOT}/ComfyUI/requirements.txt > {ROOT}/req.txt")   # keep Kaggle's own PyTorch
    sh(f"pip install -q -r {ROOT}/req.txt")
    for path, url in MODELS.items():
        os.makedirs(os.path.dirname(f"{ROOT}/ComfyUI/models/{path}"), exist_ok=True)
        sh(f"curl -L --fail --silent --show-error --retry 3 -o {ROOT}/ComfyUI/models/{path} {url}")
    log("models downloaded")
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="0")
    server = subprocess.Popen(f"cd {ROOT}/ComfyUI && python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --output-directory {ROOT}/output > {ROOT}/comfy.log 2>&1", shell=True, env=env)
    for _ in range(150):
        try:
            call("/system_stats"); break
        except Exception:
            time.sleep(2)
    else:
        raise RuntimeError("ComfyUI did not start")
    log("ComfyUI is ready")
    for c in JOB["clips"]:
        if time.time() - T0 > JOB["budget_s"]:
            report["errors"].append(f"{c['name']}: skipped, the time budget ran out"); continue
        try:
            make(c)
        except Exception as err:
            report["errors"].append(f"{c['name']}: {err}"[:900]); log(f"clip {c['name']} FAILED: {err}"[:900])
except Exception as err:
    report["errors"].append(f"setup: {err}"[:900]); log(f"FAILED: {err}"[:900])
finally:
    report["total_seconds"] = round(time.time() - T0)
    if report["errors"] and os.path.exists(ROOT + "/comfy.log"):
        print("---- last lines of the ComfyUI log ----"); print("".join(open(ROOT + "/comfy.log", errors="replace").readlines()[-40:]))
    os.makedirs(OUT, exist_ok=True)
    json.dump(report, open(OUT + "/report.json", "w"), indent=1)
    log("report: " + json.dumps(report)[:1500])
