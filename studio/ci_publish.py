#!/usr/bin/env python3
"""Run by GitHub Actions: publishes one rendered Reel to Instagram and the linked Facebook Page with the repository's token.
`ci_publish.py <episode-id>`. Skips a platform that already shows the same caption opening, so a re-run never double posts."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

import daily

PAGE_ID = json.loads((daily.ROOT.parent / "config/settings.json").read_text()).get("facebook_page_id")


# Instagram sometimes refuses a file without saying why, so a few encodings are tried. Nothing is public until publish.
BASE = ["-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", "30", "-g", "60",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", "-map_metadata", "-1"]
VARIANTS = {"as rendered": None,
            "4 Mbps": [*BASE, "-crf", "23", "-maxrate", "4M", "-bufsize", "8M"],
            "720p 3 Mbps": ["-vf", "scale=720:1280", *BASE, "-crf", "23", "-maxrate", "3M", "-bufsize", "6M"],
            "720p, first 59 s": ["-vf", "scale=720:1280", *BASE, "-crf", "23", "-maxrate", "3M", "-t", "59"]}


def instagram(ep, video, state, ig):
    for name, args in VARIANTS.items():
        file = video
        if args:
            file = Path(tempfile.mkdtemp()) / "v.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), *args, str(file)], check=True)
        try:
            media = daily.publish_episode(ep, file, {}, state, ig=ig)
            print(f"::notice::Instagram accepted the encoding: {name}")
            return media
        except daily.Fatal as e:
            if ep["id"] in state["uncertain"]:
                raise
            print(f"::warning::Instagram refused '{name}': {e}")
    raise daily.Fatal("every encoding was refused")


def main(ep_id, only=("ig", "fb")):
    ig_id, token = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
    ep = json.loads((daily.CONTENT / f"{ep_id}.json").read_text())
    video = daily.OUT / f"{ep_id}.mp4"
    hook = daily.caption(ep).split("\n")[0]
    base, auth = f"https://graph.facebook.com/{daily.API}", {"Authorization": f"Bearer {token}"}
    daily.STATE = Path(tempfile.mkdtemp()) / "state.json"
    state, failed = daily.load_state(), False

    try:
        if "ig" not in only:
            raise StopIteration
        recent = daily.http("GET", f"{base}/{ig_id}/media", headers=auth, params={"fields": "caption,permalink", "limit": 50})["data"]
        old = next((m for m in recent if hook in m.get("caption", "")), None)
        if old:
            print(f"Instagram: already posted {old.get('permalink')}")
        else:
            media = instagram(ep, video, state, daily.Instagram(ig_id, token))
            link = daily.http("GET", f"{base}/{media}", headers=auth, params={"fields": "permalink"}).get("permalink")
            print(f"::notice::Instagram posted: {link}")
    except StopIteration:
        pass
    except Exception as e:
        failed = True
        print(f"::error::Instagram: {e}")

    if "fb" not in only:
        return 1 if failed else 0
    try:
        fields = {"fields": "id,access_token,instagram_business_account", "limit": 50}
        pages = daily.http("GET", f"{base}/me/accounts", headers=auth, params=fields).get("data", [])
        page = next((p for p in pages if str((p.get("instagram_business_account") or {}).get("id")) == ig_id), None)
        if not page:
            page = daily.http("GET", f"{base}/{PAGE_ID}", headers=auth, params={"fields": fields["fields"]})
            if str((page.get("instagram_business_account") or {}).get("id")) != ig_id:
                raise daily.Fatal("the Page in settings is not linked to this Instagram account")
        pauth = {"Authorization": f"Bearer {page['access_token']}"}
        reels = daily.http("GET", f"{base}/{page['id']}/video_reels", headers=pauth, params={"fields": "description", "limit": 50})["data"]
        if any(hook in r.get("description", "") for r in reels):
            print("Facebook: already posted")
        else:
            vid = daily.publish_facebook(ep, video, state, daily.Facebook(page["id"], page["access_token"]))
            print(f"::notice::Facebook posted: https://www.facebook.com/reel/{vid}")
    except Exception as e:
        failed = True
        print(f"::error::Facebook: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:] or ("ig", "fb")))
