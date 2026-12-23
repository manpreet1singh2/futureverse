# Recovery

| Event | What happens |
|---|---|
| Restart or power cut | Finished scenes are kept. The film continues from the next scene. |
| Missed posting slot | One post goes out, then normal spacing. Never a burst. |
| Crash while uploading | Nothing was public. The upload is repeated after an hour. |
| Crash or timeout while publishing | State becomes *Result unknown*. The platform stops until its API confirms what happened. If it cannot, the dashboard asks you to look and choose. |
| Graphics memory runs out | Memory is freed and the scene is made from shorter pieces. |
| Face does not match | Up to three tries, then a silhouette shot. |
| Render or FFmpeg failure | Two more tries, 30 minutes apart. Then it waits for you in the queue. |
| Less than 15 GB free | Rendering stops. Delete old folders in `data/work`. |
| Expired token | Platform on hold. Authorise again, restart the worker, press *Clear hold*. |
| YouTube quota | Waits for the daily reset (midnight Pacific). |

Back up `data/futureverse.db` and `data/characters`. Restoring an older database can forget recent posts: check both accounts before resuming.
