"""Background service. Publishing and rendering run in separate threads, so a long render never delays a post."""
import threading, time
from . import analytics, costguard, db, pipeline, publisher
from .config import settings
from .security import logger


def _loop(name, seconds, job, stop):
    log = logger()
    while not stop.is_set():
        wait = seconds
        try:
            db.put(f"heartbeat:{name}", time.time())
            job()
        except pipeline.Busy:
            pass
        except Exception as e:
            log.error("%s: %s", name, e); db.event("error", name, str(e)); wait = max(seconds, 600)
        stop.wait(wait)


def _publish():
    for p, cfg in settings()["platforms"].items():
        if cfg["enabled"]:
            r = publisher.tick(p)
            if r.startswith(("Published", "Failed", "Result")):
                logger().info("%s: %s", p, r)


def _render():
    if not (db.get("paused") or db.get("emergency_stop")):
        pipeline.produce_next()


def run():
    from .pipeline import one_render
    try:
        with one_render():  # nobody else is rendering, so anything still marked as working was interrupted
            db.run("UPDATE scenes SET status='pending' WHERE status='working'")
    except pipeline.Busy:
        pass
    stop = threading.Event()
    jobs = [("publisher", 30, _publish), ("renderer", 60, _render), ("analytics", 6 * 3600, analytics.collect)]
    ts = [threading.Thread(target=_loop, args=(n, s, j, stop), daemon=True) for n, s, j in jobs]
    [t.start() for t in ts]
    logger().info("Worker started. Recorded expenditure: INR %.2f", costguard.spent())
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop.set()
