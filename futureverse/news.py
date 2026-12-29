"""Real AI and robotics news from public RSS feeds. No key, read only.

A news Reel may state only what the feed itself says, and its caption names the source. Nothing violent, political or sexual is used."""
import html, re, time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from . import costguard
from .net import ApiError, request

FEEDS = {"TechCrunch": "https://techcrunch.com/category/artificial-intelligence/feed/",
         "IEEE Spectrum": "https://spectrum.ieee.org/feeds/topic/robotics.rss",
         "The Robot Report": "https://www.therobotreport.com/feed/",
         "MIT News": "https://news.mit.edu/rss/topic/artificial-intelligence2",
         "ScienceDaily": "https://www.sciencedaily.com/rss/computers_math/robotics.xml"}
AGENT = {"User-Agent": "futureverse-news/1.0 (+https://github.com/manpreet1singh2/futureverse)"}
MAX_AGE = 3 * 86400
TOPIC = re.compile(r"\b(ai|a\.i\.|artificial intelligence|robot\w*|humanoids?|chatbots?|chatgpt|openai|anthropic|gemini|deepmind|neural|machine learning|autonomous|self-driving|robotaxis?|drones?|agents?|llms?)\b", re.I)
AVOID = re.compile(r"\b(wars?|kill\w*|dead|deaths?|dies|died|murder\w*|shoot\w*|rape\w*|suicid\w*|self-harm|elections?|trump|biden|modi|putin|republicans?|democrats?|israel\w*|gaza|ukrain\w*|taiwan|north korea\w*|iran\w*|russia\w*|hamas|"
                   r"terror\w*|porn\w*|nsfw|nud\w+|sexual\w*|child abuse|abus\w*|nazi\w*|bomb\w*|weapons?|arrest\w*|lawsuits?|sues?|sued)\b", re.I)
DULL = re.compile(r"\b(raises|funding|series [a-e]|valuation|webinar|call for|podcast|deals?|best|top \d+|year in review|popular|video friday|how to|sponsored|ipo|stocks?|discount|newsletter)\b", re.I)
SHOCK = re.compile(r"\b(first|warns?|warning|bann?ed|bans?|replac\w*|jobs?|layoffs?|secret\w*|hack\w*|leak\w*|lied|lies|lying|refus\w*|escap\w*|cheat\w*|beats?|outperform\w*|surpass\w*|humanoids?|without human\w*|"
                   r"danger\w*|risk\w*|fake\w*|deepfake\w*|scam\w*|surpris\w*|unexpected\w*|breakthrough|never|record|abandon\w*|fail\w*|wrong|brain\w*|shock\w*|alarm\w*|rogue|deceiv\w*|manipulat\w*)\b", re.I)


def plain(text, limit=900):
    t = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0]


def parse(raw, source):
    """Items of one RSS feed. An item without a date or a link is skipped: its age or its source could not be shown."""
    out = []
    for i in ET.fromstring(raw).iter("item"):
        link = (i.findtext("link") or "").strip()
        try:
            when = parsedate_to_datetime((i.findtext("pubDate") or "").strip()).timestamp()
        except (ValueError, TypeError, AttributeError):
            continue
        if link.startswith("https://"):
            out.append({"source": source, "title": plain(i.findtext("title"), 200), "summary": plain(i.findtext("description")), "url": link, "published": when})
    return out


def score(item):
    text = item["title"] + " " + item["summary"][:300]
    return 2 * len(set(m.lower() for m in SHOCK.findall(item["title"]))) + len(set(m.lower() for m in SHOCK.findall(text))) - 4 * bool(DULL.search(item["title"]))


def good(item, now):
    text = item["title"] + " " + item["summary"]
    return (0 <= now - item["published"] + 3600 <= MAX_AGE and len(item["summary"]) >= 60 and TOPIC.search(item["title"] + " " + item["summary"][:300]) and not AVOID.search(text))


def headlines(used=(), now=None):
    """Fresh, suitable news, the most striking first. A feed that does not answer is skipped. Never raises."""
    now, out = now or time.time(), []
    for source, url in FEEDS.items():
        try:
            out += [i for i in parse(request("GET", url, headers=AGENT, timeout=30, action="news feed", raw=True)[0], source) if good(i, now)]
        except (ApiError, costguard.CostBlocked, ET.ParseError, OSError, ValueError) as err:
            print(f"::warning::No news from {source}: {err}"[:240], flush=True)
    out = [i for i in out if i["url"] not in used]
    return sorted(out, key=lambda i: (score(i), i["published"]), reverse=True)
