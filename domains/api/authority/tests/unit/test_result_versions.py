"""The result version a caller is answered, and the advice a refusal gives."""

from __future__ import annotations

import pytest
from arkhai_api_contracts.refusals import RESULT_VERSION_UNSUPPORTED

from arkhai_api_authority import IssuanceError
from arkhai_api_authority.keys_service import select_result_version


def _refusal(named: list[int]) -> str:
    with pytest.raises(IssuanceError) as refused:
        select_result_version(named)
    assert refused.value.reason == RESULT_VERSION_UNSUPPORTED
    assert "supported: 1, 2" in refused.value.message
    return refused.value.message


@pytest.mark.parametrize("named", [[0], [-1, 0]])
def test_only_older_versions_advise_upgrading_the_storefront(named):
    message = _refusal(named)

    assert message.endswith("; upgrade the storefront to a release naming one")


@pytest.mark.parametrize("named", [[3], [3, 7]])
def test_only_newer_versions_advise_upgrading_the_service(named):
    message = _refusal(named)

    assert message.endswith("; upgrade the issuing service to a release supporting one")


@pytest.mark.parametrize("named", [[0, 3], []])
def test_older_and_newer_versions_together_advise_no_upgrade(named):
    message = _refusal(named)

    assert "upgrade" not in message


@pytest.mark.parametrize(("named", "answered"), [(None, 1), ([1], 1), ([1, 2], 2), ([2, 9], 2)])
def test_the_highest_supported_version_named_is_answered(named, answered):
    assert select_result_version(named) == answered
