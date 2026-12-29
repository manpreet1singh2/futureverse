"""Zero-cost protection. Fail closed: a destination that is not listed here is blocked."""
import time
from urllib.parse import urlsplit
from . import db

# host -> (provider, what it costs, daily call ceiling well under the free quota or None)
FREE_HOSTS = {
    "graph.facebook.com": ("instagram", "Free official API", 5000),
    "rupload.facebook.com": ("instagram", "Free official API", 200),
    "www.googleapis.com": ("youtube", "Free quota; excess is refused, never billed", 400),
    "youtubeanalytics.googleapis.com": ("youtube", "Free quota", 400),
    "oauth2.googleapis.com": ("google-oauth", "Free", 1000),
    "generativelanguage.googleapis.com": ("gemini", "Free tier only while billing is off on the key's Google project", 120),
    "api.groq.com": ("groq", "Free plan; excess is refused unless a payment method is added", 120),
    "hn.algolia.com": ("trends", "Free public read-only API, no key", 60),
    "trends.google.com": ("trends", "Free public RSS feed, no key", 60),
    "techcrunch.com": ("news", "Free public RSS feed, no key", 60),
    "spectrum.ieee.org": ("news", "Free public RSS feed, no key", 60),
    "www.therobotreport.com": ("news", "Free public RSS feed, no key", 60),
    "news.mit.edu": ("news", "Free public RSS feed, no key", 60),
    "www.sciencedaily.com": ("news", "Free public RSS feed, no key", 60),
    "openrouter.ai": ("openrouter", "Free models only; excess is refused unless credits are bought", 45),
}
LOCAL = {"127.0.0.1", "localhost", "::1"}


class CostBlocked(RuntimeError):
    pass


def check(url, action="call"):
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    if host in LOCAL:
        return "local"
    entry = FREE_HOSTS.get(host)
    if not entry or u.scheme != "https" or u.port not in (None, 443):
        return _block(host or "unknown", action, "Destination is not on the verified-free list")
    provider, _, ceiling = entry
    if host == "www.googleapis.com" and not u.path.startswith(("/youtube/v3/", "/upload/youtube/v3/")):
        return _block(provider, action, "Only YouTube Data API paths are allowed")
    if spent() > 0:
        return _block(provider, action, "Recorded expenditure is above zero")
    used = db.one("SELECT COUNT(*) n FROM external_calls WHERE provider=? AND allowed=1 AND ts>?", provider, time.time() - 86400)["n"]
    if used >= ceiling:
        return _block(provider, action, f"Daily safety ceiling of {ceiling} calls reached")
    db.run("INSERT INTO external_calls(ts,provider,action,allowed,reason) VALUES(?,?,?,1,'free')", time.time(), provider, action)
    return provider


def _block(provider, action, reason):
    db.run("INSERT INTO external_calls(ts,provider,action,allowed,reason) VALUES(?,?,?,0,?)", time.time(), provider, action, reason)
    db.event("error", "cost", f"Blocked {provider}: {reason}")
    raise CostBlocked(f"{provider}: {reason}")


def spent():
    return db.one("SELECT COALESCE(SUM(amount_inr),0) s FROM spend")["s"]


def report():
    return {"spent_inr": spent(),
            "basis": "Sum of the spend ledger. The app has no way to pay: it only calls listed free endpoints. "
                     "Charges made outside this app are not visible here.",
            "calls_24h": db.rows("SELECT provider, SUM(allowed) allowed, SUM(1-allowed) blocked FROM external_calls WHERE ts>? GROUP BY provider", time.time() - 86400),
            "providers": [{"host": h, "provider": p, "cost": c, "ceiling": n} for h, (p, c, n) in FREE_HOSTS.items()]}
