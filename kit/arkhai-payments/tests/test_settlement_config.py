from __future__ import annotations

import asyncio
import json
import tomllib
from collections.abc import Mapping
from typing import Any

import market_arkhai_payments.settlement_config as settlement_config
import pytest
from market_arkhai_payments import PaymentsClient
from market_core.schemas import PriceBasis, SettlementOption, derive_settlement_option_id
from market_arkhai_payments.settlement_config import (
    ARKHAI_PAYMENTS_MECHANISM,
    ArkhaiPaymentsConfig,
    ArkhaiPaymentsConfigurationError,
    arkhai_payments_option_builder,
    arkhai_payments_preflight,
    create_arkhai_payments_registration,
    payments_client_for_owner,
    payments_livemode,
    resolve_payments_api_key,
)
from market_identity import Ed25519Signer, Eip191Signer
from market_deal_lifecycle.configuration import DisputeEntry
from market_arkhai_payments.fixtures import dispute_lifecycle
from market_deal_lifecycle.terms import DisputeWindowBeforeDeadline
from market_settlement_runtime import (
    SettlementConfigurationRegistry,
    SettlementPublicationClause,
)
from market_settlement_runtime.rate_publication import DisputeWindowUnstated, PoolDeliveryDeadline

import payment_terms

BUYER = "00000000-0000-4000-8000-000000000011"
PAYEE = "00000000-0000-4000-8000-000000000012"
DISPUTE_AUTHORITY = "00000000-0000-4000-8000-000000000013"
API_KEY_ENV = "ARKHAI_PAYMENTS_TEST_API_KEY"
# A public test-only key that authenticates to nothing; never use it on a public
# network.
OVERLAY_KEY = "sk_test_secret_overlay_canary"
SERVICE_IDENTIFIER = Ed25519Signer(bytes(range(32))).identity.identifier


def _resources(clause, **facts: Any):
    """What publication hands the builder, the authority's entry stating the
    dispute ``facts`` given; the authority needs a case hold as long as the
    entry's, unbounded where it states none."""
    authority = DisputeEntry.model_validate({
        **facts,
        **dispute_lifecycle(DISPUTE_AUTHORITY)["adjudication"]["dispute"],
        "advertisement": {"mechanisms": [ARKHAI_PAYMENTS_MECHANISM],
                          "minimum_dispute_window_seconds": 0,
                          "minimum_case_hold_seconds": facts.get("case_hold_max_seconds")},
    })
    return {"publication_clause": clause, "dispute_authorities": (authority,),
            "dispute_interfaces": frozenset({authority.interface})}


def _config(**overrides: Any) -> ArkhaiPaymentsConfig:
    values: dict[str, Any] = {
        "enabled": True,
        "service_url": "https://payments.example",
        "service_identity": Ed25519Signer(bytes(range(32))).identity,
        "fee_bps": 250,
        "api_key_env": API_KEY_ENV,
    }
    values.update(overrides)
    return ArkhaiPaymentsConfig.model_validate(values)


def test_config_requires_tls_for_non_loopback_and_pins_ed25519_identity() -> None:
    for retired in (DISPUTE_AUTHORITY, None):
        with pytest.raises(ValueError, match=r"\[\[Dispute\]\]"):
            _config(dispute_authority=retired)
    with pytest.raises(ValueError, match="HTTPS"):
        _config(service_url="http://payments.example")
    with pytest.raises(ValueError, match="Ed25519"):
        _config(service_identity=Eip191Signer("0x" + "01" * 32).identity)


def test_development_auth_is_explicit_and_loopback_only() -> None:
    with pytest.raises(ValueError, match="loopback"):
        _config(
            service_url="https://payments.example",
            api_key_env=None,
            development_auth=True,
        )

    config = _config(
        service_url="http://127.0.0.1:3180",
        api_key_env=None,
        development_auth=True,
    )
    assert config.development_auth


@pytest.mark.parametrize(
    "overrides, named",
    [
        ({"api_key": OVERLAY_KEY}, ("api_key", "api_key_env")),
        ({"api_key_env": None, "api_key": OVERLAY_KEY, "development_auth": True,
          "service_url": "http://127.0.0.1:3180"}, ("development_auth", "api_key")),
        ({"development_auth": True, "service_url": "http://127.0.0.1:3180"},
         ("development_auth", "api_key_env")),
        ({"enabled": False, "api_key": OVERLAY_KEY}, ("api_key", "api_key_env")),
    ],
    ids=["both-key-forms", "key-with-development-auth", "variable-with-development-auth",
         "both-key-forms-disabled"],
)
def test_conflicting_key_forms_are_refused_naming_both(overrides, named) -> None:
    with pytest.raises(ValueError) as refused:
        _config(**overrides)
    message = str(refused.value)
    assert all(form in message for form in named)
    assert OVERLAY_KEY not in message


def test_a_validation_error_never_shows_a_stated_key() -> None:
    # Short enough that an error would print it whole if it showed its input.
    with pytest.raises(ValueError) as refused:
        _config(api_key="tok")
    assert "tok" not in str(refused.value)


@pytest.mark.parametrize("key", ["", "   ", "two\nlines"], ids=["empty", "blank", "multi-line"])
def test_an_unusable_api_key_is_refused_without_echoing_it(key) -> None:
    with pytest.raises(ValueError, match="api_key must be a nonempty single-line key") as refused:
        _config(api_key_env=None, api_key=key)
    if key.strip():
        assert key not in str(refused.value)


@pytest.mark.parametrize("path", ["", "  "], ids=["empty", "blank"])
def test_an_empty_ca_bundle_path_is_refused(path) -> None:
    with pytest.raises(ValueError, match="ca_bundle_path must name a file"):
        _config(ca_bundle_path=path)


def test_api_key_from_toml_text_validates_strictly_and_never_shows() -> None:
    document = tomllib.loads(
        f"""
        enabled = true
        service_url = "https://payments.example"
        service_identity = {{ scheme = "ed25519", identifier = "{SERVICE_IDENTIFIER}" }}
        fee_bps = 250
        api_key = "{OVERLAY_KEY}"
        ca_bundle_path = "/run/payments-lane-double/lane-ca.pem"
        """
    )
    config = ArkhaiPaymentsConfig.model_validate(document)

    assert config.api_key is not None
    assert config.api_key.get_secret_value() == OVERLAY_KEY
    assert config.ca_bundle_path == "/run/payments-lane-double/lane-ca.pem"
    assert OVERLAY_KEY not in repr(config)
    assert OVERLAY_KEY not in config.model_dump_json()
    assert OVERLAY_KEY not in json.dumps(config.model_dump(mode="json"))
    assert ArkhaiPaymentsConfig.model_fields["api_key"].json_schema_extra == {"secret": True}


def test_the_key_resolves_from_whichever_form_is_stated() -> None:
    stated = _config(api_key_env=None, api_key=OVERLAY_KEY)
    assert resolve_payments_api_key(
        stated, environment={API_KEY_ENV: "unread"}
    ).get_secret_value() == OVERLAY_KEY
    named = _config()
    assert resolve_payments_api_key(
        named, environment={API_KEY_ENV: "from-variable"}
    ).get_secret_value() == "from-variable"

    with pytest.raises(ArkhaiPaymentsConfigurationError, match=API_KEY_ENV):
        resolve_payments_api_key(named, environment={})
    with pytest.raises(ArkhaiPaymentsConfigurationError, match=API_KEY_ENV):
        resolve_payments_api_key(named, environment={API_KEY_ENV: "two\nlines"})
    with pytest.raises(ArkhaiPaymentsConfigurationError, match="api_key or api_key_env"):
        resolve_payments_api_key(_config(api_key_env=None), environment={})


def test_the_key_resolves_from_the_process_environment_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(API_KEY_ENV, "from-process")
    assert resolve_payments_api_key(_config()).get_secret_value() == "from-process"


def test_preflight_reads_a_stated_key_and_no_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(API_KEY_ENV, raising=False)
    ready = asyncio.run(arkhai_payments_preflight(
        _config(api_key_env=None, api_key=OVERLAY_KEY), {}, "seller"))
    assert ready.ready
    assert OVERLAY_KEY not in repr(ready)


def test_an_unread_registry_is_a_public_detail_and_no_blocker() -> None:
    registry = SettlementConfigurationRegistry([create_arkhai_payments_registration()])
    config = registry.resolve(
        {
            "priority": [ARKHAI_PAYMENTS_MECHANISM],
            "arkhai_payments": {
                "enabled": True,
                "service_url": "https://payments.example",
                "service_identity": Ed25519Signer(bytes(range(32))).identity,
                "fee_bps": 250,
                "api_key": OVERLAY_KEY,
            },
        },
        role="seller",
    )
    unread = [
        {"registry": "https://registry.example", "last_failed_at": "2026-01-01T00:00:00+00:00"}
    ]

    # Through the registry, which refuses a public detail its registration
    # does not allowlist.
    (status,) = asyncio.run(registry.ordered_readiness(
        config, role="seller", resources={"dispute_authorities_unread": unread}))
    (without,) = asyncio.run(registry.ordered_readiness(config, role="seller", resources={}))

    assert (status.ready, status.blockers) == (True, ())
    assert status.public_details == {"dispute_authorities_unread": unread}
    assert (without.ready, dict(without.public_details)) == (True, {})


@pytest.mark.parametrize("role, form", [
    ("seller", "api_key in the secret overlay"),
    ("buyer", "api_key_env naming the variable that holds it"),
])
def test_preflight_names_the_roles_own_key_form_when_none_is_stated(role: str, form: str) -> None:
    readiness = asyncio.run(arkhai_payments_preflight(_config(api_key_env=None), {}, role))
    assert [(blocker.code, blocker.kind) for blocker in readiness.blockers] == [
        ("arkhai_payments.api_key_missing", "configuration")
    ]
    assert readiness.blockers[0].message == f"a payments key is required: {form}"


def test_preflight_checks_configured_environment_name_without_exposing_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(API_KEY_ENV, raising=False)
    config = _config()
    readiness = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))

    assert not readiness.ready
    assert [(blocker.code, blocker.kind) for blocker in readiness.blockers] == [
        ("arkhai_payments.credential_missing", "configuration")
    ]
    assert "secret" not in repr(readiness).lower()

    monkeypatch.setenv(API_KEY_ENV, "never-print-this")
    ready = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))
    assert ready.ready
    assert "never-print-this" not in repr(ready)


def test_publication_builder_preserves_option_identity_and_rate_units(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(API_KEY_ENV, "test-secret")
    config = _config()
    readiness = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))
    clause = SettlementPublicationClause.model_validate(
        {
            "mechanism": ARKHAI_PAYMENTS_MECHANISM,
            "asset": "USD/2",
            "rate": "1.25",
            "per": "hour",
            "mechanism_input": {
                "payee_account": PAYEE,
                "asset": "USD/2",
                "window": "P7D",
                "deposit_agreement": True,
                "dispute_window_seconds": 604800,
            },
        }
    )

    built = arkhai_payments_option_builder(
        config,
        readiness,
        _resources(clause),
        "seller",
    )
    unselected = {key: value for key, value in _resources(clause).items()
                  if key != "publication_clause"}
    assert arkhai_payments_option_builder(config, readiness, unselected, "seller") == {
        "accepted_escrows": [], "settlement_options": [],
    }
    registration = create_arkhai_payments_registration()
    option = built["settlement_options"][0]

    assert built["accepted_escrows"] == []
    assert option["settlement"]["schema"] == ARKHAI_PAYMENTS_MECHANISM
    assert option.get("price", {}).get("rates", []) == [
        {"field": "amount", "per": "hour", "value": "125"}
    ]
    assert option["option_id"]
    for unit in ("unit", "item"):
        unit_clause = clause.model_copy(update={"rate": "125", "per": unit})
        unit_option = arkhai_payments_option_builder(
            config, readiness, _resources(unit_clause), "seller"
        )["settlement_options"][0]
        assert unit_option.get("price", {}).get("rates", []) == [
            {"field": "amount", "per": unit, "value": "125"}
        ]
        assert unit_option["settlement"] == option["settlement"]
    assert registration.client_factory is None
    assert registration.accepted_obligation_builder is None
    assert registration.settlement_verifier is None
    assert registration.buyer_compatibility(config, option, {})
    assert not registration.buyer_compatibility(
        config,
        {**option, "price": {**option["price"], "asset": "not-an-asset"}},
        {},
    )

    descriptors = {field.descriptor.name for field in registration.clause_fields}
    assert descriptors == {
        "arkhai_payments.payee_account",
        "arkhai_payments.window",
        "arkhai_payments.approval_window",
        "arkhai_payments.period",
        "arkhai_payments.billing_kind",
        "arkhai_payments.deposit_agreement",
    }


@pytest.mark.parametrize(("pool", "configured", "published"), [
    (None, 900, 900),
    (1200, 900, 900),
    (900, 1200, 900),
    (1200, None, 1200),
    (None, None, None),
], ids=["no-pool", "pool-above", "pool-caps", "pool-fills", "neither"])
def test_publication_builder_publishes_its_clause_s_deadline_capped_at_the_pool_s(
    monkeypatch: pytest.MonkeyPatch, pool, configured, published,
) -> None:
    """The builder reads its clause's own deadline and resolves it through the
    pool's deadline publication hands it, so the one rule both paths share
    decides the term; with no pool given, the clause's own publishes."""
    monkeypatch.setenv(API_KEY_ENV, "test-secret")
    config = _config()
    readiness = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))
    clause = _deadline_clause(configured)
    capped: list[tuple[int, int]] = []
    resources = {**_resources(clause), "compute": True, "pool_delivery_deadline": PoolDeliveryDeadline(
        pool, capped=lambda configured, published: capped.append((configured, published)),
    )}

    (option,) = arkhai_payments_option_builder(config, readiness, resources, "seller")["settlement_options"]

    assert option["lifecycle"].get("delivery_deadline_seconds") == published
    assert capped == ([(configured, published)] if configured is not None and published != configured else [])
    # The deadline is a lifecycle term, never a settlement parameter.
    assert "delivery_deadline_seconds" not in option["settlement"]
    without_pool = {key: value for key, value in resources.items() if key != "pool_delivery_deadline"}
    (own,) = arkhai_payments_option_builder(config, readiness, without_pool, "seller")["settlement_options"]
    assert own["lifecycle"].get("delivery_deadline_seconds") == configured


def test_publication_builder_refuses_a_window_short_of_the_pool_s_deadline_as_its_own_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A once clause stating no deadline publishes its pool's 7200 seconds,
    which its window of 3600 cannot cover: the refusal is the type publication
    turns into the refusal of that option alone."""
    monkeypatch.setenv(API_KEY_ENV, "test-secret")
    config = _config()
    readiness = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))
    clause = _deadline_clause(None, dispute_window_seconds=3600)
    resources = {**_resources(clause), "compute": True, "pool_delivery_deadline": PoolDeliveryDeadline(7200)}
    with pytest.raises(DisputeWindowBeforeDeadline):
        arkhai_payments_option_builder(config, readiness, resources, "seller")


def _once_option(monkeypatch: pytest.MonkeyPatch, clause: SettlementPublicationClause, **facts: Any) -> dict:
    monkeypatch.setenv(API_KEY_ENV, "test-secret")
    config = _config()
    readiness = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))
    (option,) = arkhai_payments_option_builder(
        config, readiness, {**_resources(clause, **facts), "compute": True}, "seller",
    )["settlement_options"]
    return option


@pytest.mark.parametrize(("window", "entry", "published"), [
    (7200, {"dispute_window_seconds": 3600, "case_hold_max_seconds": 86400}, (7200, None)),
    (None, {"dispute_window_seconds": 3600, "case_hold_max_seconds": 86400}, (3600, 86400)),
    (None, {"dispute_window_seconds": 3600}, (3600, None)),
], ids=["clause-window-alone", "entry-pair", "entry-window-alone"])
def test_a_once_option_takes_its_window_and_hold_from_one_place(monkeypatch, window, entry, published) -> None:
    # An explicit null, as a stored clause may hold it, states no window.
    option = _once_option(monkeypatch, _deadline_clause(None, dispute_window_seconds=window), **entry)
    adjudication = option["lifecycle"]["adjudication"]
    assert (adjudication["dispute_window_seconds"], adjudication["case_hold_max_seconds"]) == published


def test_a_once_option_whose_window_neither_place_states_is_refused_naming_both(monkeypatch) -> None:
    with pytest.raises(DisputeWindowUnstated) as refused:
        _once_option(monkeypatch, _deadline_clause(None, dispute_window_seconds=None))
    assert "dispute_window_seconds in the payments clause" in str(refused.value)
    assert "[[Dispute]] entry of" in str(refused.value) and DISPUTE_AUTHORITY in str(refused.value)


def test_a_once_clause_stating_a_case_hold_alone_is_refused_whatever_its_entry_states(monkeypatch) -> None:
    clause = _deadline_clause(None, dispute_window_seconds=None, case_hold_max_seconds=86400)
    with pytest.raises(ValueError, match="case_hold_max_seconds requires dispute_window_seconds"):
        _once_option(monkeypatch, clause, dispute_window_seconds=3600)


def test_a_once_option_whose_entry_window_is_short_of_its_delivery_deadline_is_refused(monkeypatch) -> None:
    with pytest.raises(DisputeWindowBeforeDeadline):
        _once_option(monkeypatch, _deadline_clause(1200, dispute_window_seconds=None), dispute_window_seconds=600)


def test_a_once_option_names_its_entry_s_rule_system_in_its_terms_and_identity(monkeypatch) -> None:
    named = _once_option(monkeypatch, _deadline_clause(None), rule_system="mechanical-only")
    unnamed = _once_option(monkeypatch, _deadline_clause(None))
    assert named["lifecycle"]["adjudication"]["rule_system"] == "mechanical-only"
    assert "rule_system" not in unnamed["lifecycle"]["adjudication"]
    assert named["option_id"] != unnamed["option_id"]
    # An option naming none is written in the bytes that carry no such key at
    # all, so its identity is the one a stored listing already holds.
    assert unnamed["option_id"] == "17cdbb6fc52dce6efbeb43c2009bc41b553ab770421afd8e00ea0cb8e2af6ecd"


def _deadline_clause(
    configured: int | None, *, dispute_window_seconds: int | None = 604800, **mechanism_input: Any,
) -> SettlementPublicationClause:
    return SettlementPublicationClause.model_validate({
        "mechanism": ARKHAI_PAYMENTS_MECHANISM, "asset": "USD/2", "rate": "1.25", "per": "hour",
        "mechanism_input": {
            "payee_account": PAYEE, "asset": "USD/2", "window": "P7D",
            "dispute_window_seconds": dispute_window_seconds, **mechanism_input,
            **({"delivery_deadline_seconds": configured} if configured is not None else {}),
        },
    })


def test_publication_builder_rejects_precision_loss_and_fractional_base_units(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(API_KEY_ENV, "test-secret")
    config = _config()
    readiness = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))
    input_data = {
        "payee_account": PAYEE,
        "asset": "USD/2",
        "window": "P7D",
        "deposit_agreement": False,
        "dispute_window_seconds": 604800,
    }

    for rate, unit in (("1.001", "hour"), ("1.25", "day"), ("1.25", "unit")):
        clause = SettlementPublicationClause.model_validate(
            {
                "mechanism": ARKHAI_PAYMENTS_MECHANISM,
                "asset": "USD/2",
                "rate": rate,
                "per": unit,
                "mechanism_input": input_data,
            }
        )
        with pytest.raises(ValueError):
            arkhai_payments_option_builder(
                config,
                readiness,
                _resources(clause),
                "seller",
            )


def test_owner_client_provider_uses_configured_key_or_development_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, Mapping[str, Any]]] = []

    def capture_client(service_url: str, **kwargs: Any) -> PaymentsClient:
        calls.append((service_url, kwargs))
        return kwargs  # type: ignore[return-value]

    monkeypatch.setattr(settlement_config, "PaymentsClient", capture_client)
    prod = payments_client_for_owner(
        _config(),
        PAYEE,
        environment={API_KEY_ENV: "owner-scoped-key"},
    )
    assert prod == {
        "timeout": 10.0,
        "transport": None,
        "ca_bundle": None,
        "api_key": "owner-scoped-key",
    }

    dev_config = _config(
        service_url="http://localhost:3180",
        api_key_env=None,
        development_auth=True,
    )
    dev = payments_client_for_owner(dev_config, BUYER, environment={})
    assert dev == {
        "timeout": 10.0,
        "transport": None,
        "ca_bundle": None,
        "development_account": BUYER,
    }
    stated = payments_client_for_owner(
        _config(api_key_env=None, api_key=OVERLAY_KEY, ca_bundle_path="/run/ca/lane-ca.pem"),
        PAYEE,
        environment={},
    )
    assert stated == {
        "timeout": 10.0,
        "transport": None,
        "ca_bundle": "/run/ca/lane-ca.pem",
        "api_key": OVERLAY_KEY,
    }
    assert calls == [
        ("https://payments.example", prod),
        ("http://localhost:3180", dev),
        ("https://payments.example", stated),
    ]

    with pytest.raises(ArkhaiPaymentsConfigurationError, match="environment variable"):
        payments_client_for_owner(_config(), PAYEE, environment={})


def test_registration_has_no_client_factory_or_settlement_lifecycle() -> None:
    registration = create_arkhai_payments_registration()
    assert registration.client_factory is None
    assert registration.accepted_obligation_builder is None
    assert registration.settlement_verifier is None


def _with_params(option: SettlementOption, **changes: Any) -> SettlementOption:
    raw = option.model_dump(mode="json", exclude_none=True)
    raw.pop("option_id")
    raw["settlement"] = {**raw["settlement"], **changes}
    return SettlementOption(option_id=derive_settlement_option_id(**raw), **raw)


def test_the_installed_projection_bills_a_once_option_as_one_total() -> None:
    project = create_arkhai_payments_registration().project_billing
    assert project is not None
    assert project(payment_terms.option()) == PriceBasis(unit="total")
    with pytest.raises(ValueError, match="requires an Arkhai payments option"):
        project(_with_params(payment_terms.option(), schema="fixture.other.v1"))


@pytest.mark.parametrize("params", [
    {"period": "PT15M", "reserve_ahead_seconds": 1800},
    {"period": "PT15M", "reserve_ahead_seconds": 1800, "setup_amount": "500"},
])
def test_the_installed_projection_bills_a_complete_rate_option_per_period(
    params: dict[str, Any],
) -> None:
    # A setup charge beside the rate does not make the option a total: the
    # accepted amount is still one period's price.
    project = create_arkhai_payments_registration().project_billing
    assert project is not None
    assert project(_with_params(payment_terms.option(), **params)) == PriceBasis(
        unit="per_period", period="PT15M", period_seconds=900,
    )


@pytest.mark.parametrize(("params", "rule"), [
    ({"period": "PT15M"}, "must appear together"),
    ({"reserve_ahead_seconds": 1800}, "must appear together"),
    ({"setup_amount": "500"}, "setup_amount requires a rate part"),
])
def test_the_installed_projection_refuses_an_incomplete_rate_rather_than_label_it_a_total(
    params: dict[str, Any], rule: str,
) -> None:
    # A rate option projected as a total would charge its one period's price
    # for the whole term, so an unpaired rate never falls back to total.
    project = create_arkhai_payments_registration().project_billing
    assert project is not None
    with pytest.raises(ValueError, match=rule):
        project(_with_params(payment_terms.option(), **params))


def test_attach_agreement_is_a_buyer_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(API_KEY_ENV, "present")
    config = _config(attach_agreement=True)

    seller = asyncio.run(arkhai_payments_preflight(config, {}, "seller"))
    assert [(blocker.code, blocker.kind) for blocker in seller.blockers] == [
        ("arkhai_payments.attach_agreement_buyer_only", "configuration")
    ]
    buyer = asyncio.run(arkhai_payments_preflight(config, {}, "buyer"))
    assert buyer.ready
    assert not _config().attach_agreement


def test_client_factory_serves_a_disabled_mechanism() -> None:
    from market_arkhai_payments import payments_client_for_owner

    config = _config(
        enabled=False, development_auth=True, service_url="http://127.0.0.1:9", api_key_env=None
    )
    with payments_client_for_owner(config, "11111111-1111-4111-8111-111111111111") as client:
        assert client is not None


def test_live_payments_are_read_only_from_a_section_stating_true() -> None:
    assert payments_livemode({}) is False
    assert payments_livemode({"arkhai_payments": {"livemode": False}}) is False
    assert payments_livemode({"arkhai_payments": {"livemode": "true"}}) is False
    assert payments_livemode({"arkhai_payments": "on"}) is False
    assert payments_livemode({"Arkhai_Payments": {"LIVEMODE": True}}) is True
