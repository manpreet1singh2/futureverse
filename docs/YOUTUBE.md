# Connect YouTube

1. In Google Cloud create a project. **Do not attach a billing account.** Enable *YouTube Data API v3* and *YouTube Analytics API*.
2. Set up the OAuth consent screen and create an OAuth client of type **Desktop app**. While the app is in Testing, Google expires refresh tokens after 7 days.
3. Put `YT_CLIENT_ID` and `YT_CLIENT_SECRET` in `.env`.
4. Run `python -m futureverse youtube-auth` and approve in your browser. The token is saved to `.env` and never shown.
5. Keep visibility on Private for the first upload.

**Uploads stay private until Google audits the project.** This applies to API projects created after 28 July 2020. Apply with the YouTube API Services audit form. If YouTube changes the visibility, the dashboard says so.

Uploads declare synthetic media. Google documents a default of 100 uploads a day per project; this program stops at 10.
