"""A buyer's RFQ answered by two respondents through the real buyer CLI in the VM lane.

Against ``registry-b``, which offers RFQs over introduction custody and lists the
lane's account double as an account issuer, a buyer and two respondents each sign in
to an account of their own with ``market login``, so each signs as its account's key
and carries its account certificate. The buyer posts an RFQ; a respondent finds it
by region and start; both respond, one offering part of the count; the buyer selects
both; and each pair reads the other's contact, a respondent reading no introduction
but its own. The registry's write gate is on, and every party presents the stack's
write-scoped bootstrap key: with a key sent, the registry judges the key alone, so
none of the three writes rests on the account (the registry's integration suite
proves an account-granted write).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from lane_double_controls import ControlClient
from market_identity import AccountIssuer, IdentityScheme

from core_buyer.account_login import AccountSettings
from e2e_harness.settings import settings
from tests.e2e.roles.buyer_cli import BuyerCli, _toml_quote, create_profiled_buyer_cli
from tests.e2e.roles.helpers.account_login_stages import AccountLoginStages, whole_seconds
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.helpers.lane_time import LaneTime

pytestmark = [
    # These holds are taken before the module reads the stack and are released
    # after its last fixture. No background timer the scenario did not ask for
    # runs while it operates on the lane.
    pytest.mark.usefixtures(
        "storefront_loops_held", "alice_loops_held",
        "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held", "capacity_reservation_watchdog_held", "alice_provisioning_held",
        "registry_loops_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources",
    ),
    pytest.mark.e2e_buyer_rfq,
]

_PARTIES = ("buyer", "first", "second")
_REGION = "DE"
_NODES = 4
_PARTIAL = 2
_NOTE = "Racked together in one hall."
#: Each party's contact, in the reserved ``.example.test`` domain.
_CONTACTS = {party: {"email": f"{party}@rfq-lane.example.test"} for party in _PARTIES}


@dataclass
class RfqLaneState:
    signed_in: dict[str, str] = field(default_factory=dict)
    start_latest: str = ""
    rfq: dict[str, Any] | None = None
    found: bool = False
    responses: dict[str, dict[str, Any]] = field(default_factory=dict)
    introductions: dict[str, str] = field(default_factory=dict)
    read: bool = False


def _setting(name: str) -> str:
    value = str(settings.get(name, "") or "")
    if not value:
        pytest.fail(f"{name} is not configured for this lane")
    return value


def _account_seconds(name: str) -> int:
    try:
        return whole_seconds(f"ACCOUNT.{name}", settings.get(f"ACCOUNT.{name}"))
    except ValueError as error:
        pytest.fail(str(error))


def _instant(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _market(party: BuyerCli, *arguments: str) -> dict[str, Any]:
    """``market rfq <arguments>`` run without a terminal, answering JSON."""
    run = party.run(["rfq", *arguments])
    assert run.returncode == 0, run.stderr()
    return json.loads(run.stdout())


@pytest.fixture(scope="module")
def rfq_state() -> RfqLaneState:
    return RfqLaneState()


@pytest.fixture(scope="module")
def account_controls() -> Iterator[ControlClient]:
    with ControlClient(
        _setting("ACCOUNT.ISSUER"),
        token=_setting("ACCOUNT.CONTROL_TOKEN"),
        ca_bundle_path=_setting("ACCOUNT.CA_BUNDLE_PATH"),
    ) as controls:
        yield controls


@pytest.fixture(scope="module")
def parties(buyer_cli_binary: Path, tmp_path_factory) -> dict[str, BuyerCli]:
    """Each party's isolated buyer home, configured for ``registry-b`` alone with
    the account double as its issuer.

    The marketplace credential seeds the profile each home starts with; the
    account profile ``market login`` writes replaces it, so the three parties sign
    as three accounts' keys.
    """
    registry_url = _setting("REGISTRY_B.API_URL").rstrip("/")
    authority = {
        "authority": _setting("REGISTRY_B.AUTHORITY_ID"),
        "identities": [{"scheme": "eip191", "identifier": _setting("REGISTRY_B.IDENTIFIER")}],
    }
    sections = (
        "[registry.auth]",
        f"{_toml_quote(registry_url)} = {_toml_quote(_setting('REGISTRY.BOOTSTRAP_API_KEY'))}",
        "",
        "[Account]",
        f"issuer = {_toml_quote(_setting('ACCOUNT.ISSUER'))}",
        f"client_id = {_toml_quote(_setting('ACCOUNT.CLIENT_ID'))}",
        f"ca_bundle_path = {_toml_quote(_setting('ACCOUNT.CA_BUNDLE_PATH'))}",
        "",
    )
    return {
        party: create_profiled_buyer_cli(
            binary=buyer_cli_binary,
            base=tmp_path_factory.mktemp(f"rfq_{party}"),
            domain_identity="vms.compute",
            marketplace_scheme=IdentityScheme(
                str(settings.BUYER.get("marketplace_scheme", "eip191") or "eip191")
            ),
            marketplace_credential=_setting("BUYER.MARKETPLACE_CREDENTIAL"),
            registries=(registry_url,),
            registry_authorities={registry_url: authority},
            toml_sections=sections,
            credential_variable="ARKHAI_E2E_BUYER_MARKETPLACE_CREDENTIAL",
        )
        for party in _PARTIES
    }


@pytest.fixture(scope="module")
def contact_files(tmp_path_factory) -> dict[str, Path]:
    directory = tmp_path_factory.mktemp("rfq_contacts")
    files = {}
    for party, contact in _CONTACTS.items():
        files[party] = directory / f"{party}.json"
        files[party].write_text(json.dumps(contact), encoding="utf-8")
    return files


class TestStage00_Accounts:
    def test_00a_each_party_signs_in_to_an_account_of_its_own(
        self, parties, account_controls, rfq_state, lane_time: LaneTime | None,
    ):
        assert lane_time is not None, "the VM RFQ lane needs its injected time"
        service = AccountSettings(
            issuer=_setting("ACCOUNT.ISSUER"), client_id=_setting("ACCOUNT.CLIENT_ID"),
            ca_bundle_path=Path(_setting("ACCOUNT.CA_BUNDLE_PATH")),
        )
        issuer = AccountIssuer.model_validate(settings.get("ACCOUNT.ISSUER_ENTRY"))
        for party, cli in parties.items():
            # The double signs in the account it was last programmed with, so
            # each party's login follows its own programming.
            account = account_controls.program_account(str(uuid.uuid4()))
            completed = AccountLoginStages(
                cli, service, issuer=issuer, subject=account.subject,
                grace_seconds=_account_seconds("REFRESH_REUSE_GRACE_SECONDS"),
                clock_bound_seconds=_account_seconds("CLOCK_BOUND_SECONDS"), clock=lane_time,
            ).code_login()
            principal = completed.profile.primary_principal.identifier
            assert principal == account.key.x
            selected = cli.run(["profile", "select", "account"])
            assert selected.returncode == 0, selected.stderr()
            rfq_state.signed_in[party] = principal
        assert len(set(rfq_state.signed_in.values())) == len(_PARTIES)


class TestStage01_Create:
    def test_01a_the_buyer_posts_an_rfq(self, parties, rfq_state, lane_time: LaneTime | None):
        require_state(rfq_state, "signed_in")
        assert lane_time is not None
        now = lane_time.now()
        rfq_state.start_latest = _instant(now + int(timedelta(days=37).total_seconds()))
        created = _market(
            parties["buyer"], "create", "--node-count", str(_NODES), "--region", _REGION,
            "--start-earliest", _instant(now + int(timedelta(days=30).total_seconds())),
            "--start-latest", rfq_state.start_latest,
            "--term-seconds", str(int(timedelta(days=30).total_seconds())), "--note", _NOTE,
        )
        assert created["state"] == "open"
        assert created["buyer_reference"]
        assert _market(parties["buyer"], "show", created["rfq_id"])["note"] == _NOTE
        rfq_state.rfq = created


class TestStage02_Discovery:
    def test_02a_a_respondent_finds_the_rfq_by_region_and_start(self, parties, rfq_state):
        require_state(rfq_state, "rfq", "start_latest")
        assert rfq_state.rfq is not None
        found = _market(
            parties["first"], "search", "--query",
            f"region={_REGION} start_from>={rfq_state.start_latest}", "--limit", "200",
        )
        ids = [item["rfq_id"] for item in found["items"]]
        assert rfq_state.rfq["rfq_id"] in ids, found
        item = next(item for item in found["items"] if item["rfq_id"] == rfq_state.rfq["rfq_id"])
        assert item["request"]["node_count"] == _NODES
        # A note is shown only in the RFQ's detail, never in a search.
        assert _NOTE not in json.dumps(found)
        rfq_state.found = True


class TestStage03_Responses:
    @pytest.mark.parametrize(("party", "nodes"), [("first", _PARTIAL), ("second", _NODES)])
    def test_03a_each_respondent_responds_consenting_to_share_its_contact(
        self, parties, contact_files, rfq_state, party, nodes,
    ):
        require_state(rfq_state, "found")
        assert rfq_state.rfq is not None
        responded = _market(
            parties[party], "respond", rfq_state.rfq["rfq_id"], "--node-count", str(nodes),
            "--counterparty", rfq_state.rfq["buyer_reference"],
            "--contact-file", str(contact_files[party]), "--consent", "--json",
        )
        assert (responded["state"], responded["node_count"]) == ("pending", nodes)
        rfq_state.responses[party] = responded

    def test_03b_the_buyer_reads_both_responses(self, parties, rfq_state):
        require_state(rfq_state, "responses")
        assert rfq_state.rfq is not None
        detail = _market(parties["buyer"], "show", rfq_state.rfq["rfq_id"])
        counts = {row["respondent_reference"]: row["node_count"] for row in detail["responses"]}
        assert counts == {
            rfq_state.responses["first"]["respondent_reference"]: _PARTIAL,
            rfq_state.responses["second"]["respondent_reference"]: _NODES,
        }


class TestStage04_Selection:
    @pytest.mark.parametrize("party", ["first", "second"])
    def test_04a_the_buyer_selects_each_response(self, parties, contact_files, rfq_state, party):
        require_state(rfq_state, "responses")
        assert rfq_state.rfq is not None
        selected = _market(
            parties["buyer"], "select", rfq_state.rfq["rfq_id"],
            "--counterparty", rfq_state.responses[party]["respondent_reference"],
            "--contact-file", str(contact_files["buyer"]), "--consent", "--json",
        )
        assert selected["state"] == "selected"
        assert selected["introduction_id"]
        rfq_state.introductions[party] = selected["introduction_id"]


class TestStage05_Introductions:
    @pytest.mark.parametrize("party", ["first", "second"])
    def test_05a_each_pair_reads_the_other_s_contact(self, parties, rfq_state, party):
        require_state(rfq_state, "introductions")
        introduction = rfq_state.introductions[party]
        by_owner = _market(parties["buyer"], "introduction", "show", introduction, "--json")
        by_respondent = _market(
            parties[party], "introduction", "show", introduction, "--role", "seller", "--json",
        )
        assert by_owner["counterparty_contact"] == _CONTACTS[party]
        assert by_respondent["counterparty_contact"] == _CONTACTS["buyer"]
        assert by_owner["retention"] == by_respondent["retention"]

    def test_05b_a_respondent_reads_no_introduction_but_its_own(self, parties, rfq_state):
        require_state(rfq_state, "introductions")
        refused = parties["second"].run(
            ["rfq", "introduction", "show", rfq_state.introductions["first"], "--role", "seller"]
        )
        assert refused.returncode == 1, refused.stderr()
        assert "rfq_introduction_not_found" in refused.stderr()
        rfq_state.read = True


class TestStage06_Close:
    def test_06a_the_buyer_closes_the_rfq(self, parties, rfq_state):
        require_state(rfq_state, "read")
        assert rfq_state.rfq is not None
        closed = _market(parties["buyer"], "close", rfq_state.rfq["rfq_id"])
        assert closed["state"] == "closed"
