"""An application built from this storefront's routers, admitted as the
storefront's composition admits it."""

from __future__ import annotations

from typing import Any

from market_authenticated_requests import AuthenticatedApplication, Unauthenticated, install
from market_identity import Identity, TrustedIdentitySet

import apicredits_storefront.admission as admission
from apicredits_storefront.admission import ALL_UNAUTHENTICATED_PATHS, storefront_core


def admitted(app: Any) -> AuthenticatedApplication:
    """``app`` wrapped in the storefront's admission core, every route of it
    declared or marked."""

    return install(app, storefront_core, unauthenticated=Unauthenticated.of(*ALL_UNAUTHENTICATED_PATHS))


def trust_administrators(monkeypatch: Any, *administrators: Identity) -> None:
    """Make ``administrators`` the storefront's configured administrator set."""

    monkeypatch.setattr(
        admission,
        "administrator_identities",
        lambda: TrustedIdentitySet(identities=administrators),
    )
