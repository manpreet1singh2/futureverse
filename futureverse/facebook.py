"""Cross-post each Reel to the Facebook Page that the Instagram account is linked to (official Graph API, no extra secret).

The Page token is asked from Facebook at run time with the same Instagram token (/me/accounts) and is never printed or stored.
It works only if that token was granted pages_show_list, pages_read_engagement and pages_manage_posts. If not, nothing is posted
and the log says exactly which permission is missing. A Facebook problem can never stop or repeat an Instagram post.
"""
import os
from pathlib import Path
from .config import settings
from .net import ApiError, request
from .security import mask


def _base():
    return f"https://graph.facebook.com/{settings()['platforms']['instagram']['api_version']}"


def _version():
    return settings()["platforms"]["instagram"]["api_version"]


def page():
    """(page_id, page_token, name) of the Page linked to IG_USER_ID, or raises ApiError with a plain reason.

    Tokens made with a chosen set of assets often get an empty /me/accounts list although the Page is granted, so the Page named in
    settings (facebook_page_id) is asked for directly, and its Page token is taken from it."""
    ig, tok = os.environ.get("IG_USER_ID"), os.environ.get("IG_ACCESS_TOKEN")
    if not (ig and tok):
        raise ApiError("The Instagram token or account ID is not set", definite=True)
    auth = {"Authorization": f"Bearer {tok}"}
    d = request("GET", f"{_base()}/me/accounts", headers=auth, action="facebook pages",
                params={"fields": "id,name,access_token,instagram_business_account", "limit": 50})[0]
    for p in d.get("data") or []:
        if str((p.get("instagram_business_account") or {}).get("id")) == str(ig) and p.get("access_token"):
            return p["id"], p["access_token"], p.get("name", "")
    pid = os.environ.get("FB_PAGE_ID") or settings().get("facebook_page_id")
    if not pid:
        raise ApiError("No Facebook Page is linked to this token. Authorise again and tick the Page", definite=True)
    p = request("GET", f"{_base()}/{pid}", headers=auth, action="facebook page",
                params={"fields": "id,name,access_token,instagram_business_account"})[0]
    if str((p.get("instagram_business_account") or {}).get("id")) != str(ig):
        raise ApiError("The Facebook Page in settings is not linked to this Instagram account", definite=True)
    if not p.get("access_token"):
        raise ApiError("Facebook gave no Page token. The token needs pages_manage_posts and full control of the Page", definite=True)
    return p["id"], p["access_token"], p.get("name", "")


def post(video, caption):
    """Publish one Reel on the Page. Returns the Facebook video id."""
    pid, tok, _ = page()
    auth = {"Authorization": f"OAuth {tok}"}
    s = request("POST", f"{_base()}/{pid}/video_reels", form={"upload_phase": "start"}, headers=auth, action="facebook reel start")[0]
    vid = s["video_id"]
    data = Path(video).read_bytes()
    request("POST", f"https://rupload.facebook.com/video-upload/{_version()}/{vid}", data=data, timeout=900, action="facebook reel upload",
            headers={**auth, "offset": "0", "file_size": str(len(data)), "Content-Type": "application/octet-stream"})
    request("POST", f"{_base()}/{pid}/video_reels", headers=auth, timeout=180, action="facebook reel publish",
            form={"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": caption})
    return vid


def cross_post(video, caption):
    """Never raises. Prints one plain line saying what happened."""
    try:
        print(f"Facebook: published as video {post(video, caption)}", flush=True)
        return True
    except (ApiError, OSError, KeyError) as e:
        print(mask(f"::warning::Facebook was not posted (Instagram is not affected): {e}")[:500], flush=True)
        return False


def check():
    """Read-only: say whether the Page can be reached and which permissions the token has."""
    try:
        tok = os.environ["IG_ACCESS_TOKEN"]
        perms = request("GET", f"{_base()}/me/permissions", headers={"Authorization": f"Bearer {tok}"}, action="permissions")[0].get("data", [])
        have = sorted(p["permission"] for p in perms if p.get("status") == "granted")
        print("## Facebook\nPermissions granted to the token:", ", ".join(have) or "none")
        need = [p for p in ("pages_show_list", "pages_read_engagement", "pages_manage_posts") if p not in have]
        print("Missing:", ", ".join(need) or "nothing")
        pid, _, name = page()
        print(f"Page found: {name} ({pid}), linked to the Instagram account and a Page token was granted.")
        print("Facebook posting is ready." if not need else "Facebook posting is NOT ready: permissions are missing.")
    except (ApiError, KeyError) as e:
        print(mask(f"Facebook is NOT ready: {e}")[:600])
