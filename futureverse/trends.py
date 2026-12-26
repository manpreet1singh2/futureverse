"""Today's trending ideas from free public sources, used only as a spark for original fiction.

Two keyless, read-only sources: the Hacker News front page (technology and science) and Google Trends for India (RSS).
Both go through the cost guard like every other call. If a source does not answer, the writer simply carries on without a topic."""
import random, re
import xml.etree.ElementTree as ET
from . import costguard
from .net import ApiError, request

HN = "https://hn.algolia.com/api/v1/search"
GOOGLE = "https://trends.google.com/trending/rss"
AGENT = {"User-Agent": "futureverse-trends/1.0 (+https://github.com/manpreet1singh2/futureverse)"}
# Nothing violent, political, medical, sexual or legal is turned into entertainment.
AVOID = re.compile(r"\b(war|wars|kill\w*|dead|death|dies|died|attack\w*|shoot\w*|murder\w*|rape\w*|suicide|elect\w*|trump|biden|modi|putin|israel|gaza|ukrain\w*|hamas|terror\w*|"
                   r"lawsuit|sues?|sued|arrest\w*|porn\w*|nsfw|covid|vaccin\w*|cancer|crash\w*|hostage\w*|bomb\w*|nazi\w*|abus\w*|layoffs?)\b", re.I)
WANT = re.compile(r"\b(ai|a\.i\.|robot\w*|humanoid|space\w*|moon|lunar|mars|nasa|isro|rocket\w*|satellite\w*|orbit\w*|asteroid\w*|planet\w*|telescope\w*|quantum|battery|batteries|solar|fusion|"
                  r"energy|ocean\w*|brain\w*|neural|neuro\w*|chip\w*|drone\w*|autonomous|self-driving|automat\w*|translat\w*|language model\w*|memory|climate|desert|water|internet|simulation|"
                  r"clone\w*|genom\w*|dna|exoskeleton|3d[- ]print\w*)\b", re.I)


def clean(title):
    t = re.sub(r"^(show|ask|tell) hn:\s*", "", title or "", flags=re.I)
    t = re.sub(r"\s+[-|–—]\s+[^-|–—]{2,30}$", "", t)         # a trailing site name
    t = re.sub(r"\s+", " ", t).strip(" \"'")
    return t[:90]


def ok(title):
    return bool(title) and 12 <= len(title) and not AVOID.search(title)


def hacker_news(limit=40):
    r, _, _ = request("GET", HN, params={"tags": "front_page", "hitsPerPage": str(limit)}, headers=AGENT, timeout=30, action="trending tech")
    return [clean(h.get("title")) for h in (r.get("hits") or []) if isinstance(h, dict)]


def google_trends(geo="IN"):
    raw, _, _ = request("GET", GOOGLE, params={"geo": geo}, headers=AGENT, timeout=30, action="trending searches", raw=True)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    return [clean(i.findtext("title")) for i in root.iter("item")]


def topics():
    """Trending ideas that are safe and fit science fiction, best first. Never raises."""
    out = []
    for source, only_tech in ((hacker_news, False), (google_trends, True)):
        try:
            out += [t for t in source() if ok(t) and (not only_tech or WANT.search(t))]
        except (ApiError, costguard.CostBlocked, OSError, ValueError, TypeError) as e:
            print(f"::warning::No trending topics from {source.__name__}: {e}"[:300], flush=True)
    tech = [t for t in out if WANT.search(t)]
    return tech + [t for t in out if t not in tech]


def pick():
    """One trending idea for the next story, or None. Chosen among the first ten so a story is never built on a stale list."""
    found = topics()
    return random.choice(found[:10]) if found else None
