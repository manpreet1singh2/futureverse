# Posting from GitHub (storyboard films)

`post.yml` runs on GitHub's own free runner and keeps itself going: after each run it sleeps until the next post is due and then starts itself again, so it does not depend on GitHub's timer. An hourly timer restarts it if it ever stops. When a post is due it renders the next episode as a storyboard film (Hindi audio, English subtitles), checks it and publishes it to Instagram. Your computer can be off.

- **Switch:** repository variable `FUTUREVERSE_CLOUD`. `on` posts, anything else stops it. This is the emergency stop. To stop at once, also cancel the running *Post next Reel* run.
- **Account:** repository variable `IG_USER_ID`. **Token:** repository secret `IG_ACCESS_TOKEN`, which only you enter.
- **No duplicates:** each run reads the account's recent posts and skips episodes already there.
- **Pace:** one post an hour (`cloud_posts_per_24h` in `config/settings.json`, 24 a day). Instagram allows 100 API posts a day; a new account posting this often can still be limited by Instagram as spam.
- **Only one at a time:** a run that finds an older run still going stops at once. So *Run workflow* does nothing while the chain is alive; that is intended.
- **New stories:** fifty episodes are hand-written in `scripts/`. More are written automatically only if you put a key for a free AI service in the repository secrets: `GEMINI_API_KEY` (Google AI Studio, tried first), `GROQ_API_KEY`, `OPENROUTER_API_KEY`. `write.yml` then runs after every post; when fewer than 48 episodes are waiting it asks for up to six new ones, with Hindi lines. A story that fails the checks or resembles an earlier one is thrown away; the rest go to `content/episodes_auto.json`. Nobody reads them before they are posted; delete an entry from that file to drop it. Without a key nothing happens and posting ends when the episodes run out.
- **Keep those keys free:** never switch on billing for the Google project, add a payment method at Groq, or buy OpenRouter credits. With billing on, the same key is charged. These free tiers can be withdrawn by the provider at any time; GitHub's own (GitHub Models) was retired in 2026.
- **It stops by itself** when no unposted episode is left. Fifty episodes last about two days at this pace.
- **Risk:** a runner that mostly sleeps is in use almost all day. That is free on a public repository, but GitHub may treat it as misuse and switch Actions off for the repository. Setting `cron` only and removing the last step of `post.yml` returns to timer-only posting.
- **These are storyboards, not realistic video.** Realistic footage still needs ComfyUI on your computer.
- **Cost:** the repository is public, so GitHub Actions minutes are free and unlimited. GitHub pauses scheduled workflows after 60 days without any change to the repository.
