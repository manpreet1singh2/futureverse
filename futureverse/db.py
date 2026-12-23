"""SQLite state. Every publishing-state change is a transaction."""
import json, sqlite3, time, uuid
from contextlib import contextmanager
from .config import home
from .security import mask

SCHEMA = """
CREATE TABLE IF NOT EXISTS reels(
  id TEXT PRIMARY KEY, episode_no INTEGER UNIQUE, title TEXT, category TEXT, story TEXT NOT NULL,
  fingerprint TEXT, status TEXT NOT NULL DEFAULT 'draft', backend TEXT, video_path TEXT, cover_path TEXT,
  video_sha TEXT UNIQUE, caption TEXT, score REAL, quality TEXT, retries INTEGER DEFAULT 0,
  is_test INTEGER DEFAULT 0, created REAL, updated REAL, rendered REAL);
CREATE UNIQUE INDEX IF NOT EXISTS one_title ON reels(title) WHERE is_test=0;
CREATE TABLE IF NOT EXISTS scenes(
  reel_id TEXT, idx INTEGER, spec TEXT, clip_path TEXT, seed INTEGER, attempts INTEGER DEFAULT 0,
  identity REAL, clip_sha TEXT, status TEXT DEFAULT 'pending', PRIMARY KEY(reel_id, idx));
CREATE TABLE IF NOT EXISTS publications(
  id TEXT PRIMARY KEY, reel_id TEXT NOT NULL, platform TEXT NOT NULL, state TEXT NOT NULL,
  remote_id TEXT, media_id TEXT, permalink TEXT, attempts INTEGER DEFAULT 0, not_before REAL DEFAULT 0,
  error TEXT, created REAL, updated REAL, published REAL, UNIQUE(reel_id, platform));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts REAL, level TEXT, area TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS spend(id INTEGER PRIMARY KEY, ts REAL, provider TEXT, amount_inr REAL, note TEXT);
CREATE TABLE IF NOT EXISTS external_calls(id INTEGER PRIMARY KEY, ts REAL, provider TEXT, action TEXT, allowed INTEGER, reason TEXT);
CREATE TABLE IF NOT EXISTS metrics(reel_id TEXT, platform TEXT, ts REAL, data TEXT, PRIMARY KEY(reel_id, platform, ts));
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
"""


def connect():
    home().mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(home() / "futureverse.db", timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=FULL")
    c.executescript(SCHEMA)
    return c


@contextmanager
def tx():
    c = connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except BaseException:
        if c.in_transaction:
            c.execute("ROLLBACK")
        raise
    finally:
        c.close()


def rows(sql, *a):
    c = connect()
    try:
        return [dict(r) for r in c.execute(sql, a)]
    finally:
        c.close()


def one(sql, *a):
    r = rows(sql, *a)
    return r[0] if r else None


def run(sql, *a):
    with tx() as c:
        return c.execute(sql, a).rowcount


def event(level, area, message):
    run("INSERT INTO events(ts,level,area,message) VALUES(?,?,?,?)", time.time(), level, area, mask(message)[:2000])


def get(key, default=None):
    r = one("SELECT value FROM kv WHERE key=?", key)
    return json.loads(r["value"]) if r else default


def put(key, value):
    run("INSERT INTO kv VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, json.dumps(value))


def add_reel(story, fingerprint, caption, is_test=False):
    rid, now = "FV-" + uuid.uuid4().hex[:10], time.time()
    with tx() as c:
        # Test films are numbered -1, -2, ... so they never use up a real episode.
        n = c.execute("SELECT MIN(COALESCE(MIN(episode_no),0),0)-1 FROM reels" if is_test else "SELECT MAX(COALESCE(MAX(episode_no),0),0)+1 FROM reels").fetchone()[0]
        story = {**story, "episode": n}
        c.execute("INSERT INTO reels(id,episode_no,title,category,story,fingerprint,caption,is_test,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (rid, n, story["title"], story["category"], json.dumps(story), json.dumps(fingerprint), caption, int(is_test), now, now))
        for i, s in enumerate(story["scenes"]):
            c.execute("INSERT INTO scenes(reel_id,idx,spec) VALUES(?,?,?)", (rid, i, json.dumps(s)))
    return rid


def set_reel(rid, **kw):
    kw["updated"] = time.time()
    run(f"UPDATE reels SET {','.join(k + '=?' for k in kw)} WHERE id=?", *kw.values(), rid)
