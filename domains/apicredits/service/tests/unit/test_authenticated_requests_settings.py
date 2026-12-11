"""The admission core's retention and sweep interval, as the service's settings
give them: a day each when no layer states one, as stated otherwise, and refused
naming the key when a value is not a positive whole number of seconds."""

from __future__ import annotations

import pytest
from dynaconf import Dynaconf
from pydantic import ValidationError

from apicredits_service.config import Settings
from apicredits_service.settings_source import load_settings_source

RETENTION = "recorded_outcome_retention_seconds"
SWEEP = "replay_prune_interval_seconds"
ENVIRONMENT = {
    RETENTION: "APICREDITS_AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS",
    SWEEP: "APICREDITS_AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS",
}


def _stated(**values: object) -> Settings:
    source = Dynaconf(environments=False)
    for key, value in values.items():
        source.set(key, value)
    return Settings(source)


def _loaded(monkeypatch: pytest.MonkeyPatch, tmp_path, **environment: str) -> Settings:
    """The settings the service's loader resolves, the committed defaults
    included, with ``environment`` in its override layer."""
    monkeypatch.setenv("CONFIG_DIRECTORY", str(tmp_path))
    monkeypatch.delenv("ACTIVE_PROFILES", raising=False)
    for name in ENVIRONMENT.values():
        monkeypatch.delenv(name, raising=False)
    for key, value in environment.items():
        monkeypatch.setenv(ENVIRONMENT[key], value)
    return Settings(load_settings_source())


def test_each_is_a_day_when_no_layer_states_it(monkeypatch, tmp_path) -> None:
    settings = _loaded(monkeypatch, tmp_path).authenticated_requests

    assert (settings.recorded_outcome_retention_seconds, settings.replay_prune_interval_seconds) == (86_400, 86_400)


def test_each_is_read_as_its_environment_variable_states_it(monkeypatch, tmp_path) -> None:
    settings = _loaded(monkeypatch, tmp_path, **{RETENTION: "3600", SWEEP: "600"}).authenticated_requests

    assert (settings.recorded_outcome_retention_seconds, settings.replay_prune_interval_seconds) == (3_600, 600)


def test_each_is_read_as_a_configuration_layer_states_it() -> None:
    settings = _stated(authenticated_requests={RETENTION: 7200, SWEEP: 900}).authenticated_requests

    assert (settings.recorded_outcome_retention_seconds, settings.replay_prune_interval_seconds) == (7_200, 900)


@pytest.mark.parametrize("key", [RETENTION, SWEEP])
@pytest.mark.parametrize("value", ["0", "-1", "a-day"])
def test_a_value_that_is_not_a_positive_integer_is_refused_naming_the_key(
    monkeypatch, tmp_path, key: str, value: str
) -> None:
    settings = _loaded(monkeypatch, tmp_path, **{key: value})

    with pytest.raises(ValidationError) as refused:
        settings.authenticated_requests

    assert key in str(refused.value)


def test_an_unknown_key_is_refused_naming_it() -> None:
    with pytest.raises(ValidationError) as refused:
        _stated(authenticated_requests={"recorded_outcome_retention": 60}).authenticated_requests

    assert "recorded_outcome_retention" in str(refused.value)
