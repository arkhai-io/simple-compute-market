"""What an issuance request admits: its body and its issuance id.

Unit tests of the request model and of the issuance id's type, each validated
as the issuance routes validate them; the routes' integration tests send one
malformed request per refusal.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import TypeAdapter, ValidationError

from core_registry.api.key_issuance_model import ApiKeyIssuanceRequest
from core_registry.api.key_issuance_routes import IssuanceId, _instant

ISSUANCE_ID = TypeAdapter(IssuanceId)


def test_the_name_is_compared_once_its_surrounding_whitespace_is_stripped() -> None:
    assert (
        ApiKeyIssuanceRequest(name="  storefront-a\n", scope="write").name
        == "storefront-a"
    )


@pytest.mark.parametrize("name", ["n", "n" * 128, "  " + "n" * 128 + "  "])
def test_a_name_of_1_to_128_characters_after_stripping_is_admitted(name: str) -> None:
    assert ApiKeyIssuanceRequest(name=name, scope="read").name == name.strip()


@pytest.mark.parametrize(
    "body",
    [
        {"name": "storefront-a"},
        {"scope": "write"},
        {"name": "", "scope": "write"},
        {"name": "   ", "scope": "write"},
        {"name": "n" * 129, "scope": "write"},
        {"name": "storefront-a", "scope": "admin"},
        {"name": "storefront-a", "scope": "write", "signer": "ed25519:x"},
    ],
    ids=[
        "no scope",
        "no name",
        "empty name",
        "blank name",
        "long name",
        "unknown scope",
        "unknown field",
    ],
)
def test_a_body_hiding_a_default_or_an_unknown_field_is_refused(body: dict) -> None:
    with pytest.raises(ValidationError):
        ApiKeyIssuanceRequest.model_validate(body)


@pytest.mark.parametrize(
    "issuance_id",
    ["a", "setup-7f3c9a2e-01", "A.b_c:d-e", "9" + "x" * 127],
)
def test_a_bounded_path_safe_issuance_id_is_admitted(issuance_id: str) -> None:
    assert ISSUANCE_ID.validate_python(issuance_id) == issuance_id


@pytest.mark.parametrize(
    "issuance_id",
    [
        "",
        "-setup",
        ".setup",
        "setup id",
        "setup/id",
        "setup~id",
        "séance",
        "9" + "x" * 128,
    ],
    ids=[
        "empty",
        "leading dash",
        "leading dot",
        "space",
        "slash",
        "tilde",
        "non-ASCII",
        "129 characters",
    ],
)
def test_any_other_issuance_id_is_refused(issuance_id: str) -> None:
    with pytest.raises(ValidationError):
        ISSUANCE_ID.validate_python(issuance_id)


def test_an_instant_is_written_as_canonical_utc_text_keeping_its_microseconds() -> None:
    assert _instant(None) is None
    assert (
        _instant(datetime(2026, 12, 17, 16, 50, 2, 250000, tzinfo=UTC))
        == "2026-12-17T16:50:02.250000Z"
    )
    assert (
        _instant(datetime(2026, 12, 17, 18, 50, 2, tzinfo=timezone(timedelta(hours=2))))
        == "2026-12-17T16:50:02Z"
    )
