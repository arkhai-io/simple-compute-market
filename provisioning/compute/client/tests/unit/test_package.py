"""What installing the provisioning service's client brings with it."""

from __future__ import annotations

from importlib.metadata import distribution

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

#: The kinds of package a client must not bring: a web framework or its server, and
#: persistence. A service of this repository's brings at least one of them.
_REFUSED = {"alembic", "fastapi", "psycopg", "sqlalchemy", "starlette", "uvicorn"}


def _installed_with(name: str) -> set[str]:
    """Every distribution ``name`` installs, itself among them."""

    found: set[str] = set()
    waiting = [name]
    while waiting:
        current = canonicalize_name(waiting.pop())
        if current in found:
            continue
        found.add(current)
        for stated in distribution(current).requires or ():
            requirement = Requirement(stated)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                waiting.append(requirement.name)
    return found


def test_the_client_installs_no_service_persistence_or_web_framework() -> None:
    installed = _installed_with("arkhai-compute-provisioning-client")

    assert not installed & _REFUSED
    assert {name for name in installed if name.startswith("arkhai-")} == {
        "arkhai-compute-provisioning-client",
        "arkhai-compute-provisioning-contracts",
        "arkhai-core",
        "arkhai-injected-time",
        "arkhai-kit-identity",
        "arkhai-kit-signed-http",
    }
