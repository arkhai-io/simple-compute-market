"""The storefront's admission core: every storefront route admits through it.

A storefront authenticates inside its routes, in the admission core's dependency
form: each route takes a :class:`~market_authenticated_requests.RouteAdmission`
naming its operation, the roles it admits, how an exact retry is resolved, and,
for an operation acting on one object, how that object's identifier is derived.
The composition wraps the whole application with the core
(:func:`market_authenticated_requests.install`), so every answer naming a request
is signed, a path no route serves included.

The core is built as the routes are imported, before the lifespan resolves the
storefront's signer and opens its database, so the signer, the trust and the
database location are read per request through the callables the storefront
passes. The replay rows live in the storefront's own database, in the table the
admission kit's migration creates, one connection per replay step.

A storefront trusts per role: its administrators, its own seller principal, its
service peers. A buyer is anyone whose signature verifies
(:class:`AnyVerifiedPrincipal`); each buyer route checks the principal against
what the buyer owns -- a negotiation's buyer, an Agreement's buyer, a listing's
durable owner -- and refuses another with 403 after admission.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from market_authenticated_requests import (
    AdmissionCore,
    AuthenticatedRequestsSettings,
    SignedOutcome,
    Trust,
    sqlite_replay_store,
)
from market_identity import Identity, Signer
from pydantic import ValidationError

ADMIN_ROLE = "admin"
BUYER_ROLE = "buyer"
SELLER_ROLE = "seller"
SERVICE_ROLE = "service"

#: The signed operation of the storefronts' time-setting request,
#: ``POST /api/v1/admin/time``. It acts on no target object. Under injected
#: time the core exempts it from both freshness bounds, every other check kept.
ADMIN_TIME_OPERATION = "admin_time"

#: The paths every storefront serves without authentication, beside the OpenAPI
#: pages :meth:`market_authenticated_requests.Unauthenticated.of` adds.
STOREFRONT_UNAUTHENTICATED_PATHS: tuple[str, ...] = ("/health",)


#: The configuration section of the admission core's settings, read in any letter
#: case as every storefront section is.
AUTHENTICATED_REQUESTS_SECTION = "authenticated_requests"


def authenticated_requests_settings(raw: Any) -> AuthenticatedRequestsSettings:
    """``[authenticated_requests]``: how long a recorded outcome answers an exact
    retry, and how often expired replay rows are swept.

    Each key is read in any letter case and is a positive whole number of
    seconds, 86400 when absent; an absent section takes both defaults. Any other
    value, or a key the section does not have, is refused naming it.
    """

    if raw is None:
        return AuthenticatedRequestsSettings()
    if hasattr(raw, "to_dict"):
        raw = raw.to_dict()
    if not isinstance(raw, Mapping):
        raise ValueError(f"[{AUTHENTICATED_REQUESTS_SECTION}] must be a table")
    folded: dict[str, Any] = {}
    for key, value in raw.items():
        name = str(key).lower()
        if name in folded:
            raise ValueError(f"[{AUTHENTICATED_REQUESTS_SECTION}] states {key!r} in two spellings")
        folded[name] = value
    try:
        return AuthenticatedRequestsSettings.model_validate(folded)
    except ValidationError as exc:
        problems = "; ".join(
            f"[{AUTHENTICATED_REQUESTS_SECTION}].{'.'.join(map(str, error['loc']))}: {error['msg']}"
            for error in exc.errors()
        )
        raise ValueError(problems) from None


class AnyVerifiedPrincipal:
    """Trusts every principal whose signature verified.

    For the buyer role: a storefront is open to every buyer, and each buyer
    route checks the principal against what it acts on.
    """

    def allows(self, identity: Identity) -> bool:
        return True


class SignedOutcomeCaptures:
    """The core's signed-outcome hook, dispatching each answer by its operation.

    A route that keeps evidence of its signed exchange registers a capture for
    its operations; the capture receives every signed answer to a verified
    request for them -- refusals and recorded answers to exact retries included
    -- and decides from the response's status what it keeps. An answer to an
    operation nothing registered is not captured.
    """

    def __init__(self) -> None:
        self._captures: dict[str, Callable[[SignedOutcome], None]] = {}

    def register(
        self, operations: Iterable[str], capture: Callable[[SignedOutcome], None]
    ) -> None:
        """Capture the signed answers to ``operations`` with ``capture``.

        One operation has one capture: registering a second is refused, since
        which evidence an exchange leaves must not depend on registration order.
        """

        names = tuple(operations)
        taken = sorted(name for name in names if name in self._captures)
        if taken:
            raise ValueError("signed outcomes already captured for: " + ", ".join(taken))
        for name in names:
            self._captures[name] = capture

    def __call__(self, outcome: SignedOutcome) -> None:
        capture = self._captures.get(outcome.request.operation)
        if capture is not None:
            capture(outcome)


def storefront_admission_core(
    *,
    signer: Callable[[], Signer],
    trust: Callable[[str], Trust],
    database_path: Callable[[], str | os.PathLike[str]],
    settings: AuthenticatedRequestsSettings,
    captures: SignedOutcomeCaptures | None = None,
) -> AdmissionCore:
    """The admission core of one storefront.

    ``signer`` gives the storefront's signing identity, whose principal every
    request's audience must list; ``trust`` whom it trusts in a role;
    ``database_path`` its own database, which must carry the replay table the
    admission kit's migration creates; ``settings`` the retention of recorded
    outcomes and the sweep's interval; ``captures`` the evidence each route
    keeps of its signed exchanges.
    """

    def connect() -> sqlite3.Connection:
        return sqlite3.connect(os.fspath(database_path()))

    return AdmissionCore(
        signer=signer,
        trust=trust,
        store=sqlite_replay_store(connect),
        settings=settings,
        time_setting_operation=ADMIN_TIME_OPERATION,
        on_signed_outcome=captures,
    )


__all__ = [
    "ADMIN_ROLE",
    "ADMIN_TIME_OPERATION",
    "AUTHENTICATED_REQUESTS_SECTION",
    "BUYER_ROLE",
    "SELLER_ROLE",
    "SERVICE_ROLE",
    "STOREFRONT_UNAUTHENTICATED_PATHS",
    "AnyVerifiedPrincipal",
    "SignedOutcomeCaptures",
    "authenticated_requests_settings",
    "storefront_admission_core",
]
