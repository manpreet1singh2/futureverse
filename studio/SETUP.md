# Studio setup: Instagram and Facebook tokens, IDs and account settings

Nothing posts until `PUBLISH=on` is set in `studio/.env`. Run `daily.py morning --dry` first and watch the video.
Meta changes its dashboards often. If a menu name differs, follow the linked docs.

## 1. Prerequisites (one time)

1. Instagram account switched to **Professional** (Business or Creator): Settings and privacy > Account type and tools > Switch to professional account.
2. A **Facebook Page** you manage, linked to that Instagram account: Page > Settings > Linked accounts > Instagram (or Instagram app > Edit profile > Page).
3. A Meta developer account and an app at <https://developers.facebook.com/apps> (type: Business). Add the **Facebook Login for Business** product (or Facebook Login).
4. While the app is in Development mode, only people with a role on the app (you as admin) can use it. That is enough for posting to your own accounts; App Review and Business Verification are needed only to serve other people's accounts.

Docs: [Instagram content publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing), [Facebook Reels publishing](https://developers.facebook.com/documentation/video-api/guides/reels-publishing).

## 2. Permissions to request

Instagram (Facebook Login path): `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`.
Facebook Page Reels: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`. The user must be able to create content on the Page (full control or CREATE_CONTENT task).
Tick the Page and the Instagram account when the permission dialog asks which assets to grant.

## 3. Get the tokens and IDs

Use the Graph API Explorer (<https://developers.facebook.com/tools/explorer>), choose your app, then:

1. **User token:** Generate Access Token with the permissions above. It lasts about 1 hour.
2. **Long-lived user token (about 60 days):**
   `GET /oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=SHORT_TOKEN`
   (run this from your own terminal, never paste the app secret anywhere shared).
3. **Page ID and Page token:** with the long-lived user token, `GET /me/accounts?fields=id,name,access_token,instagram_business_account`.
   - `id` is `FB_PAGE_ID`.
   - `access_token` of that Page is `FB_PAGE_TOKEN`. A Page token derived from a long-lived user token does not expire on a timer (it is invalidated if you change your password, lose the Page role or remove the app).
   - `instagram_business_account.id` is `IG_USER_ID`.
   - If the list is empty, you did not tick the Page in the permission dialog. Authorise again.
   - You can also read the ID directly: `GET /PAGE_ID?fields=instagram_business_account`.
4. **IG_ACCESS_TOKEN:** use the long-lived user token from step 2 (Instagram publishing works with it through the linked Page). It expires after about 60 days. Calendar a reminder at day 50 and repeat steps 1 to 2, then update `.env`. The Page token in step 3 must be re-fetched from the new user token too.

Put them in `studio/.env` (`chmod 600 studio/.env`, never commit it):

```
PUBLISH=on
IG_USER_ID=...
IG_ACCESS_TOKEN=...
FB_PAGE_ID=...
FB_PAGE_TOKEN=...
```

You can run only one platform: leave the other pair empty. A half-filled pair is an error.

## 4. First run checklist

1. `PUBLISH=off`, `python daily.py morning --dry` and review `out/<id>.mp4` (9:16, at least 540x960, 3 to 90 seconds, which Facebook Reels requires).
2. Set `PUBLISH=on` and run one slot by hand before installing any schedule.
3. State is tracked per platform in `studio/state.json`. If a publish call times out, the episode is parked under `uncertain` for that platform and never retried automatically. Check the account, then remove the entry by hand if it really did not post.

## 5. Account settings that help reach

- **Professional account** gives insights, which you need to see what works.
- **AI label:** turn on "AI info" / the AI-generated label when Instagram and Facebook offer it for the post or account (Reels settings). The caption also carries a plain disclosure. Honest labelling avoids penalties and removals for synthetic media. The API upload does not set this label for you; check the first posts in the app.
- **Hashtags:** Instagram now allows at most 5 per post. The caption builder uses 5: two broad, three episode-specific. Do not add more or unrelated tags.
- **Posting times:** the schedule posts at 08:00 and 19:00 local time. Check Insights > Total followers > Most active times after two weeks and move the slots to when your audience is online. Keep the cadence steady (one morning, one evening).
- **First line hook:** the caption opens with the first spoken line; the first 1 to 2 seconds of the video must also show motion or a question.
- **Trial reels:** Instagram's Trial Reels show a Reel to non-followers first, before followers. Turn it on in the app when sharing (Reel share screen > Trial), watch the 24 to 72 hour results, and share the winners to followers. Availability for professional accounts and through the API varies, so use it from the app on a few episodes.
- **Original, watermark-free video:** do not reupload clips with other apps' watermarks. Keep captions on screen (already English burn-in).
- **Replies:** answer comments in the first hour; the caption asks a real question to invite them.
- **Facebook Page:** add a profile photo, cover, and the same bio; turn on Reels for the Page and keep the Instagram link (cross-posting happens here via API, so turn off any duplicate auto-share to avoid double posts).

## 6. Bio text suggestions

Instagram (150 characters max):
```
AI explains tomorrow: robots, tech, risks. 2 new videos daily (Hindi voice, English captions). AI-generated.
```
Facebook Page "About":
```
FutureVerse shows what AI, robots and technology could mean for tomorrow, next year and the next decade, including the risks. Hindi narration with English captions. Two new Reels every day. All videos are AI-generated; predictions are possibilities, not facts.
```
Profile name keywords help search: for example "FutureVerse | AI and Future Tech".

## 7. Not done by this setup

No launchd schedule is installed by this file. When you are ready: `studio/install_schedule.sh install`.
