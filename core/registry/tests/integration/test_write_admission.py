"""The registry's write rule and the account issuers it pins.

Application integration: the registry's served application over a database its
migration chain built, through httpx's in-process transport, with the clock held
by an injected time source. No production route grants to an account, so the suite
mounts one route of its own that does, ``POST /test/account-writes``, for its
tests alone; it admits a buyer through the registry's admission core and answers
what :func:`~core_registry.api.admission.admit_write` decided. The real listing and
publisher write routes show that they never count an account.

The real write routes are driven through the typed client, which carries a
certificate from its certificate source and explains an ``admission_required``
refusal from it. It signs only the routes it knows, so the requests to the mounted
route are signed through the identity kit's profile and sent as raw HTTP, every
answer verified as the typed client verifies one. Those cases prove the registry's
rule on the server side, not the typed client's contract for a write granted to an
account: their raw calls are a gap under the integration-test rule that the typed
client is the contract, to close once a registry route the client reaches grants to
accounts.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from fastapi import Depends, Request
from injected_time import InjectedTime
from market_authenticated_requests import Admitted, RouteAdmission
from market_identity import (
    Ed25519Signer,
    ExactRetry,
    MarketRequest,
    TrustedIdentitySet,
    VerificationCode,
    sign_market_request,
    verify_market_response,
)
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
    UpdateListingRequest,
)
from sqlalchemy.orm import Session

from core_registry.api.admission import admit_write, registry_core
from core_registry.config import settings
from core_registry.db.database import get_db
from core_registry.db.models import Listing
from core_registry.main import api, app
from tests.integration.conftest import ED25519_SECRET

T = 1_794_822_300
ACCOUNT_WRITE_PATH = "/test/account-writes"
ACCOUNT_WRITE_OPERATION = "test.account_write"
CURRENT_KID = "development-2026-12-a"
NEXT_KID = "development-2026-12-b"
ADMIN_KEY = "admin-token"  # A development fixture; never a deployment's key.
CALLER = Ed25519Signer(ED25519_SECRET)


def _mount_account_write_route() -> list:
    """Mount a write route that grants to accounts; answer the routes it added."""

    before = list(api.router.routes)

    @api.post(ACCOUNT_WRITE_PATH)
    async def account_write(
        request: Request,
        admitted: Admitted = Depends(
            RouteAdmission(
                registry_core, operation=ACCOUNT_WRITE_OPERATION, roles={"buyer"}, exact_retry=ExactRetry.RERUN
            )
        ),
        db: Session = Depends(get_db),
    ) -> dict:
        admission = admit_write(admitted, request, db, accounts=True)
        account = admission.account
        return {
            "granted_by": admission.granted_by,
            "account": None if account is None else {"issuer": account.issuer, "subject": account.subject},
        }

    return [route for route in api.router.routes if route not in before]


@pytest.fixture(autouse=True)
def held_time():
    before = injected_time.installed()
    injected_time.install(InjectedTime(start=T))
    yield
    injected_time.install(before)


@pytest.fixture(autouse=True)
def account_write_route():
    # Removed again, so no other module's view of the registry's routes sees it.
    added = _mount_account_write_route()
    yield
    for route in added:
        api.router.routes.remove(route)
    api.openapi_schema = None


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


async def _send(
    registry_authority: Ed25519Signer,
    *,
    method: str,
    path: str,
    role: str,
    body: dict | None = None,
    account: str | None = None,
    key: str | None = None,
    authorization: str | None = None,
) -> httpx.Response:
    """Send one signed request, and return its answer once it verifies as the
    typed client verifies every answer.

    A raw call, not a client method: the typed client cannot sign the mounted
    route, and no route it reaches grants to accounts yet (see the module's
    docstring); deferred, not exempt."""

    operation, resource = ACCOUNT_WRITE_OPERATION, None
    content = b"" if body is None else json.dumps(body, separators=(",", ":")).encode()
    request = MarketRequest(
        method=method, role=role, operation=operation, resource=resource, request_id=uuid.uuid4().hex, origin=T
    )
    expected = TrustedIdentitySet(identities=(registry_authority.identity,))
    signed = sign_market_request(
        signer=CALLER, request=request, body=content, created=T, audience=expected, account=account
    )
    headers = dict(signed.headers)
    if body is not None:
        headers["Content-Type"] = "application/json"
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    if authorization is not None:
        headers["Authorization"] = authorization
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        response = await http.request(method, path, headers=headers, content=content)
    verification = verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=request.binding,
        expected_principals=expected,
        now=T,
        max_skew=300,
    )
    assert verification.code == VerificationCode.VERIFIED, verification
    return response


async def _account_write(registry_authority, *, account=None, key=None, authorization=None) -> httpx.Response:
    return await _send(
        registry_authority,
        method="POST",
        path=ACCOUNT_WRITE_PATH,
        role="buyer",
        body={},
        account=account,
        key=key,
        authorization=authorization,
    )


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


ACCOUNT = {"issuer": DEVELOPMENT_ISSUER, "subject": DEVELOPMENT_SUBJECT}


# -- The write rule ---------------------------------------------------------------


async def test_an_open_registry_admits_a_signed_write_with_no_grant(open_gate, registry_authority):
    response = await _account_write(registry_authority)

    assert response.status_code == 200
    assert response.json() == {"granted_by": "open", "account": None}


async def test_an_open_registry_ignores_any_key_and_returns_the_account(open_gate, registry_authority):
    response = await _account_write(registry_authority, account=_certificate(), key="not-a-key")

    assert response.status_code == 200
    assert response.json() == {"granted_by": "open", "account": ACCOUNT}


async def test_a_gated_route_granting_to_accounts_admits_an_account(gated, registry_authority):
    response = await _account_write(registry_authority, account=_certificate())

    assert response.status_code == 200
    assert response.json() == {"granted_by": "account", "account": ACCOUNT}


async def test_a_gated_write_presenting_no_grant_is_refused_naming_both_grants(gated, registry_authority):
    response = await _account_write(registry_authority)

    assert response.status_code == 403
    assert response.json()["code"] == "admission_required"
    assert response.json()["accepts"] == ["write_key", "account"]


async def test_a_revoked_key_beside_an_account_is_refused_without_falling_back(gated, registry_authority):
    key, key_id = await _mint("write")
    await _revoke(key_id)

    response = await _account_write(registry_authority, account=_certificate(), key=key)

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or revoked API key"}


async def test_a_read_scoped_key_beside_an_account_is_refused_without_falling_back(gated, registry_authority):
    key, _ = await _mint("read")

    response = await _account_write(registry_authority, account=_certificate(), key=key)

    assert response.status_code == 403
    assert response.json() == {"detail": "Write access requires a write-scoped API key"}


async def test_a_valid_key_and_an_account_are_admitted_by_the_key_with_the_account(gated, registry_authority):
    key, _ = await _mint("write")

    response = await _account_write(registry_authority, account=_certificate(), key=key)

    assert response.status_code == 200
    assert response.json() == {"granted_by": "write_key", "account": ACCOUNT}


async def test_an_authorization_header_of_another_scheme_sends_no_key(gated, registry_authority):
    response = await _account_write(registry_authority, account=_certificate(), authorization="Basic dXNlcjpwYXNz")

    assert response.status_code == 200
    assert response.json() == {"granted_by": "account", "account": ACCOUNT}


async def test_an_empty_bearer_key_is_refused_as_an_invalid_key(gated, registry_authority):
    response = await _account_write(registry_authority, account=_certificate(), authorization="Bearer ")

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or revoked API key"}


# -- The real write routes, through the typed client --------------------------------------


def _typed_client(registry_authority, answer: str | NoCertificate, *, api_key: str | None = None) -> RegistryClient:
    source = MagicMock(spec=CertificateSource)
    source.certificate.return_value = answer
    return RegistryClient(
        "http://test",
        signer=CALLER,
        caller_role="seller",
        expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
        registry_authority="test-registry",
        transport=httpx.ASGITransport(app=app),
        api_key=api_key,
        certificates=source,
    )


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

    async with _typed_client(registry_authority, _certificate(), api_key=key) as client:
        await client.publish_listing(_typed_listing("key-and-account"))
        listing = await client.get_listing("key-and-account")

    # The certificate verified before the route ran, the key granted the write, and
    # the seller's evidence record keeps the certificate among its covered values.
    assert listing.publication is not None
    assert listing.publication["request"]["account"] == _certificate()


async def test_a_publication_carrying_a_certificate_and_no_key_is_refused_and_publishes_nothing(
    gated, registry_authority, db_session
):
    async with _typed_client(registry_authority, _certificate()) as client:
        with pytest.raises(AdmissionRequiredError) as refused:
            await client.publish_listing(_typed_listing("account-only"))

    assert refused.value.accepts == ("write_key",)
    assert (refused.value.certificate_sent, refused.value.no_certificate) == (True, None)
    assert db_session.query(Listing).filter(Listing.listing_id == "account-only").count() == 0


async def test_a_gated_publication_sent_without_a_certificate_is_explained_with_the_source_s_reason(
    gated, registry_authority
):
    reason = NoCertificate("the issuer https://accounts.example.net did not answer; run market login")

    async with _typed_client(registry_authority, reason) as client:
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
    async with _typed_client(registry_authority, _certificate()) as client:
        with pytest.raises(AdmissionRequiredError) as refused:
            await OTHER_WRITES[operation](client)

    assert refused.value.accepts == ("write_key",)
    assert refused.value.certificate_sent is True


# -- The issuers the registry pins --------------------------------------------------


@pytest.mark.parametrize("account_issuers", [(development_account_issuer(labels=(CURRENT_KID, NEXT_KID)),)])
@pytest.mark.parametrize("kid", [CURRENT_KID, NEXT_KID])
async def test_during_a_rotation_a_certificate_signed_with_either_pinned_key_verifies(
    open_gate, registry_authority, kid
):
    response = await _account_write(registry_authority, account=_certificate(key=development_issuer_key(kid)))

    assert response.status_code == 200
    assert response.json()["account"] == ACCOUNT


@pytest.mark.parametrize("account_issuers", [(development_account_issuer(labels=(NEXT_KID,)),)])
async def test_once_the_old_key_is_removed_its_certificates_are_refused(open_gate, registry_authority):
    response = await _account_write(
        registry_authority, account=_certificate(key=development_issuer_key(CURRENT_KID))
    )

    assert response.status_code == 401
    assert response.json() == {"code": "account_certificate_refused", "check": "signature"}


async def test_a_certificate_signed_by_a_key_the_registry_does_not_list_is_refused(open_gate, registry_authority):
    response = await _account_write(
        registry_authority, account=_certificate(key=development_issuer_key("development-unlisted"))
    )

    assert response.status_code == 401
    assert response.json() == {"code": "account_certificate_refused", "check": "signature"}


@pytest.mark.parametrize("account_issuers", [(development_account_issuer(max_lifetime_seconds=2100),)])
async def test_a_fresh_certificate_from_an_issuer_300_seconds_ahead_verifies_at_the_minimum_bound(
    open_gate, registry_authority
):
    # Issued at the issuer's instant, 300 seconds ahead: its 30-minute exp lies
    # exactly 2100 seconds after the registry's instant.
    response = await _account_write(registry_authority, account=_certificate(issued_at=T + 300))

    assert response.status_code == 200
    assert response.json()["account"] == ACCOUNT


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
