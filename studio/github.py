"""Delivery through GitHub: the Mac pushes one video to the `publish` branch, and the studio-publish workflow posts it
with the repository's own Instagram secret. The GitHub token is read from the macOS Keychain and never written to a file."""
import json, os, shutil, subprocess, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = "manpreet1singh2/futureverse"
FILES = ["studio/daily.py", "studio/github.py", "studio/ci_publish.py", "config/settings.json", ".github/workflows/studio-publish.yml"]


def token():
    r = subprocess.run(["security", "find-generic-password", "-s", "futureverse-github", "-w"], capture_output=True, text=True)
    if r.returncode or not r.stdout.strip():
        raise RuntimeError("no GitHub token in the Keychain (service futureverse-github)")
    return r.stdout.strip()


def api(path, tok):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", headers={"Authorization": f"Bearer {tok}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def push(ep_id, video, platforms, tok):
    """A fresh single commit each time, so old videos never pile up in the repository. Returns the commit id."""
    helper = '!f() { test "$1" = get && echo username=x-access-token && echo "password=$GH_T"; }; f'
    env = {**os.environ, "GH_T": tok, "GIT_TERMINAL_PROMPT": "0"}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for rel in [*FILES, f"studio/content/{ep_id}.json"]:
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT.parent / rel, d / rel)
        (d / "studio/out").mkdir()
        shutil.copy(video, d / f"studio/out/{ep_id}.mp4")
        (d / "studio/publish.txt").write_text(f"{ep_id} {' '.join(platforms)}\n")

        def git(*args):
            r = subprocess.run(["git", "-C", tmp, "-c", "credential.helper=", "-c", f"credential.helper={helper}",
                                "-c", "user.name=FutureVerse", "-c", "user.email=132709448+manpreet1singh2@users.noreply.github.com",
                                *args], capture_output=True, text=True, env=env, timeout=900)
            if r.returncode:
                raise RuntimeError(f"git {args[0]} failed: {r.stderr.strip()[-300:]}")
            return r.stdout.strip()
        git("init", "-q", "-b", "publish")
        git("add", "-A")
        git("commit", "-qm", f"Publish {ep_id}")
        git("push", "-qf", f"https://github.com/{REPO}.git", "publish")
        return git("rev-parse", "HEAD")


def publish(ep_id, video, platforms, tries=60, pause=20, sleep=time.sleep):
    """{platform: link} for every platform the workflow confirmed. Missing ones are tried again by a later run,
    and the workflow skips anything the account already shows."""
    tok = token()
    sha = push(ep_id, video, platforms, tok)
    for _ in range(tries):
        sleep(pause)
        try:
            runs = api(f"actions/runs?head_sha={sha}", tok).get("workflow_runs", [])
            if runs and runs[0]["status"] == "completed":
                done = {}
                for job in api(f"actions/runs/{runs[0]['id']}/jobs", tok)["jobs"]:
                    for note in api(f"check-runs/{job['id']}/annotations", tok):
                        words = note["message"].split()
                        if words[:1] == ["DONE"]:
                            done[words[1]] = words[2] if len(words) > 2 else ""
                        else:
                            print(f"GitHub {note['annotation_level']}: {note['message'][:300]}")
                return done
        except OSError as e:
            print(f"waiting for GitHub ({e})")
    raise RuntimeError("GitHub did not finish in time")
