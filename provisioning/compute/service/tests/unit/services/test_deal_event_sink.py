"""The storefront peer's client: how it is built, and whose answers it accepts."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from market_identity import (
    Ed25519Signer,
    TrustedIdentitySet,
    sign_market_response,
    verify_market_request,
)
from vm_storefront_client import RefusalError, Unverified

from compute_provisioning_service.identity import ProvisioningIdentityContext
from compute_provisioning_service.services.deal_event_sink import (
    StorefrontPeer,
    storefront_peer_url,
)


def _answering_as(signer: Ed25519Signer) -> httpx.MockTransport:
    """A storefront answering every request signed by ``signer``."""

    def answer(request: httpx.Request) -> httpx.Response:
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query="",
        ).request
        signed = sign_market_response(
            signer=signer, status=200, body=b"{}", request=verified, created=injected_time.now(),
        )
        return httpx.Response(
            200, content=b"{}", headers={"content-type": "application/json", **signed.headers}
        )

    return httpx.MockTransport(answer)


def test_the_peer_accepts_the_principals_the_authority_holds_at_each_request():
    current, rotated = Ed25519Signer(b"\x12" * 32), Ed25519Signer(b"\x14" * 32)
    held = [TrustedIdentitySet(identities=(rotated.identity,))]
    identity = ProvisioningIdentityContext(
        signer=Ed25519Signer(b"\x11" * 32),
        storefront_principal=current.identity,
        admin_principal=Ed25519Signer(b"\x13" * 32).identity,
        storefront_site_id="site-west",
    )
    peer = StorefrontPeer(
        "https://configured.example", identity,
        SimpleNamespace(active_principals=lambda role: held[-1]),
        transport=_answering_as(current),
    )

    with pytest.raises(RefusalError) as refused:
        peer.client().get_system_status_sync_without_preload_content()
    assert refused.value.unverified is Unverified.PROOF_FAILED
    held.append(TrustedIdentitySet(identities=(current.identity,)))
    peer.client().get_system_status_sync_without_preload_content()
    peer.close()


def test_no_configured_storefront_is_refused_when_a_delivery_needs_it():
    peer = StorefrontPeer("", MagicMock(), MagicMock())

    with pytest.raises(RuntimeError, match="storefront_url"):
        peer.client()


def test_the_peer_url_drops_a_trailing_slash():
    assert storefront_peer_url(SimpleNamespace(storefront_url="https://configured.example/")) == (
        "https://configured.example"
    )
    assert storefront_peer_url(SimpleNamespace(storefront_url=None)) == ""
