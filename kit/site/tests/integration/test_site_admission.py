"""Admission of the site's capacity routes under the admission core.

Library integration: the capacity router over a real ledger, installed under the
core in the middleware form with the site's route table and trust, over a real
SQLite replay store, reached through the typed client wherever it constructs the
request. A raw request appears only on a rejection path, and asserts the status
and whether the answer is the authority's signed answer, nothing of its body.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from market_authenticated_requests import ROUTE_FAILURE_DETAIL
from market_identity.wire import MARKET_OPERATION, MARKET_REQUEST_ID, SIGNATURE
from market_site_client import SiteCapacityClientError

from .site_authority import (
    GATED,
    HOST_ID,
    IMPOSTOR,
    OPERATOR,
    POOL_ID,
    SiteAuthority,
    migrated_ledger,
    migrated_replay_database,
    send_raw,
    send_signed,
    signed_by_authority,
    site_identity,
    start_authority,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("source")]


@pytest.fixture
def authority(tmp_path: Path) -> SiteAuthority:
    return start_authority(
        migrated_ledger(tmp_path / "ledger.sqlite3"),
        migrated_replay_database(tmp_path / "replay.sqlite3"),
    )


def _refused_with(error: SiteCapacityClientError, status: int) -> bool:
    """Whether the typed client raised for a refusal it verified as the
    authority's: an answer it cannot verify raises a subclass instead."""

    return type(error) is SiteCapacityClientError and error.status_code == status


async def test_a_signed_seller_request_is_served_and_its_answer_signed(authority: SiteAuthority):
    # The typed client verifies every answer before it returns one.
    await authority.admin_client().register_resource(HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID)

    resources = await authority.client().snapshot()

    assert [resource["resource_id"] for resource in resources] == [HOST_ID]


async def test_an_unsigned_request_stating_a_request_identity_is_refused_signed(authority: SiteAuthority):
    """A request carrying no signature is of no protocol the site accepts, and the
    refusal is signed over the request identity it states."""

    # Rejection path: the typed client signs every request.
    response = await send_raw(
        authority.app,
        "GET",
        "/api/v1/capacity/snapshot",
        headers={MARKET_OPERATION: "capacity_snapshot", MARKET_REQUEST_ID: "unsigned-1"},
    )

    assert response.status_code == 400
    assert signed_by_authority(response, method="GET", operation="capacity_snapshot", request_id="unsigned-1")


async def test_a_request_stating_no_request_identity_is_answered_unsigned(authority: SiteAuthority):
    """No request identity is invented to sign over, so the refusal carries none."""

    # Rejection path: the typed client states a request identity on every request.
    response = await send_raw(authority.app, "GET", "/api/v1/capacity/snapshot", headers={})

    assert response.status_code == 400
    assert SIGNATURE not in response.headers


async def test_an_untrusted_principal_is_refused(authority: SiteAuthority):
    with pytest.raises(SiteCapacityClientError) as refused:
        await authority.client(signer=IMPOSTOR).snapshot()

    assert _refused_with(refused.value, 403)


async def test_a_role_the_route_does_not_admit_is_refused(authority: SiteAuthority):
    """A principal trusted in a role no capacity route admits reaches none of them."""

    # Rejection path: the typed client signs only as `seller` or `admin`.
    response = await send_signed(
        authority.app,
        "GET",
        "/api/v1/capacity/snapshot",
        operation="capacity_snapshot",
        request_id="service-1",
        role="service",
        signer=GATED,
    )

    assert response.status_code == 403
    assert signed_by_authority(response, method="GET", operation="capacity_snapshot", request_id="service-1")


async def test_admin_reaches_a_route_that_names_only_seller(authority: SiteAuthority):
    resources = await authority.client(signer=OPERATOR, role="admin").snapshot()

    assert resources == []


async def test_a_role_with_no_configured_principals_is_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """A role the route admits but the deployment trusts nobody in admits nobody,
    and the operator's log names the role."""

    authority = start_authority(
        migrated_ledger(tmp_path / "ledger.sqlite3"),
        migrated_replay_database(tmp_path / "replay.sqlite3"),
        identity=site_identity({"admin": [OPERATOR.identity.identifier]}),
    )

    with caplog.at_level(logging.WARNING, logger="market_site.auth"), pytest.raises(
        SiteCapacityClientError
    ) as refused:
        await authority.client().snapshot()

    assert _refused_with(refused.value, 403)
    assert "No trusted principals configured for role 'seller'" in caplog.text


async def test_a_path_no_contract_names_is_answered_with_a_signed_404(authority: SiteAuthority):
    # Rejection path: the typed client resolves only the routes the site serves.
    response = await send_signed(
        authority.app,
        "GET",
        "/api/v1/capacity/not-a-route",
        operation="capacity_snapshot",
        request_id="unknown-1",
    )

    assert response.status_code == 404
    assert signed_by_authority(response, method="GET", operation="capacity_snapshot", request_id="unknown-1")


async def test_a_known_path_under_another_method_is_answered_with_a_signed_405(authority: SiteAuthority):
    # Rejection path: the typed client resolves only the routes the site serves.
    response = await send_signed(
        authority.app,
        "DELETE",
        "/api/v1/capacity/reservations",
        operation="capacity_reservations_list",
        request_id="delete-1",
    )

    assert response.status_code == 405
    assert response.headers["allow"] == "GET, POST"
    assert signed_by_authority(
        response, method="DELETE", operation="capacity_reservations_list", request_id="delete-1"
    )


async def test_a_release_naming_no_reservation_is_refused_signed(authority: SiteAuthority):
    """The release's resource is the reservation its body names; a body naming
    none binds no resource, and is refused before any handler runs."""

    # Rejection path: the typed client refuses to build a release naming no
    # reservation.
    response = await send_signed(
        authority.app,
        "POST",
        "/api/v1/capacity/releases",
        operation="capacity_release",
        request_id="release-1",
        body={"failure_reason": "operator"},
    )

    assert response.status_code == 400
    assert signed_by_authority(response, method="POST", operation="capacity_release", request_id="release-1")


async def test_a_route_failing_after_authentication_is_answered_with_a_signed_500(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """The failure's detail reaches the operator's log and not the caller."""

    def unreadable_ledger():
        raise RuntimeError("ledger file unreadable: internal detail")

    authority = start_authority(
        migrated_ledger(tmp_path / "ledger.sqlite3"),
        migrated_replay_database(tmp_path / "replay.sqlite3"),
        get_ledger=unreadable_ledger,
    )

    with caplog.at_level(logging.ERROR), pytest.raises(SiteCapacityClientError) as failed:
        await authority.client().snapshot()

    assert _refused_with(failed.value, 500)
    assert str(failed.value) == ROUTE_FAILURE_DETAIL
    assert "internal detail" in caplog.text
