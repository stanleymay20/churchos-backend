"""A small request limit per caller. It lives in this process's memory, so with several
server processes each keeps its own count. Use a shared store before scaling out.

Behind a host's proxy, set FORWARDED_ALLOW_IPS (read by uvicorn) to the proxy's addresses.
Without it every visitor seems to come from the proxy and shares one limit."""
import hashlib
import threading
import time
from collections import OrderedDict

from fastapi import HTTPException, Request

_lock = threading.Lock()
_seen: "OrderedDict[tuple[str, str], tuple[float, int]]" = OrderedDict()
MAX_CALLERS = 20_000


def limit(name: str, times: int, seconds: int, by_account: bool = False):
    def check(request: Request) -> None:
        token = request.headers.get("authorization", "") if by_account else ""
        who = hashlib.sha256(token.encode()).hexdigest() if token else (request.client.host if request.client else "unknown")
        caller = (name, who)
        now = time.monotonic()
        with _lock:
            start, count = _seen.pop(caller, (now, 0))
            if now - start >= seconds:
                start, count = now, 0
            _seen[caller] = (start, count + 1)
            while len(_seen) > MAX_CALLERS:
                _seen.popitem(last=False)
        if count + 1 > times:
            wait = max(1, int(seconds - (now - start)) + 1)
            raise HTTPException(429, "Too many requests. Please wait and try again.", {"Retry-After": str(wait)})

    return check


def reset() -> None:
    with _lock:
        _seen.clear()
