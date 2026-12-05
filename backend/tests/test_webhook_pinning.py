"""Outbound job webhooks: SSRF checks and DNS-rebinding protection."""

import socket

import httpx
import pytest

from app.services import outbound_webhooks as ow
from app.services.outbound_webhooks import CallbackUrlError

PUBLIC = "93.184.216.34"


def _addrinfo(*ips):
    out = []
    for ip in ips:
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        sockaddr = (ip, 443, 0, 0) if fam == socket.AF_INET6 else (ip, 443)
        out.append((fam, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr))
    return out


@pytest.mark.parametrize(
    "ip, public",
    [
        ("8.8.8.8", True),
        ("2001:4860:4860::8888", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),  # cloud metadata
        ("100.64.0.1", False),  # carrier-grade NAT
        ("0.0.0.0", False),
        ("::1", False),
        ("fe80::1%eth0", False),
        ("fd00::1", False),
        ("::ffff:127.0.0.1", False),  # IPv4-mapped loopback
        ("::ffff:169.254.169.254", False),
        ("64:ff9b::7f00:1", False),  # NAT64-wrapped loopback
        ("not-an-ip", False),
    ],
)
def test_public_ip_classification(ip, public):
    assert ow._is_public_ip(ip) is public


def test_pinned_request_connects_to_checked_ip(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo(PUBLIC))
    req = ow.build_pinned_request("https://hooks.example.com/cb?x=1", b"{}", {"X-A": "1"})
    assert req.url.host == PUBLIC
    assert req.url.path == "/cb" and req.url.query == b"x=1"
    assert req.headers["host"] == "hooks.example.com"
    assert req.headers["x-a"] == "1"
    # TLS server name / certificate check still use the real hostname
    assert req.extensions["sni_hostname"] == "hooks.example.com"


def test_pinned_request_keeps_explicit_port_and_ipv6(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo("2001:4860:4860::8888"))
    req = ow.build_pinned_request("https://hooks.example.com:8443/cb", b"{}", {})
    assert req.url.host == "2001:4860:4860::8888"
    assert req.url.port == 8443
    assert req.headers["host"] == "hooks.example.com:8443"


def test_any_private_address_rejects_the_host(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo(PUBLIC, "127.0.0.1"))
    with pytest.raises(CallbackUrlError, match="public"):
        ow.build_pinned_request("https://hooks.example.com/cb", b"{}", {})


def test_dns_rebinding_cannot_reach_internal_address(monkeypatch):
    """Public at upload time, internal at delivery time → nothing is sent."""
    answers = iter([_addrinfo(PUBLIC), _addrinfo("169.254.169.254")])
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: next(answers))

    assert ow.validate_callback_url("https://rebind.example.com/cb")  # check at upload

    sent: list[httpx.Request] = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200)))
    assert ow.deliver_webhook("https://rebind.example.com/cb", {"event": "bulk.completed"}, client=client) is False
    assert sent == []


def test_delivery_goes_to_the_ip_that_was_checked(monkeypatch):
    """Even if a later lookup would differ, the request uses the checked IP."""
    calls = {"n": 0}

    def resolver(*a, **k):
        calls["n"] += 1
        return _addrinfo(PUBLIC) if calls["n"] == 1 else _addrinfo("127.0.0.1")

    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert ow.deliver_webhook("https://hooks.example.com/cb", {"event": "bulk.completed"}, client=client)
    assert calls["n"] == 1  # resolved once per attempt, by us
    assert len(sent) == 1
    assert sent[0].url.host == PUBLIC
    assert sent[0].headers["x-valimail-signature"].startswith("sha256=")


def test_redirects_are_not_followed(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo(PUBLIC))
    monkeypatch.setattr(ow.time, "sleep", lambda s: None)
    sent: list[httpx.Request] = []

    def handler(request):
        sent.append(request)
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    assert ow.deliver_webhook("https://hooks.example.com/cb", {"event": "x"}, client=client) is False
    assert all(r.url.host == PUBLIC for r in sent)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/x",
        "https://user:pass@example.com/x",
        "https:///nohost",
        "https://example.com:99999/x",
        "",
    ],
)
def test_malformed_callback_urls_rejected(url):
    with pytest.raises(CallbackUrlError):
        ow.validate_callback_url(url, resolve=False)
