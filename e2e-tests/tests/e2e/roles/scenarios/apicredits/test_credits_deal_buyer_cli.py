"""Full API-credits deal, driven by `market credits buy`.

The domain's end-to-end (openspec/specs/api-credits/architecture.md, "Market shape"):

    discover → negotiate (new key) → settle → consume to 402
             → buy again into the existing key → consume succeeds
             → lane time an hour forward → each call charged once, to 402

The topology (the API-credit lane): a registry speaking the ``api_credits``
schema, the credits service, the credits storefront (derives one listing
from the lane's route for the sample app), the sample app gated by the
Python middleware, and the lane's own compute-schema registry. The buyer runs
the same `market` binary as the VM tests — its schema filter routes discovery
to the api-credits registry while leaving the compute registry alone.

Consuming runs against the gated sample app directly with the issued
bearer secret, exactly as a real client of that API would.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from market_identity import IdentityScheme
import pytest

from tests.e2e.roles.buyer_cli import (
    BuyerCli,
    _alkahest_addresses_path,
    _toml_quote,
    create_profiled_buyer_cli,
)
from tests.e2e.roles.helpers.compute_deal import advance_storefront
from tests.e2e.roles.helpers.domain_deal import (
    DealStage,
    DomainDealState,
    assert_market_run_succeeded,
    ordered_events,
)
from tests.e2e.roles.scenarios.apicredits.conftest import lane_setting

# The address the lane's route for the sample app registers
# (domains/apicredits/routes.credits.yaml), which the credits service resolves
# at issuance; the listing states none.
ROUTE_ADDRESS = "http://sample-app:8085"

log = logging.getLogger(__name__)

pytestmark = pytest.mark.e2e_credits_deal


def _registry_pin(prefix: str) -> tuple[str, dict[str, Any]]:
    url = lane_setting(f"API_CREDITS.{prefix}_URL").rstrip("/")
    return url, {
        "authority": lane_setting(f"API_CREDITS.{prefix}_AUTHORITY_ID"),
        "identities": [
            {
                "scheme": lane_setting(f"API_CREDITS.{prefix}_SCHEME"),
                "identifier": lane_setting(f"API_CREDITS.{prefix}_IDENTIFIER"),
            }
        ],
    }


@pytest.fixture(scope="module")
def credits_buyer_cli(buyer_cli_binary, tmp_path_factory) -> BuyerCli:
    """Compose API credits over the shared profile/config fixture."""
    private_key = lane_setting("BUYER.PRIVATE_KEY")
    wallet_address = lane_setting("BUYER.WALLET_ADDRESS")
    marketplace_credential = lane_setting("BUYER.MARKETPLACE_CREDENTIAL")

    rpc_url = lane_setting("BUYER.CHAIN_RPC_URL")
    if rpc_url.startswith("http://"):
        rpc_url = "ws://" + rpc_url[len("http://"):]
    elif rpc_url.startswith("https://"):
        rpc_url = "wss://" + rpc_url[len("https://"):]
    alkahest_path = _alkahest_addresses_path()
    if not alkahest_path:
        pytest.fail("Could not locate alkahest_anvil_addresses.json")

    # Every registry the buyer reads has to be pinned: discovery is
    # authenticated in both directions and the CLI refuses outright ("Missing
    # required [registry.authorities] identity pins") rather than reading an
    # index whose responses it cannot attribute. Two registries here, because
    # the schema filter routing to the credits one is what this scenario
    # exercises — so the compute registry must be pinned as well, even though
    # nothing in this scenario discovers through it.
    compute_registry, compute_pin = _registry_pin("COMPUTE_REGISTRY")
    credits_registry, credits_pin = _registry_pin("REGISTRY")
    registries = (compute_registry, credits_registry)
    authorities: dict[str, dict[str, Any]] = {
        compute_registry: compute_pin,
        credits_registry: credits_pin,
    }
    log.info("[credits_buyer_cli] registries=%s rpc=%s", registries, rpc_url)
    yield create_profiled_buyer_cli(
        binary=buyer_cli_binary,
        base=tmp_path_factory.mktemp("credits_buyer_cli"),
        domain_identity="api_credits.v1",
        marketplace_scheme=IdentityScheme.EIP191,
        marketplace_credential=marketplace_credential,
        registries=registries,
        registry_authorities=authorities,
        credential_variable="ARKHAI_E2E_BUYER_MARKETPLACE_CREDENTIAL",
        toml_sections=(
            "[wallet]",
            f"address = {_toml_quote(wallet_address)}",
            f"private_key = {_toml_quote(private_key)}",
            "",
            "[chains.anvil]",
            f"rpc_url = {_toml_quote(rpc_url)}",
            "",
            # Same reason as the VM buyer's section: a mechanism the buyer
            # has installed is not one it will use, `enabled` defaults to
            # false, and with no [Settlement] at all `credits buy` refuses
            # with "no buyer settlement mechanism is enabled" before it
            # writes its first run-log event. The credits seller prices its
            # derived listing in an anvil ERC-20, so alkahest is the
            # mechanism to select here; the section is capitalised because
            # lowercase is refused as legacy.
            "[Settlement]",
            "schema_version = 1",
            'priority = ["alkahest.v1"]',
            "",
            "[Settlement.alkahest]",
            "enabled = true",
            # The anvil chain's address book, which every Alkahest read on
            # that chain resolves through this table.
            f"address_books = {{ anvil = {_toml_quote(alkahest_path)} }}",
            'release_models = ["recipient"]',
            "trusted_oracle_addresses = []",
            "interruptible_oracle_addresses = []",
            "",
        ),
    )


@pytest.fixture(scope="module")
def credits_deal_state() -> DomainDealState:
    return DomainDealState(domain_identity="api_credits.v1")


def _forecast(secret: str, base_url: str) -> httpx.Response:
    with httpx.Client(timeout=15) as c:
        return c.get(
            f"{base_url.rstrip('/')}/api/forecast",
            headers={"Authorization": f"Bearer {secret}"},
        )


def _listing_derived(credits_storefront_admin) -> None:
    """Step the storefront's chain probe and then a derivation pass, so discovery
    reads the listing derived from the lane's route instead of racing the
    derivation's timer."""
    advance_storefront(credits_storefront_admin, "alkahest-chain-probe")
    advance_storefront(credits_storefront_admin, "listing-derivation")
    listings = credits_storefront_admin.list_listings(status="open").listings
    services = [listing.listing_resource.get("service_name") for listing in listings]
    assert services == ["weather-api"], f"no listing was derived from the lane's route: {listings}"
    assert listings[0].listing_resource.get("base_url") is None, listings[0].listing_resource


def test_credits_full_deal(
    credits_buyer_cli: BuyerCli,
    credits_deal_state: DomainDealState,
    credits_storefront_admin,
    lane_time,
) -> None:
    _listing_derived(credits_storefront_admin)

    # --- 1. Buy 3 credits into a fresh key --------------------------------
    buy = credits_buyer_cli.run([
        "credits", "buy",
        "--quantity", "3",
        "--new-key",
        # `market credits buy` has no --service-name; service selection
        # goes through the typed resource query, the same surface the
        # VM buyer filters on.
        "--resource", 'service_name="weather-api"',
        "--max-matches", "5",
        "--max-rounds", "10",
        "--poll-interval", "1.0",
        "--settlement-timeout", "300",
        "--expiration", "3600",
        "--yes",
    ], timeout=320.0)
    assert_market_run_succeeded(buy, command="market credits buy --new-key")
    lifecycle = ordered_events(
        buy.read_events(),
        "discover",
        "negotiation_started",
        "negotiation_completed",
        "settlement_submitted",
        "credentials_delivered",
        "run_ended",
    )
    credits_deal_state.complete(
        DealStage.DISCOVERY,
        listing_id=str(lifecycle[1]["listing_id"]),
    )
    credits_deal_state.complete(
        DealStage.NEGOTIATION,
        negotiation_id=str(lifecycle[-1]["negotiation_id"]),
    )
    credits_deal_state.complete(
        DealStage.SETTLEMENT,
        settlement_id=str(lifecycle[-1]["escrow_uid"]),
    )

    buy.wait_for_event("credentials_delivered", timeout=10.0)
    creds = credits_buyer_cli.credentials("credits", buy.run_id)
    secret = creds["secret"]
    base_url = creds["base_url"]
    key_id = creds["key_id"]
    assert secret and base_url and key_id, "credentials event is incomplete"
    assert base_url.rstrip("/") == ROUTE_ADDRESS
    credits_deal_state.complete(
        DealStage.DELIVERY,
        fulfillment_ref=str(lifecycle[-1]["fulfillment_uid"]),
        delivery={"key_id": key_id, "service": "weather-api"},
    )
    log.info("[credits] issued key %s, base_url %s", key_id, base_url)

    # --- 2. Consume the 3 credits, then hit 402 ---------------------------
    for i in range(3):
        r = _forecast(secret, base_url)
        assert r.status_code == 200, f"consume #{i+1} got {r.status_code}: {r.text}"
        assert r.json()["forecast"] == "sunny"

    drained = _forecast(secret, base_url)
    assert drained.status_code == 402, (
        f"expected 402 after draining, got {drained.status_code}: {drained.text}"
    )
    body = drained.json()
    assert body["error"] == "insufficient_credits"
    # The purchase pointer is the re-purchase loop's signpost.
    assert body["purchase"]["service_name"] == "weather-api"
    credits_deal_state.complete(
        DealStage.TEARDOWN,
        teardown={"kind": "grant_consumed", "status_code": drained.status_code},
    )
    credits_deal_state.assert_complete()

    # --- 3. Top up the SAME key with 3 more credits -----------------------
    topup = credits_buyer_cli.run([
        "credits", "buy",
        "--quantity", "3",
        "--key-id", key_id,
        # `market credits buy` has no --service-name; service selection
        # goes through the typed resource query, the same surface the
        # VM buyer filters on.
        "--resource", 'service_name="weather-api"',
        "--max-matches", "5",
        "--max-rounds", "10",
        "--poll-interval", "1.0",
        "--settlement-timeout", "300",
        "--expiration", "3600",
        "--yes",
    ], timeout=320.0)
    assert_market_run_succeeded(topup, command="market credits buy --key-id")
    topup.wait_for_event(
        "run_ended", predicate=lambda e: e.get("status") == "ready", timeout=10.0,
    )

    # --- 4. Consume succeeds again ------------------------------------------
    # The lane runs the sample app with no verify cache, so the very next
    # request re-verifies the key and sees the top-up.
    recovered = _forecast(secret, base_url)
    assert recovered.status_code == 200, (
        f"the first request after the top-up answered {recovered.status_code}: "
        f"{recovered.text}. The lane's sample app re-verifies every request "
        "(APICREDITS_MIDDLEWARE_VERIFY_TTL_SECONDS=0 in compose.apicredits-lane.yml)."
    )
    assert recovered.json()["forecast"] == "sunny"

    # --- 5. An hour of lane time later, each call is still charged once ----
    # Lane time moves every party an hour forward, the sample app and the
    # credits service among them, past the signing skew: the middleware's
    # signed consume requests are accepted only because both sides moved. The
    # two credits left are charged one per call, and the next call finds none.
    # A blocked skip on a wall-time run, which cannot reach the instant.
    if lane_time is None:
        pytest.skip("blocked: an hour forward needs lane time, and the run has none")
    lane_time.reach(lane_time.now() + 3600, fixed_by_agreement=False)
    for i in range(2):
        later = _forecast(secret, base_url)
        assert later.status_code == 200, f"consume #{i+1} after the advance got {later.status_code}: {later.text}"
        assert later.json()["forecast"] == "sunny"
    exhausted_again = _forecast(secret, base_url)
    assert exhausted_again.status_code == 402, exhausted_again.text
    assert exhausted_again.json()["error"] == "insufficient_credits"
