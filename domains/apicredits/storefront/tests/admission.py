"""An application built from this storefront's routers, admitted as the
storefront's composition admits it."""

from __future__ import annotations

from typing import Any

from arkhai_api_selling.admission import ALL_UNAUTHENTICATED_PATHS
from market_authenticated_requests import AuthenticatedApplication, Unauthenticated, install
from market_identity import Identity, TrustedIdentitySet

import apicredits_storefront.container as container
from apicredits_storefront.utils import config


def admitted(app: Any) -> AuthenticatedApplication:
    """``app`` wrapped in the storefront's admission core, every route of it
    declared or marked."""

    return install(
        app,
        container.ADMISSION.core,
        unauthenticated=Unauthenticated.of(*ALL_UNAUTHENTICATED_PATHS),
    )


def trust_administrators(monkeypatch: Any, *administrators: Identity) -> None:
    """Make ``administrators`` the storefront's configured administrator set."""

    monkeypatch.setattr(
        config,
        "resolve_admin_identities",
        lambda: TrustedIdentitySet(identities=administrators),
    )
