# Posting from GitHub (storyboard films)

`post.yml` checks four times an hour on GitHub's own free runner. If a post is due it renders the next episode as a storyboard film (Hindi audio, English subtitles), checks it and publishes it to Instagram. Your computer can be off.

- **Switch:** repository variable `FUTUREVERSE_CLOUD`. `on` posts, anything else stops it. This is the emergency stop.
- **Account:** repository variable `IG_USER_ID`. **Token:** repository secret `IG_ACCESS_TOKEN`, which only you enter.
- **No duplicates:** each run reads the account's recent posts and skips episodes already there.
- **Pace:** 13 a day is the ceiling. A post goes out about every 105 minutes when GitHub runs every check; GitHub skips some scheduled checks, so the real number can be lower.
- **New stories:** `write.yml` runs three times a day. When fewer than 40 episodes are waiting it asks GitHub Models (free, rate-limited, no key) for new ones, with Hindi lines. A story that fails the checks or resembles an earlier one is thrown away. Accepted stories go to `content/episodes_auto.json`. Nobody reads them before they are posted; delete an entry from that file to drop it.
- **It stops by itself** when no unposted episode is left.
- **These are storyboards, not realistic video.** Realistic footage still needs ComfyUI on your computer.
- **Cost:** the repository is public, so GitHub Actions minutes are free and unlimited. GitHub Models is free within its rate limits; never switch on paid usage for Models. GitHub pauses scheduled workflows after 60 days without any change to the repository; the writer's commits count as changes.
