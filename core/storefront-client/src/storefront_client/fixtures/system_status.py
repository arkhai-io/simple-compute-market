"""Contract fixture for what a storefront's signed system status carries,
``GET /api/v1/system/status``: its identity report, ``identity``, and the
storefront connection it loaded, ``storefront_connection``.

- ``build_inactive_configured_entry()`` and ``build_identity_report()`` construct
  the report a conforming storefront sends, for the client's tests.
- ``validate_identity_report()`` asserts that a report a storefront serialized
  has that shape and that the client reads it, for the storefront's tests.
- ``build_storefront_connection_status()`` constructs a status naming the
  connection a conforming storefront loaded, or none, for consumers' tests.
- ``validate_storefront_connection()`` asserts that a status a storefront
  serialized reports a connection id, or ``None``, as the client reads it.

Usage in a consumer test::

    from storefront_client.fixtures.system_status import build_identity_report
    HealthResponse.from_dict({"status": "ok", "identity": build_identity_report()})

Usage in a producer test::

    from storefront_client.fixtures.system_status import validate_identity_report
    validate_identity_report(status.model_dump(mode="json")["identity"])
"""

from __future__ import annotations

from typing import Any

from market_identity import Ed25519Signer

from storefront_client.models import INACTIVE_CAUSES, HealthResponse

_ENTRY_FIELDS = {"authority", "subject", "principal", "cause"}


def build_inactive_configured_entry(
    *,
    authority: str = "storefront.administrator",
    subject: str = "operator",
    principal: dict[str, str] | None = None,
    cause: str = "never_bound",
) -> dict[str, Any]:
    """One entry of ``identity.inactive_configured``; its default principal is a
    deterministic development key's, never used on any network."""
    return {
        "authority": authority,
        "subject": subject,
        "principal": (
            principal
            if principal is not None
            else Ed25519Signer(b"\x61" * 32).identity.model_dump(mode="json")
        ),
        "cause": cause,
    }


def build_identity_report(*entries: dict[str, Any]) -> dict[str, Any]:
    """A status's ``identity``, listing ``entries``; with none, the report of a
    storefront that checked and found no inactive configured principal."""
    return {"inactive_configured": list(entries)}


def validate_identity_report(actual: Any) -> None:
    """Assert that *actual* is a status's ``identity`` as the client reads it."""
    assert isinstance(actual, dict), "identity must be an object"
    assert "inactive_configured" in actual, "identity must hold inactive_configured"
    entries = actual["inactive_configured"]
    assert isinstance(entries, list), "identity.inactive_configured must be a list"
    for index, entry in enumerate(entries):
        where = f"identity.inactive_configured[{index}]"
        assert isinstance(entry, dict), f"{where} must be an object"
        assert _ENTRY_FIELDS <= set(entry), (
            f"{where} must hold {sorted(_ENTRY_FIELDS)}, got {sorted(entry)}"
        )
        assert entry["cause"] in INACTIVE_CAUSES, (
            f"{where}.cause {entry['cause']!r} is not one of {sorted(INACTIVE_CAUSES)}"
        )
    HealthResponse.from_dict({"status": "ok", "identity": actual})


def build_storefront_connection_status(connection: str | None) -> dict[str, Any]:
    """A signed status naming *connection*, the storefront connection the
    storefront loaded; ``None``, a storefront that loaded none."""
    return {"status": "ok", "identity": build_identity_report(), "storefront_connection": connection}


def validate_storefront_connection(status: Any) -> str | None:
    """Assert that the status document *status* reports the storefront connection
    it loaded, a non-empty id or ``None``, and that the client reads it back;
    return it."""
    assert isinstance(status, dict), "status must be an object"
    assert "storefront_connection" in status, "status must hold storefront_connection"
    connection = status["storefront_connection"]
    assert connection is None or (isinstance(connection, str) and connection), (
        "storefront_connection must be a non-empty string or null"
    )
    assert HealthResponse.from_dict(status).storefront_connection == connection
    return connection
