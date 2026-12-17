from __future__ import annotations

from hashlib import sha256
from ipaddress import ip_address

from fastapi import APIRouter, Request, Response

from app.services.abuse_control import (
    _client_fingerprint,
    attribute_client,
    rate_limit_subject,
)

router = APIRouter()


def _non_public(address: str) -> bool:
    try:
        return not ip_address(address).is_global
    except ValueError:
        return False


@router.get("/client-attribution", include_in_schema=False)
async def client_attribution(request: Request, response: Response) -> dict:
    """Show the caller how its own requests are attributed for rate limits.

    Read-only and consumes no quota. It echoes only the caller's own address;
    the proxy address is shown only when it is a non-public infrastructure
    address. The bucket tag is a one-way digest, never the stored key.
    """
    attribution = attribute_client(request)
    fingerprint = _client_fingerprint(rate_limit_subject(attribution.ip))
    response.headers["Cache-Control"] = "no-store"
    return {
        "client_ip": attribution.ip,
        "source": attribution.source,
        "bucket_tag": sha256(fingerprint.encode("ascii")).hexdigest()[:12],
        "peer_trusted": attribution.peer_trusted,
        "peer": attribution.peer if _non_public(attribution.peer) else "public",
    }
