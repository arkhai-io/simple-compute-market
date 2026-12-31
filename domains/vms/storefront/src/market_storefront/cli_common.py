"""CLI helpers for the storefront's `market-storefront` console script.

Storefront URL resolution, the administrator client, container-path
translation, and venv-aware subprocess wrappers, shared across the per-group
CLI modules. Configuration is read from TOML by the commands that need it.
"""

from __future__ import annotations

from pathlib import Path
import os
import subprocess

import httpx
import typer
from core_storefront.administrator_signing import AdministratorSigningError
from market_identity import Signer, TrustedIdentitySet
from vm_storefront_client import RefusalError, VmStorefrontClient, signed_client

# parents[2]: market_storefront -> src -> storefront
STOREFRONT_ROOT = Path(__file__).resolve().parents[2]


def _find_repo_root() -> Path:
    """Best-effort monorepo root: nearest ancestor with the repo markers.

    In the container image the package lives at /app/src/... with no
    repo checkout above it; fall back to the filesystem root so import
    succeeds — REPO_ROOT consumers are dev-machine conveniences (the
    zerotier scripts path) that don't apply in-container.
    """
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "domains").is_dir() and (parent / "kit").is_dir():
            return parent
    return here.parents[-1]


REPO_ROOT = _find_repo_root()

#: What a command that calls the storefront reports and exits on, rather than
#: a traceback: the storefront's refusal, no storefront answering at all, or a
#: value the storefront's API specification does not admit, which its client
#: raises as a ``ValueError``.
STOREFRONT_FAILURES: tuple[type[Exception], ...] = (
    RefusalError,
    httpx.TransportError,
    ValueError,
)


def storefront_failure_message(exc: Exception) -> str:
    """The line a command prints for one of ``STOREFRONT_FAILURES``.

    A request no storefront answered names the scheme, host, and port it was
    sent to and the transport error's type.
    """
    if isinstance(exc, RefusalError):
        return f"Storefront error: HTTP {exc.status}: {exc.reason}"
    if not isinstance(exc, httpx.TransportError):
        return f"Storefront error: {exc}"
    try:
        url = exc.request.url
    except RuntimeError:
        origin = "the storefront URL"
    else:
        port = f":{url.port}" if url.port is not None else ""
        origin = f"{url.scheme}://{url.host}{port}"
    return f"Storefront error: no storefront answered at {origin} ({type(exc).__name__})"


def resolve_storefront_url(
    explicit_url: str | None,
    default_port: int = 8000,
) -> str:
    """Resolve the URL the CLI should dial to reach the storefront.

    Precedence: explicit ``--storefront-url`` > ``base_url`` from
    ``storefront.toml`` (the same file the server reads) > ``http://localhost:{default_port}``.
    """
    if explicit_url:
        return explicit_url
    from market_config.config_loader import get_dotted, load_storefront_config

    cfg = load_storefront_config()
    base_url = get_dotted(cfg, "base_url")
    if isinstance(base_url, str) and base_url:
        return base_url
    return f"http://localhost:{default_port}"


def _signing_refused(exc: Exception) -> typer.Exit:
    typer.secho(str(exc), err=True, fg=typer.colors.RED)
    return typer.Exit(code=2)


def admin_client(base_url: str) -> VmStorefrontClient:
    """A client signing as the storefront's administrator.

    It signs with the operator's credential where `[Administrator.credential]`
    names one, and otherwise as the storefront, from its credential file; either
    way it accepts only answers the configured `[Identity.principal]` signs.
    Administrator routes authenticate a principal the storefront pins under
    `identity.administrators`, so the signing principal must be pinned there.
    """
    # Resolving the signer loads the storefront's settings, which only a
    # command that talks to the storefront needs.
    from .utils.config import resolve_administrator_signing

    try:
        signing = resolve_administrator_signing()
    except AdministratorSigningError as exc:
        raise _signing_refused(exc) from exc
    return signed_client(
        base_url,
        signer=signing.signer,
        role="admin",
        trusted=signing.expected_publishers,
    )


def seller_signer(command: str) -> Signer:
    """The storefront's own signer for the seller command ``command``.

    A seller's act signs as the storefront and runs in its pod, so the command
    exits, sending nothing, where `[Administrator.credential]` names an
    operator's credential.
    """
    # Local for the same reason as in `admin_client`.
    from .utils.config import resolve_seller_signer

    try:
        return resolve_seller_signer(command)
    except AdministratorSigningError as exc:
        raise _signing_refused(exc) from exc


def refuse_in_operator_mode(command: str) -> None:
    """Exit, having done nothing, where `[Administrator.credential]` names an
    operator's credential: the seller command ``command`` runs in the
    storefront's pod. For a command that does other work before it signs."""
    # Local for the same reason as in `admin_client`.
    from .utils.config import refuse_seller_command_in_operator_mode

    try:
        refuse_seller_command_in_operator_mode(command)
    except AdministratorSigningError as exc:
        raise _signing_refused(exc) from exc


def seller_client(base_url: str, *, command: str) -> VmStorefrontClient:
    """A client signing as the storefront's seller, for the seller command
    ``command``; see :func:`seller_signer`."""
    signer = seller_signer(command)
    return signed_client(
        base_url,
        signer=signer,
        role="seller",
        trusted=TrustedIdentitySet(identities=(signer.identity,)),
    )


def _resolve_db_path(db: str | None) -> str | None:
    """Return the SQLite DB path from explicit ``--db`` or
    ``db_path`` in ``storefront.toml`` (same file the server reads)."""
    if db:
        return db
    from market_config.config_loader import get_dotted, load_storefront_config

    cfg = load_storefront_config()
    toml_db = get_dotted(cfg, "db_path")
    if isinstance(toml_db, str) and toml_db and Path(toml_db).exists():
        return toml_db
    return None


def run_step(
    label: str,
    cmd: list[str],
    cwd: Path,
    extra_env: dict[str, str] | None = None,
) -> None:
    typer.echo(f"==> {label} at {cwd}")
    env = os.environ.copy()
    venv_path = cwd / ".venv"
    if cwd.resolve() == STOREFRONT_ROOT.resolve():
        storefront_venv = STOREFRONT_ROOT / ".venv"
        if storefront_venv.exists():
            venv_path = storefront_venv
    venv_bin = venv_path / "bin"
    if venv_bin.exists():
        env["VIRTUAL_ENV"] = str(venv_path)
        env["PATH"] = f"{venv_bin}{os.pathsep}{env.get('PATH', '')}"
    if extra_env:
        env.update(extra_env)
    subprocess.run(cmd, cwd=cwd, check=True, env=env)
