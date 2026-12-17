"""SSRF-safe HTTP fetching, shared by Link Check, the archive and every ingest job.

Rules: http/https only, standard ports only, every hostname resolved once and EVERY address checked; private,
loopback, link-local, CGNAT, multicast, reserved and metadata addresses are refused; production connects to the
vetted IP (pinned, SNI + Host set to the real name, so TLS is still verified); redirects are followed by hand and each
hop is checked again; size caps, timeouts, no cookies, a neutral User-Agent. Page scripts are never executed."""
import ipaddress
import socket
from dataclasses import dataclass, field

import httpx

from core import config

UA = "Mozilla/5.0 (compatible; SuiteCheck/1.0; +https://{domain}/about)"
ALLOWED_PORTS = {80, 443, 8080, 8443}
BLOCKED_NAMES = ("localhost", ".localhost", ".local", ".internal", ".lan", ".home.arpa", ".intranet", ".corp")
_EXTRA_BLOCKED = [ipaddress.ip_network(n) for n in (
    "100.64.0.0/10", "192.0.0.0/24", "192.0.2.0/24", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24",
    "0.0.0.0/8", "240.0.0.0/4", "64:ff9b::/96", "100::/64", "2001:db8::/32", "fec0::/10")]


class BlockedURL(Exception):
    pass


def ip_is_public(ip):
    ip = ipaddress.ip_address(ip)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        return ip_is_public(ip.ipv4_mapped)
    if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
            or ip.is_unspecified or not ip.is_global):
        return False
    return not any(ip in n for n in _EXTRA_BLOCKED)


def check_url(url):
    """Static checks before any DNS lookup. Returns (httpx.URL, host, port)."""
    try:
        u = httpx.URL(url)
    except Exception as e:
        raise BlockedURL(f"unparseable URL: {e}") from e
    if u.scheme not in ("http", "https"):
        raise BlockedURL(f"scheme {u.scheme!r} not allowed")
    host = (u.host or "").lower().rstrip(".")
    if not host:
        raise BlockedURL("no host")
    if u.userinfo:
        raise BlockedURL("credentials in URL")
    port = u.port or (443 if u.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise BlockedURL(f"port {port} not allowed")
    if host in BLOCKED_NAMES or any(host.endswith(s) for s in BLOCKED_NAMES if s.startswith(".")):
        raise BlockedURL(f"internal hostname {host}")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        if not ip_is_public(ip):
            raise BlockedURL(f"non-public address {ip}")
    except ValueError:
        # integer / octal / hex IPv4 tricks ("2130706433", "0x7f.1", "0177.0.0.1")
        if all(p.isdigit() or p.startswith("0x") for p in host.split(".")) and any(c.isdigit() for c in host):
            raise BlockedURL(f"ambiguous numeric host {host}")
    return u, host, port


def resolve_public(host, port, resolver=None):
    """Resolve once; refuse if ANY address is non-public (stops DNS tricks mixing public and private answers)."""
    try:
        return [str(ipaddress.ip_address(host.strip("[]")))]
    except ValueError:
        pass
    resolver = resolver or (lambda h, p: [ai[4][0] for ai in socket.getaddrinfo(h, p, type=socket.SOCK_STREAM)])
    try:
        ips = list(dict.fromkeys(resolver(host, port)))
    except socket.gaierror as e:
        raise BlockedURL(f"does not resolve: {host}") from e
    if not ips:
        raise BlockedURL(f"does not resolve: {host}")
    bad = [ip for ip in ips if not ip_is_public(ip)]
    if bad:
        raise BlockedURL(f"{host} resolves to non-public address {bad[0]}")
    return ips


@dataclass
class Hop:
    url: str
    status: int | None
    ip: str | None
    location: str | None = None


@dataclass
class FetchResult:
    url: str                    # final URL
    status: int | None
    headers: dict
    body: bytes
    truncated: bool
    hops: list = field(default_factory=list)
    ip: str | None = None
    error: str | None = None


def _client(transport=None, timeout=10.0):
    kw = dict(timeout=httpx.Timeout(timeout, connect=min(timeout, 6.0)), follow_redirects=False,
              headers={"User-Agent": UA.format(domain=config.DOMAIN), "Accept": "*/*"})
    if transport is not None:
        kw["transport"] = transport
    else:
        kw["trust_env"] = config.EGRESS == "proxy"
    return httpx.Client(**kw)


def fetch(url, *, max_bytes=2_000_000, timeout=10.0, max_redirects=10, method="GET", transport=None, resolver=None,
          accept=None):
    """Fetch with SSRF protection. `transport`/`resolver` are for tests."""
    hops, cur = [], url
    with _client(transport, timeout) as client:
        for _ in range(max_redirects + 1):
            u, host, port = check_url(cur)
            ips = resolve_public(host, port, resolver) if (transport is None and config.EGRESS == "direct") or resolver \
                else _soft_resolve(host, port)
            ip = ips[0] if ips else None
            headers = {"Accept": accept} if accept else {}
            if transport is None and config.EGRESS == "direct" and ip:
                ip_host = f"[{ip}]" if ":" in ip else ip
                target = u.copy_with(host=ip_host.strip("[]"))
                headers["Host"] = host if port in (80, 443) else f"{host}:{port}"
                ext = {"sni_hostname": host} if u.scheme == "https" else {}
                req = client.build_request(method, target, headers=headers, extensions=ext)
            else:
                req = client.build_request(method, u, headers=headers)
            try:
                resp = client.send(req, stream=True)
            except httpx.HTTPError as e:
                hops.append(Hop(str(u), None, ip))
                return FetchResult(str(u), None, {}, b"", False, hops, ip, f"{type(e).__name__}: {e}")
            try:
                loc = resp.headers.get("location")
                hops.append(Hop(str(u), resp.status_code, ip, loc))
                if resp.status_code in (301, 302, 303, 307, 308) and loc:
                    cur = str(u.join(loc))
                    if resp.status_code == 303:
                        method = "GET"
                    continue
                body, truncated = bytearray(), False
                for chunk in resp.iter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        body, truncated = body[:max_bytes], True
                        break
                return FetchResult(str(u), resp.status_code, dict(resp.headers), bytes(body), truncated, hops, ip)
            finally:
                resp.close()
    return FetchResult(cur, None, {}, b"", False, hops, None, f"too many redirects (>{max_redirects})")


def _soft_resolve(host, port):
    """Proxy mode (dev only): check what we can locally; the proxy does the final lookup."""
    try:
        return resolve_public(host, port)
    except BlockedURL as e:
        if "non-public" in str(e):
            raise
        return []
