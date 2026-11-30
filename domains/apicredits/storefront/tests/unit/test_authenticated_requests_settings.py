"""The API-credit storefront's ``[authenticated_requests]``."""

from __future__ import annotations

import pytest
from dynaconf import Dynaconf

from apicredits_storefront.utils.config import authenticated_requests


def test_authenticated_requests_take_their_defaults_and_stated_values() -> None:
    defaults = authenticated_requests(Dynaconf(environments=False))
    source = Dynaconf(environments=False)
    source.set("Authenticated_Requests", {"RECORDED_OUTCOME_RETENTION_SECONDS": 600})

    stated = authenticated_requests(source)

    assert defaults.recorded_outcome_retention_seconds == 86_400
    assert defaults.replay_prune_interval_seconds == 86_400
    assert stated.recorded_outcome_retention_seconds == 600
    assert stated.replay_prune_interval_seconds == 86_400


@pytest.mark.parametrize("value", [0, -1, "a-day"])
def test_an_unusable_setting_is_refused_by_its_key(value: object) -> None:
    source = Dynaconf(environments=False)
    source.set("authenticated_requests", {"replay_prune_interval_seconds": value})

    with pytest.raises(ValueError, match=r"\[authenticated_requests\]\.replay_prune_interval_seconds"):
        authenticated_requests(source)
