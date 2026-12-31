#!/usr/bin/env python3
"""The whole daily job on GitHub Actions: `ci_daily.py morning|evening`. Renders, waits for the slot's time, posts.
PUBLISH=off (a manual dry run) only renders. state.json is kept by the workflow on the `studio-state` branch."""
import json, os, sys, time
from datetime import datetime

import daily

PAGE_ID = json.loads((daily.ROOT.parent / "config/settings.json").read_text()).get("facebook_page_id")


def facebook_page(ig_id, token):
    """(page id, page token) of the Facebook Page linked to the Instagram account, asked for with the same token."""
    base, auth = f"https://graph.facebook.com/{daily.API}", {"Authorization": f"Bearer {token}"}
    fields = "id,access_token,instagram_business_account"
    pages = daily.http("GET", f"{base}/me/accounts", headers=auth, params={"fields": fields, "limit": 50}).get("data", [])
    page = next((p for p in pages if str((p.get("instagram_business_account") or {}).get("id")) == ig_id), None)
    page = page or daily.http("GET", f"{base}/{PAGE_ID}", headers=auth, params={"fields": fields})
    if str((page.get("instagram_business_account") or {}).get("id")) != ig_id:
        raise daily.Fatal("the Page in settings is not linked to this Instagram account")
    return page["id"], page["access_token"]


def reconcile(state, slot, ig_id, token):
    """Anything Instagram already shows is marked posted, even if an earlier run died before saving its state."""
    recent = daily.http("GET", f"https://graph.facebook.com/{daily.API}/{ig_id}/media",
                        headers={"Authorization": f"Bearer {token}"}, params={"fields": "caption", "limit": 50})["data"]
    for ep in daily.episodes(slot):
        hook = daily.caption(ep).split("\n")[0]
        if any(hook in m.get("caption", "") for m in recent):
            state["posted"].setdefault(ep["id"], {"seen": True})
            state["uncertain"].pop(ep["id"], None)


def main(slot):
    live = os.environ.get("PUBLISH") == "on"
    state = daily.load_state()
    if live:
        ig_id, token = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
        try:
            os.environ["FB_PAGE_ID"], os.environ["FB_PAGE_TOKEN"] = facebook_page(ig_id, token)
            print(f"::add-mask::{os.environ['FB_PAGE_TOKEN']}")
        except Exception as e:      # Instagram still goes out
            print(f"::warning::Facebook is not reachable: {e}")
        key = daily.slot_key(slot)
        day = state.setdefault("days", {}).get(key, {})
        if day.get("done"):
            print(f"{key} is already posted.")
            return 0
        reconcile(state, slot, ig_id, token)
        daily.save_state(state)
    plats = ["ig", "fb"] if os.environ.get("FB_PAGE_TOKEN") else ["ig"]
    pinned = state.get("days", {}).get(daily.slot_key(slot), {}).get("ep") if live else None
    ep = next((e for e in daily.episodes(slot) if e["id"] == pinned), None) or daily.pick(slot, state, plats, fresh=live)
    if not ep:
        print(f"::error::No {slot} episode left. Add new ones to studio/content.")
        return 1
    daily.ensure_video(ep)
    if not live:
        print(f"Dry run: {ep['id']} rendered, nothing posted.")
        return 0
    due = datetime.now().replace(hour=daily.SLOT_HOUR[slot], minute=0, second=0, microsecond=0)
    wait = (due - datetime.now()).total_seconds()      # TZ is Asia/Kolkata in the workflow
    if 0 < wait < 2 * 3600:
        print(f"Ready. Posting at {due:%H:%M}.", flush=True)
        time.sleep(wait)
    code = daily.main([slot])
    if not os.environ.get("FB_PAGE_TOKEN"):      # Facebook is still owed: leave the slot open for the retry runs
        state = daily.load_state()
        state.get("days", {}).get(daily.slot_key(slot), {}).pop("done", None)
        daily.save_state(state)
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
