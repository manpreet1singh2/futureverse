"""YouTube Shorts through the official Data API with OAuth and resumable upload."""
import base64, hashlib, http.server, os, secrets, time, urllib.parse, webbrowser
from pathlib import Path
from .config import settings
from .net import ApiError, request

API = "https://www.googleapis.com/youtube/v3"
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/yt-analytics.readonly"
_token = {"value": None, "exp": 0}


def access_token():
    if _token["value"] and _token["exp"] > time.time() + 60:
        return _token["value"]
    e = {k: os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")}
    if not all(e.values()):
        raise ApiError("YouTube is not authorised: run `python -m futureverse youtube-auth`", definite=True)
    r = request("POST", "https://oauth2.googleapis.com/token", action="token", form={
        "client_id": e["YT_CLIENT_ID"], "client_secret": e["YT_CLIENT_SECRET"],
        "refresh_token": e["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"})[0]
    _token.update(value=r["access_token"], exp=time.time() + r["expires_in"])
    return _token["value"]


def _h():
    return {"Authorization": f"Bearer {access_token()}"}


def account():
    r = request("GET", f"{API}/channels", params={"part": "snippet", "mine": "true"}, headers=_h(), action="account")[0]
    if not r.get("items"):
        raise ApiError("This Google account has no YouTube channel", definite=True)
    return {"username": r["items"][0]["snippet"]["title"]}


def start_session(video, title, description, tags):
    """Open an upload session. No video exists until every byte has been received."""
    size = Path(video).stat().st_size
    body = {"snippet": {"title": title[:100], "description": description[:4900], "tags": tags[:15], "categoryId": "1"},
            "status": {"privacyStatus": settings()["platforms"]["youtube"]["visibility"],
                       "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    _, _, hd = request("POST", "https://www.googleapis.com/upload/youtube/v3/videos",
                       params={"uploadType": "resumable", "part": "snippet,status"}, body=body, action="start upload",
                       headers={**_h(), "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"})
    loc = {k.lower(): v for k, v in hd.items()}.get("location")
    if not loc:
        raise ApiError("YouTube did not open an upload session", definite=True)
    return loc


def send(session, video):
    data = Path(video).read_bytes()
    r, st, _ = request("PUT", session, data=data, headers={**_h(), "Content-Type": "video/mp4"}, timeout=1800, action="upload video")
    if not r.get("id"):
        raise ApiError(f"YouTube returned no video ID (HTTP {st})")
    return r["id"], r.get("status", {}).get("privacyStatus")


def session_result(session, size):
    """Ask what happened to an interrupted upload: a video ID, 'incomplete', or None if unknown."""
    try:
        r, st, _ = request("PUT", session, data=b"", headers={**_h(), "Content-Range": f"bytes */{size}"}, action="check upload")
    except ApiError:
        return None
    return "incomplete" if st == 308 else r.get("id")


def insights(video_id):
    r = request("GET", "https://youtubeanalytics.googleapis.com/v2/reports", headers=_h(), action="analytics", params={
        "ids": "channel==MINE", "startDate": "2025-01-01", "endDate": time.strftime("%Y-%m-%d"),
        "metrics": "views,estimatedMinutesWatched,averageViewPercentage,likes,comments,shares,subscribersGained",
        "filters": f"video=={video_id}"})[0]
    names = [c["name"] for c in r.get("columnHeaders", [])]
    return dict(zip(names, r["rows"][0])) if r.get("rows") else {}


def authorise():
    """Local OAuth (PKCE + state). The user signs in to Google in their own browser."""
    cid, sec = os.environ.get("YT_CLIENT_ID"), os.environ.get("YT_CLIENT_SECRET")
    if not (cid and sec):
        raise SystemExit("Put YT_CLIENT_ID and YT_CLIENT_SECRET in .env first (docs/YOUTUBE.md).")
    state, verifier, got = secrets.token_urlsafe(24), secrets.token_urlsafe(64), {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.update(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            self.send_response(200); self.end_headers()
            self.wfile.write(b"FUTUREVERSE: done. You can close this tab.")

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_port}"
    chal = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES, "state": state,
        "access_type": "offline", "prompt": "consent", "code_challenge": chal, "code_challenge_method": "S256"})
    print("Sign in and approve in your browser.")
    webbrowser.open(url) or print(url)
    while "state" not in got:
        srv.handle_request()
    if got["state"] != state or "code" not in got:
        raise SystemExit("Authorisation was refused or did not match this request.")
    r = request("POST", "https://oauth2.googleapis.com/token", action="token", form={
        "client_id": cid, "client_secret": sec, "code": got["code"], "code_verifier": verifier,
        "redirect_uri": redirect, "grant_type": "authorization_code"})[0]
    from .config import ROOT
    env = ROOT / ".env"
    lines = [l for l in (env.read_text().splitlines() if env.exists() else []) if not l.startswith("YT_REFRESH_TOKEN=")]
    fd = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines + [f"YT_REFRESH_TOKEN={r['refresh_token']}"]) + "\n")
    os.chmod(env, 0o600)
    print("Saved to .env. The token was not printed.")
