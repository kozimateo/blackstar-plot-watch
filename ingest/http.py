"""HTTP for ingest jobs: fixed official endpoints, polite User-Agent, retries with backoff, size cap, transport
injection for tests. Every response that becomes a record is archived (core.archive) so flags can cite it."""
import time

import httpx

from core import config, netsafe

UA = "SuiteDataBot/1.0 (+https://{domain}/about; public-interest research)"


class SourceError(Exception):
    pass


def client(transport=None, headers=None, timeout=30.0, auth=None):
    h = {"User-Agent": UA.format(domain=config.DOMAIN), "Accept": "application/json"}
    h.update(headers or {})
    return httpx.Client(transport=transport, headers=h, timeout=timeout, follow_redirects=True, auth=auth)


def get(c, url, params=None, retries=3, max_bytes=50_000_000, ok=(200,)):
    netsafe.check_url(url)
    last = None
    for attempt in range(retries):
        try:
            r = c.get(url, params=params)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(min(30, 2 ** attempt * float(r.headers.get("retry-after", 1) or 1)))
                continue
            if r.status_code not in ok:
                raise SourceError(f"HTTP {r.status_code} for {url}")
            if len(r.content) > max_bytes:
                raise SourceError(f"response too large for {url}")
            return r
        except httpx.HTTPError as e:
            last = f"{type(e).__name__}: {e}"
            time.sleep(2 ** attempt)
    raise SourceError(last or "failed")
