"""The bare-metal chart's values schema carries the definition its typed models generate.

The definition keeps secret-marked fields out of the chart's pass-through
``config`` and closes every typed section, so a key the storefront does not read
is refused where the configuration is written. These tests fail when the
committed schema is stale, so a model or registration change cannot reach the
chart without regenerating it (``make helm-values-schema``). The generator's own
rules are tested with ``market_config.values_schema``; these cover the
definition the bare-metal storefront's settings produce. The chart's render
tests assert what Helm then refuses and accepts.
"""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft7Validator
from market_config.values_schema import any_case, stale_files
from market_delivery import RESERVED_SECTION_KEYS

from arkhai_bare_metal_storefront import values_schema
from arkhai_bare_metal_storefront.config import BareMetalStorefrontSettings

REPO = Path(__file__).resolve().parents[4]
SCHEMAS = tuple(REPO / relative for relative in values_schema.SCHEMA_FILES)


def _field(node: dict, name: str):
    """A field's schema, keyed by the any-case pattern for ``name``."""
    return node["patternProperties"][any_case(name)]


def _allowed(node: dict, *names: str) -> bool:
    patterns = {p for p, schema in node["patternProperties"].items() if schema is not False}
    return patterns == {any_case(n) for n in names}


def _walk(node):
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def test_the_committed_values_schema_carries_the_generated_definition() -> None:
    definition = values_schema.storefront_config_definition()
    stale = stale_files(SCHEMAS, definition, name=values_schema.DEFINITION)
    assert not stale, f"regenerate with `make helm-values-schema`: {[str(p) for p in stale]}"


def test_the_command_checks_the_schema_file_the_storefront_names() -> None:
    """The command ``make helm-values-schema`` runs finds the one file the
    storefront names, its own chart's, under the repository root it is given."""
    assert values_schema.SCHEMA_FILES == ("helm/charts/bare-metal-storefront/values.schema.json",)
    assert values_schema.main(["check", "--root", str(REPO)]) == 0


def test_the_document_is_closed_to_the_settings_the_storefront_reads() -> None:
    definition = values_schema.storefront_config_definition()

    assert definition["additionalProperties"] is False
    # The storefront reads its dispute credentials from its secret overlay
    # alone, and the CLI alone reads [Administrator], so both are refused here.
    refused = {"disputecredential", "administrator"}
    assert _allowed(definition, *(set(BareMetalStorefrontSettings.model_fields) - refused))
    for name in refused:
        assert _field(definition, name) is False, name
    for section in ("Identity", "registry", "capacity", "pricing", "negotiation", "Wallet"):
        assert _field(definition, section)["additionalProperties"] is False, section
    peer = _field(_field(definition, "Identity"), "service_peers")["additionalProperties"]
    assert peer["additionalProperties"] is False
    assert _allowed(peer, "role", "site_id", "principals")
    chain = _field(definition, "Chains")["additionalProperties"]
    assert chain["additionalProperties"] is False
    assert _allowed(chain, "rpc_url", "chain_id")


def test_the_wallet_key_is_refused_and_the_registry_takes_no_write_token() -> None:
    definition = values_schema.storefront_config_definition()

    wallet = _field(definition, "Wallet")
    assert _field(wallet, "private_key") is False
    assert _allowed(wallet, "address")
    assert _allowed(_field(definition, "registry"), "urls", "authorities")


def test_the_durations_carry_their_bounds_from_the_shared_type() -> None:
    capacity = _field(values_schema.storefront_config_definition(), "capacity")

    poll = _field(capacity, "poll_interval")
    assert poll["type"] == ["number", "null"]
    assert poll["exclusiveMinimum"] == 0
    assert poll["maximum"] > 0


def test_settlement_is_closed_to_the_registered_mechanisms() -> None:
    settlement = _field(values_schema.storefront_config_definition(), "Settlement")

    assert settlement["additionalProperties"] is False
    assert _allowed(
        settlement, "schema_version", "priority", "alkahest", "arkhai_payments", "contact",
        "rate_servicing",
    )
    assert _allowed(
        _field(settlement, "rate_servicing"), "alkahest", "arkhai_payments", "contact"
    )


def test_delivery_states_the_kits_own_settings_and_types_installed_sinks() -> None:
    delivery = _field(values_schema.storefront_config_definition(), "Delivery")

    assert set(values_schema.DELIVERY_SETTINGS) == RESERVED_SECTION_KEYS
    for name in RESERVED_SECTION_KEYS:
        assert _field(delivery, name) is not False


def test_delivery_states_the_settings_the_vm_chart_does() -> None:
    """``[Delivery]``'s own settings are stated by each storefront's generator,
    the delivery kit naming them only; they must agree. Read from the VM chart's
    committed definition, which VM's own drift test holds to its code, so
    neither storefront imports the other."""
    delivery = _field(values_schema.storefront_config_definition(), "Delivery")
    vm = json.loads((REPO / "helm" / "charts" / "storefront" / "values.schema.json").read_text())
    vm_delivery = _field(vm["definitions"]["storefrontServiceConfig"], "Delivery")

    for name in RESERVED_SECTION_KEYS:
        assert _field(delivery, name) == _field(vm_delivery, name), name
    for sink in ("apprise", "file", "smtp", "webhook"):
        assert _field(delivery, sink)["additionalProperties"] is False


def _refusals(config: dict) -> list[str]:
    validator = Draft7Validator(values_schema.storefront_config_definition())
    return [error.message for error in validator.iter_errors(config)]


_DISPUTE_CREDENTIAL = {
    "interface": "arkhai.mediation.v1",
    "origin": "https://dispute.example",
    "account": "acct_example",
    "record_key": "ed25519:example",
}


def test_a_dispute_credential_is_refused_whole() -> None:
    """A dispute credential reaches the storefront only through its secret
    overlay, never by a variable its configuration names, so no entry is
    accepted in ``config``: not with its token, not naming a variable, not
    without either, and not as null, in any spelling of the section."""
    assert _field(values_schema.storefront_config_definition(), "DisputeCredential") is False
    for section in ("DisputeCredential", "disputecredential", "DISPUTECREDENTIAL"):
        for stated in (
            [{**_DISPUTE_CREDENTIAL, "api_key": "a-token"}],
            [{**_DISPUTE_CREDENTIAL, "api_key_env": "DISPUTE_API_KEY"}],
            [_DISPUTE_CREDENTIAL],
            [],
            None,
        ):
            assert _refusals({section: stated}), (section, stated)


def test_a_payments_key_named_by_variable_is_refused() -> None:
    """The payments key reaches the storefront only through its secret overlay,
    so ``api_key_env`` is refused beside ``api_key``, in any spelling and as
    null; the rest of the section stays accepted."""
    settlement = _field(values_schema.storefront_config_definition(), "Settlement")
    payments = _field(settlement, "arkhai_payments")
    assert _field(payments, "api_key") is False
    assert _field(payments, "api_key_env") is False
    accepted = {"enabled": True, "service_url": "https://payments.example"}
    assert not _refusals({"Settlement": {"arkhai_payments": accepted}})
    for spelling in ("api_key_env", "API_KEY_ENV", "Api_Key_Env"):
        for value in ("ARKHAI_PAYMENTS_API_KEY", None):
            stated = {"Settlement": {"Arkhai_Payments": {**accepted, spelling: value}}}
            assert _refusals(stated), (spelling, value)


def test_a_null_removing_a_section_a_field_or_a_delivery_instance_validates() -> None:
    """A values file's ``null`` removes the key it names, so the definition lets
    it through wherever the key is accepted."""
    for config in (
        {"Settlement": None, "capacity": None},
        {"Wallet": {"address": None}, "capacity": {"poll_interval": None}},
        {"Settlement": {"priority": None, "alkahest": None}},
        {"Delivery": {"enabled": ["audit"], "audit": None, "file": None}},
        {"Identity": {"service_peers": {"site": {"principals": [{"scheme": None}]}}}},
    ):
        assert not _refusals(config), config


def test_a_refused_key_stays_refused_as_null() -> None:
    """A secret, and a key the storefront does not read, are refused whatever
    their value; the storefront keeps no retired-key catalogue, its closed
    document refusing every key it does not read."""
    # Each pair is refused with the key stated as null and accepted without it,
    # so the refusal is that key's.
    for refused, accepted in (
        ({"Wallet": {"private_key": None}}, {"Wallet": {}}),
        ({"wallet": {"PRIVATE_KEY": None}}, {"wallet": {}}),
        ({"negotiation_timeout": None}, {}),
        (
            {"Delivery": {"enabled": ["hook"], "hook": {"sink": "webhook", "url": None}}},
            {"Delivery": {"enabled": ["hook"], "hook": {"sink": "webhook"}}},
        ),
    ):
        assert _refusals(refused), refused
        assert not _refusals(accepted), accepted


def test_the_definition_carries_no_defaults_references_or_markers() -> None:
    for node in _walk(values_schema.storefront_config_definition()):
        if isinstance(node, dict):
            assert not {"default", "$ref", "$defs", "secret", "required"} & set(node), node


def test_authenticated_requests_take_two_positive_whole_seconds() -> None:
    section = _field(values_schema.storefront_config_definition(), "authenticated_requests")

    assert section["additionalProperties"] is False
    assert _allowed(section, "recorded_outcome_retention_seconds", "replay_prune_interval_seconds")
    validator = Draft7Validator(section)
    assert validator.is_valid({"recorded_outcome_retention_seconds": 600})
    for refused in (
        {"recorded_outcome_retention_seconds": 0},
        {"replay_prune_interval_seconds": -1},
        {"replay_prune_interval_seconds": "a-day"},
        {"retention": 60},
    ):
        assert not validator.is_valid(refused), refused


def test_the_storefront_connection_is_closed_to_the_settings_it_reads() -> None:
    section = _field(values_schema.storefront_config_definition(), "StorefrontConnection")

    assert section["additionalProperties"] is False
    assert _allowed(
        section,
        "service_document",
        "environment",
        "directory_principals",
        "payout_probe_interval_seconds",
        "payout_probe_timeout_seconds",
        "installed",
    )
    validator = Draft7Validator(section)
    digest = "0" * 64
    assert validator.is_valid(
        {
            "service_document": "https://example.test/.well-known/arkhai/seller-services.json",
            "Installed": {
                "connection": "sc_01JF8Q2W7KEXAMPLE",
                "case": "paid",
                "owns": [{"setting": "Settlement.arkhai_payments.api_key", "sha256": digest}],
            },
        }
    )
    for refused in (
        {"installed": {"connection": "sc_01JF8Q2W7KEXAMPLE", "case": "lapsed"}},
        {"installed": {"connection": "", "case": "paid"}},
        {"installed": {"connection": "sc_01JF8Q2W7KEXAMPLE", "case": "paid", "api_key": "x"}},
        {"installed": {"connection": "sc_01JF8Q2W7KEXAMPLE", "case": "paid",
                       "owns": [{"setting": "wallet.private_key", "sha256": "short"}]}},
        {"payout_probe_interval_seconds": 0},
        {"payout_clock_margin_seconds": 60},
        {"service_url": "https://example.test"},
    ):
        assert not validator.is_valid(refused), refused
