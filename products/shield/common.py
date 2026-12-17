"""Shared bits for the Shield tools: page loading, a privacy-preserving rate limiter (in memory only, salted
hashes of client IPs, nothing logged or stored)."""
import hashlib
import os
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

PAGES = Path(__file__).parent / "pages"
_SALT = os.urandom(16)


def page(name, **subs):
    html = (PAGES / name).read_text()
    for k, v in subs.items():
        html = html.replace("{{" + k + "}}", v)
    nav = (PAGES / "_nav.html").read_text()
    return HTMLResponse(html.replace("{{nav}}", nav))


class RateLimit:
    def __init__(self, per_minute=20):
        self.n, self.hits = per_minute, defaultdict(deque)

    def __call__(self, request: Request):
        ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0].strip()
        k = hashlib.sha256(_SALT + ip.encode()).hexdigest()[:16]
        q, now = self.hits[k], time.monotonic()
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.n:
            raise HTTPException(429, "Too many checks. Wait a minute and try again.")
        q.append(now)
        if len(self.hits) > 50_000:
            self.hits.clear()
