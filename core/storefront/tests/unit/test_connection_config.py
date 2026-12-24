"""``[StorefrontConnection]``'s typed model: each field, each default, each refusal."""

from __future__ import annotations

import hashlib

import pytest
from market_identity import Ed25519Signer

from core_storefront.connection_config import (
    InstalledConnection,
    OwnedSetting,
    StorefrontConnectionConfig,
    StorefrontConnectionConfigError,
    require_renewable_payout_schedule,
    storefront_connection_config,
)

# A deterministic development key; never used on any network.
DIRECTORY = Ed25519Signer(b"\x62" * 32).identity.model_dump(mode="json")
CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
DIGEST = hashlib.sha256(b"rk_example").hexdigest()
#: A value no refusal may repeat.
SECRET_LOOKING = "sc_value_never_printed"


def _installed(**overrides) -> dict:
    return {
        "connection": CONNECTION,
        "case": "paid",
        "owns": [{"setting": 'registry.auth."https://registry.example.test"', "sha256": DIGEST}],
    } | overrides


def test_an_absent_section_configures_no_service_and_no_connection() -> None:
    config = storefront_connection_config(None)

    assert (config.service_document, config.environment, config.directory_principals) == (None, None, None)
    assert (config.installed, config.connection) == (None, None)


def test_the_probe_interval_and_budget_default_to_thirty_and_ten_seconds() -> None:
    config = storefront_connection_config({})

    assert (config.payout_probe_interval_seconds, config.payout_probe_timeout_seconds) == (30, 10)


def test_every_field_is_read_in_any_case() -> None:
    config = storefront_connection_config(
        {
            "Service_Document": "https://example.test/.well-known/arkhai/seller-services.json",
            "ENVIRONMENT": "prod",
            "directory_principals": [{"SCHEME": DIRECTORY["scheme"], "Identifier": DIRECTORY["identifier"]}],
            "Payout_Probe_Interval_Seconds": 5,
            "PAYOUT_PROBE_TIMEOUT_SECONDS": 2.5,
            "Installed": {"Connection": CONNECTION, "CASE": "introductions", "owns": []},
        }
    )

    assert config.service_document == "https://example.test/.well-known/arkhai/seller-services.json"
    assert config.environment == "prod"
    assert [principal.model_dump(mode="json") for principal in config.directory_principals] == [DIRECTORY]
    assert (config.payout_probe_interval_seconds, config.payout_probe_timeout_seconds) == (5, 2.5)
    assert config.installed == InstalledConnection(connection=CONNECTION, case="introductions")
    assert config.connection == CONNECTION


def test_an_installed_marker_holds_its_connection_case_and_ownership_mark() -> None:
    config = storefront_connection_config({"installed": _installed()})

    assert config.installed == InstalledConnection(
        connection=CONNECTION,
        case="paid",
        owns=(OwnedSetting(setting='registry.auth."https://registry.example.test"', sha256=DIGEST),),
    )


def test_a_marker_lists_nothing_owned_unless_it_says() -> None:
    config = storefront_connection_config({"installed": {"connection": CONNECTION, "case": "paid"}})

    assert config.installed is not None and config.installed.owns == ()


def _refusal(raw: object) -> str:
    with pytest.raises(StorefrontConnectionConfigError) as refused:
        storefront_connection_config(raw)
    return str(refused.value)


def test_a_marker_with_no_connection_id_is_refused_naming_the_setting() -> None:
    message = _refusal({"installed": {"case": "paid"}})

    assert "StorefrontConnection.installed.connection" in message


def test_a_marker_with_an_empty_connection_id_is_refused_naming_the_setting() -> None:
    message = _refusal({"installed": _installed(connection="")})

    assert "StorefrontConnection.installed.connection" in message


def test_an_unknown_case_is_refused_naming_the_setting_and_never_its_value() -> None:
    message = _refusal({"installed": _installed(case=SECRET_LOOKING)})

    assert "StorefrontConnection.installed.case" in message
    assert SECRET_LOOKING not in message


def test_a_marker_with_no_case_is_refused_naming_the_setting() -> None:
    message = _refusal({"installed": {"connection": CONNECTION}})

    assert "StorefrontConnection.installed.case" in message


def test_an_owned_setting_whose_digest_is_not_a_sha256_is_refused_naming_it_and_never_its_value() -> None:
    message = _refusal({"installed": _installed(owns=[{"setting": "Settlement.arkhai_payments.api_key", "sha256": SECRET_LOOKING}])})

    assert "StorefrontConnection.installed.owns.0.sha256" in message
    assert SECRET_LOOKING not in message


def test_a_key_the_section_does_not_read_is_ignored() -> None:
    config = storefront_connection_config({"later_setting": 1, "installed": _installed(later_field="x")})

    assert config.connection == CONNECTION


def test_a_stated_clock_margin_is_ignored_and_the_model_holds_no_field_for_one() -> None:
    config = storefront_connection_config({"payout_clock_margin_seconds": -1})

    assert config == storefront_connection_config({})
    assert not [name for name in StorefrontConnectionConfig.model_fields if "margin" in name]


BOTH_PROBE_SETTINGS = (
    "StorefrontConnection.payout_probe_interval_seconds",
    "StorefrontConnection.payout_probe_timeout_seconds",
)


def _schedule(interval: float, budget: float, case: str | None) -> dict:
    schedule: dict = {
        "payout_probe_interval_seconds": interval,
        "payout_probe_timeout_seconds": budget,
    }
    if case is not None:
        schedule["installed"] = _installed(case=case)
    return schedule


#: Schedules at or over the longest a payout status lives.
UNRENEWABLE = [(50, 10), (49.25, 11.5), (30, 30.5), (61, 0.5)]


@pytest.mark.parametrize(("interval", "budget"), [(49.5, 10), (30, 29.5)])
def test_a_paid_schedule_just_under_a_status_s_life_is_accepted(interval: float, budget: float) -> None:
    config = storefront_connection_config(_schedule(interval, budget, "paid"))

    assert config.payout_probe_interval_seconds == interval


@pytest.mark.parametrize(("interval", "budget"), UNRENEWABLE)
def test_a_paid_schedule_that_can_renew_nothing_is_refused_naming_both_settings_and_no_value(
    interval: float, budget: float
) -> None:
    message = _refusal(_schedule(interval, budget, "paid"))

    for setting in BOTH_PROBE_SETTINGS:
        assert setting in message
    for value in (interval, budget):
        assert str(value) not in message
    with pytest.raises(StorefrontConnectionConfigError) as refused:
        require_renewable_payout_schedule(interval, budget)
    for setting in BOTH_PROBE_SETTINGS:
        assert setting in str(refused.value)


@pytest.mark.parametrize("case", ["introductions", None], ids=["introductions", "no-marker"])
@pytest.mark.parametrize(("interval", "budget"), UNRENEWABLE)
def test_a_schedule_nothing_reads_refuses_nothing(interval: float, budget: float, case: str | None) -> None:
    config = storefront_connection_config(_schedule(interval, budget, case))

    assert (config.payout_probe_interval_seconds, config.payout_probe_timeout_seconds) == (interval, budget)


def test_the_section_s_json_schema_refuses_a_key_it_does_not_read() -> None:
    schema = StorefrontConnectionConfig.model_json_schema()

    assert schema["additionalProperties"] is False
    assert schema["$defs"]["InstalledConnection"]["additionalProperties"] is False
    assert schema["$defs"]["OwnedSetting"]["additionalProperties"] is False


def test_a_section_that_is_not_a_table_is_refused() -> None:
    assert "[StorefrontConnection] is malformed: it must be a table" in _refusal(SECRET_LOOKING)


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("payout_probe_interval_seconds", 0),
        ("payout_probe_interval_seconds", -1),
        ("payout_probe_timeout_seconds", 0),
        ("payout_probe_timeout_seconds", -1),
    ],
)
def test_a_probe_setting_out_of_range_is_refused_naming_it(setting: str, value: float) -> None:
    message = _refusal({setting: value})

    assert f"StorefrontConnection.{setting}" in message


def test_an_empty_list_of_directory_principals_is_refused_naming_it() -> None:
    message = _refusal({"directory_principals": []})

    assert "StorefrontConnection.directory_principals" in message


def test_an_empty_environment_is_refused_naming_it() -> None:
    assert "StorefrontConnection.environment" in _refusal({"environment": ""})


def test_a_malformed_directory_principal_is_refused_naming_it() -> None:
    message = _refusal({"directory_principals": [{"scheme": "rsa", "identifier": SECRET_LOOKING}]})

    assert "StorefrontConnection.directory_principals.0" in message
    assert SECRET_LOOKING not in message


def test_an_owned_setting_with_no_path_is_refused_naming_it() -> None:
    message = _refusal({"installed": _installed(owns=[{"setting": "", "sha256": DIGEST}])})

    assert "StorefrontConnection.installed.owns.0.setting" in message


def test_an_empty_service_document_is_refused_naming_it() -> None:
    message = _refusal({"service_document": ""})

    assert "StorefrontConnection.service_document" in message
