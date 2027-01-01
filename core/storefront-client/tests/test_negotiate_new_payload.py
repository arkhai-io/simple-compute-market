import asyncio
import json

import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet

from storefront_client.client import StorefrontClient, SyncStorefrontClient
from storefront_double import SIGNED_HEADERS, AsyncStorefront, SyncStorefront

_SIGNER = Ed25519Signer(bytes(range(32)))
_PUBLISHER = Ed25519Signer(bytes(range(1, 33)))
_RESPONSE = {"negotiation_id": "neg-1"}


def _CapturingAsyncTransport():
    return AsyncStorefront(_PUBLISHER, _RESPONSE)


def _CapturingSyncTransport():
    return SyncStorefront(_PUBLISHER, _RESPONSE)


def _negotiate_kwargs(envelope):
    return {
        "listing_id": "listing-1",
        "initial_amount": 7,
        "provision_terms": envelope,
        "escrow_address": "0x" + "11" * 20,
        "escrow_expiration_unix": 4_600,
        "literal_fields": {},
        "request_id": "request-1",
    }


def test_async_and_sync_negotiate_new_are_byte_equivalent(held_time):
    envelope = {
        "kind": "compute.v1",
        "version": 1,
        "payload": {"duration_seconds": 3600, "ssh_public_key": "ssh-ed25519 x"},
    }
    async_transport = _CapturingAsyncTransport()
    sync_transport = _CapturingSyncTransport()

    async def _run() -> None:
        async with StorefrontClient(
            "http://test",
            signer=_SIGNER,
            caller_role="buyer",
            expected_publishers=TrustedIdentitySet(
                identities=(_PUBLISHER.identity,)
            ),
            transport=async_transport,
        ) as client:
            await client.negotiate_new(**_negotiate_kwargs(envelope))

    asyncio.run(_run())
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="buyer",
        expected_publishers=TrustedIdentitySet(
            identities=(_PUBLISHER.identity,)
        ),
        transport=sync_transport,
    ) as client:
        client.negotiate_new(**_negotiate_kwargs(envelope))

    async_request = async_transport.requests[0]
    sync_request = sync_transport.requests[0]
    assert async_request.content == sync_request.content
    assert async_request.content == json.dumps(
        json.loads(async_request.content),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    for name in SIGNED_HEADERS:
        assert async_request.headers.get(name) == sync_request.headers.get(name)
    body = json.loads(async_request.content)
    assert body["provision_terms"] == envelope
    assert body["proposal"]["literal_fields"] == {}
    assert body["buyer_principal"] == _SIGNER.identity.model_dump(mode="json")
    assert "buyer_address" not in body


@pytest.mark.parametrize(
    "legacy",
    [
        {"duration_seconds": 60, "ssh_public_key": ""},
        {"kind": "compute.v1", "payload": {"duration_seconds": 60}},
        {"kind": "compute.v1", "version": 0, "payload": {}},
    ],
)
def test_sync_client_rejects_legacy_or_incompatible_envelope_before_http(legacy):
    transport = _CapturingSyncTransport()
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="buyer",
        expected_publishers=TrustedIdentitySet(
            identities=(_PUBLISHER.identity,)
        ),
        transport=transport,
    ) as client:
        with pytest.raises(ValueError, match="^provision_terms"):
            client.negotiate_new(
                listing_id="listing-1",
                initial_amount=7,
                provision_terms=legacy,
                escrow_address="0x" + "11" * 20,
            )
    assert transport.requests == []


@pytest.mark.parametrize(
    "escrow_address",
    [pytest.param("", id="empty"), pytest.param(None, id="omitted")],
)
def test_an_escrow_opening_naming_no_escrow_contract_is_refused_before_http(escrow_address):
    """A storefront refuses an escrow naming no contract, so the client never
    fills one in; a caller with no escrow opens selection-only."""
    transport = _CapturingSyncTransport()
    kwargs = {**_negotiate_kwargs(_ENVELOPE)}
    kwargs.pop("escrow_address")
    if escrow_address is not None:
        kwargs["escrow_address"] = escrow_address
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=transport,
    ) as client:
        with pytest.raises(ValueError, match="escrow_address"):
            client.negotiate_new(**kwargs)

    assert transport.requests == []


def test_an_escrow_opening_names_no_token_it_was_not_given():
    transport = _CapturingSyncTransport()
    kwargs = {**_negotiate_kwargs(_ENVELOPE)}
    kwargs.pop("literal_fields")
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=transport,
    ) as client:
        client.negotiate_new(**kwargs)

    body = json.loads(transport.requests[0].content)
    assert body["proposal"]["escrow_address"] == "0x" + "11" * 20
    assert body["proposal"]["literal_fields"] == {}


_SELECTION = {
    "option_id": "a" * 64,
    "settlement": {"schema": "example.rated.v1"},
    "expiration_unix": 2_000,
}


def _selection_kwargs(envelope, **overrides):
    return {
        "listing_id": "listing-1",
        "initial_amount": None,
        "provision_terms": envelope,
        "proposal_fields": {"amount": "180"},
        "settlement_selection": _SELECTION,
        "selection_only": True,
        "request_id": "request-1",
        **overrides,
    }


_ENVELOPE = {
    "kind": "bare_metal.v2",
    "version": 1,
    "payload": {"duration_seconds": 3600, "ssh_public_key": "ssh-ed25519 x"},
}


def test_a_selection_only_opening_carries_no_escrow_and_is_identical_in_both_clients(
    held_time,
):
    async_transport = _CapturingAsyncTransport()
    sync_transport = _CapturingSyncTransport()
    publishers = TrustedIdentitySet(identities=(_PUBLISHER.identity,))

    async def _run() -> None:
        async with StorefrontClient(
            "http://test", signer=_SIGNER, caller_role="buyer",
            expected_publishers=publishers, transport=async_transport,
        ) as client:
            await client.negotiate_new(**_selection_kwargs(_ENVELOPE))

    asyncio.run(_run())
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=publishers, transport=sync_transport,
    ) as client:
        client.negotiate_new(**_selection_kwargs(_ENVELOPE))

    assert async_transport.requests[0].content == sync_transport.requests[0].content
    body = json.loads(async_transport.requests[0].content)
    assert body["proposal"] == {"fields": {"amount": "180"}}
    assert body["settlement_selection"] == _SELECTION


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"settlement_selection": None}, id="no selection"),
        pytest.param({"chain_name": "anvil"}, id="chain"),
        pytest.param({"escrow_address": "0x" + "11" * 20}, id="escrow address"),
        pytest.param({"token": "0x" + "22" * 20}, id="token"),
        pytest.param({"literal_fields": {}}, id="literal fields"),
        pytest.param({"rates": []}, id="rates"),
    ],
)
def test_a_selection_only_opening_refuses_an_escrow_parameter(overrides):
    transport = _CapturingSyncTransport()
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=transport,
    ) as client:
        with pytest.raises(ValueError):
            client.negotiate_new(**_selection_kwargs(_ENVELOPE, **overrides))

    assert transport.requests == []


def test_an_escrow_opening_with_a_selection_is_unchanged():
    """Without ``selection_only``, a selection still rides beside the escrow
    carrier, so existing callers send what they sent before."""
    transport = _CapturingSyncTransport()
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=transport,
    ) as client:
        client.negotiate_new(
            **_selection_kwargs(
                _ENVELOPE,
                selection_only=False,
                chain_name="",
                escrow_address="0x" + "11" * 20,
                escrow_expiration_unix=4_600,
                literal_fields={},
            )
        )

    body = json.loads(transport.requests[0].content)
    assert body["proposal"]["chain_name"] == "anvil"
    assert body["settlement_selection"] == _SELECTION


@pytest.mark.parametrize("expiry", [None, 0], ids=["absent", "zero"])
def test_an_escrow_opening_naming_a_request_id_states_its_expiry(expiry):
    """The default expiry, an hour from the call, differs between a call and its
    exact retry, which the client refuses for changed content; so an escrow
    opening naming a ``request_id`` without an expiry, or with ``0``, which the
    default replaces, is refused before HTTP in both clients."""
    kwargs = {**_negotiate_kwargs(_ENVELOPE)}
    kwargs.pop("escrow_expiration_unix")
    if expiry is not None:
        kwargs["escrow_expiration_unix"] = expiry
    publishers = TrustedIdentitySet(identities=(_PUBLISHER.identity,))
    async_transport = _CapturingAsyncTransport()
    sync_transport = _CapturingSyncTransport()

    async def _run() -> None:
        async with StorefrontClient(
            "http://test", signer=_SIGNER, caller_role="buyer",
            expected_publishers=publishers, transport=async_transport,
        ) as client:
            with pytest.raises(ValueError, match="escrow_expiration_unix"):
                await client.negotiate_new(**kwargs)

    asyncio.run(_run())
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=publishers, transport=sync_transport,
    ) as client:
        with pytest.raises(ValueError, match="escrow_expiration_unix"):
            client.negotiate_new(**kwargs)

    assert async_transport.requests == [] and sync_transport.requests == []


def test_an_exact_retry_of_an_escrow_opening_stating_its_expiry_carries_the_same_content(
    held_time,
):
    """A retry made after the clock has moved, as one after a timeout is, sends
    the first call's content."""
    transport = _CapturingSyncTransport()
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=transport,
    ) as client:
        client.negotiate_new(**_negotiate_kwargs(_ENVELOPE))
        held_time.set(held_time.now() + 5)
        client.negotiate_new(**_negotiate_kwargs(_ENVELOPE))

    first, retried = transport.requests
    assert first.content == retried.content


def test_settle_restates_no_negotiated_term_and_is_identical_in_both_clients(held_time):
    """Settlement names the accepted negotiation, the buyer, and the EVM
    settlement-effect address. The SSH key and chain are negotiated terms."""
    async_transport = _CapturingAsyncTransport()
    sync_transport = _CapturingSyncTransport()
    publishers = TrustedIdentitySet(identities=(_PUBLISHER.identity,))
    kwargs = {
        "negotiation_id": "negotiation-1",
        "buyer_evm_address": "0x" + "33" * 20,
        "request_id": "request-1",
    }

    async def _run() -> None:
        async with StorefrontClient(
            "http://test", signer=_SIGNER, caller_role="buyer",
            expected_publishers=publishers, transport=async_transport,
        ) as client:
            await client.settle_evm("0x" + "ab" * 32, **kwargs)

    asyncio.run(_run())
    with SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="buyer",
        expected_publishers=publishers, transport=sync_transport,
    ) as client:
        client.settle_evm("0x" + "ab" * 32, **kwargs)

    assert async_transport.requests[0].content == sync_transport.requests[0].content
    body = json.loads(async_transport.requests[0].content)
    assert set(body) == {"negotiation_id", "buyer_principal", "buyer_evm_address"}
