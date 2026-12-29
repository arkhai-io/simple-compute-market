"""The registry's time: its setting, its administrator time route and status.

Application integration: the running registry, in process, through the registry's
client, whose administrator calls send the shared bearer key the registry's `/admin`
routes require. The client and the registry read this process's one time source, so a
setting moves both. The registry serves the setting of its time only when its source is
injected as it is imported, which this suite's process is not, so an injected test asks
``full_app``, which serves it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone

import injected_time
import pytest
from injected_time import InjectedTime, WallTime
from market_signed_http.fixtures.answer_check import rejection_test
from registry_client import RefusalError
from registry_client.generated.models import TimeSet

from core_registry.config import settings
from core_registry.db.models import Listing
from tests.integration.conftest import RawClient, client_of, full_app, publication

T = 1794822300
ADMIN_KEY = "admin-token"  # A development fixture; never a deployment's key.


@pytest.fixture(autouse=True)
def admin_key(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)


@pytest.fixture
async def administrator(maker_signer, registry_authority):
    """A client of ``full_app`` holding the administrator's key."""
    async with client_of(maker_signer, registry_authority, application=full_app, admin_key=ADMIN_KEY) as client:
        yield client


@pytest.fixture
def installed_source():
    """Restore the process source after a test installs its own."""
    before = injected_time.installed()
    yield
    injected_time.install(before)


@pytest.fixture
def injected_source(installed_source):
    source = InjectedTime(start=T)
    injected_time.install(source)
    return source


async def test_an_injected_registry_is_set_through_its_route_and_reports_it(
    administrator, injected_source
):
    before = await administrator.get_admin_status()
    answer = await administrator.set_time(TimeSet(now=T + 1800))
    after = await administrator.get_admin_status()
    with pytest.raises(RefusalError) as backward:
        await administrator.set_time(TimeSet(now=T))
    held = await administrator.get_admin_status()

    assert before.time.to_dict() == {"source": "injected", "now": T}
    assert (answer.source, answer.now) == ("injected", T + 1800)
    assert after.time.to_dict() == {"source": "injected", "now": T + 1800}
    assert backward.value.status == 409
    assert backward.value.code == "time_moves_forward"
    assert held.time.to_dict() == {"source": "injected", "now": T + 1800}


async def test_a_setting_that_is_no_whole_number_is_refused_unchanged(registry_authority, injected_source):
    # Rejection-path test: the client's own class refuses a time that is not an integer.
    async with RawClient(registry_authority, full_app) as raw:
        response = await raw.request(
            "POST",
            "/admin/time",
            json={"now": True},
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
            extensions=rejection_test(422, "invalid_time"),
        )

    assert response.status_code == 422
    assert injected_source.now() == T


@pytest.mark.parametrize("key", ("", "wrong-token"))
async def test_a_setting_without_the_administrator_key_is_refused_unchanged(
    maker_signer, registry_authority, injected_source, key
):
    async with client_of(maker_signer, registry_authority, application=full_app, admin_key=key) as client:
        with pytest.raises(RefusalError) as refused:
            await client.set_time(TimeSet(now=T + 1800))
        with pytest.raises(RefusalError) as unread:
            await client.get_admin_status()

    assert refused.value.status == 401
    assert unread.value.status == 401
    assert injected_source.now() == T


async def test_a_wall_time_registry_sets_no_time_and_reports_wall(
    maker_signer, registry_authority, installed_source
):
    injected_time.install(WallTime())

    async with client_of(maker_signer, registry_authority, admin_key=ADMIN_KEY) as client:
        status = await client.get_admin_status()
        with pytest.raises(RefusalError) as missing:
            await client.set_time(TimeSet(now=T))

    assert status.time.to_dict() == {"source": "wall"}
    assert missing.value.status == 404


async def test_a_publication_signed_after_an_advance_is_accepted(
    administrator, injected_source, db_session
):
    """`registry-discovery`'s "A storefront publishes after an advance": the
    registry and the storefront set to one instant 1800 s on, the storefront's
    publication, signed at that instant, is accepted."""
    await administrator.set_time(TimeSet(now=T + 1800))

    await administrator.publish_listing(
        publication(
            "after-advance",
            listing_resource={"gpu_model": "H200", "region": "us-west", "offering_mode": "vm"},
            accepted_escrows=[
                {
                    "chain_name": "anvil",
                    # Development fixture addresses; never used on a public network.
                    "escrow_address": "0x" + "11" * 20,
                    "literal_fields": {"token": "0x" + "22" * 20},
                }
            ],
            storefront_url="http://seller",
        )
    )

    db_session.expire_all()
    listing = db_session.get(Listing, "after-advance")
    # The registry stores times as UTC with no zone.
    assert listing.created_at == datetime.fromtimestamp(T + 1800, timezone.utc).replace(
        tzinfo=None
    )


@pytest.mark.parametrize(("source", "served"), (("injected", "True"), ("wall", "False")))
def test_the_composition_serves_the_time_setting_only_under_injected_time(source, served):
    """The composition root itself, started in a process of its own with
    ``TIME_SOURCE`` set: its app serves ``POST /admin/time`` only when injected."""
    started = subprocess.run(
        [
            sys.executable,
            "-c",
            "import core_registry.main as m; "
            "print(any(getattr(r, 'path', None) == '/admin/time' for r in m.app.routes))",
        ],
        env={**os.environ, "TIME_SOURCE": source},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode == 0, started.stderr
    assert started.stdout.strip().splitlines()[-1] == served


def test_a_registry_started_with_a_misspelled_source_refuses_naming_it():
    """The composition root itself, started in a process of its own with
    ``TIME_SOURCE`` set in its environment."""
    started = subprocess.run(
        [sys.executable, "-c", "import core_registry.main"],
        env={**os.environ, "TIME_SOURCE": "injectd"},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode != 0
    assert "InvalidTimeSource: TIME_SOURCE is \"wall\" or \"injected\", not 'injectd'" in (
        started.stderr
    )
