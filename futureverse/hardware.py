"""Phase 1: read-only audit of this computer. Names of credentials are reported, never their values."""
import json, os, platform, re, shutil, subprocess
from pathlib import Path
from .config import folder, home


def _run(*a):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=25).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def audit():
    sysname, d = platform.system(), {}
    d["os"] = f"{sysname} {platform.mac_ver()[0] or platform.release()} ({platform.machine()})"
    d["cpu"], d["cores"], d["gpu"], vram, ram = platform.processor(), os.cpu_count(), "None found", 0, 0
    if sysname == "Darwin":
        d["cpu"] = _run("sysctl", "-n", "machdep.cpu.brand_string")
        ram = int(_run("sysctl", "-n", "hw.memsize") or 0) / 2**30
        cores = re.search(r"Total Number of Cores: (\d+)", _run("system_profiler", "SPDisplaysDataType"))
        d["gpu"] = f"{d['cpu']} GPU" + (f", {cores[1]} cores" if cores else "") + " (shares system memory)"
        vram = ram * .72
    else:
        try:
            ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
        except (ValueError, AttributeError):
            ram = int(re.sub(r"\D", "", _run("powershell", "-Command", "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory")) or 0) / 2**30
        nv = _run("nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits")
        if nv:
            name, mem = nv.splitlines()[0].rsplit(",", 1); d["gpu"], vram = name.strip(), int(mem) / 1024
    d["ram_gb"], d["gpu_memory_gb"] = round(ram), round(vram)
    d["free_disk_gb"] = round(shutil.disk_usage(Path.home()).free / 1e9)
    d["tools"] = {n: (_run(*c).splitlines() or ["not installed"])[0][:70] for n, c in {
        "python": ("python3", "--version"), "node": ("node", "--version"), "git": ("git", "--version"), "ffmpeg": ("ffmpeg", "-version"),
        "docker": ("docker", "--version"), "ollama": ("ollama", "--version")}.items()}
    spots = [Path.home() / p for p in ("ComfyUI", "Documents/ComfyUI", "ai/ComfyUI", "Desktop/ComfyUI")] + [Path("/Applications/ComfyUI.app")]
    d["comfyui"] = [str(p) for p in spots if p.exists()]
    d["models"] = sorted({f"{f.name} ({f.stat().st_size / 1e9:.1f} GB)" for p in spots if (p / "models").is_dir() for f in (p / "models").rglob("*.safetensors")})[:60]
    d["credentials_present"] = [k for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN") if os.environ.get(k)]
    d["verdict"] = verdict(sysname, ram, vram, d["free_disk_gb"])
    return d


def verdict(sysname, ram, vram, disk):
    out = []
    mac = sysname == "Darwin"
    if vram < 8 and not mac:
        out.append("No suitable graphics memory: realistic video cannot be made here. Free alternative: use a Mac with 24 GB or more, or a PC with an 8 GB or larger NVIDIA card. Previz still works for private tests.")
    elif mac and ram < 24:
        out.append("Below 24 GB of memory: the stock video model will swap to disk and may fail. Use quantised builds, close other apps and expect very few videos.")
    elif mac:
        out.append("Can run the 5B video model. Published reference: 41 frames at 720p took about 15 minutes on a 64 GB Mac, which is hours per finished film.")
    else:
        out.append("Can run the 5B video model with offloading.")
    out.append("Character editing model: " + ("fits" if (ram if mac else vram) >= 48 else "the full file does not fit. Use a quantised build, or set keyframe_mode to \"prompt\" and rely on the face check to reject mismatches."))
    out.append(f"Disk: {'enough' if disk > 130 else 'tight: the full model set is about 90 GB, plus work files'} ({disk} GB free).")
    out.append("Ten films a day is not promised. After three real renders the dashboard shows the measured daily capacity.")
    return out


def write_report():
    d = audit()
    p = folder("reports") / "hardware.md"
    lines = ["# Hardware report", ""] + [f"- **{k.replace('_', ' ')}**: {v}" for k, v in d.items() if k not in ("tools", "verdict", "models")]
    lines += ["", "## Tools"] + [f"- {k}: {v}" for k, v in d["tools"].items()] + ["", "## Existing models"] + ([f"- {m}" for m in d["models"]] or ["- none found"]) + ["", "## What this means"] + [f"- {v}" for v in d["verdict"]]
    p.write_text("\n".join(lines) + "\n")
    (home() / "reports/hardware.json").write_text(json.dumps(d, indent=1))
    return p, d
