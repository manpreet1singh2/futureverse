"""Paths, settings and secrets. Secrets come only from the environment or a private .env."""
import json, os, stat
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_KEYS = ("FUTUREVERSE_ADMIN_PASSWORD", "IG_ACCESS_TOKEN", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "KAGGLE_KEY")


def load_env(path=None):
    path = Path(path or ROOT / ".env")
    if not path.exists():
        return
    if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise PermissionError(f"{path.name} is readable by other users. Run: chmod 600 {path}")
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def git_identity():
    """On GitHub the jobs commit their results and then rebase on main. The rebase needs a name, or it stops with 'empty ident name' and the results are lost."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        import subprocess
        for k, v in (("user.name", "github-actions[bot]"), ("user.email", "41898282+github-actions[bot]@users.noreply.github.com")):
            subprocess.run(["git", "-C", str(ROOT), "config", k, v], check=False)


def home():
    return Path(os.environ.get("FUTUREVERSE_HOME") or ROOT / "data").expanduser()


def folder(name):
    p = home() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def settings():
    base = json.loads((ROOT / "config/settings.json").read_text())
    local = home() / "settings.local.json"
    if local.exists():
        for k, v in json.loads(local.read_text()).items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                for k2, v2 in v.items():
                    if isinstance(v2, dict) and isinstance(base[k].get(k2), dict):
                        base[k][k2].update(v2)
                    else:
                        base[k][k2] = v2
            else:
                base[k] = v
    return base


def save_local(patch):
    p = home() / "settings.local.json"
    home().mkdir(parents=True, exist_ok=True)
    cur = json.loads(p.read_text()) if p.exists() else {}
    for k, v in patch.items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                slot = cur.setdefault(k, {})
                slot[k2] = {**slot.get(k2, {}), **v2} if isinstance(v2, dict) else v2
        else:
            cur[k] = v
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=2))
    tmp.replace(p)
