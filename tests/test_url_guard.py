"""SSRF egress guard: scheme/credential/DNS policy for subscriber webhooks."""

from __future__ import annotations

import socket

import pytest

from argus.alerts.url_guard import UrlNotAllowed, _check_ip, assert_allowed


def fake_addr(*ips: str):
    """Patch getaddrinfo so `hostname` resolves to the given IPs."""

    def _getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, None, None, "", (ip, port or 80)) for ip in ips]

    return _getaddrinfo


async def test_https_public_passes(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", fake_addr("93.184.216.34"))
    assert await assert_allowed("https://hooks.example.com/x") == "https://hooks.example.com/x"


@pytest.mark.parametrize(
    ("url", "why"),
    [
        ("ftp://hooks.example.com", "scheme"),
        ("file:///etc/passwd", "scheme"),
        ("http://", "missing host"),
        ("http://user:pass@hooks.example.com", "credentials"),
        ("https://169.254.169.254/latest/meta-data/", "metadata"),
        ("http://127.0.0.1:6333/collections", "loopback"),
        ("http://10.0.0.5/internal", "rfc1918"),
        ("http://192.168.1.10/admin", "rfc1918"),
        ("http://172.16.0.9/qdrant", "rfc1918"),
        ("http://[::1]:9000/", "v6 loopback"),
    ],
)
async def test_blocked(url, why):
    with pytest.raises(UrlNotAllowed):
        await assert_allowed(url)


async def test_dns_rebinding_to_metadata_blocked(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", fake_addr("93.184.216.34", "169.254.169.254"))
    with pytest.raises(UrlNotAllowed):
        await assert_allowed("https://rebind.example.com/hook")


async def test_unresolvable_host_rejected(monkeypatch):
    def _fail(host, port, *a, **k):
        raise socket.gaierror(11001, "lookup failed")

    monkeypatch.setattr(socket, "getaddrinfo", _fail)
    with pytest.raises(UrlNotAllowed, match="does not resolve"):
        await assert_allowed("https://nothing.invalid/hook")


@pytest.mark.parametrize(
    ("ip", "blocked"),
    [
        ("8.8.8.8", False),
        ("100.64.0.7", True),
        ("224.0.0.1", True),
        ("fe80::1", True),
        ("2606:4700::1111", False),
    ],
)
def test_check_ip(ip, blocked):
    if blocked:
        with pytest.raises(UrlNotAllowed):
            _check_ip(ip)
    else:
        _check_ip(ip)  # no raise
