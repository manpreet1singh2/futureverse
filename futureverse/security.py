"""Token masking for everything that reaches a log, the database or the dashboard."""
import logging, os, re
from .config import SECRET_KEYS, folder

PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), re.compile(r"github_pat_\w{20,}"),
    re.compile(r"\bEAA[A-Za-z0-9]{20,}"), re.compile(r"\bIG[A-Za-z0-9_-]{40,}"),
    re.compile(r"\bya29\.[\w-]{10,}"), re.compile(r"\b1//[\w-]{20,}"),
    re.compile(r"(?i)((?:access_token|refresh_token|client_secret|password)[\"']?\s*[=:]\s*[\"']?)[^&\s\"',}]+"),
    re.compile(r"(?i)(authorization:?\s*(?:oauth|bearer)\s+)\S+"),
]


def mask(text):
    text = str(text)
    for k in SECRET_KEYS:
        v = os.environ.get(k)
        if v and len(v) >= 6:
            text = text.replace(v, "[hidden]")
    for p in PATTERNS:
        text = p.sub(lambda m: (m.group(1) if m.groups() else "") + "[hidden]", text)
    return text


class MaskFormatter(logging.Formatter):
    def format(self, record):
        return mask(super().format(record))


def logger():
    log = logging.getLogger("futureverse")
    if not log.handlers:
        log.setLevel(logging.INFO)
        for h in (logging.StreamHandler(), logging.FileHandler(folder("logs") / "futureverse.log")):
            h.setFormatter(MaskFormatter("%(asctime)s %(levelname)s %(message)s"))
            log.addHandler(h)
    return log
