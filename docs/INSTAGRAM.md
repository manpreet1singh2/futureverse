# Connect Instagram

You do every sign-in, code and approval yourself. Never put a password in this project.

1. Switch the account to Professional (Creator or Business) and link it to a Facebook Page.
2. At developers.facebook.com create a Business app and add Instagram with **Facebook Login for Business**. The direct file upload used here is documented only for that login type.
3. Request `instagram_basic`, `instagram_content_publish`, `pages_read_engagement` and, for statistics, `instagram_manage_insights`. An app used only by its own admins on their own account can normally run without app review; Meta decides.
4. In Business Settings create a System User, assign the Page, Instagram account and app, and generate a token with only those permissions.
5. Put `IG_USER_ID` and `IG_ACCESS_TOKEN` in `.env`.
6. Run `python -m futureverse check-accounts`. It reads the account name and posts nothing.

Every Reel is sent with Meta's `is_ai_generated` label. Meta's documentation gives both 50 and 100 posts per 24 hours, so the program asks the live limit endpoint before each post.

Instagram has no private Reels. The first real publish is public.

Spacing: 13 a day means one Reel about every 111 minutes. Change it in Settings (13, 10 or 5).
