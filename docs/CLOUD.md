# Posting from GitHub (storyboard films)

`post.yml` runs every hour on GitHub's own free runner. If a post is due it renders the next episode as a storyboard film (Hindi audio, English subtitles), checks it and publishes it to Instagram. Your computer can be off.

- **Switch:** repository variable `FUTUREVERSE_CLOUD`. `on` posts, anything else stops it. This is the emergency stop.
- **Account:** repository variable `IG_USER_ID`. **Token:** repository secret `IG_ACCESS_TOKEN`, which only you enter.
- **No duplicates:** each run reads the account's recent posts and skips episodes already there.
- **Pace:** with hourly checks and 13 a day configured, a post goes out about every two hours (12 a day).
- **It stops by itself** when every written episode is posted. There are thirty. New stories need the local story model, which does not run on GitHub.
- **These are storyboards, not realistic video.** Realistic footage still needs ComfyUI on your computer.
- **Cost:** an idle check uses about one free minute, a posting run about ten. That is roughly 800 of the 2,000 free minutes a month for a private repository. Keep the Actions budget at $0 so GitHub stops instead of charging.
