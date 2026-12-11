"""The registry's write rule and the account issuers it pins.

Application integration: the registry's served application over a database its
migration chain built, through httpx's in-process transport, with the clock held
by an injected time source, driven through the typed client, which carries a
certificate from its certificate source and explains an ``admission_required``
refusal from it. The RFQ writes are the routes granting to accounts, so the rule's
cases are RFQ creates and responses, served as a registry with RFQs on serves them
(``rfqs_offered``); the create's request record and the response's consent record,
which the registry keeps, carry the account the write was attributed to. The real listing and publisher write
routes show that they never count an account.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_identity.fixtures.accounts import (
    DEVELOPMENT_ISSUER,
    DEVELOPMENT_SUBJECT,
    build_account_certificate,
    development_account_issuer,
    development_issuer_key,
)
from registry_client import (
    AdmissionRequiredError,
    CertificateSource,
    ListingRequest,
    NoCertificate,
    RegistryClient,
    RegistryClientError,
    UpdateListingRequest,
)

from core_registry.config import settings
from core_registry.db.models import Listing, Rfq, RfqConsentRecord, RfqResponse, RfqWriteRecord
from core_registry.main import app
from tests.integration.conftest import ED25519_SECRET

T = 1_794_822_300
CURRENT_KID = "development-2026-12-a"
NEXT_KID = "development-2026-12-b"
ADMIN_KEY = "admin-token"  # A development fixture; never a deployment's key.
CALLER = Ed25519Signer(ED25519_SECRET)
OWNER = Ed25519Signer(bytes(range(40, 72)))


@pytest.fixture(autouse=True)
def held_time():
    before = injected_time.installed()
    injected_time.install(InjectedTime(start=T))
    yield
    injected_time.install(before)


@pytest.fixture(autouse=True)
def admin_key(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)


@pytest.fixture
def gated(monkeypatch):
    monkeypatch.setattr(settings, "require_write_api_key", True)


@pytest.fixture
def open_gate(monkeypatch):
    monkeypatch.setattr(settings, "require_write_api_key", False)


@pytest.fixture
def account_issuers():
    return (development_account_issuer(),)


class _Authorization(httpx.AsyncBaseTransport):
    """The registry behind an intermediary that sets ``Authorization`` on every
    request, as a proxy may; the typed client itself sends a key only as a bearer
    key, and its signature does not cover the header."""

    def __init__(self, value: str) -> None:
        self._registry = httpx.ASGITransport(app=app)
        self._value = value

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.headers["Authorization"] = self._value
        return await self._registry.handle_async_request(request)


def _client(
    registry_authority,
    answer: str | NoCertificate | None,
    *,
    role: str = "buyer",
    api_key: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    signer: Ed25519Signer = CALLER,
) -> RegistryClient:
    """The typed client signing as ``signer`` under ``role``, its certificate
    source giving ``answer`` for every request, or no source for ``None``."""

    source = None
    if answer is not None:
        source = MagicMock(spec=CertificateSource)
        source.certificate.return_value = answer
    return RegistryClient(
        "http://test",
        signer=signer,
        caller_role=role,
        expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
        registry_authority="test-registry",
        transport=transport or httpx.ASGITransport(app=app),
        api_key=api_key,
        certificates=source,
    )


async def _create(registry_authority, answer=None, **arguments):
    async with _client(registry_authority, answer, **arguments) as client:
        return await client.create_rfq({})


async def _respond(registry_authority, answer):
    """``CALLER``'s response, as a seller, to an RFQ ``OWNER`` creates under its
    own account, so the response's grant alone is what the case varies."""

    owner_certificate = build_account_certificate(OWNER.identity, now=T)
    async with _client(registry_authority, owner_certificate, signer=OWNER) as owner:
        rfq = await owner.create_rfq({})
        descriptor = await owner.get_registry_descriptor()
    assert descriptor.rfqs.retention is not None
    async with _client(registry_authority, answer, role="seller") as respondent:
        return await respondent.respond_to_rfq(
            rfq.rfq_id,
            counterparty=rfq.buyer_reference,
            disclosed={
                "retention": descriptor.rfqs.retention.model_dump(mode="json"),
                "latest_respond_by": rfq.latest_respond_by,
            },
            contact={"email": "capacity@respondent.example.test"},
        )


def _kept_account(db_session, rfq_id: str) -> str | None:
    """The certificate the create's kept request record carries, if any."""

    db_session.expire_all()
    return db_session.get(RfqWriteRecord, rfq_id).request.get("account")


def _listing(listing_id: str) -> dict:
    return {
        "listing_id": listing_id,
        "storefront_url": "http://write-admission/",
        "listing_resource": {"region": "example"},
        "accepted_escrows": [],
        "settlement_options": [{"option_id": "a" * 64, "settlement": {"schema": "example.payment.v1"}}],
        "demands": [],
        "max_duration_seconds": None,
    }


# The administrator's key routes have no typed-client method, so these raw
# calls, which set a case up with a key, are deferred debt under the rule that
# the typed client is the contract, recorded in the change index's unowned work.
async def _mint(scope: str) -> tuple[str, int]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        minted = await http.post(
            "/admin/api-keys", headers={"Authorization": f"Bearer {ADMIN_KEY}"}, json={"name": scope, "scope": scope}
        )
    return minted.json()["key"], minted.json()["id"]


async def _revoke(key_id: int) -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        await http.delete(f"/admin/api-keys/{key_id}", headers={"Authorization": f"Bearer {ADMIN_KEY}"})


def _certificate(**overrides) -> str:
    return build_account_certificate(CALLER.identity, now=T, **overrides)


def _refusal(refused: pytest.ExceptionInfo[RegistryClientError]) -> dict:
    return json.loads(refused.value.body)


# -- The write rule, on a route granting to accounts --------------------------------


async def test_an_open_registry_admits_a_signed_write_with_no_grant(open_gate, rfqs_offered, registry_authority, db_session):
    created = await _create(registry_authority)

    assert created.state == "open"
    assert _kept_account(db_session, created.rfq_id) is None


async def test_an_open_registry_ignores_any_key_and_keeps_the_account(
    open_gate, rfqs_offered, registry_authority, db_session
):
    created = await _create(registry_authority, _certificate(), api_key="not-a-key")

    assert _kept_account(db_session, created.rfq_id) == _certificate()


async def test_a_gated_route_granting_to_accounts_admits_an_account_and_attributes_the_write_to_it(
    gated, rfqs_offered, registry_authority, db_session
):
    # With the gate on and no key sent, the account is the one grant that can
    # admit the write; the kept record attributes the RFQ to its certificate.
    created = await _create(registry_authority, _certificate())

    assert created.state == "open"
    assert _kept_account(db_session, created.rfq_id) == _certificate()


async def test_a_gated_write_presenting_no_grant_is_refused_naming_both_grants(
    gated, rfqs_offered, registry_authority, db_session
):
    reason = NoCertificate("no account profile; run market login")

    with pytest.raises(AdmissionRequiredError) as refused:
        await _create(registry_authority, reason)

    assert refused.value.accepts == ("write_key", "account")
    assert (refused.value.certificate_sent, refused.value.no_certificate) == (False, reason)
    assert db_session.query(Rfq).count() == 0


async def test_a_gated_response_admits_an_account_and_its_consent_record_names_it(
    gated, rfqs_offered, registry_authority, db_session
):
    response = await _respond(registry_authority, _certificate())

    db_session.expire_all()
    record = db_session.query(RfqConsentRecord).filter_by(response_id=response.response_id).one()
    assert (record.account_issuer, record.account_subject) == (DEVELOPMENT_ISSUER, DEVELOPMENT_SUBJECT)


async def test_a_gated_response_presenting_no_grant_is_refused_naming_both_grants(
    gated, rfqs_offered, registry_authority, db_session
):
    reason = NoCertificate("no account profile; run market login")

    with pytest.raises(AdmissionRequiredError) as refused:
        await _respond(registry_authority, reason)

    assert refused.value.accepts == ("write_key", "account")
    assert db_session.query(RfqResponse).count() == 0


async def test_a_revoked_key_beside_an_account_is_refused_without_falling_back(gated, rfqs_offered, registry_authority):
    key, key_id = await _mint("write")
    await _revoke(key_id)

    with pytest.raises(RegistryClientError) as refused:
        await _create(registry_authority, _certificate(), api_key=key)

    assert refused.value.status_code == 401
    assert _refusal(refused) == {"detail": "Invalid or revoked API key"}


async def test_a_read_scoped_key_beside_an_account_is_refused_without_falling_back(
    gated, rfqs_offered, registry_authority
):
    key, _ = await _mint("read")

    with pytest.raises(RegistryClientError) as refused:
        await _create(registry_authority, _certificate(), api_key=key)

    assert refused.value.status_code == 403
    assert _refusal(refused) == {"detail": "Write access requires a write-scoped API key"}


async def test_a_valid_key_and_an_account_are_admitted_keeping_the_account(
    gated, rfqs_offered, registry_authority, db_session
):
    key, _ = await _mint("write")

    created = await _create(registry_authority, _certificate(), api_key=key)

    assert _kept_account(db_session, created.rfq_id) == _certificate()


async def test_an_authorization_header_of_another_scheme_sends_no_key(
    gated, rfqs_offered, registry_authority, db_session
):
    created = await _create(registry_authority, _certificate(), transport=_Authorization("Basic dXNlcjpwYXNz"))

    assert _kept_account(db_session, created.rfq_id) == _certificate()


async def test_an_empty_bearer_key_is_refused_as_an_invalid_key(gated, rfqs_offered, registry_authority):
    with pytest.raises(RegistryClientError) as refused:
        await _create(registry_authority, _certificate(), transport=_Authorization("Bearer "))

    assert refused.value.status_code == 401
    assert _refusal(refused) == {"detail": "Invalid or revoked API key"}


# -- The listing and publisher write routes, which grant to no account ---------------------


def _typed_listing(listing_id: str) -> ListingRequest:
    body = _listing(listing_id)
    return ListingRequest(
        listing_id=listing_id,
        storefront_url=body["storefront_url"],
        listing_resource=body["listing_resource"],
        accepted_escrows=body["accepted_escrows"],
        settlement_options=body["settlement_options"],
    )


async def test_a_publication_with_a_write_key_and_a_certificate_is_published_keeping_the_certificate(
    gated, registry_authority
):
    key, _ = await _mint("write")

    async with _client(registry_authority, _certificate(), role="seller", api_key=key) as client:
        await client.publish_listing(_typed_listing("key-and-account"))
        listing = await client.get_listing("key-and-account")

    # The certificate verified before the route ran, the key granted the write, and
    # the seller's evidence record keeps the certificate among its covered values.
    assert listing.publication is not None
    assert listing.publication["request"]["account"] == _certificate()


async def test_a_publication_carrying_a_certificate_and_no_key_is_refused_and_publishes_nothing(
    gated, registry_authority, db_session
):
    async with _client(registry_authority, _certificate(), role="seller") as client:
        with pytest.raises(AdmissionRequiredError) as refused:
            await client.publish_listing(_typed_listing("account-only"))

    assert refused.value.accepts == ("write_key",)
    assert (refused.value.certificate_sent, refused.value.no_certificate) == (True, None)
    assert db_session.query(Listing).filter(Listing.listing_id == "account-only").count() == 0


async def test_a_gated_publication_sent_without_a_certificate_is_explained_with_the_source_s_reason(
    gated, registry_authority
):
    reason = NoCertificate("the issuer https://accounts.example.net did not answer; run market login")

    async with _client(registry_authority, reason, role="seller") as client:
        with pytest.raises(AdmissionRequiredError) as refused:
            await client.publish_listing(_typed_listing("no-certificate"))

    assert refused.value.accepts == ("write_key",)
    assert (refused.value.certificate_sent, refused.value.no_certificate) == (False, reason)


# The other listing and publisher write routes, each through its client method: the
# write rule decides before the route reads its target, so none need exist.
OTHER_WRITES = {
    "listing.update": lambda client: client.update_listing("account-only", UpdateListingRequest(updates={})),
    "listing.delete": lambda client: client.delete_listing("account-only"),
    "publisher.identity.rotate": lambda client: client.rotate_publisher_identity(1, Ed25519Signer(bytes(range(2, 34)))),
    "publisher.identity.retire": lambda client: client.retire_publisher_identity(1, "nonce-1"),
}


@pytest.mark.parametrize("operation", list(OTHER_WRITES))
async def test_no_other_listing_or_publisher_write_grants_to_an_account(gated, registry_authority, operation):
    async with _client(registry_authority, _certificate(), role="seller") as client:
        with pytest.raises(AdmissionRequiredError) as refused:
            await OTHER_WRITES[operation](client)

    assert refused.value.accepts == ("write_key",)
    assert refused.value.certificate_sent is True


# -- The issuers the registry pins --------------------------------------------------


@pytest.mark.parametrize("account_issuers", [(development_account_issuer(labels=(CURRENT_KID, NEXT_KID)),)])
@pytest.mark.parametrize("kid", [CURRENT_KID, NEXT_KID])
async def test_during_a_rotation_a_certificate_signed_with_either_pinned_key_verifies(
    open_gate, rfqs_offered, registry_authority, db_session, kid
):
    certificate = _certificate(key=development_issuer_key(kid))

    created = await _create(registry_authority, certificate)

    assert _kept_account(db_session, created.rfq_id) == certificate


@pytest.mark.parametrize("account_issuers", [(development_account_issuer(labels=(NEXT_KID,)),)])
async def test_once_the_old_key_is_removed_its_certificates_are_refused(open_gate, rfqs_offered, registry_authority):
    with pytest.raises(RegistryClientError) as refused:
        await _create(registry_authority, _certificate(key=development_issuer_key(CURRENT_KID)))

    assert refused.value.status_code == 401
    assert _refusal(refused) == {"code": "account_certificate_refused", "check": "signature"}


async def test_a_certificate_signed_by_a_key_the_registry_does_not_list_is_refused(
    open_gate, rfqs_offered, registry_authority
):
    with pytest.raises(RegistryClientError) as refused:
        await _create(registry_authority, _certificate(key=development_issuer_key("development-unlisted")))

    assert refused.value.status_code == 401
    assert _refusal(refused) == {"code": "account_certificate_refused", "check": "signature"}


@pytest.mark.parametrize("account_issuers", [(development_account_issuer(max_lifetime_seconds=2100),)])
async def test_a_fresh_certificate_from_an_issuer_300_seconds_ahead_verifies_at_the_minimum_bound(
    open_gate, rfqs_offered, registry_authority, db_session
):
    # Issued at the issuer's instant, 300 seconds ahead: its 30-minute exp lies
    # exactly 2100 seconds after the registry's instant.
    certificate = _certificate(issued_at=T + 300)

    created = await _create(registry_authority, certificate)

    assert _kept_account(db_session, created.rfq_id) == certificate


# -- Startup ----------------------------------------------------------------------------

PLAIN_HTTP_ISSUER = {**development_account_issuer().model_dump(mode="json"), "issuer": "http://accounts.example.net"}
SHORT_BOUND_ISSUER = {**development_account_issuer().model_dump(mode="json"), "max_lifetime_seconds": 2099}


@pytest.mark.parametrize(
    ("entry", "reason"),
    [(PLAIN_HTTP_ISSUER, "issuer must be an https URL"), (SHORT_BOUND_ISSUER, "max_lifetime_seconds")],
    ids=["plain-http-issuer", "lifetime-bound-2099"],
)
def test_the_registry_refuses_to_start_naming_a_refused_issuer_entry(tmp_path, entry, reason):
    # The registry's own process, importing its served application as uvicorn does,
    # from an empty working directory so no dotenv file is read.
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith(("REGISTRY_", "ACTIVE_PROFILES", "CONFIG_DIRECTORY"))
    }
    environment["REGISTRY_ACCOUNT_ISSUERS"] = json.dumps([entry])
    started = subprocess.run(
        [sys.executable, "-c", "import core_registry.main"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert started.returncode != 0
    assert f'REGISTRY_ACCOUNT_ISSUERS entry 0 ("{entry["issuer"]}") is refused' in started.stderr
    assert reason in started.stderr
