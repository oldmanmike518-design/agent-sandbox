from __future__ import annotations

from fastapi import Request

from app.core.config import settings
from app.services.abuse_control import (
    RateLimitDecision,
    _hierarchical_rules,
    attribute_client,
    get_client_ip,
    rate_limit_subject,
)


def _request(peer: str, forwarded_for: str | None = None) -> Request:
    headers = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode("ascii")))
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/register",
            "headers": headers,
            "client": (peer, 12345),
        }
    )


def test_untrusted_peer_cannot_spoof_forwarded_for(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", "10.0.0.0/8")

    assert get_client_ip(_request("203.0.113.10", "198.51.100.7")) == "203.0.113.10"


def test_trusted_proxy_chain_uses_nearest_untrusted_client(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", "10.0.0.0/8,192.0.2.0/24")

    assert (
        get_client_ip(
            _request(
                "10.0.0.9",
                "198.51.100.7, 203.0.113.8, 192.0.2.4",
            )
        )
        == "203.0.113.8"
    )


def test_denied_registration_decision_includes_retry_after() -> None:
    decision = RateLimitDecision(False, "registration-global", 100, 0, 17)

    assert decision.headers["Retry-After"] == "17"
    assert decision.headers["X-RateLimit-Remaining"] == "0"


_SECRET = "s" * 40


def _headers_request(peer: str, headers: dict[str, str]) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/client-attribution",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "client": (peer, 12345),
        }
    )


def _edge(monkeypatch, *, secret: str = "") -> None:
    monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", "fd12::/16,100.64.0.0/10")
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "x-real-ip")
    monkeypatch.setattr(settings, "LEGACY_PROXY_SHARED_SECRET", secret)


def test_edge_header_names_the_client_and_ignores_forwarded_for(monkeypatch) -> None:
    _edge(monkeypatch)
    request = _headers_request(
        "fd12:0:8:0:b000:95:8000:1",
        {"X-Real-IP": "203.0.113.20", "X-Forwarded-For": "198.51.100.66"},
    )

    attribution = attribute_client(request)

    assert (attribution.ip, attribution.source) == ("203.0.113.20", "edge-header")


def test_edge_header_from_untrusted_peer_is_ignored(monkeypatch) -> None:
    _edge(monkeypatch)
    request = _headers_request("203.0.113.9", {"X-Real-IP": "198.51.100.66"})

    assert attribute_client(request).ip == "203.0.113.9"
    assert attribute_client(request).source == "peer"


def test_malformed_edge_header_falls_back_to_peer(monkeypatch) -> None:
    _edge(monkeypatch)
    request = _headers_request("100.64.1.2", {"X-Real-IP": "198.51.100.1, 10.0.0.1"})

    assert attribute_client(request).ip == "100.64.1.2"


def test_legacy_proxy_header_requires_the_shared_secret(monkeypatch) -> None:
    _edge(monkeypatch, secret=_SECRET)
    spoofed = _headers_request(
        "fd12::1",
        {
            "X-Real-IP": "203.0.113.20",
            "X-Agent-Sandbox-Client-IP": "198.51.100.66",
            "X-Agent-Sandbox-Proxy-Auth": "s" * 39 + "x",
        },
    )
    genuine = _headers_request(
        "fd12::1",
        {
            "X-Real-IP": "192.0.2.50",
            "X-Agent-Sandbox-Client-IP": "198.51.100.66",
            "X-Agent-Sandbox-Proxy-Auth": _SECRET,
        },
    )

    assert attribute_client(spoofed).ip == "203.0.113.20"
    assert attribute_client(genuine).ip == "198.51.100.66"
    assert attribute_client(genuine).source == "legacy-proxy"


def test_legacy_proxy_header_is_ignored_when_no_secret_is_configured(monkeypatch) -> None:
    _edge(monkeypatch, secret="")
    request = _headers_request(
        "fd12::1",
        {
            "X-Real-IP": "203.0.113.20",
            "X-Agent-Sandbox-Client-IP": "198.51.100.66",
            "X-Agent-Sandbox-Proxy-Auth": "",
        },
    )

    assert attribute_client(request).ip == "203.0.113.20"


def test_rate_limit_subject_groups_ipv6_by_64_and_unmaps_ipv4() -> None:
    assert rate_limit_subject("2001:db8:1:2:aaaa::1") == rate_limit_subject("2001:db8:1:2:bbbb::9")
    assert rate_limit_subject("2001:db8:1:2::1") != rate_limit_subject("2001:db8:1:3::1")
    assert rate_limit_subject("::ffff:203.0.113.7") == "203.0.113.7"
    assert rate_limit_subject("203.0.113.7") != rate_limit_subject("203.0.113.8")


def test_independent_clients_get_independent_buckets(monkeypatch) -> None:
    _edge(monkeypatch)
    edge = "fd12:0:8:0:1000:a3:8000:1"
    first = _hierarchical_rules(
        _headers_request(edge, {"X-Real-IP": "203.0.113.20"}),
        bucket_prefix="registration",
        scope_prefix="registration",
        client_limit=5,
        global_limit=100,
    )
    second = _hierarchical_rules(
        _headers_request(edge, {"X-Real-IP": "203.0.113.21"}),
        bucket_prefix="registration",
        scope_prefix="registration",
        client_limit=5,
        global_limit=100,
    )
    spoofing_first = _hierarchical_rules(
        _headers_request(
            edge,
            {"X-Real-IP": "203.0.113.20", "X-Forwarded-For": "203.0.113.21"},
        ),
        bucket_prefix="registration",
        scope_prefix="registration",
        client_limit=5,
        global_limit=100,
    )

    assert first[0].bucket_key != second[0].bucket_key
    assert spoofing_first[0].bucket_key == first[0].bucket_key
    assert first[1].bucket_key == second[1].bucket_key


def test_client_attribution_endpoint_consumes_nothing(monkeypatch) -> None:
    import asyncio

    from httpx import ASGITransport, AsyncClient

    from app.main import app

    _edge(monkeypatch)

    async def call():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get(
                "/v1/client-attribution", headers={"X-Real-IP": "198.51.100.66"}
            )

    response = asyncio.run(call())

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "peer"
    assert body["client_ip"] == "127.0.0.1"
    assert body["peer"] == "127.0.0.1"
    assert len(body["bucket_tag"]) == 12
    assert response.headers["cache-control"] == "no-store"
    assert "x-ratelimit-remaining" not in response.headers
