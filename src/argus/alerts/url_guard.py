"""Outbound webhook URL validation — SSRF guard for subscriber-registered hooks.

Applied twice by design: at subscribe time (reject bad URLs with 400) and
again immediately before each dispatch (DNS can be re-armed between the two,
so registration alone is not sufficient). Operator-configured alert targets
(``ARGUS_ALERT_WEBHOOK_URL`` / Slack) are trusted and bypass this guard.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

# Blocklist: loopback, RFC1918, link-local (incl. cloud metadata), and
# IPv4/IPv6 ranges that must never be reachable from subscriber webhooks.
_BLOCKED_V4 = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("224.0.0.0/3"),
]
_BLOCKED_V6 = [
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
]


class UrlNotAllowed(ValueError):
    """Raised when a webhook URL fails the egress policy."""


def _check_ip(ip: str) -> None:
    addr = ipaddress.ip_address(ip)
    nets = _BLOCKED_V6 if addr.version == 6 else _BLOCKED_V4
    if (
        any(addr in net for net in nets)
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
    ):
        raise UrlNotAllowed(f"webhook host resolves to a blocked address ({ip})")


def _validate_url_parts(parts) -> None:
    """Scheme / host / credential policy for outbound subscriber webhooks."""
    if parts.scheme not in ("http", "https"):
        raise UrlNotAllowed(f"webhook scheme must be http(s), got {parts.scheme!r}")
    if not parts.hostname:
        raise UrlNotAllowed("webhook URL has no hostname")
    if parts.username or parts.password:
        raise UrlNotAllowed("webhook URL must not embed credentials")


async def assert_allowed(url: str) -> str:
    """Validate `url` against the egress policy; returns the normalized URL.

    Rejects non-http(s) schemes, embedded credentials, and any host whose DNS
    resolves (all records) into private/link-local/reserved space.
    """
    parts = urlsplit(url.strip())
    _validate_url_parts(parts)
    try:
        # Loop's getaddrinfo is the non-blocking wrapper around the stdlib call.
        infos = await asyncio.get_running_loop().getaddrinfo(
            parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)
        )
    except socket.gaierror as exc:
        raise UrlNotAllowed(f"webhook host does not resolve ({exc})") from exc
    for info in infos:
        _check_ip(info[4][0])
    return url.strip()
