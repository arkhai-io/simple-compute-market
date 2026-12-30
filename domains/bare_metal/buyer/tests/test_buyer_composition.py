from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import typer
from arkhai_bare_metal_buyer import cli
from arkhai_bare_metal_buyer.cli import (
    _IntroductionContext,
    _json,
    _safe_projection,
    bare_metal_app,
    bare_metal_listing_params,
    settlement_app,
)
from arkhai_bare_metal_buyer.config import load_bare_metal_buyer_config
from arkhai_bare_metal_buyer.plugin import domain
from arkhai_bare_metal_buyer.settlement_composition import buyer_term_context
from core_buyer.cli import build_app
from market_contact_exchange import ContactSettlementConfig, contact_accepted_obligation_builder
from market_core.schemas import SettlementPlan, derive_settlement_option_id
from market_settlement_runtime import derive_obligation_ref
from market_core import DomainCapability
from typer.testing import CliRunner
from market_identity import IdentityScheme, TrustedIdentitySet, create_signer
from pydantic import BaseModel
from registry_client.fixtures.filter_specifications import build_filter_specification
from registry_client.fixtures.listings import build_listing, build_listing_detail, build_listing_page
from registry_client.generated.models.filter_specification import FilterSpecification
from registry_client.generated.models.listing_detail import ListingDetail
from registry_client.generated.models.listing_page import ListingPage
from seller import BUYER_SIGNER, SELLER_SIGNER, SELLER_TRUST, reaching

PRINCIPAL = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def test_config_is_secret_free_and_strict(tmp_path: Path) -> None:
    path = tmp_path / "buyer.toml"
    path.write_text(
        """
[bare_metal]
registry_url = "https://registry.example"
registry_authority = "registry-prod"
registry_principals = [{scheme = "ed25519", identifier = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}]
default_duration_seconds = 7200
""".strip(),
        encoding="utf-8",
    )
    config = load_bare_metal_buyer_config(path)
    assert config.default_duration_seconds == 7200
    assert config.registry_trust.identities[0].identifier == PRINCIPAL

    path.write_text(
        path.read_text() + '\nprivate_key = "forbidden"\n', encoding="utf-8"
    )
    with pytest.raises(ValueError):
        load_bare_metal_buyer_config(path)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("livemode = true\n", True, id="declared live"),
        pytest.param("", False, id="undeclared"),
    ],
)
def test_the_payments_mode_in_the_file_reaches_the_loaded_config(
    tmp_path: Path, line: str, expected: bool
) -> None:
    # Development fixtures: a placeholder service identity and accounts, never
    # for use on a public network.
    path = tmp_path / "buyer.toml"
    path.write_text(
        f"""
[bare_metal]
registry_url = "https://registry.example"
registry_authority = "registry-prod"
registry_principals = [{{scheme = "ed25519", identifier = "{PRINCIPAL}"}}]
payer_account = "11111111-1111-4111-8111-111111111111"

[bare_metal.arkhai_payments]
enabled = true
service_url = "http://127.0.0.1:9"
service_identity = {{scheme = "ed25519", identifier = "{PRINCIPAL}"}}
fee_bps = 250
development_auth = true
{line}""".strip(),
        encoding="utf-8",
    )
    config = load_bare_metal_buyer_config(path)
    assert config.arkhai_payments is not None
    assert config.arkhai_payments.livemode is expected


def test_transient_action_material_is_not_rendered() -> None:
    safe = _safe_projection(
        {
            "status": "awaiting_action",
            "action": {
                "kind": "redirect",
                "expires_at_unix": 123,
                "url": "https://provider.example/secret",
                "bank_instructions": {"account": "123"},
            },
        }
    )
    assert safe == {
        "status": "awaiting_action",
        "action_required": {"kind": "redirect", "expires_at_unix": 123},
    }


def test_plugin_declares_real_buyer_capability() -> None:
    contract = domain
    assert DomainCapability.BUYER in contract.declared_capabilities
    assert contract.buyer is not None
    assert contract.buyer.register_commands is not None


def test_json_output_serializes_nested_wire_models(capsys) -> None:
    class NestedWireModel(BaseModel):
        value: str

    class WireResponse:
        def to_dict(self):
            return {"results": [NestedWireModel(value="ready")]}

    _json(WireResponse())

    assert json.loads(capsys.readouterr().out) == {
        "results": [{"value": "ready"}],
    }



def test_introduction_commands_are_registered() -> None:

    names = {command.name for command in bare_metal_app.registered_commands}
    # The payment purchase and the introduction request are top-level commands.
    assert {"request-introduction", "buy"} <= names
    (contact,) = [
        group for group in settlement_app.registered_groups if group.name == "contact"
    ]
    commands = {command.name for command in contact.typer_instance.registered_commands}
    assert commands == {"introduce"}
    (introduction,) = contact.typer_instance.registered_groups
    assert introduction.name == "introduction"
    assert {command.name for command in introduction.typer_instance.registered_commands} == {
        "end"
    }


def test_settlement_commands_sit_under_the_bare_metal_command() -> None:
    """Spec scenario "Bare metal's settlement commands are namespaced": the
    plugin registers one root command, so it composes beside a domain whose
    `settlement` group is at the root, as VM's is."""
    root = typer.Typer()
    cli.register_commands(root)

    assert [group.name for group in root.registered_groups] == ["bare-metal"]
    assert root.registered_commands == []
    (settlement,) = [
        group for group in bare_metal_app.registered_groups if group.name == "settlement"
    ]
    assert settlement.typer_instance is settlement_app

    app = build_app(domains=[domain])
    runner = CliRunner()
    namespaced = runner.invoke(app, ["bare-metal", "settlement", "contact", "--help"])
    assert namespaced.exit_code == 0, namespaced.output
    assert "introduce" in namespaced.output
    assert runner.invoke(app, ["settlement", "contact", "--help"]).exit_code != 0


def test_the_context_builds_sinks_before_recovering_the_deal(monkeypatch) -> None:
    """A misconfigured sink is refused before anything is revealed."""

    order: list[str] = []
    deal = SimpleNamespace(
        negotiation_id="neg-1",
        settlement_plan={"obligations": []},
        seller_url="https://seller.invalid",
        buyer_principal=None,
    )
    identity = SimpleNamespace(signer=object(), profile_id="profile-1")

    def sinks(config):
        order.append("sinks")
        return SimpleNamespace(sinks=(), warnings=())

    def recovered(run_id, config):
        order.append("deal")
        return deal, identity, lambda: None

    monkeypatch.setattr(cli, "load_buyer_delivery_sinks", sinks)
    monkeypatch.setattr(cli, "_recovered_deal", recovered)

    run = cli._IntroductionContext().recover("run-1", None, deliver=True)
    assert order == ["sinks", "deal"]
    assert run.deliver is not None

    order.clear()
    quiet = cli._IntroductionContext().recover("run-1", None, deliver=False)
    assert order == ["deal"]
    assert quiet.deliver is None


def test_an_introduction_command_verifies_against_the_publisher_set_the_resolver_reads(
    monkeypatch,
) -> None:
    """The command's storefront client trusts what the resolver reads, once a request.

    The run recorded the seller's first publisher set; the deal's trust resolver
    now reads a rotated one, and the rotated set is the one the command's
    storefront client addresses its request to and verifies the answer against.
    """

    buyer, seller = BUYER_SIGNER, SELLER_SIGNER
    rotated_signer = create_signer(IdentityScheme.ED25519, bytes([3]) * 32)
    rotated = TrustedIdentitySet(identities=(rotated_signer.identity,))
    settlement = {
        "schema": "contact-exchange.v1",
        "profile": "default",
        "channel": "email",
        "terms": "Quoted per engagement.",
        "claimant_principal": seller.identity.model_dump(mode="json"),
    }
    artifacts = contact_accepted_obligation_builder(
        ContactSettlementConfig(),
        {"option_id": derive_settlement_option_id(settlement=settlement), "settlement": settlement},
        {
            "buyer_principal": buyer.identity,
            "seller_principal": seller.identity,
            "expiration_unix": 4_000_000_000,
        },
    )
    plan = SettlementPlan.model_validate(
        {"obligations": [artifacts.obligation], "service_terms": dict(artifacts.service_terms)}
    )
    ref = derive_obligation_ref("neg-1", 0, plan.obligations[0].model_dump(mode="json"))
    deal = SimpleNamespace(
        negotiation_id="neg-1",
        settlement_plan=plan.model_dump(mode="json"),
        seller_url="https://seller.invalid",
        publisher_principals=TrustedIdentitySet(identities=(seller.identity,)),
    )
    identity = SimpleNamespace(signer=buyer, profile_id="profile-1")
    resolved: list[TrustedIdentitySet] = []

    def trust() -> TrustedIdentitySet:
        resolved.append(rotated)
        return rotated

    revealed = {
        "obligation_ref": ref,
        "mechanism": "contact-exchange.v1",
        "revealed": True,
        "introduction": {"listing_id": "listing-1"},
        "counterparty_contact": {"email": "seller@example.test"},
    }
    monkeypatch.setattr(cli, "_recovered_deal", lambda run_id, config: (deal, identity, trust))

    with reaching(lambda _request: revealed, signer=rotated_signer) as storefront:
        result = CliRunner().invoke(settlement_app, ["contact", "introduction", "--run-id", "run-1"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["counterparty_contact"] == {"email": "seller@example.test"}
    assert resolved == [rotated]
    [request] = storefront.received
    assert (request.method, str(request.url)) == ("GET", f"https://seller.invalid/api/v1/introductions/{ref}")
    assert request.headers["market-operation"] == "introduction_read"
    assert request.headers["market-resource"] == ref


def _no_answer(request: httpx.Request) -> dict:
    raise httpx.ConnectError("connection refused", request=request)


@pytest.mark.parametrize("verb", ["result", "access"])
@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (lambda _request: (409, {"detail": "outside an active lease"}), "outside an active lease"),
        (_no_answer, "connection refused"),
    ],
    ids=["refused", "unanswered"],
)
def test_a_delivery_read_that_fails_says_why_in_one_line(monkeypatch, verb, answer, said) -> None:
    deal = SimpleNamespace(negotiation_id="neg-1", seller_url="https://seller.invalid")
    identity = SimpleNamespace(signer=BUYER_SIGNER, profile_id="profile-1")
    monkeypatch.setattr(cli, "_recovered_deal", lambda run_id, config: (deal, identity, lambda: SELLER_TRUST))

    with reaching(answer):
        result = CliRunner().invoke(bare_metal_app, [verb, "--run-id", "run-1"])

    assert result.exit_code == 1
    [line] = result.stderr.splitlines()
    assert line.startswith("Delivery read failed: ") and said in line


# The two compute-schema filters these tests query, declared as a registry does.
_FILTER_SPEC = build_filter_specification(
    {"name": "gpu_model"},
    {"name": "gpu_count_min", "query_name": "gpu_count", "query_aliases": ["gpu_count_min"],
     "path": "$.listing_resource.gpu_count", "op": "range", "value_type": "integer",
     "alias_kind": "lower_bound"},
    schema_id="compute.market", schema_version=2, etag="spec-etag-1",
)


class _SpecClient:
    def __init__(self) -> None:
        self.spec_reads = 0

    def get_filter_spec_sync(self) -> FilterSpecification:
        self.spec_reads += 1
        return _FILTER_SPEC


def test_a_listing_read_is_always_restricted_to_bare_metal() -> None:
    client = _SpecClient()

    assert bare_metal_listing_params(client, None, registry_url="https://registry") == {
        "filters": {"offering_mode": "bare_metal"}
    }
    assert client.spec_reads == 0


class _Registry:
    """The registry's client: ten listings of the 17 that match, or one read alone."""

    def __init__(self) -> None:
        self.searches: list[dict] = []

    def __enter__(self) -> _Registry:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def list_listings_sync(self, **search) -> ListingPage:
        self.searches.append(search)
        return build_listing_page((build_listing(f"listing-{n}") for n in range(10)), total=17)

    def get_listing_sync(self, listing_id: str) -> ListingDetail:
        return build_listing_detail(build_listing(listing_id, storefront_url="https://seller.example"))


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> _Registry:
    client = _Registry()
    monkeypatch.setattr(
        cli, "load_bare_metal_buyer_config", lambda _path: SimpleNamespace(registry_url="https://registry")
    )
    monkeypatch.setattr(cli, "fresh_identity", lambda: None)
    monkeypatch.setattr(cli, "registry_client", lambda _config, _identity: client)
    return client


def test_list_prints_how_many_listings_match_beside_its_page(registry: _Registry) -> None:
    result = CliRunner().invoke(bare_metal_app, ["list", "--limit", "10"])

    assert result.exit_code == 0, result.output
    printed = json.loads(result.stdout)
    assert (printed["total"], printed["count"], len(printed["listings"])) == (17, 10, 10)
    assert registry.searches == [{"limit": 10, "filters": {"offering_mode": "bare_metal"}}]


def test_show_prints_what_the_publisher_published_beside_the_registry_s_own_fields(registry: _Registry) -> None:
    result = CliRunner().invoke(bare_metal_app, ["show", "listing-1"])

    assert result.exit_code == 0, result.output
    printed = json.loads(result.stdout)
    assert (printed["listing_id"], printed["storefront_url"]) == ("listing-1", "https://seller.example")


def test_a_resource_query_compiles_against_the_registry_and_carries_its_etag() -> None:
    params = bare_metal_listing_params(
        _SpecClient(), "gpu_model=H200 gpu_count>=8", registry_url="https://registry"
    )

    assert params["filter_spec_etag"] == "spec-etag-1"
    assert params["filters"]["offering_mode"] == "bare_metal"
    assert set(params["filters"]) == {"offering_mode", "gpu_model", "gpu_count_min"}


def test_a_field_the_registry_does_not_declare_is_refused_before_any_read() -> None:
    with pytest.raises(typer.BadParameter, match="--resource|region"):
        bare_metal_listing_params(
            _SpecClient(), "region=us-west", registry_url="https://registry"
        )


@pytest.mark.parametrize(
    ("waivers", "allowed"),
    [
        (frozenset({"no_delivery_deadline"}), True),
        (frozenset({"no_penalty", "charged_preemption", "charged_term_end"}), False),
        (frozenset(), False),
    ],
    ids=["deadline-waiver", "every-other-waiver", "none"],
)
def test_only_the_deadline_waiver_lets_the_codec_admit_a_missing_deadline(waivers, allowed) -> None:
    context = buyer_term_context("arkhai.payments.v1", waivers=waivers)

    assert context.allow_missing_delivery_deadline is allowed
