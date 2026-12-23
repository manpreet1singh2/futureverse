"""Small FFmpeg helpers. Arguments are always lists, never a shell string."""
import json, subprocess
from fractions import Fraction


def ff(*args, timeout=1800):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *map(str, args)], capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError("FFmpeg failed: " + p.stderr[-600:])
    return p.stderr


def probe(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    if p.returncode:
        raise RuntimeError("Not a readable media file")
    d = json.loads(p.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    return {"duration": float(d["format"]["duration"]), "size": int(d["format"]["size"]), "container": d["format"]["format_name"],
            "video": v and {"codec": v["codec_name"], "w": v["width"], "h": v["height"], "fps": float(Fraction(v["avg_frame_rate"])), "pix": v["pix_fmt"], "duration": float(v.get("duration", 0))},
            "audio": a and {"codec": a["codec_name"], "rate": int(a["sample_rate"]), "duration": float(a.get("duration", 0))}}
