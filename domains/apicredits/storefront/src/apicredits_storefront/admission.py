"""The API-credit storefront's admission core, through which every signed operation admits.

What each operation admits is its specification's to say; this module says whom its roles
trust. The administrators are the configured set, the seller the storefront's own configured
principal, and a buyer anyone whose signature verifies: each buyer handler checks the
principal against what the buyer owns and refuses another with 403 after admission.

The core is built as the application is, before the lifespan resolves the signer and opens
the database, so both are read from the container per request.
"""

from __future__ import annotations

from core_storefront.admission import (
    ADMIN_ROLE,
    BUYER_ROLE,
    SELLER_ROLE,
    AnyVerifiedPrincipal,
    storefront_admission_core,
)
from core_storefront.identity_config import AdministratorTrust
from market_authenticated_requests import Trust
from market_identity import Signer, TrustedIdentitySet

import apicredits_storefront.container as container
from apicredits_storefront.utils.config import (
    authenticated_requests,
    resolve_administrators,
    resolve_identity_config,
)


def _signer() -> Signer:
    signer = container.resolved_marketplace_signer
    if signer is None:
        raise RuntimeError("the storefront's signing identity is not resolved")
    return signer


def _database_path() -> str:
    db = container.resolved_sqlite_client
    if db is None:
        raise RuntimeError("the storefront's database is not open")
    return str(db.db_path)


def administrator_identities() -> AdministratorTrust:
    """The storefront's configured administrators, whom its administrator
    operations admit."""
    return resolve_administrators()


_TRUST = {
    ADMIN_ROLE: lambda: administrator_identities(),
    SELLER_ROLE: lambda: TrustedIdentitySet(identities=(resolve_identity_config().principal,)),
    BUYER_ROLE: AnyVerifiedPrincipal,
}


def _trust(role: str) -> Trust:
    # The core asks only for a role some operation admits, each of them a key here.
    return _TRUST[role]()


storefront_core = storefront_admission_core(
    signer=_signer,
    trust=_trust,
    database_path=_database_path,
    settings=authenticated_requests(),
)
