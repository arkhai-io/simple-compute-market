"""The registry's profile env files, layered under ACTIVE_PROFILES.

Every value is a public development fixture, never for a public network.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from market_identity.fixtures.accounts import development_account_issuer
from market_introduction_custody import KeysetConfigurationError
from tink import aead, json_proto_keyset_format, secret_key_access
from tink.testing import keyset_builder

from core_registry.config import load_settings, profile_env_files

# Anvil's well-known development account 3; never use it on a public network.
IDENTIFIER = "0x90f79bf6eb2c4f870365e785982e1f101e93b906"
# The lanes' mediation double's account and origin, public development values.
AUTHORITIES = [{"account": "00000000-0000-4000-8000-0000000000d1", "origin": "https://mediation-double:8443"}]


def _keyset_line() -> str:
    """A fresh introduction custody keyset as a secret profile states it: one
    AES-256-GCM key built with Tink's own keyset builder, its JSON on one line,
    single-quoted so the dotenv reader takes it literally."""
    builder = keyset_builder.new_keyset_builder()
    builder.set_primary_key(builder.add_new_key(aead.aead_key_templates.AES256_GCM))
    text = json_proto_keyset_format.serialize(builder.keyset_handle(), secret_key_access.TOKEN)
    return "REGISTRY_INTRODUCTION_CUSTODY_KEYSET='" + json.dumps(json.loads(text), separators=(",", ":")) + "'"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    # The default dotenv files are read from the working directory, so each test
    # runs in an empty one; and the process environment overrides every file, so
    # none of these may leak in from the shell running the tests.
    monkeypatch.chdir(tmp_path)
    for name in (
        "REGISTRY_AUTHORITY_ID", "REGISTRY_AUTHORITY_IDENTIFIER",
        "REGISTRY_DESCRIPTOR_DISPLAY_NAME", "REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY",
        "REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES", "REGISTRY_ACCOUNT_ISSUERS",
        "REGISTRY_RFQS_ENABLED", "REGISTRY_INTRODUCTION_RETENTION_SECONDS",
        "REGISTRY_RFQ_MAX_HORIZON_SECONDS", "REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL",
        "REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL", "REGISTRY_RFQ_RETENTION_SECONDS",
        "REGISTRY_INTRODUCTION_CUSTODY_KEYSET", "REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS",
        "CONFIG_DIRECTORY", "ACTIVE_PROFILES",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def profiles(tmp_path) -> Path:
    directory = tmp_path / "profiles"
    directory.mkdir()
    return directory


def _profile(directory: Path, name: str, *lines: str) -> None:
    (directory / f"config-{name}.env").write_text("\n".join(lines) + "\n")


def _selecting(directory: Path, profiles: str) -> dict[str, str]:
    return {"CONFIG_DIRECTORY": str(directory), "ACTIVE_PROFILES": profiles}


def test_two_profiles_layer_and_the_later_wins(profiles):
    _profile(profiles, "registry", "REGISTRY_AUTHORITY_ID=bare-metal-registry",
             "REGISTRY_DESCRIPTOR_DISPLAY_NAME=Local registry")
    _profile(profiles, "lane", "REGISTRY_DESCRIPTOR_DISPLAY_NAME=Lane registry")

    settings = load_settings(_selecting(profiles, "registry,lane"))

    assert settings.registry_authority_id == "bare-metal-registry"
    assert settings.registry_descriptor_display_name == "Lane registry"


def test_a_profile_overrides_the_default_files_and_dotenv_overrides_dotenv_local(
    tmp_path, profiles,
):
    (tmp_path / ".env.local").write_text(
        "REGISTRY_AUTHORITY_ID=from-env-local\n"
        "REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY=from-env-local\n"
        "REGISTRY_DESCRIPTOR_DISPLAY_NAME=from-env-local\n"
    )
    (tmp_path / ".env").write_text(
        "REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY=from-env\n"
        "REGISTRY_DESCRIPTOR_DISPLAY_NAME=from-env\n"
    )
    _profile(profiles, "registry", "REGISTRY_DESCRIPTOR_DISPLAY_NAME=from-profile")

    settings = load_settings(_selecting(profiles, "registry"))

    assert settings.registry_authority_id == "from-env-local"
    assert settings.registry_descriptor_operator_identity == "from-env"
    assert settings.registry_descriptor_display_name == "from-profile"


def test_the_process_environment_wins_over_every_profile(profiles, monkeypatch):
    _profile(profiles, "registry", "REGISTRY_DESCRIPTOR_DISPLAY_NAME=From registry")
    _profile(profiles, "lane", "REGISTRY_DESCRIPTOR_DISPLAY_NAME=From lane")
    monkeypatch.setenv("REGISTRY_DESCRIPTOR_DISPLAY_NAME", "From process")

    settings = load_settings(_selecting(profiles, "registry,lane"))

    assert settings.registry_descriptor_display_name == "From process"


def test_no_active_profiles_loads_the_default_files_alone(tmp_path, profiles):
    (tmp_path / ".env").write_text("REGISTRY_DESCRIPTOR_DISPLAY_NAME=from-env\n")
    _profile(profiles, "registry", "REGISTRY_AUTHORITY_ID=never-read")

    settings = load_settings({"CONFIG_DIRECTORY": str(profiles)})

    assert profile_env_files({"CONFIG_DIRECTORY": str(profiles)}) == ()
    assert settings.registry_descriptor_display_name == "from-env"
    assert settings.registry_authority_id is None


def test_the_resolver_variables_are_read_from_the_process_environment_by_default(
    profiles, monkeypatch,
):
    _profile(profiles, "registry", "REGISTRY_AUTHORITY_ID=bare-metal-registry")
    monkeypatch.setenv("CONFIG_DIRECTORY", str(profiles))
    monkeypatch.setenv("ACTIVE_PROFILES", "registry")

    assert load_settings().registry_authority_id == "bare-metal-registry"


def test_a_missing_profile_file_is_skipped(profiles):
    _profile(profiles, "registry", "REGISTRY_AUTHORITY_ID=bare-metal-registry")

    settings = load_settings(_selecting(profiles, "registry, absent ,"))

    assert settings.registry_authority_id == "bare-metal-registry"
    assert profile_env_files(_selecting(profiles, "registry, absent ,")) == (
        profiles / "config-registry.env", profiles / "config-absent.env",
    )


def test_a_json_list_is_parsed_from_a_single_quoted_line(profiles):
    _profile(
        profiles, "payments-lane",
        f"REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES='{json.dumps(AUTHORITIES)}'",
    )

    settings = load_settings(_selecting(profiles, "payments-lane"))

    assert settings.registry_descriptor_recommended_dispute_authorities == AUTHORITIES


def test_a_hex_identifier_is_read_as_a_string(profiles):
    _profile(profiles, "registry", f"REGISTRY_AUTHORITY_IDENTIFIER={IDENTIFIER}")

    settings = load_settings(_selecting(profiles, "registry"))

    assert settings.registry_authority_identifier == IDENTIFIER


def test_the_retention_and_sweep_interval_default_to_a_day(profiles):
    settings = load_settings(_selecting(profiles, ""))

    assert settings.authenticated_requests.recorded_outcome_retention_seconds == 86_400
    assert settings.authenticated_requests.replay_prune_interval_seconds == 86_400


def test_a_profile_states_the_retention_and_sweep_interval(profiles):
    _profile(
        profiles, "registry",
        "AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS=3600",
        "AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS=600",
    )

    settings = load_settings(_selecting(profiles, "registry"))

    assert settings.authenticated_requests.recorded_outcome_retention_seconds == 3_600
    assert settings.authenticated_requests.replay_prune_interval_seconds == 600


@pytest.mark.parametrize("key", ["recorded_outcome_retention_seconds", "replay_prune_interval_seconds"])
@pytest.mark.parametrize("value", ["0", "-1", "a-day"])
def test_a_setting_that_is_not_a_positive_integer_is_refused(profiles, key, value):
    _profile(profiles, "registry", f"AUTHENTICATED_REQUESTS__{key.upper()}={value}")

    with pytest.raises(ValueError, match=key):
        load_settings(_selecting(profiles, "registry"))


# The identity kit's development account issuer, pinned with its current and next
# keys: public development fixtures, never for a public network.
TWO_KEY_ISSUER = development_account_issuer(labels=("development-2026-12-a", "development-2026-12-b")).model_dump(
    mode="json"
)
CURRENT_KEY, NEXT_KEY = TWO_KEY_ISSUER["keys"]


def _issuers(profiles: Path, entries: object):
    _profile(profiles, "registry", f"REGISTRY_ACCOUNT_ISSUERS='{json.dumps(entries)}'")
    return load_settings(_selecting(profiles, "registry"))


def _entry(**changes: object) -> dict:
    entry = {key: value for key, value in TWO_KEY_ISSUER.items() if key != "max_lifetime_seconds"}
    entry.update(changes)
    return {key: value for key, value in entry.items() if value is not None}


def test_no_account_issuers_are_trusted_by_default(profiles):
    assert load_settings(_selecting(profiles, "")).account_issuers == ()


def test_a_two_key_issuer_entry_is_parsed_with_the_default_lifetime_bound(profiles):
    settings = _issuers(profiles, [_entry()])

    (issuer,) = settings.account_issuers
    assert issuer.issuer == "https://accounts.example.net"
    assert issuer.audience == "urn:arkhai:market"
    assert [key.kid for key in issuer.keys] == ["development-2026-12-a", "development-2026-12-b"]
    assert issuer.max_lifetime_seconds == 3600


def test_a_lifetime_bound_of_the_minimum_is_accepted(profiles):
    (issuer,) = _issuers(profiles, [_entry(max_lifetime_seconds=2100)]).account_issuers

    assert issuer.max_lifetime_seconds == 2100


def test_two_issuers_are_parsed_in_order(profiles):
    other = _entry(issuer="https://accounts.example.org", keys=[CURRENT_KEY])

    settings = _issuers(profiles, [_entry(), other])

    assert [issuer.issuer for issuer in settings.account_issuers] == [
        "https://accounts.example.net", "https://accounts.example.org",
    ]


REFUSED_ENTRIES = {
    "a missing audience": _entry(audience=None),
    "no keys": _entry(keys=[]),
    "an unknown member": _entry(roles=["buyer"]),
    "a plain-HTTP issuer": _entry(issuer="http://accounts.example.net"),
    "an EC key": _entry(keys=[{"kty": "EC", "crv": "P-256", "kid": "k", "x": CURRENT_KEY["x"]}]),
    "an X25519 key": _entry(keys=[{**CURRENT_KEY, "crv": "X25519"}]),
    "a key that is no Ed25519 public key": _entry(keys=[{**CURRENT_KEY, "x": "not-a-key"}]),
    "a key without a kid": _entry(keys=[{key: value for key, value in CURRENT_KEY.items() if key != "kid"}]),
    "a kid repeated within the entry": _entry(keys=[CURRENT_KEY, {**NEXT_KEY, "kid": CURRENT_KEY["kid"]}]),
    "a lifetime bound of 2099": _entry(max_lifetime_seconds=2099),
    "a lifetime bound that is not an integer": _entry(max_lifetime_seconds=2100.5),
    "a lifetime bound given as a string": _entry(max_lifetime_seconds="3600"),
}


@pytest.mark.parametrize("case", list(REFUSED_ENTRIES))
def test_a_malformed_issuer_entry_refuses_startup_naming_the_entry(profiles, case):
    good = _entry(issuer="https://accounts.example.org", keys=[CURRENT_KEY])
    bad = REFUSED_ENTRIES[case]

    with pytest.raises(ValueError, match=r"REGISTRY_ACCOUNT_ISSUERS entry 1\b") as refused:
        _issuers(profiles, [good, bad])

    if "issuer" in bad:
        assert json.dumps(bad["issuer"]) in str(refused.value)


def test_an_entry_that_is_not_an_object_refuses_startup_naming_it(profiles):
    with pytest.raises(ValueError, match=r"REGISTRY_ACCOUNT_ISSUERS entry 0 is refused"):
        _issuers(profiles, ["https://accounts.example.net"])


def test_a_duplicate_issuer_refuses_startup_naming_the_later_entry(profiles):
    with pytest.raises(ValueError, match=r'entry 1 \("https://accounts.example.net"\) repeats an issuer'):
        _issuers(profiles, [_entry(), _entry(keys=[NEXT_KEY])])


def test_a_value_that_is_not_a_list_refuses_startup(profiles):
    with pytest.raises(ValueError, match="REGISTRY_ACCOUNT_ISSUERS must be a JSON list"):
        _issuers(profiles, _entry())


def test_more_issuers_than_a_descriptor_states_refuse_startup(profiles):
    entries = [_entry(issuer=f"https://accounts-{index}.example.net", keys=[CURRENT_KEY]) for index in range(65)]

    assert len(_issuers(profiles, entries[:64]).account_issuers) == 64
    with pytest.raises(ValueError, match="REGISTRY_ACCOUNT_ISSUERS names more than the 64 issuers"):
        _issuers(profiles, entries)


def test_rfqs_are_off_and_introductions_kept_thirty_days_unless_configured(profiles):
    settings = load_settings(_selecting(profiles, ""))

    assert settings.rfqs_enabled is False
    assert settings.introduction_retention_seconds == 2_592_000


def test_a_profile_turns_rfqs_on_and_sets_the_introduction_retention(profiles):
    _profile(profiles, "rfqs", "REGISTRY_RFQS_ENABLED=true", "REGISTRY_INTRODUCTION_RETENTION_SECONDS=604800")
    _profile(profiles, "secrets", _keyset_line())

    settings = load_settings(_selecting(profiles, "rfqs,secrets"))

    assert settings.rfqs_enabled is True
    assert settings.introduction_retention_seconds == 604_800


@pytest.mark.parametrize("window", ["indefinite", "0", "-60", "30d"])
def test_an_introduction_retention_that_is_not_a_positive_number_of_seconds_is_refused(profiles, window):
    _profile(profiles, "rfqs", f"REGISTRY_INTRODUCTION_RETENTION_SECONDS={window}")

    with pytest.raises(ValidationError, match="REGISTRY_INTRODUCTION_RETENTION_SECONDS"):
        load_settings(_selecting(profiles, "rfqs"))


def test_rfqs_are_bounded_to_ninety_days_and_a_hundred_open_unless_configured(profiles):
    settings = load_settings(_selecting(profiles, ""))

    assert settings.rfq_max_horizon_seconds == 7_776_000
    assert settings.rfq_max_open_per_principal == 100


def test_a_profile_sets_the_rfq_horizon_and_open_cap(profiles):
    _profile(profiles, "rfqs", "REGISTRY_RFQ_MAX_HORIZON_SECONDS=2592000", "REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL=5")

    settings = load_settings(_selecting(profiles, "rfqs"))

    assert (settings.rfq_max_horizon_seconds, settings.rfq_max_open_per_principal) == (2_592_000, 5)


@pytest.mark.parametrize("horizon", ["2591999", "0", "-1", "90d"])
def test_a_horizon_shorter_than_the_default_deadline_is_refused(profiles, horizon):
    _profile(profiles, "rfqs", f"REGISTRY_RFQ_MAX_HORIZON_SECONDS={horizon}")

    with pytest.raises(ValidationError, match="REGISTRY_RFQ_MAX_HORIZON_SECONDS"):
        load_settings(_selecting(profiles, "rfqs"))


@pytest.mark.parametrize("cap", ["0", "-5", "many"])
def test_an_open_cap_that_is_not_a_positive_integer_is_refused(profiles, cap):
    _profile(profiles, "rfqs", f"REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL={cap}")

    with pytest.raises(ValidationError, match="REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL"):
        load_settings(_selecting(profiles, "rfqs"))


def test_a_respondent_holds_at_most_a_hundred_pending_responses_unless_configured(profiles):
    assert load_settings(_selecting(profiles, "")).rfq_max_pending_responses_per_principal == 100

    _profile(profiles, "rfqs", "REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL=7")

    assert load_settings(_selecting(profiles, "rfqs")).rfq_max_pending_responses_per_principal == 7


@pytest.mark.parametrize("cap", ["0", "-5", "many"])
def test_a_pending_cap_that_is_not_a_positive_integer_is_refused(profiles, cap):
    _profile(profiles, "rfqs", f"REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL={cap}")

    with pytest.raises(ValidationError, match="REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL"):
        load_settings(_selecting(profiles, "rfqs"))


def test_an_ended_rfq_is_kept_ninety_days_unless_configured(profiles):
    assert load_settings(_selecting(profiles, "")).rfq_retention_seconds == 7_776_000

    _profile(profiles, "rfqs", "REGISTRY_RFQ_RETENTION_SECONDS=2592000")

    assert load_settings(_selecting(profiles, "rfqs")).rfq_retention_seconds == 2_592_000


def test_an_rfq_retention_shorter_than_the_introduction_retention_is_refused_naming_both(profiles):
    _profile(
        profiles,
        "rfqs",
        "REGISTRY_INTRODUCTION_RETENTION_SECONDS=3600",
        "REGISTRY_RFQ_RETENTION_SECONDS=3599",
    )

    with pytest.raises(ValidationError) as refused:
        load_settings(_selecting(profiles, "rfqs"))

    assert "REGISTRY_RFQ_RETENTION_SECONDS (3599)" in str(refused.value)
    assert "REGISTRY_INTRODUCTION_RETENTION_SECONDS (3600)" in str(refused.value)


def test_the_default_rfq_retention_refuses_a_longer_introduction_retention(profiles):
    _profile(profiles, "rfqs", "REGISTRY_INTRODUCTION_RETENTION_SECONDS=7776001")

    with pytest.raises(ValidationError, match="REGISTRY_RFQ_RETENTION_SECONDS"):
        load_settings(_selecting(profiles, "rfqs"))


def test_no_keyset_is_read_and_the_deadline_worker_runs_every_five_minutes_unless_configured(profiles):
    settings = load_settings(_selecting(profiles, ""))

    assert settings.introduction_custody_keyset is None
    assert settings.custody_keyset() is None
    assert settings.rfq_deadline_interval_seconds == 300


def test_a_secret_profile_carries_the_keyset_and_a_profile_the_deadline_interval(profiles):
    _profile(profiles, "rfqs", "REGISTRY_RFQS_ENABLED=true", "REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS=60")
    line = _keyset_line()
    _profile(profiles, "secrets", line)

    settings = load_settings(_selecting(profiles, "rfqs,secrets"))

    keyset = settings.custody_keyset()
    assert keyset is not None
    assert keyset.primary_key_id == json.loads(line.split("=", 1)[1][1:-1])["primaryKeyId"]
    assert settings.rfq_deadline_interval_seconds == 60
    # The keyset is a secret: the settings never show it.
    assert line.split("=", 1)[1][1:-1] not in repr(settings)


@pytest.mark.parametrize("keyset", [None, "'not-a-keyset-but-a-secret-value'"])
def test_rfqs_on_refuse_settings_without_a_usable_keyset_naming_the_setting(profiles, keyset):
    _profile(profiles, "rfqs", "REGISTRY_RFQS_ENABLED=true",
             *([] if keyset is None else [f"REGISTRY_INTRODUCTION_CUSTODY_KEYSET={keyset}"]))

    with pytest.raises(KeysetConfigurationError) as refused:
        load_settings(_selecting(profiles, "rfqs"))

    assert "REGISTRY_INTRODUCTION_CUSTODY_KEYSET" in str(refused.value)
    assert "not-a-keyset-but-a-secret-value" not in str(refused.value)


def test_rfqs_off_read_no_keyset_even_an_unusable_one(profiles):
    _profile(profiles, "rfqs", "REGISTRY_INTRODUCTION_CUSTODY_KEYSET='not-a-keyset'")

    assert load_settings(_selecting(profiles, "rfqs")).custody_keyset() is None


@pytest.mark.parametrize("interval", ["0", "-300", "5m"])
def test_a_deadline_interval_that_is_not_a_positive_integer_is_refused(profiles, interval):
    _profile(profiles, "rfqs", f"REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS={interval}")

    with pytest.raises(ValidationError, match="REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS"):
        load_settings(_selecting(profiles, "rfqs"))
