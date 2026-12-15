"""The storefront's administrator API, as its command line reaches it.

A command that operates the running storefront calls its administrator API
through the canonical storefront client and never reads or writes the
storefront's database. An administrator command signs with the operator's
credential where ``[Administrator.credential]`` names one, on an operator's
machine, and otherwise as the storefront, from ``[Identity.principal]`` and the
file ``[Identity] credential_file`` names; its signing principal must be one of
the storefront's ``[Identity.administrators]``. A seller command signs as the
storefront alone, so it runs in the storefront's pod. Either way the command
accepts only answers ``[Identity.principal]`` signs, and connects to
``--storefront-url``, else the configured ``base_url``.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import typer
from core_storefront.administrator_signing import AdministratorSigningError
from market_identity import TrustedIdentitySet
from storefront_client import StorefrontClientError, SyncStorefrontClient

from .config import (
    BareMetalConfigurationError,
    BareMetalStorefrontSettings,
    load_storefront_settings,
)


def storefront_url(explicit: str | None, configured: str) -> str:
    """The flag, else the configured ``base_url``."""
    return (explicit or configured).rstrip("/")


def _settings() -> BareMetalStorefrontSettings:
    """The CLI's settings, a configuration that cannot be read refused as a bad
    parameter before anything is sent."""
    try:
        return load_storefront_settings()
    except BareMetalConfigurationError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _signing(resolve: Callable[[], Any]) -> Any:
    """``resolve()``'s signing, each refusal before anything is sent: an operator
    credential that cannot be loaded, or a seller command in operator mode,
    exits 2 with its message; a missing storefront identity, or without
    ``[Administrator.credential]`` its credential file, is a bad parameter."""
    try:
        return resolve()
    except AdministratorSigningError as exc:
        typer.secho(str(exc), err=True, fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc
    except (KeyError, ValueError) as exc:
        raise typer.BadParameter(
            "the storefront identity ([Identity.principal]) is required, and, "
            "without [Administrator.credential], an [Identity] credential_file "
            f"holding its credential: {exc}"
        ) from exc


@contextlib.contextmanager
def _storefront_client(
    explicit_url: str | None, *, role: str, settings: Any, signer: Any, expected: Any
) -> Iterator[Any]:
    with SyncStorefrontClient(
        storefront_url(explicit_url, settings.base_url),
        signer=signer,
        caller_role=role,
        expected_publishers=expected,
    ) as client:
        yield client


def storefront_admin_client(explicit_url: str | None) -> contextlib.AbstractContextManager[Any]:
    """The storefront client, signing as the storefront's administrator: with the
    operator's credential ``[Administrator.credential]`` names, else as the
    storefront; either way accepting only the storefront's answers."""
    settings = _settings()
    signing = _signing(settings.administrator_signing)
    return _storefront_client(
        explicit_url,
        role="admin",
        settings=settings,
        signer=signing.signer,
        expected=signing.expected_publishers,
    )


def storefront_seller_client(
    explicit_url: str | None, *, command: str
) -> contextlib.AbstractContextManager[Any]:
    """The storefront client, signing as the storefront's seller, for the seller
    command ``command``'s own routes; it exits, sending nothing, where
    ``[Administrator.credential]`` names an operator's credential, since a
    seller's act runs in the storefront's pod."""
    settings = _settings()
    signer = _signing(lambda: settings.seller_signer(command))
    return _storefront_client(
        explicit_url,
        role="seller",
        settings=settings,
        signer=signer,
        expected=TrustedIdentitySet(identities=(signer.identity,)),
    )


def refuse_in_operator_mode(command: str) -> None:
    """Exit, having done nothing, where ``[Administrator.credential]`` names an
    operator's credential: the seller command ``command`` runs in the
    storefront's pod. For a command that does other work before it signs."""
    settings = _settings()
    _signing(lambda: settings.refuse_seller_command(command))


def _origin(exc: Any) -> str:
    """The scheme, host, and port a failed request was sent to."""
    try:
        url = exc.request.url
    except RuntimeError:
        return "the storefront URL"
    port = f":{url.port}" if url.port is not None else ""
    return f"{url.scheme}://{url.host}{port}"


@contextlib.contextmanager
def reporting_failures() -> Iterator[None]:
    """Report a storefront's refusal, or its absence, on stderr and exit with status 1.

    A request no storefront answered is reported by the origin it was sent to
    and the transport error's type, never a traceback.
    """
    try:
        yield
    except StorefrontClientError as exc:
        typer.secho(f"Storefront error: {exc}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1) from exc
    except httpx.TransportError as exc:
        typer.secho(
            f"Storefront error: no storefront answered at {_origin(exc)} "
            f"({type(exc).__name__})",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from exc


__all__ = [
    "refuse_in_operator_mode",
    "reporting_failures",
    "storefront_admin_client",
    "storefront_seller_client",
    "storefront_url",
]
