"""Unit tests for the storefront's dynaconf-backed configuration.

Exercises the layered load (``settings.toml`` defaults + XDG overlay files)
and the composite functions (``AGENT_ID``, ``BASE_URL_OVERRIDE``, ``CHAINS``).
No live RPC, no real network — tests build dynaconf instances from in-memory
dicts or temp files.
"""

from __future__ import annotations

import json

from pathlib import Path

import pytest
import tomllib
from arkhai_vms_negotiation.rl.settings import RlPolicySettings
from dynaconf import Dynaconf
from market_identity import TrustedIdentitySet, create_signer

from market_storefront.utils import config as agent_config

# ---------------------------------------------------------------------------
# settings.toml defaults — the committed schema is the source of truth.
# Every key callers depend on must have a default here.
# ---------------------------------------------------------------------------


def test_settings_toml_provides_baseline_defaults():
    s = agent_config.settings
    assert s.port == 8000
    # registry.urls intentionally defaults to [] — see settings.toml. Shipping
    # a non-empty default would cause dynaconf's merge_enabled=True to *append*
    # any user-supplied list rather than replace it, leaving the storefront
    # heartbeating to both the default and the user's registry.
    assert s.registry.urls == []
    assert s.registry.discovery_timeout == 5.0
    assert s.provisioning.service_url == "http://localhost:8085"
    assert s.provisioning.timeout == 3600
    assert s.provisioning.get("identity") is None
    # Default policy chain ends in "bisection" (not "rl") — prevents
    # silent RL failures when torch is unavailable.
    assert s.negotiation.policies == [
        "has_matching_inventory_guard",
        "escrow_shape_guard",
        "bisection",
    ]
    assert s.pricing.publish_priceless is False
    assert list(s.pricing.settlements) == []
    packaged = tomllib.loads(agent_config._DEFAULTS_FILE.read_text())
    assert "storefront_domains" not in packaged
    # Listings derive only from site projections; no setting selects a source.
    assert "use_site_projection_for_listings" not in packaged.get("capacity", {})


def test_the_time_source_is_unset_by_default_and_read_in_any_case() -> None:
    assert agent_config.configured_time_source(Dynaconf(environments=False)) is None
    source = Dynaconf(environments=False)
    source.set("Time", {"SOURCE": "injected"})

    assert agent_config.configured_time_source(source) == "injected"


def test_the_time_section_declares_its_two_sources_and_refuses_any_other() -> None:
    assert agent_config.TimeConfigDeclaration().source == "wall"
    assert agent_config.TimeConfigDeclaration(source="injected").source == "injected"
    with pytest.raises(ValueError) as refused:
        agent_config.TimeConfigDeclaration(source="injectd")
    assert "[Time] source" in str(refused.value) and "injectd" in str(refused.value)


def test_structured_settlement_publication_defaults_are_validated() -> None:
    source = Dynaconf(environments=False)
    source.set(
        "settlement",
        {
            "schema_version": 1,
            "priority": ["alkahest.v1"],
            "alkahest": {"enabled": True},
        },
    )
    source.set(
        "pricing.settlements",
        [
            {
                "mechanism": "alkahest.v1",
                "asset": "0x" + "11" * 20,
                "rate": "2.00",
                "per": "hour",
                "mechanism_input": {
                    "chain": "base_sepolia",
                    "escrow_kind": "erc20_escrow_obligation_default",
                },
            }
        ],
    )

    clauses = agent_config.settlement_publication_defaults(source)

    assert len(clauses) == 1
    assert clauses[0].mechanism == "alkahest.v1"
    assert clauses[0].rate == "2.00"
    assert clauses[0].mechanism_input == {
        "chain": "base_sepolia",
        "escrow_kind": "erc20_escrow_obligation_default",
    }


def _alkahest_clause(**mechanism_input) -> dict:
    return {
        "mechanism": "alkahest.v1",
        "asset": "0x" + "11" * 20,
        "rate": "2.00",
        "per": "hour",
        "mechanism_input": {
            "chain": "base_sepolia",
            "escrow_kind": "erc20_escrow_obligation_default",
            **mechanism_input,
        },
    }


def test_a_disabled_mechanisms_configured_clause_is_read_for_publication_to_drop() -> None:
    """Publication drops the clause, ruling the mechanism out, so the defaults
    keep it rather than refusing the whole configuration."""
    source = Dynaconf(environments=False)
    source.set(
        "settlement",
        {"schema_version": 1, "priority": [], "alkahest": {"enabled": False}},
    )
    source.set("pricing.settlements", [_alkahest_clause()])

    (clause,) = agent_config.settlement_publication_defaults(source)

    assert clause.mechanism == "alkahest.v1"
    assert clause.mechanism_input["chain"] == "base_sepolia"


def test_a_disabled_mechanisms_unreadable_clause_is_still_refused() -> None:
    source = Dynaconf(environments=False)
    source.set(
        "settlement",
        {"schema_version": 1, "priority": [], "alkahest": {"enabled": False}},
    )
    source.set("pricing.settlements", [_alkahest_clause(private_key="must-not-cross")])

    with pytest.raises(ValueError, match="not public metadata"):
        agent_config.settlement_publication_defaults(source)


def test_structured_publication_defaults_reject_partial_or_secret_input() -> None:
    source = Dynaconf(environments=False)
    source.set(
        "settlement",
        {
            "schema_version": 1,
            "priority": ["alkahest.v1"],
            "alkahest": {"enabled": True},
        },
    )
    source.set(
        "pricing.settlements",
        [
            {
                "mechanism": "alkahest.v1",
                "asset": "0x" + "11" * 20,
                "rate": "2",
                "per": "hour",
                "mechanism_input": {
                    "chain": "base_sepolia",
                    "escrow_kind": "erc20_escrow_obligation_default",
                    "private_key": "must-not-cross",
                },
            }
        ],
    )

    with pytest.raises(ValueError, match="not public metadata"):
        agent_config.settlement_publication_defaults(source)


def test_public_identity_defaults_do_not_include_secret_or_wallet_values():
    s = agent_config.settings
    assert s.identity.principal.scheme == ""
    assert s.identity.principal.identifier == ""
    assert s.get("wallet") is None
    assert s.integrations.gemini_api_key == ""


def test_the_identity_config_carries_the_credential_files_path_not_its_content():
    """The settings name the file; the signer, built from it by
    ``core_storefront.identity_config``, is the only reader of its content."""
    principal = create_signer("ed25519", b"\x01" * 32).identity
    source = Dynaconf(environments=False)
    source.set("identity.principal", principal.model_dump(mode="json"))
    source.set("identity.credential_file", "/run/secrets/storefront.credential")

    config = agent_config.get_identity_config(source)

    assert config.principal == principal
    assert config.credential_file == "/run/secrets/storefront.credential"


def test_public_administrator_binding_is_scheme_tagged():
    administrator = create_signer("ed25519", b"\x05" * 32).identity
    source = Dynaconf(environments=False)
    source.set(
        "identity.administrators",
        {
            "operator": {
                "principals": [administrator.model_dump(mode="json")],
            }
        },
    )

    assert agent_config.get_administrator_configs(source) == {
        "operator": TrustedIdentitySet(identities=(administrator,))
    }


def test_service_peer_bindings_are_structured():
    current = create_signer("ed25519", b"\x03" * 32).identity
    next_authority = create_signer("ed25519", b"\x06" * 32).identity
    principals = [
        current.model_dump(mode="json"),
        next_authority.model_dump(mode="json"),
    ]
    source = Dynaconf(environments=False)
    source.set(
        "identity.service_peers",
        {
            "provisioning_default": {
                "role": "service",
                "site_id": "default",
                "principals": principals,
            }
        },
    )

    trust = TrustedIdentitySet(identities=(current, next_authority))
    assert agent_config.get_service_peer_configs(source) == {
        "provisioning_default": ("service", "default", trust)
    }


def test_service_peer_binding_rejects_missing_site():
    authority = create_signer("ed25519", b"\x04" * 32).identity
    source = Dynaconf(environments=False)
    source.set(
        "identity.service_peers",
        {
            "provisioning_default": {
                "role": "service",
                "principals": [authority.model_dump(mode="json")],
            }
        },
    )

    with pytest.raises(ValueError, match="site_id"):
        agent_config.get_service_peer_configs(source)


def test_the_servicing_interval_is_read_from_its_key():
    packaged = tomllib.loads(agent_config._DEFAULTS_FILE.read_text())
    assert packaged["settlement_servicing_interval_seconds"] == 30
    assert "claims_sweep_interval" not in packaged
    assert agent_config.settlement_servicing_interval(Dynaconf(environments=False)) == 30.0

    source = Dynaconf(environments=False)
    source.set("settlement_servicing_interval_seconds", 2)
    assert agent_config.settlement_servicing_interval(source) == 2.0


@pytest.mark.parametrize("spelling", ["claims_sweep_interval", "CLAIMS_SWEEP_INTERVAL"])
def test_the_retired_servicing_interval_is_not_read_as_the_interval(spelling):
    """The startup refusal names the old key with its replacement
    (tests/unit/test_startup_refusal.py); the loader never reads it in its
    place."""
    source = Dynaconf(environments=False)
    source.set(spelling, 5)
    assert agent_config.settlement_servicing_interval(source) == 30.0


@pytest.mark.parametrize("value", [0, -1, "soon", True, 1e11, 1e-7])
def test_an_unusable_servicing_interval_is_refused_by_its_key(value):
    source = Dynaconf(environments=False)
    source.set("settlement_servicing_interval_seconds", value)
    with pytest.raises(ValueError, match=r"^\[settlement_servicing_interval_seconds\] ") as refused:
        agent_config.settlement_servicing_interval(source)
    assert refused.value.__context__ is None


@pytest.mark.parametrize("value", [0, -1, 1e11])
def test_an_unusable_retention_sweep_interval_is_refused_by_its_key(value):
    with pytest.raises(
        ValueError, match=r"^\[Settlement\.contact\.retention_sweep_interval_seconds\] "
    ):
        agent_config.introduction_retention_sweep_interval(value)


def test_a_retention_sweep_interval_is_read_as_seconds():
    assert agent_config.introduction_retention_sweep_interval(3600) == 3600.0


def test_the_default_penalty_multiple_is_24_periods_unless_stated():
    packaged = tomllib.loads(agent_config._DEFAULTS_FILE.read_text())
    assert packaged["pricing"]["default_premature_stop_penalty_periods"] == 24
    assert agent_config.default_premature_stop_penalty_periods(Dynaconf(environments=False)) == 24

    source = Dynaconf(environments=False)
    source.set("pricing", {"default_premature_stop_penalty_periods": 6})
    assert agent_config.default_premature_stop_penalty_periods(source) == 6


@pytest.mark.parametrize("value", [0, -1, 1.5, "24", True])
def test_a_default_penalty_multiple_that_is_not_a_positive_integer_is_refused_by_its_key(value):
    source = Dynaconf(environments=False)
    source.set("pricing", {"default_premature_stop_penalty_periods": value})
    with pytest.raises(
        ValueError, match=r"^\[pricing\]\.default_premature_stop_penalty_periods must be a positive integer"
    ) as refused:
        agent_config.default_premature_stop_penalty_periods(source)
    assert refused.value.__context__ is None


def _negotiation(**values) -> Dynaconf:
    source = Dynaconf(environments=False)
    source.set("negotiation", values)
    return source


@pytest.mark.parametrize(
    "stated",
    [{}, {"rl": {}}, {"rl": {"seller_model_path": ""}}],
    ids=["no section", "an empty section", "an empty path"],
)
def test_the_rl_policy_runs_the_packaged_checkpoint_unless_configured(stated):
    assert agent_config.negotiation_rl_settings(_negotiation(**stated)) == RlPolicySettings()


def test_the_packaged_settings_state_the_rl_policys_defaults():
    packaged = tomllib.loads(agent_config._DEFAULTS_FILE.read_text())["negotiation"]
    assert packaged["rl"] == {"node_types": 5, "seller_model_path": ""}
    assert "seller_model_path" not in packaged
    assert "buyer_model_path" not in packaged


@pytest.mark.parametrize("keys", [("node_types", "seller_model_path"),
                                  ("NODE_TYPES", "SELLER_MODEL_PATH")])
def test_the_rl_policys_settings_are_read_from_their_section(keys, tmp_path):
    """The file need not exist: the policy itself reports a missing checkpoint."""
    count, path = keys
    checkpoint = tmp_path / "seller.pt"
    source = _negotiation(rl={count: 3, path: str(checkpoint)})
    assert agent_config.negotiation_rl_settings(source) == RlPolicySettings(
        node_types=3, seller_model_path=checkpoint
    )


@pytest.mark.parametrize("value", [0, -1, 1.5, "5", "", True, None])
def test_an_rl_node_type_count_that_is_not_a_positive_integer_is_refused_by_its_key(value):
    with pytest.raises(ValueError, match=r"^\[negotiation\.rl\]\.node_types must be"):
        agent_config.negotiation_rl_settings(_negotiation(rl={"node_types": value}))


@pytest.mark.parametrize("value", ["models/seller.pt", " ", 5, True, None])
def test_an_rl_checkpoint_path_that_is_not_absolute_is_refused_by_its_key(value):
    with pytest.raises(ValueError, match=r"^\[negotiation\.rl\]\.seller_model_path must be"):
        agent_config.negotiation_rl_settings(_negotiation(rl={"seller_model_path": value}))


@pytest.mark.parametrize("key", ["buyer_model_path", "gpu_slot_map"])
def test_any_other_key_of_the_rl_section_is_refused_by_name(key):
    with pytest.raises(ValueError, match=rf"^\[negotiation\.rl\]\.{key} is not a setting"):
        agent_config.negotiation_rl_settings(_negotiation(rl={key: "x"}))


def test_an_rl_section_that_is_not_a_table_is_refused():
    with pytest.raises(ValueError, match=r"^\[negotiation\.rl\] must be a table"):
        agent_config.negotiation_rl_settings(_negotiation(rl="seller.pt"))


# ---------------------------------------------------------------------------
# Composites — AGENT_ID and AGENT_NAME are computed once at module load,
# BASE_URL_OVERRIDE once on first read. get_agent_id() supports per-call override.
# ---------------------------------------------------------------------------


def test_default_agent_id_when_unset_emits_warning():
    """No agent_id in any layer → AGENT_ID is the safe default and a
    UserWarning was emitted at module load. The warning itself is
    asserted in a separate test using a fresh module reload.
    """
    assert agent_config.AGENT_ID == agent_config.DEFAULT_AGENT_ID


def test_get_agent_id_with_explicit_override():
    assert agent_config.get_agent_id("custom_agent") == "custom_agent"


def test_get_agent_id_rejects_invalid_identifier():
    with pytest.raises(ValueError, match="not a valid identifier"):
        agent_config.get_agent_id("not-a-python-identifier")


def test_agent_name_falls_back_to_agent_id_when_unset():
    assert agent_config.AGENT_NAME == agent_config.AGENT_ID


def test_base_url_override_uses_settings_default_when_zerotier_absent():
    # No zerotier network configured → raw base_url is returned as-is.
    assert agent_config.BASE_URL_OVERRIDE == agent_config.settings.base_url


# ---------------------------------------------------------------------------
# CHAINS — built from the [chains.<name>] overlay tables, keyed by name.
# ---------------------------------------------------------------------------


def test_chains_dict_built_from_overlay(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "arkhai"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "storefront.toml").write_text(
        """
[chains.anvil]
rpc_url = "http://localhost:8545"

[chains.base_sepolia]
rpc_url = "https://sepolia.base.org"
chain_id = 84532
"""
    )
    s = agent_config._build_settings()
    chains = agent_config._build_chains(s)
    assert set(chains) == {"anvil", "base_sepolia"}
    assert chains["anvil"].rpc_url == "http://localhost:8545"
    assert chains["anvil"].chain_id == 31337  # from KNOWN_CHAIN_IDS
    assert chains["base_sepolia"].chain_id == 84532


def test_chains_dict_empty_when_no_chains_section(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    s = agent_config._build_settings()
    assert agent_config._build_chains(s) == {}


# ---------------------------------------------------------------------------
# Layered loading: settings.toml → storefront.toml → storefront.json →
# storefront.secrets.toml. Tests build a fresh dynaconf instance pointing at a
# tmp XDG dir to verify the overlay precedence end-to-end.
# ---------------------------------------------------------------------------


def test_a_stated_provisioning_mode_loads_beside_the_section_it_sits_in(
    tmp_path, monkeypatch
):
    """`[provisioning]` is untyped, and the storefront reads no mode from it:
    a file stating one loads, its service URL read as stated."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config_dir = tmp_path / "arkhai"
    config_dir.mkdir()
    (config_dir / "storefront.toml").write_text(
        '[provisioning]\nservice_url = "http://provisioning.example:8081"\nmode = "mock"\n'
    )

    s = agent_config._build_settings()

    assert s.get("provisioning.service_url") == "http://provisioning.example:8081"


def test_build_settings_reads_a_rendered_json_layer_under_the_overlay(
    tmp_path, monkeypatch
):
    """The runtime path a chart deployment takes: no storefront.toml, a
    rendered storefront.json, and the Secret overlay winning over it."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config_dir = tmp_path / "arkhai"
    config_dir.mkdir()
    address = "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc"
    (config_dir / "storefront.json").write_text(
        json.dumps(
            {
                "port": 8001,
                "log_level": "DEBUG",
                "Wallet": {"address": address},
                "Chains": {"anvil": {"chain_id": 31337, "rpc_url": "http://public:8545"}},
            }
        )
    )
    (config_dir / "storefront.secrets.toml").write_text(
        '[chains.anvil]\nrpc_url = "http://credentialed:8545"\n'
    )

    s = agent_config._build_settings()

    assert s.port == 8001
    assert s.log_level == "DEBUG"
    assert agent_config.get_evm_wallet_address(s) == address
    assert s.chains.anvil.chain_id == 31337
    assert s.chains.anvil.rpc_url == "http://credentialed:8545"
    # Untouched key still has its settings.toml default.
    assert s.negotiation.policies == [
        "has_matching_inventory_guard",
        "escrow_shape_guard",
        "bisection",
    ]


def _build_isolated(tmp_path: Path, overlay_files: list[Path]) -> Dynaconf:
    """Build a Dynaconf instance matching the storefront's layered shape.

    Mirrors :func:`market_storefront.utils.config._build_settings` but does
    NOT touch the module-level singleton — other modules that captured a
    reference to the singleton continue to see the production settings,
    which is essential because test execution order is not guaranteed.
    """
    return Dynaconf(
        settings_file=[str(agent_config._DEFAULTS_FILE)],
        includes=[str(p) for p in overlay_files if p.exists()],
        envvar_prefix="STOREFRONT",
        envvar_separator="__",
        load_dotenv=False,
        environments=False,
        merge_enabled=True,
    )


def test_storefront_toml_overlay_wins_over_settings_defaults(tmp_path):
    overlay = tmp_path / "storefront.toml"
    overlay.write_text("""
port = 8001

[chains.anvil]
rpc_url = "http://localhost:8545"
""")
    cfg = _build_isolated(tmp_path, [overlay])
    assert cfg.port == 8001
    assert cfg.chains.anvil.rpc_url == "http://localhost:8545"
    # Untouched key still has its settings.toml default.
    assert cfg.negotiation.policies == [
        "has_matching_inventory_guard",
        "escrow_shape_guard",
        "bisection",
    ]


def test_storefront_domain_overlay_is_the_complete_explicit_selection(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("STOREFRONT_STOREFRONT_DOMAINS")
    overlay = tmp_path / "storefront.toml"
    overlay.write_text(
        """
[[storefront_domains]]
contribution = "vms"
offering_mode = "vm"
domain_identity = "compute.v1"
contract_version = "1.0"

[[storefront_domains]]
contribution = "bare_metal"
offering_mode = "bare_metal"
domain_identity = "bare_metal.v1"
contract_version = "1.0"
"""
    )

    cfg = _build_isolated(tmp_path, [overlay])

    assert [domain.contribution for domain in cfg.storefront_domains] == [
        "vms",
        "bare_metal",
    ]


def test_secrets_overlay_wins_over_storefront_toml(tmp_path):
    base = tmp_path / "storefront.toml"
    base.write_text("""
[integrations]
gemini_api_key = "public-placeholder"
""")
    secret = tmp_path / "storefront.secrets.toml"
    secret.write_text("""
[integrations]
gemini_api_key = "secret-value"
""")
    cfg = _build_isolated(tmp_path, [base, secret])
    assert cfg.integrations.gemini_api_key == "secret-value"


def test_secrets_overlay_completes_public_chain_configuration(tmp_path):
    base = tmp_path / "storefront.toml"
    base.write_text("""
[Chains.base_sepolia]
chain_id = 84532
""")
    secret = tmp_path / "storefront.secrets.toml"
    secret.write_text("""
[chains.base_sepolia]
rpc_url = "https://rpc.example.invalid"
""")

    cfg = _build_isolated(tmp_path, [base, secret])

    assert cfg.chains.base_sepolia.chain_id == 84532
    assert cfg.chains.base_sepolia.rpc_url == "https://rpc.example.invalid"


def test_env_var_wins_over_overlay_files(tmp_path, monkeypatch):
    overlay = tmp_path / "storefront.toml"
    overlay.write_text("port = 8001\n")
    monkeypatch.setenv("STOREFRONT_PORT", "9999")
    cfg = _build_isolated(tmp_path, [overlay])
    assert cfg.port == 9999


def test_nested_env_var_via_double_underscore(tmp_path, monkeypatch):
    """STOREFRONT_CHAINS__ANVIL__RPC_URL → settings.chains.anvil.rpc_url.
    The double underscore separator is dynaconf's nested-key convention.
    """
    monkeypatch.setenv("STOREFRONT_CHAINS__ANVIL__RPC_URL", "http://env-host:8545")
    cfg = _build_isolated(tmp_path, [])
    assert cfg.chains.anvil.rpc_url == "http://env-host:8545"


# ---------------------------------------------------------------------------
# EVM wallet settings are optional mechanism inputs, apart from the marketplace
# identity. A stated address is returned as stated; with none, the seller is the
# account its key signs as.
# ---------------------------------------------------------------------------


# Anvil's first published development key and the address it signs as; never
# use them on a public network.
_ANVIL_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
_ANVIL_ADDRESS = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"


def test_evm_wallet_helpers_return_the_stated_address(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "arkhai"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "storefront.toml").write_text(f"""
[wallet]
private_key = "{_ANVIL_KEY}"
address = "0xdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef"
""")
    cfg = agent_config._build_settings()
    assert agent_config.get_evm_wallet_address(cfg) == (
        "0xdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef"
    )
    assert agent_config.get_evm_wallet_private_key(cfg) == _ANVIL_KEY


def test_an_omitted_wallet_address_is_the_account_its_key_signs_as(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "arkhai"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "storefront.toml").write_text(f"""
[wallet]
private_key = "{_ANVIL_KEY}"
""")
    cfg = agent_config._build_settings()

    assert agent_config.get_evm_wallet_address(cfg) == _ANVIL_ADDRESS


def test_build_chains_uses_known_chain_id_when_omitted(tmp_path, monkeypatch):
    """A [chains.<name>] table that omits chain_id falls back to the
    KNOWN_CHAIN_IDS lookup by name — operators don't have to repeat
    canonical values like 31337 for anvil."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "arkhai"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "storefront.toml").write_text(
        """
[chains.anvil]
rpc_url = "http://localhost:8545"
"""
    )
    s = agent_config._build_settings()
    chains = agent_config._build_chains(s)
    assert chains["anvil"].chain_id == 31337


def test_build_chains_explicit_chain_id_wins(tmp_path, monkeypatch):
    """An explicit chain_id in [chains.<name>] overrides the KNOWN
    table — useful for chains the storefront doesn't ship a default
    for, or for operators running a custom fork."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "arkhai"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "storefront.toml").write_text(
        """
[chains.anvil]
rpc_url = "http://localhost:8545"
chain_id = 999999
"""
    )
    s = agent_config._build_settings()
    chains = agent_config._build_chains(s)
    assert chains["anvil"].chain_id == 999999


def test_authenticated_requests_take_their_defaults_and_stated_values():
    defaults = agent_config.authenticated_requests(Dynaconf(environments=False))
    assert defaults.recorded_outcome_retention_seconds == 86_400
    assert defaults.replay_prune_interval_seconds == 86_400

    source = Dynaconf(environments=False)
    source.set("authenticated_requests", {"recorded_outcome_retention_seconds": 600})
    stated = agent_config.authenticated_requests(source)
    assert stated.recorded_outcome_retention_seconds == 600
    assert stated.replay_prune_interval_seconds == 86_400


@pytest.mark.parametrize("value", [0, -1, "a-day"])
def test_an_unusable_authenticated_requests_setting_is_refused_by_its_key(value):
    source = Dynaconf(environments=False)
    source.set("authenticated_requests", {"replay_prune_interval_seconds": value})
    with pytest.raises(
        ValueError, match=r"\[authenticated_requests\]\.replay_prune_interval_seconds"
    ):
        agent_config.authenticated_requests(source)
