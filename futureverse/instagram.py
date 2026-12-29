"""Instagram Reels through the official API (Facebook Login for Business, resumable upload from disk)."""
import os, time
from pathlib import Path
from .config import settings
from .net import ApiError, request


def _base():
    return f"https://graph.facebook.com/{settings()['platforms']['instagram']['api_version']}"


def creds():
    u, t = os.environ.get("IG_USER_ID"), os.environ.get("IG_ACCESS_TOKEN")
    if not (u and t):
        raise ApiError("Instagram is not authorised: set IG_USER_ID and IG_ACCESS_TOKEN", definite=True)
    return u, t


def _auth(t):
    return {"Authorization": f"Bearer {t}"}


def _call(method, path, action, **kw):
    _, t = creds()
    return request(method, f"{_base()}/{path}", headers=_auth(t), action=action, **kw)[0]


def account():
    return _call("GET", creds()[0], "account", params={"fields": "username"})


def limit():
    """Live limit from Meta. Its documentation gives both 50 and 100, so the API answer decides."""
    d = _call("GET", f"{creds()[0]}/content_publishing_limit", "limit", params={"fields": "quota_usage,config"})["data"][0]
    return d.get("quota_usage", 0), d.get("config", {}).get("quota_total", 50)


def container(caption):
    """An empty container for one Reel. Nothing is public yet."""
    return _call("POST", f"{creds()[0]}/media", "create container", form={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption, "is_ai_generated": "true",
        "share_to_feed": "true", "thumb_offset": "500"})["id"]


def send(box, video):
    data = Path(video).read_bytes()
    request("POST", f"https://rupload.facebook.com/ig-api-upload/{settings()['platforms']['instagram']['api_version']}/{box}",
            data=data, headers={"Authorization": f"OAuth {creds()[1]}", "offset": "0", "file_size": str(len(data)),
                                "Content-Type": "application/octet-stream"}, timeout=900, action="upload video")


def upload(video, caption):
    """Create and fill a container. Nothing is public yet, so this step is safe to repeat."""
    box = container(caption)
    send(box, video)
    return box


def deliver(video, caption, tries=3, pause=90):
    """Upload the film and wait until Instagram has processed it. Returns the container, ready to publish.
    Instagram's upload server works on the film inside the upload call and often gives up after about 35 seconds with 'ProcessingFailedError',
    although it has the whole file (seen in our own log: refused 36 s after the upload began). So after that answer the container is still watched
    for five minutes, and only if it does not finish is the film sent again, into a new container.
    Nothing is public until publish() is called for one container, so trying again can never post twice."""
    last = None
    for n in range(tries):
        if n:
            print(f"Sending the film again in {pause} s (try {n + 1} of {tries}).", flush=True)
            time.sleep(pause)
        box, failed = container(caption), None
        try:
            send(box, video)
        except ApiError as e:
            if e.definite and "ProcessingFailedError" not in str(e):
                raise                               # a real refusal (token, permission, limit): trying again cannot help
            failed = last = e
            print(f"::warning::The upload server answered: {e}. Checking whether Instagram has the film anyway."[:400], flush=True)
        try:
            wait_ready(box, tries=20 if failed else 10, pause=15 if failed else 30)
            if failed:
                print("Instagram has the film and has processed it. The upload server's answer was a false alarm.", flush=True)
            return box
        except ApiError as e:
            last = e
            print(f"::warning::This upload did not become ready: {e}"[:400], flush=True)
    raise last


def status(container):
    return _call("GET", container, "status", params={"fields": "status_code"})["status_code"]


def wait_ready(container, tries=10, pause=30):
    for _ in range(tries):
        d = _call("GET", container, "status", params={"fields": "status_code,status"})
        s = d["status_code"]
        if s == "FINISHED":
            return
        if s in ("ERROR", "EXPIRED"):
            raise ApiError(f"Instagram could not process the video ({s}: {d.get('status', '')})"[:300], definite=True)
        time.sleep(pause)
    raise ApiError("Instagram is still processing the video", definite=True)


def publish(container):
    return _call("POST", f"{creds()[0]}/media_publish", "publish", form={"creation_id": container}, timeout=180)["id"]


def permalink(media_id):
    return _call("GET", media_id, "permalink", params={"fields": "permalink"}).get("permalink")


def insights(media_id):
    d = _call("GET", f"{media_id}/insights", "insights", params={
        "metric": "views,reach,likes,comments,shares,saved,ig_reels_avg_watch_time"})["data"]
    return {m["name"]: m["values"][0]["value"] for m in d}


def trending(kind="music", search=None):
    """The audio Instagram currently offers to apps (its Audio API, Facebook Login only): trending, or matching a search. Read-only: nothing is attached or posted."""
    d = _call("GET", "ig_audio", "trending audio", params={"audio_type": kind, "user_id": creds()[0], **({"search_query": search} if search else {})})
    return (d.get("audio") or d.get("data") or []) if isinstance(d, dict) else d      # Instagram answers {"audio": [...], "paging": {...}}


if __name__ == "__main__":
    import sys
    from .security import mask
    bad = 0
    for kind, search in (("music", None), ("original_sound", None), ("music", "suspense"), ("music", "cinematic")):
        what = f"{kind} for the search '{search}'" if search else f"trending {kind}"
        try:
            raw = _call("GET", "ig_audio", "trending audio", params={"audio_type": kind, "user_id": creds()[0], **({"search_query": search} if search else {})})
            got = (raw.get("audio") or raw.get("data") or []) if isinstance(raw, dict) else raw
            shape = ", ".join(f"{k}: {type(v).__name__}" for k, v in sorted(raw.items())) if isinstance(raw, dict) else type(raw).__name__
            print(f"## {what}: {len(got)} offered to this app (the answer holds: {shape or 'nothing'})")
            for a in got[:8]:
                who = a.get("display_artist") or a.get("ig_username") or "?"
                print(f"- {a.get('title') or '?'} | {who} | {round((a.get('duration_in_ms') or 0) / 1000)} s | fields: {', '.join(sorted(k for k, v in a.items() if v not in (None, '')))}")
        except ApiError as err:
            bad += 1
            print(mask(f"## {what}: NOT available to this app. Instagram answered: {err}")[:600])
    from . import facebook
    facebook.check()
    sys.exit(1 if bad == 4 else 0)
