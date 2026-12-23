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


def upload(video, caption):
    """Create and fill a container. Nothing is public yet, so this step is safe to repeat."""
    uid, tok = creds()
    c = _call("POST", f"{uid}/media", "create container", form={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption, "is_ai_generated": "true"})
    data = Path(video).read_bytes()
    request("POST", f"https://rupload.facebook.com/ig-api-upload/{settings()['platforms']['instagram']['api_version']}/{c['id']}",
            data=data, headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data)),
                                "Content-Type": "application/octet-stream"}, timeout=900, action="upload video")
    return c["id"]


def status(container):
    return _call("GET", container, "status", params={"fields": "status_code"})["status_code"]


def wait_ready(container, tries=10, pause=30):
    for _ in range(tries):
        s = status(container)
        if s == "FINISHED":
            return
        if s in ("ERROR", "EXPIRED"):
            raise ApiError(f"Instagram could not process the video ({s})", definite=True)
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
