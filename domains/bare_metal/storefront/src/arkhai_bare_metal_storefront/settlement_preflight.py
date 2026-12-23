"""Bare metal's settlement preflight, run apart from the storefront.

It composes the settlement root as the storefront does and reads each
mechanism's readiness from that configuration, with no chain client or probe
and no registry read, so it contacts nothing. From the storefront's database it
reads whether the database is exactly at this image's migration chain and,
where contact exchange is configured, whether the custody keyset holds every
key a stored contact names, both of which startup requires. It opens the
database read-only, so it changes neither the database nor its directory. A
read-only open of a database in WAL journal mode can still create files beside
it, so the file's header is read first and such a database is not opened.
"""

from __future__ import annotations

import asyncio
import stat
from pathlib import Path

from core_storefront.connection.checks import CONFIGURATION, CheckResult, settlement_result
from market_contact_exchange import ContactSettlementConfig
from market_contact_exchange_storefront import (
    KeysetConfigurationError,
    MissingKeysError,
    check_custody_keys,
)
from market_schema_migrations import CheckState
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy

from .config import BareMetalStorefrontSettings
from .domain_runtime import get_market_domain_contract
from .migrations import IncompatibleStorefrontDatabase, require_compatible_storefront_database
from .settlement_composition import BareMetalStorefrontSettlementComposition
from .settlement_inputs import seller_readiness_resources, settlement_inputs

_INSPECT = "bare-metal-storefront status"


def _configuration(action: str) -> CheckResult:
    return CheckResult.failed("settlement", CONFIGURATION, action)


def _unopenable(path: str) -> str | None:
    """Why the database at ``path`` must not be opened, from its file alone, or
    ``None`` where it may be, or is absent."""
    try:
        if not stat.S_ISREG(Path(path).stat().st_mode):
            return f"{path} is not a database file"
        with Path(path).open("rb") as database:
            header = database.read(100)
    except FileNotFoundError:
        return None
    except OSError:
        return f"the storefront database at {path} cannot be read where the command runs"
    if len(header) < 100 or not header.startswith(b"SQLite format 3\x00"):
        return f"{path} is not a database file"
    # The header's file format versions: 1 is a rollback journal, 2 is WAL.
    if header[18] != 1 or header[19] != 1:
        return (
            f"the storefront database at {path} is not in a rollback-journal mode, and "
            "check opens no other: a WAL database can gain files beside it when read"
        )
    return None


def settlement_preflight(settings: BareMetalStorefrontSettings) -> CheckResult:
    """The ``settlement`` check: ``ok`` with every enabled mechanism ready."""
    refusal = _unopenable(settings.db_path)
    if refusal is not None:
        return _configuration(refusal)
    try:
        require_compatible_storefront_database(settings.db_path)
    except IncompatibleStorefrontDatabase as exc:
        if exc.result.state is CheckState.ABSENT:
            # Migrating here would create a second, empty database.
            return _configuration(
                f"no storefront database at {settings.db_path} where the command runs: run "
                "check where the storefront's database is; a new storefront's is created "
                "by bare-metal-storefront-migrate"
            )
        return _configuration(str(exc))
    try:
        signer = settings.signer()
        principal = signer.identity
        inputs = settlement_inputs(settings, signer=signer, principal=principal)
        composition = BareMetalStorefrontSettlementComposition.from_raw_config(
            settings.settlement,
            disputes=RegistryDisputePolicy.from_document(settings.model_dump()),
            default_penalty_periods=settings.pricing.default_premature_stop_penalty_periods,
            resources=seller_readiness_resources(
                settings, inputs, signer=signer, principal=principal,
                domain=get_market_domain_contract(),
            ),
        )
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        # A refusal's text may quote a value, so none is reported.
        return _configuration(
            "the storefront's [Identity], [Settlement], [Wallet] or [Chains] configuration "
            "cannot compose its settlement mechanisms: correct it"
        )
    if isinstance(composition.config.mechanism_config("contact"), ContactSettlementConfig):
        try:
            check_custody_keys(settings.db_path, settings.introduction_custody.keyset)
        except (KeysetConfigurationError, MissingKeysError) as exc:
            # Custody's refusals name the setting or the key ids, never a key.
            return _configuration(str(exc))
    statuses = asyncio.run(composition.readiness(clauses=()))
    return settlement_result(statuses, inspect=_INSPECT)
