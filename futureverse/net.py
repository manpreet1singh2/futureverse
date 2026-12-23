"""The only way out to the network. Every request passes the cost guard first."""
import json, urllib.error, urllib.parse, urllib.request
from . import costguard
from .security import mask


class ApiError(RuntimeError):
    """definite=True means the server answered and refused; False means the outcome is unknown."""
    def __init__(self, message, status=0, body=None, definite=False):
        super().__init__(mask(message))
        self.status, self.body, self.definite = status, body or {}, definite


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None  # a redirect could leave the verified-free list


_opener = urllib.request.build_opener(_NoRedirect)


def request(method, url, params=None, form=None, body=None, data=None, headers=None, timeout=60, action="call", raw=False):
    costguard.check(url, action)
    headers = dict(headers or {})
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json; charset=UTF-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _opener.open(req, timeout=timeout) as r:
            content, status, hd = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        content, status, hd = e.read(), e.code, dict(e.headers)
        if status == 308:  # YouTube "resume incomplete"
            return {}, status, hd
        try:
            parsed = json.loads(content)
        except ValueError:
            parsed = {"raw": content[:500].decode("utf8", "replace")}
        raise ApiError(f"HTTP {status}: {parsed}", status, parsed, definite=status < 500) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise ApiError(f"Network problem: {e}") from None
    if raw:
        return content, status, hd
    try:
        return (json.loads(content) if content else {}), status, hd
    except ValueError:
        return {"raw": content[:500].decode("utf8", "replace")}, status, hd
