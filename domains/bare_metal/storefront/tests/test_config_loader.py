"""The bare-metal storefront's configuration loader.

Settings are read from the packaged defaults and the configuration files under
``XDG_CONFIG_HOME``, then the loader's environment override layer. Every value
below is a development fixture and must never be used on a public network.
"""

from __future__ import annotations

import pytest
from market_arkhai_payments import payments_livemode, resolve_payments_api_key
from market_identity import Ed25519Signer
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy

from arkhai_bare_metal_storefront.config import (
    BareMetalConfigurationError,
    configured_authenticated_requests,
    configured_time_source,
    load_storefront_settings,
)
from arkhai_bare_metal_storefront.settlement_composition import (
    BareMetalStorefrontSettlementComposition,
)
from storefront_configuration import (
    ADMIN,
    REGISTRY_URL,
    SELLER,
    SELLER_CREDENTIAL,
    publishable_configuration,
    write_configuration,
)

WALLET_KEY = "0x" + "55" * 32
# Development fixture: the payments service identity the storefront pins.
PAYMENTS_SERVICE = Ed25519Signer(b"\x07" * 32)
DISPUTE_ACCOUNT = "33333333-3333-4333-8333-333333333333"


def _payments_section() -> dict:
    return {
        "enabled": True,
        "service_url": "http://127.0.0.1:9",
        "service_identity": PAYMENTS_SERVICE.identity.model_dump(mode="json"),
        "fee_bps": 250,
        "development_auth": True,
    }


@pytest.mark.parametrize(
    ("toml", "expected"),
    [
        pytest.param("[Settlement.arkhai_payments]\nlivemode = true\n", True, id="declared live"),
        pytest.param(None, False, id="undeclared"),
    ],
)
def test_the_payments_mode_in_the_files_reaches_the_composed_stage(
    monkeypatch, tmp_path, toml, expected
):
    document = publishable_configuration(tmp_path / "storefront.db")
    document["Settlement"] = {
        "schema_version": 1,
        "priority": ["arkhai.payments.v1"],
        "arkhai_payments": _payments_section(),
    }
    write_configuration(monkeypatch, tmp_path, document, toml=toml)

    settings = load_storefront_settings()
    composition = BareMetalStorefrontSettlementComposition.from_raw_config(settings.settlement)

    assert composition.arkhai_payments_stage().config.livemode is expected
    # The mode the runtime's builder reads, which startup warns of beside an
    # injected time source.
    assert payments_livemode(settings.settlement) is expected


def test_the_packaged_defaults_state_every_interval(monkeypatch, tmp_path):
    write_configuration(monkeypatch, tmp_path)

    settings = load_storefront_settings()

    assert settings.base_url == "http://localhost:8000"
    assert settings.port == 8000
    assert settings.db_path == "bare-metal-storefront.db"
    assert settings.negotiation_timeout_seconds == 1800
    assert settings.negotiation_watchdog_interval == 60
    assert settings.settlement_servicing_interval_seconds == 30
    assert settings.payment_reconciliation_interval == 30
    assert settings.capacity.poll_interval == 5
    assert settings.capacity.publication_interval_seconds == 30
    assert settings.capacity.confirmation_window_seconds == 15
    assert settings.capacity.placement == "fill_first"
    # No lease bound is shipped: a pool that resolves none publishes with no
    # relative limit, and startup is not refused.
    assert settings.pricing.default_max_duration_seconds is None
    assert settings.pricing.default_premature_stop_penalty_periods == 24
    assert settings.pricing.defaults.gpu == {}
    assert settings.registry.urls == []
    assert settings.settlement == {"schema_version": 1, "priority": []}


def test_each_file_layers_over_the_one_before(monkeypatch, tmp_path):
    write_configuration(
        monkeypatch,
        tmp_path,
        {"base_url": "http://rendered:8000", "pricing": {"default_max_duration_seconds": 7200}},
        toml='base_url = "http://operator:8000"\n\n[capacity]\npoll_interval = 2\n',
    )

    settings = load_storefront_settings()

    # storefront.json, the rendered document, wins over storefront.toml ...
    assert settings.base_url == "http://rendered:8000"
    # ... and each keeps what the other does not state, over the defaults.
    assert settings.capacity.poll_interval == 2
    assert settings.capacity.publication_interval_seconds == 30
    assert settings.pricing.default_max_duration_seconds == 7200


def test_a_configured_penalty_multiple_replaces_the_packaged_default(monkeypatch, tmp_path):
    write_configuration(
        monkeypatch, tmp_path, toml="[pricing]\ndefault_premature_stop_penalty_periods = 6\n",
    )

    assert load_storefront_settings().pricing.default_premature_stop_penalty_periods == 6


def test_per_model_clauses_are_read_under_the_models_own_spelling(monkeypatch, tmp_path):
    """``[pricing.defaults.gpu.<model>]`` keeps the model as a machine's shape
    names it, its clauses read in any case like ``[pricing].settlements``; a
    model stating no clauses defers to them."""
    write_configuration(
        monkeypatch,
        tmp_path,
        toml=(
            "[pricing.defaults.gpu.H100]\n"
            'settlements = [{ Mechanism = "alkahest.v1", asset = "USDC" }]\n'
            "[pricing.defaults.gpu.A100]\n"
        ),
    )

    gpu = load_storefront_settings().pricing.defaults.gpu

    assert set(gpu) == {"H100", "A100"}
    assert gpu["H100"].settlements == [{"mechanism": "alkahest.v1", "asset": "USDC"}]
    assert gpu["A100"].settlements is None


def test_the_secret_overlay_wins_on_a_conflicting_key(monkeypatch, tmp_path):
    write_configuration(
        monkeypatch,
        tmp_path,
        {"Wallet": {"address": "0x" + "33" * 20}, "base_url": "http://rendered:8000"},
        secrets=f'base_url = "http://overlay:8000"\n\n[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
    )

    settings = load_storefront_settings()

    assert settings.base_url == "http://overlay:8000"
    assert settings.wallet.address == "0x" + "33" * 20
    assert settings.wallet.private_key == WALLET_KEY
    # The key is a secret: it is never part of the settings' representation.
    assert WALLET_KEY not in repr(settings)


#: Development-only payments key and dispute token; they authorize nothing anywhere.
PAYMENTS_KEY = "dev-only-payments-key-not-a-secret"
DISPUTE_TOKEN = "dev-only-dispute-token-not-a-secret"


def test_payments_and_dispute_keys_are_read_from_the_secret_overlay(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "storefront.db")
    section = {key: value for key, value in _payments_section().items()
               if key != "development_auth"} | {"service_url": "https://payments.test"}
    document["Settlement"] = {
        "schema_version": 1, "priority": ["arkhai.payments.v1"], "arkhai_payments": section,
    }
    authority = {
        "interface": "arkhai.mediation.v1", "origin": "https://dispute.test",
        "account": DISPUTE_ACCOUNT, "record_key": "ed25519:" + "A" * 43,
    }
    write_configuration(
        monkeypatch, tmp_path, document,
        secrets=(
            f'[Settlement.arkhai_payments]\napi_key = "{PAYMENTS_KEY}"\n\n[[DisputeCredential]]\n'
            + "".join(f'{key} = "{value}"\n' for key, value in authority.items())
            + f'api_key = "{DISPUTE_TOKEN}"\n'
        ),
    )

    settings = load_storefront_settings()
    composition = BareMetalStorefrontSettlementComposition.from_raw_config(settings.settlement)
    disputes = RegistryDisputePolicy.from_document(settings.model_dump())

    stage_config = composition.arkhai_payments_stage().config
    assert resolve_payments_api_key(stage_config, environment={}).get_secret_value() == PAYMENTS_KEY
    [credential] = disputes.config.credentials
    assert credential.resolve({}).get_secret_value() == DISPUTE_TOKEN
    assert PAYMENTS_KEY not in repr(settings)
    assert DISPUTE_TOKEN not in repr(settings)


#: Development-only registry token; it authorizes nothing anywhere.
REGISTRY_TOKEN = "dev-only-registry-token-not-a-secret"


def test_a_registry_token_is_read_from_the_secret_overlay_by_its_normalized_url(
    monkeypatch, tmp_path
):
    write_configuration(
        monkeypatch,
        tmp_path,
        publishable_configuration(tmp_path / "storefront.db"),
        secrets=f'[registry.auth]\n"HTTP://Registry.Test:8080/" = "{REGISTRY_TOKEN}"\n',
    )

    settings = load_storefront_settings()

    assert settings.registry_auth() == {REGISTRY_URL: REGISTRY_TOKEN}
    # The overlay adds the token and keeps the public pins it does not state.
    assert list(settings.registry_authorities()) == [REGISTRY_URL]
    assert REGISTRY_TOKEN not in repr(settings)


@pytest.mark.parametrize(
    ("auth", "expected"),
    [
        pytest.param({}, {}, id="no token"),
        pytest.param({REGISTRY_URL: ""}, {}, id="an empty token is none"),
    ],
)
def test_a_registry_without_a_token_has_none(monkeypatch, tmp_path, auth, expected):
    document = publishable_configuration(tmp_path / "storefront.db")
    document["registry"]["auth"] = auth
    write_configuration(monkeypatch, tmp_path, document)

    assert load_storefront_settings().registry_auth() == expected


@pytest.mark.parametrize(
    ("auth", "named"),
    [
        pytest.param(
            {"http://elsewhere.test:8080": REGISTRY_TOKEN},
            "'http://elsewhere.test:8080', which is not one of",
            id="no such registry",
        ),
        pytest.param(
            {REGISTRY_URL: REGISTRY_TOKEN, REGISTRY_URL + "/": REGISTRY_TOKEN},
            "names 'http://registry.test:8080' twice",
            id="one registry twice",
        ),
    ],
)
def test_a_registry_token_is_refused_by_its_url_never_its_value(
    monkeypatch, tmp_path, auth, named
):
    document = publishable_configuration(tmp_path / "storefront.db")
    document["registry"]["auth"] = auth
    write_configuration(monkeypatch, tmp_path, document)

    with pytest.raises(BareMetalConfigurationError) as refused:
        load_storefront_settings().registry_auth()

    assert named in str(refused.value)
    assert REGISTRY_TOKEN not in str(refused.value)


def test_the_environment_override_layer_applies_over_every_file(monkeypatch, tmp_path):
    write_configuration(monkeypatch, tmp_path, {"capacity": {"poll_interval": 2}})
    monkeypatch.setenv("STOREFRONT_CAPACITY__POLL_INTERVAL", "7")
    monkeypatch.setenv("STOREFRONT_NEGOTIATION_WATCHDOG_INTERVAL", "45")
    monkeypatch.setenv(
        "STOREFRONT_IDENTITY__PRINCIPAL__IDENTIFIER",
        f"@str {SELLER.identity.identifier}",
    )
    monkeypatch.setenv("STOREFRONT_IDENTITY__PRINCIPAL__SCHEME", "eip191")

    settings = load_storefront_settings()

    assert settings.capacity.poll_interval == 7
    assert settings.negotiation_watchdog_interval == 45
    assert settings.identity.principal == SELLER.identity


def test_the_signing_credential_is_never_a_setting(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "db")
    write_configuration(monkeypatch, tmp_path, document)

    settings = load_storefront_settings()

    # The settings hold only the file's path; the signer reads the file.
    assert settings.identity.credential_file == document["Identity"]["credential_file"]
    assert SELLER_CREDENTIAL not in settings.model_dump_json()
    assert SELLER_CREDENTIAL not in repr(settings)
    assert settings.signer().identity == SELLER.identity


def test_section_and_key_names_are_read_in_any_case(monkeypatch, tmp_path):
    write_configuration(
        monkeypatch,
        tmp_path,
        {"Capacity": {"Poll_Interval": 3, "Sites": {"Site-A": "http://a.test"}}},
    )

    settings = load_storefront_settings()

    assert settings.capacity.poll_interval == 3
    # A site ID is a name, not a key, and keeps its spelling.
    assert settings.capacity.sites == {"Site-A": "http://a.test"}


@pytest.mark.parametrize(
    ("document", "named"),
    [
        pytest.param({"capacity": {"poll_interval": 0}}, "capacity.poll_interval",
                     id="a zero interval"),
        pytest.param({"capacity": {"source_confirmation_seconds": -1}},
                     "capacity.source_confirmation_seconds", id="a negative window"),
        pytest.param({"capacity": {"source_confirmation_seconds": 1e11}},
                     "capacity.source_confirmation_seconds",
                     id="a window too long to apply to an instant"),
        pytest.param({"capacity": {"poll_interval": 1e11}}, "capacity.poll_interval",
                     id="an interval too long to apply to an instant"),
        pytest.param({"negotiation_timeout_seconds": 1e11},
                     "negotiation_timeout_seconds",
                     id="a timeout the watchdog could not subtract from now"),
        pytest.param({"capacity": {"poll_interval": 1e-7}}, "capacity.poll_interval",
                     id="an interval that rounds to no time"),
        pytest.param({"negotiation_watchdog_interval": True},
                     "negotiation_watchdog_interval", id="a boolean interval"),
        pytest.param({"pricing": {"default_max_duration_seconds": "86400"}},
                     "pricing.default_max_duration_seconds", id="a bound as text"),
        pytest.param({"pricing": {"default_premature_stop_penalty_periods": 0}},
                     "pricing.default_premature_stop_penalty_periods", id="no penalty periods"),
        pytest.param({"pricing": {"default_premature_stop_penalty_periods": -3}},
                     "pricing.default_premature_stop_penalty_periods", id="negative penalty periods"),
        pytest.param({"pricing": {"default_premature_stop_penalty_periods": 1.5}},
                     "pricing.default_premature_stop_penalty_periods", id="fractional penalty periods"),
        pytest.param({"Identity": {"principal": {"scheme": "eip191", "identifier": "x"}}},
                     "identity.principal", id="a malformed principal"),
    ],
)
def test_a_setting_that_cannot_be_read_is_refused_by_key(
    monkeypatch, tmp_path, document, named
):
    write_configuration(monkeypatch, tmp_path, document)

    with pytest.raises(BareMetalConfigurationError, match=named):
        load_storefront_settings()


@pytest.mark.parametrize(
    ("document", "path"),
    [
        (
            {"Chains": {"anvil": {"rpc_url": "ws://anvil:8545",
                                  "alkahest_address_config_path": "/book.json"}}},
            "[Chains.anvil].alkahest_address_config_path",
        ),
        (
            {"Settlement": {"alkahest": {"enabled": True,
                                         "address_config_path": "/book.json"}}},
            "[Settlement.alkahest].address_config_path",
        ),
    ],
    ids=["chain-key", "section-key"],
)
def test_a_retired_address_book_key_is_refused_naming_the_table(
    monkeypatch, tmp_path, document, path
):
    """Spec scenario "A retired key is stated", for the bare-metal storefront."""
    write_configuration(monkeypatch, tmp_path, document)

    with pytest.raises(BareMetalConfigurationError) as refused:
        load_storefront_settings()

    assert f"{path} is retired" in str(refused.value)
    assert "[Settlement.alkahest.address_books]" in str(refused.value)
    assert "/book.json" not in str(refused.value)


def test_the_confirmation_window_is_three_poll_intervals_unless_stated(
    monkeypatch, tmp_path
):
    write_configuration(monkeypatch, tmp_path, {"capacity": {"poll_interval": 2}})
    derived = load_storefront_settings().capacity

    write_configuration(
        monkeypatch,
        tmp_path,
        {"capacity": {"poll_interval": 2, "source_confirmation_seconds": 3600}},
    )
    stated = load_storefront_settings().capacity

    assert derived.source_confirmation_seconds is None
    assert derived.confirmation_window_seconds == 6
    assert stated.confirmation_window_seconds == 3600


def test_a_refusal_carries_no_secret_value_in_its_exception_chain(monkeypatch, tmp_path):
    """A wallet key that cannot be read is refused by key, and the refusal has
    no exception context: the ValidationError behind it keeps the value."""
    write_configuration(monkeypatch, tmp_path, {"Wallet": {"private_key": [WALLET_KEY]}})

    with pytest.raises(BareMetalConfigurationError) as refused:
        load_storefront_settings()

    assert "wallet.private_key" in str(refused.value)
    assert WALLET_KEY not in str(refused.value)
    assert "55" * 32 not in str(refused.value)
    assert refused.value.__context__ is None
    assert refused.value.__cause__ is None


def test_a_derived_window_too_long_to_apply_is_refused_by_its_interval(
    monkeypatch, tmp_path
):
    """Three poll intervals of 3e10 seconds exceed the longest duration a
    setting may state, though one does not: unstated, the window is refused at
    load, naming the interval it derives from, rather than overflowing at the
    first recheck. Stated, the same interval is accepted."""
    write_configuration(monkeypatch, tmp_path, {"capacity": {"poll_interval": 3e10}})

    with pytest.raises(BareMetalConfigurationError) as refused:
        load_storefront_settings()

    assert "capacity: " in str(refused.value)
    assert "poll_interval sets source_confirmation_seconds" in str(refused.value)
    write_configuration(
        monkeypatch,
        tmp_path,
        {"capacity": {"poll_interval": 3e10, "source_confirmation_seconds": 3600}},
    )
    assert load_storefront_settings().capacity.confirmation_window_seconds == 3600


def test_a_key_the_storefront_does_not_read_is_ignored(monkeypatch, tmp_path):
    """As VM's loader ignores one, so a release still starts on configuration a
    newer release wrote; the chart's values schema refuses a misspelling."""
    write_configuration(
        monkeypatch,
        tmp_path,
        {
            "capacity": {"poll_interval": 3, "drift_check_seconds": 60},
            "Wallet": {"ssh_public_key": "ssh-ed25519 AAAA test"},
            "agent_id": "bob",
        },
    )

    settings = load_storefront_settings()

    assert settings.capacity.poll_interval == 3
    assert settings.wallet.address == ""


def test_the_retired_variables_are_not_read_as_settings(monkeypatch, tmp_path):
    """The variables bare metal read before its configuration files share no
    prefix with the override layer, so one left in a deployment is never read:
    it neither breaks loading nor overrides a setting."""
    write_configuration(monkeypatch, tmp_path, {"db_path": "configured.db"})
    monkeypatch.setenv("BARE_METAL_STOREFRONT_SETTLEMENT", '{"schema_version": 1}')
    monkeypatch.setenv("BARE_METAL_STOREFRONT_CHAINS", '{"anvil": {}}')
    monkeypatch.setenv("BARE_METAL_STOREFRONT_DB_PATH", "/elsewhere.db")

    settings = load_storefront_settings()

    assert settings.db_path == "configured.db"
    assert settings.settlement == {"schema_version": 1, "priority": []}
    assert settings.chains == {}


def test_administrators_are_every_subjects_principals(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "db")
    document["Identity"]["administrators"]["second"] = {
        "principals": [SELLER.identity.model_dump(mode="json")]
    }
    write_configuration(monkeypatch, tmp_path, document)

    trust = load_storefront_settings().administrator_trust()

    assert {subject: pins.identities for subject, pins in trust.subjects.items()} == {
        **{
            subject: (ADMIN.identity,)
            for subject in document["Identity"]["administrators"]
            if subject != "second"
        },
        "second": (SELLER.identity,),
    }


def test_the_time_source_is_wall_unless_set(monkeypatch, tmp_path):
    write_configuration(monkeypatch, tmp_path)

    assert configured_time_source() is None
    assert load_storefront_settings().time.source == "wall"


def test_an_injected_time_source_is_read_in_any_case(monkeypatch, tmp_path):
    write_configuration(monkeypatch, tmp_path, toml='[Time]\nSOURCE = "injected"\n')

    assert configured_time_source() == "injected"
    assert load_storefront_settings().time.source == "injected"


def test_a_misspelled_time_source_is_refused_naming_it(monkeypatch, tmp_path):
    write_configuration(monkeypatch, tmp_path, toml='[Time]\nsource = "injectd"\n')

    with pytest.raises(BareMetalConfigurationError) as refused:
        load_storefront_settings()

    assert "[Time] source" in str(refused.value) and "injectd" in str(refused.value)


def test_authenticated_requests_take_their_defaults_and_stated_values(monkeypatch, tmp_path):
    write_configuration(monkeypatch, tmp_path)
    defaults = load_storefront_settings().authenticated_requests

    write_configuration(
        monkeypatch,
        tmp_path,
        toml="[authenticated_requests]\nRecorded_Outcome_Retention_Seconds = 600\n",
    )
    stated = load_storefront_settings().authenticated_requests

    assert defaults.recorded_outcome_retention_seconds == 86_400
    assert defaults.replay_prune_interval_seconds == 86_400
    assert stated.recorded_outcome_retention_seconds == 600
    assert stated.replay_prune_interval_seconds == 86_400
    # The admission core is built with the application, so the section is also
    # read alone, ahead of the whole model, to the same values.
    assert configured_authenticated_requests() == stated


@pytest.mark.parametrize(
    "toml",
    [
        "[authenticated_requests]\nrecorded_outcome_retention_seconds = 0\n",
        "[authenticated_requests]\nreplay_prune_interval_seconds = -1\n",
        '[authenticated_requests]\nreplay_prune_interval_seconds = "a-day"\n',
    ],
)
def test_a_bad_authenticated_requests_setting_refuses_startup_naming_it(
    monkeypatch, tmp_path, toml
):
    write_configuration(monkeypatch, tmp_path, toml=toml)

    with pytest.raises(BareMetalConfigurationError, match="authenticated_requests"):
        load_storefront_settings()


#: A development connection id; it names no connection anywhere.
CONNECTION = "sc_01JF8Q2W7KEXAMPLE"


def test_a_storefront_with_no_connection_section_loads_none(monkeypatch, tmp_path):
    write_configuration(monkeypatch, tmp_path, {})

    assert load_storefront_settings().storefrontconnection.connection is None


def test_the_installed_marker_is_read_from_the_secret_overlay(monkeypatch, tmp_path):
    write_configuration(
        monkeypatch,
        tmp_path,
        {"StorefrontConnection": {"environment": "prod"}},
        secrets=(
            "[StorefrontConnection.Installed]\n"
            f'connection = "{CONNECTION}"\n'
            'CASE = "introductions"\n'
        ),
    )

    connection = load_storefront_settings().storefrontconnection

    assert connection.environment == "prod"
    assert connection.connection == CONNECTION
    assert connection.installed is not None and connection.installed.case == "introductions"


def test_a_marker_naming_an_unknown_case_refuses_startup_naming_the_setting(
    monkeypatch, tmp_path
):
    """Spec scenario "A malformed marker", for the bare-metal storefront."""
    write_configuration(
        monkeypatch,
        tmp_path,
        secrets=f'[StorefrontConnection.installed]\nconnection = "{CONNECTION}"\ncase = "lapsed"\n',
    )

    with pytest.raises(BareMetalConfigurationError) as refused:
        load_storefront_settings()

    assert "storefrontconnection.installed.case" in str(refused.value)
    assert "lapsed" not in str(refused.value)
