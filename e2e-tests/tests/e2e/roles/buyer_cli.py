"""Buyer-CLI subprocess fixture for two-machine e2e tests.

The buyer has no long-running node: in production they invoke `market`
on their own machine to negotiate, escrow, settle, and poll. Tests
that want to verify cross-machine behavior should drive that same
binary as a subprocess, not call ``SyncStorefrontClient`` directly.

The buyer watchdog's delivered-deal cases are the one exception: they run the
shipped ``buy``, its resume and the buyer's read in the harness's own process
(``helpers/in_process_buyer.py``). Lane provisioning is mocked, so the endpoint
a deal discloses reaches no machine, and the watchdog paces its probes on a
monotonic clock no lane control moves; so the harness replaces each buyer CLI's
probe and wait-clock factories with a probe it programs and a clock it steps,
the mock layer a service gets from its doubles, applied in the harness's
process so nothing test-only ships with the CLI.

This fixture spawns the buyer's installed ``market`` CLI against a
hermetic XDG state/config dir, exposes helpers to wait on run-log
events emitted by the CLI, and parses the JSONL for assertions.

Resolution order for the binary path:
  1. ``MARKET_CLI_BIN`` env var (absolute path)
  2. ``shutil.which("market")`` (any PATH entry)
  3. ``<repo_root>/domains/vms/buyer/.venv/bin/market`` (developer default)

Each must be installed from this checkout's own wheels, which a branch's
unpublished package versions need: ``make init-buyer`` at the repository root
builds them into ``.dist/`` and the buyer's environment from them, and the
harness's own environment carries a ``market`` too once ``make dist-ci`` and
``make -C e2e-tests init`` have run. If none of those exist the fixture skips,
with instructions.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Mapping
from typing import Any, Callable, Iterable, Optional
from market_identity import (
    CredentialProviderKind,
    CredentialReference,
    IdentityScheme,
    ProfileRepository,
    ProfileStore,
    add_profile,
    create_signer,
    new_profile,
)

import pytest
from market_alkahest.dev_chain import anvil_address_book_path

from e2e_harness.settings import settings
from tests.e2e.roles.helpers.lane_time import buyer_time_file, lane_time_settings

log = logging.getLogger(__name__)

# buyer_cli.py lives at e2e-tests/tests/e2e/roles/buyer_cli.py
# Four parents = simple-compute-market (the repo root).
_REPO_ROOT = Path(__file__).resolve().parents[4]


def _resolve_market_binary() -> Optional[Path]:
    """Locate the ``market`` console script. None if not found."""
    env_override = os.environ.get("MARKET_CLI_BIN")
    if env_override:
        p = Path(env_override).expanduser()
        if p.is_file():
            return p
    on_path = shutil.which("market")
    if on_path:
        return Path(on_path)
    sibling = _REPO_ROOT / "domains" / "vms" / "buyer" / ".venv" / "bin" / "market"
    if sibling.is_file():
        return sibling
    return None


#: The options by which a ``market`` command names the run it reads. VM commands
#: take ``--from``; bare-metal recovery takes ``--run-id``.
_RUN_OPTIONS = ("--from", "--run", "--run-id")


def run_id_from_args(args: Iterable[str]) -> Optional[str]:
    """The run a ``market`` command reads, as its arguments name it.

    A command naming a run is bound to it, so its events are read from that run's
    log rather than from whichever log it may write. Each option is read in both
    forms Typer accepts, ``--run-id <id>`` and ``--run-id=<id>``.
    """
    args_list = list(args)
    for i, a in enumerate(args_list):
        if a in (*_RUN_OPTIONS, "-r") and i + 1 < len(args_list):
            return args_list[i + 1]
        for option in _RUN_OPTIONS:
            if a.startswith(option + "=") and len(a) > len(option) + 1:
                return a[len(option) + 1:]
    return None


@dataclass
class MarketRun:
    """One invocation of ``market <subcommand>``.

    Carries the resolved run-id (looked up by listing the JSONL dir
    or extracted from the run option on the args) and the
    subprocess handle. Helpers tail the run-log so the test can
    coordinate with the CLI between event milestones.
    """

    run_dir: Path
    popen: Optional[subprocess.Popen] = None
    completed: Optional[subprocess.CompletedProcess] = None
    _run_id: Optional[str] = None
    pre_existing_run_ids: frozenset[str] = field(default_factory=frozenset)

    @property
    def exited(self) -> bool:
        """Whether the CLI process has already terminated."""

        if self.completed is not None:
            return True
        return self.popen is not None and self.popen.poll() is not None

    @property
    def run_id(self) -> str:
        if self._run_id is None:
            resolved = self._resolve_run_id()
            if resolved is None:
                raise AssertionError(
                    f"market wrote no run-log to {self.run_dir} "
                    f"(rc={self.returncode}, pre-existing run-ids: "
                    f"{self.pre_existing_run_ids})."
                )
            self._run_id = resolved
        return self._run_id

    def _resolve_run_id(self) -> Optional[str]:
        """Resolve this run's log id from run-directory state, without waiting.

        The run directory is fixture-owned and per-run, so the log this
        invocation wrote is the one id that was not already present. Reading it
        is a single filesystem observation: once the process has exited the set
        of logs it will ever write is final, and while it is still running the
        caller synchronizes on an emitted event rather than on this lookup.
        """
        if not self.run_dir.exists():
            return None
        candidates = sorted(self.run_dir.glob("*.jsonl"))
        new = {path.stem for path in candidates} - self.pre_existing_run_ids
        if not new:
            return None
        if len(new) == 1:
            return next(iter(new))
        return max(candidates, key=lambda path: path.stat().st_mtime).stem

    @property
    def log_path(self) -> Path:
        return self.run_dir / f"{self.run_id}.jsonl"

    def events_or_empty(self) -> list[dict[str, Any]]:
        """Return run events without waiting, for callers reporting a failure.

        ``run_id`` blocks for ten seconds and then raises, which is correct
        while a test waits for a run-log that should still appear. A caller
        that already knows the process exited is not waiting for anything, and
        raising there replaces the failure being reported with a second,
        less informative one.
        """
        if self._run_id is None:
            resolved = self._resolve_run_id()
            if resolved is None:
                return []
            self._run_id = resolved
        return self.read_events()

    def read_events(self) -> list[dict[str, Any]]:
        path = self.log_path
        if not path.exists():
            return []
        out: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return out

    def wait_for_event(
        self,
        event_name: str,
        *,
        predicate: Optional[Callable[[dict[str, Any]], bool]] = None,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        """Tail the run-log JSONL until a matching event appears.

        Polls every 200ms. Raises ``AssertionError`` on timeout with the
        last few events for diagnosis.
        """
        deadline = time.monotonic() + timeout
        last_seen: list[str] = []
        while True:
            events = self.events_or_empty()
            last_seen = [e.get("event", "?") for e in events[-6:]]
            for ev in events:
                if ev.get("event") != event_name:
                    continue
                if predicate is None or predicate(ev):
                    return ev
            # A terminated process emits nothing further, so the run-log is
            # final at this point. Continuing to sample it would convert a
            # decided outcome into a timeout and discard the return code.
            if self.exited:
                stdout, stderr = self._drain_streams()
                raise AssertionError(
                    f"market exited rc={self.returncode} without emitting "
                    f"{event_name!r}. last events={last_seen}\n"
                    f"stdout (tail): {stdout[-1500:]}\n"
                    f"stderr (tail): {stderr[-1500:]}"
                )
            if time.monotonic() >= deadline:
                raise AssertionError(
                    f"Did not see event {event_name!r} in run {self.run_id} "
                    f"within {timeout}s while the CLI was still running. "
                    f"last events={last_seen}"
                )
            time.sleep(0.2)

    def _drain_streams(self) -> tuple[str, str]:
        if self.popen is None:
            return "", ""
        try:
            out, err = self.popen.communicate(timeout=2)
            return out or "", err or ""
        except subprocess.TimeoutExpired:
            return "", ""

    def wait(self, timeout: float = 60.0) -> int:
        if self.completed is not None:
            return self.completed.returncode
        assert self.popen is not None
        try:
            return self.popen.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.popen.kill()
            raise

    def terminate(self) -> None:
        """Stop a running CLI and reap it: a bounded wait after SIGTERM, then
        SIGKILL, which a process cannot ignore, and a wait for its exit."""
        if self.popen is not None and self.popen.poll() is None:
            self.popen.terminate()
            try:
                self.popen.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.popen.kill()
                self.popen.wait(timeout=5)

    @property
    def returncode(self) -> Optional[int]:
        if self.completed is not None:
            return self.completed.returncode
        if self.popen is not None:
            return self.popen.returncode
        return None

    def stdout(self) -> str:
        if self.completed is not None:
            return self.completed.stdout or ""
        if self.popen is not None and self.popen.returncode is not None:
            out, _ = self._drain_streams()
            return out
        return ""

    def stderr(self) -> str:
        if self.completed is not None:
            return self.completed.stderr or ""
        if self.popen is not None and self.popen.returncode is not None:
            _, err = self._drain_streams()
            return err
        return ""


class BuyerCli:
    """Helper for invoking ``market`` against a hermetic XDG environment.

    Each call to ``run`` returns a :class:`MarketRun`. Same instance can
    be reused across multiple invocations in one test (e.g. ``negotiate``
    then ``settle --from <run_id>``); both write to the same run-log dir.
    """

    def __init__(
        self,
        *,
        binary: Path,
        config_path: Path,
        state_dir: Path,
        data_dir: Path,
        home_dir: Path,
        credential_env: dict[str, str],
    ):
        self.binary = binary
        self.config_path = config_path
        self.state_dir = state_dir
        self.data_dir = data_dir
        self.home_dir = home_dir
        self.credential_env = credential_env

    @property
    def run_dir(self) -> Path:
        return self.state_dir / "arkhai" / "buy-runs"

    def environment(self) -> dict[str, str]:
        """The variables the buyer runs under: its XDG directories, ``HOME`` and
        its credentials."""
        return {
            "XDG_STATE_HOME": str(self.state_dir),
            "XDG_CONFIG_HOME": str(self.config_path.parent.parent),
            "XDG_DATA_HOME": str(self.data_dir),
            **self.credential_env,
            "HOME": str(self.home_dir),
        }

    def _resolve_run_id_from_args(self, args: Iterable[str]) -> Optional[str]:
        return run_id_from_args(args)

    def run(
        self,
        args: Iterable[str],
        *,
        background: bool = False,
        timeout: float = 180.0,
        extra_environment: Mapping[str, str] | None = None,
    ) -> MarketRun:
        """Spawn ``market <args>``, applying the call's environment overrides last.

        Foreground (``background=False``): block until exit; the returned
        :class:`MarketRun` has ``completed`` set and ``returncode``
        populated. Useful for ``market negotiate`` which terminates on
        agreement.

        Background (``background=True``): return immediately with
        ``popen`` set. Useful for ``market settle`` which blocks polling
        and needs the test to inject side-effects between event
        milestones.
        """
        args_list = list(args)
        resolved_run_id = self._resolve_run_id_from_args(args_list)
        pre = frozenset(
            p.stem for p in self.run_dir.glob("*.jsonl")
        ) if self.run_dir.exists() else frozenset()

        env = {**os.environ, **self.environment(), **(extra_environment or {})}

        cmd = [str(self.binary), "--config", str(self.config_path), *args_list]
        log.info("[buyer_cli] %s", " ".join(cmd))

        if background:
            popen = subprocess.Popen(
                cmd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            return MarketRun(
                run_dir=self.run_dir,
                popen=popen,
                pre_existing_run_ids=pre,
                _run_id=resolved_run_id,
            )

        completed = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return MarketRun(
            run_dir=self.run_dir,
            completed=completed,
            pre_existing_run_ids=pre,
            _run_id=resolved_run_id,
        )

    def credentials(self, command: str, run_id: str) -> dict[str, Any]:
        """The key ``run_id`` delivered, read through ``market <command> credentials show``."""
        shown = self.run(
            [command, "credentials", "show", "--from", run_id, "--json"], timeout=60.0,
        )
        if shown.returncode != 0:
            raise AssertionError(
                f"market {command} credentials show exited {shown.returncode}: {shown.stderr()}"
            )
        return json.loads(shown.stdout())


def _toml_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


#: The hosts a buyer process reaches directly when the run names a proxy: the
#: forwards and listeners the harness gives it on loopback.
_LOOPBACK = "127.0.0.1,localhost,::1"


def proxy_environment(proxy_url: str | None) -> dict[str, str]:
    """For a buyer process the harness runs: ``proxy_url`` as the proxy its HTTP
    client sends every HTTPS request outside loopback through; empty with none.
    Both cases of each variable are set, since an inherited lowercase one would
    otherwise win."""
    if not proxy_url:
        return {}
    return {"HTTPS_PROXY": proxy_url, "https_proxy": proxy_url,
            "NO_PROXY": _LOOPBACK, "no_proxy": _LOOPBACK}


def _time_section(time_file: str | None) -> list[str]:
    """The buyer's ``[time]`` table: injected, read from the lane-time file the
    harness writes, in an injected run; nothing otherwise, so the buyer keeps wall
    time."""
    if time_file is None:
        return []
    return ["[time]", 'source = "injected"', f"file = {_toml_quote(time_file)}", ""]


def _registry_authority_sections(
    registry_urls: tuple[str, ...],
    authorities: Mapping[str, Mapping[str, Any]] | None,
) -> tuple[str, ...]:
    """Emit `[registry.authorities."<url>"]` pins for every configured registry.

    The buyer refuses to start without them, and requires the pinned URLs to
    match `registry.urls` exactly, so a partial mapping is a configuration
    error rather than a reduced trust set. Each entry names the authority the
    registry publishes under and the identities whose signatures the buyer will
    accept from it.
    """
    if not authorities:
        return ()
    missing = [url for url in registry_urls if url not in authorities]
    if missing:
        raise ValueError(
            f"registry_authorities is missing pins for {missing}; the buyer "
            "requires one per entry in registry.urls"
        )
    lines: list[str] = []
    for url in registry_urls:
        entry = authorities[url]
        identities = entry["identities"]
        rendered = ", ".join(
            "{ scheme = "
            + _toml_quote(str(identity["scheme"]))
            + ", identifier = "
            + _toml_quote(str(identity["identifier"]))
            + " }"
            for identity in identities
        )
        lines.extend([
            f"[registry.authorities.{_toml_quote(url)}]",
            f"authority = {_toml_quote(str(entry['authority']))}",
            f"identities = [{rendered}]",
            "",
        ])
    return tuple(lines)

def create_profiled_buyer_cli(
    *,
    binary: Path,
    base: Path,
    domain_identity: str,
    marketplace_scheme: IdentityScheme | str,
    marketplace_credential: str,
    registries: Iterable[str],
    registry_authorities: Mapping[str, Mapping[str, Any]] | None = None,
    toml_sections: Iterable[str] = (),
    credential_variable: str | None = None,
    credential_environment: Mapping[str, str] | None = None,
    lane_time_file: bool = True,
) -> BuyerCli:
    """Create one hermetic buyer over the shared profile/config boundary.

    Domain scenarios supply only their public configuration sections, and in
    `credential_environment` any further credential the buyer reads from a
    variable its configuration names, such as its payments key. This helper
    owns the persistent profile, exact credential reference, XDG directories,
    and registry list without assuming a VM wallet, listing shape, provisioning
    service, result carrier, or teardown mechanism.

    In an injected run the configuration's ``[time]`` table names the lane's
    buyer time file. A buyer run in the harness's own process takes
    ``lane_time_file=False``: with no table its ``market`` callback installs no
    source, so it reads the harness's installed lane-time source.
    """
    if not marketplace_credential:
        raise ValueError(f"{domain_identity} marketplace credential is missing")
    registry_urls = tuple(
        dict.fromkeys(str(url).rstrip("/") for url in registries if str(url).strip())
    )
    if not registry_urls:
        raise ValueError(f"{domain_identity} registry list is empty")

    home_dir = base / "home"
    state_dir = base / "state"
    data_dir = base / "data"
    config_dir = base / "config" / "arkhai"
    for directory in (home_dir, state_dir, data_dir, config_dir):
        directory.mkdir(parents=True, exist_ok=True)

    signer = create_signer(marketplace_scheme, marketplace_credential)
    variable = credential_variable or (
        "ARKHAI_E2E_"
        + "".join(
            character if character.isalnum() else "_"
            for character in domain_identity.upper()
        )
        + "_MARKETPLACE_CREDENTIAL"
    )
    credential_reference = CredentialReference(
        provider=CredentialProviderKind.ENVIRONMENT,
        locator=variable,
    )
    profile = new_profile(
        name=f"e2e-{domain_identity}",
        principal=signer.identity,
        credential_reference=credential_reference,
    )
    profile_path = data_dir / "arkhai" / "buyer" / "profiles.json"
    # The store carries a revision for optimistic concurrency, and `replace`
    # requires the candidate to advance past the revision it expects. Going
    # through `add_profile` keeps both the initial revision and the increment
    # owned by the model: building the candidate directly at revision 0 — the
    # revision `empty()` returns — is refused as a non-advancing write.
    ProfileRepository(profile_path).replace(
        add_profile(ProfileStore.empty(), profile, select=True),
        expected_revision=0,
    )

    lines = [
        f"# Hermetic {domain_identity} buyer config generated by shared e2e fixtures.",
        "use_registry_dispute_authorities = true",
        "",
        "[BuyerProfile]",
        f"store_path = {_toml_quote(str(profile_path))}",
        "",
        "[registry]",
        "urls = [" + ", ".join(_toml_quote(url) for url in registry_urls) + "]",
        "",
        *_registry_authority_sections(registry_urls, registry_authorities),
        *(_time_section(buyer_time_file(lane_time_settings(settings))) if lane_time_file else ()),
        *tuple(toml_sections),
    ]
    config_path = config_dir / "buyer.toml"
    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with config_path.open("rb") as stream:
        tomllib.load(stream)

    log.info(
        "[buyer_cli] domain=%s state=%s config=%s registries=%s",
        domain_identity,
        state_dir,
        config_path,
        registry_urls,
    )
    return BuyerCli(
        binary=binary,
        config_path=config_path,
        state_dir=state_dir,
        data_dir=data_dir,
        home_dir=home_dir,
        credential_env={**(credential_environment or {}), variable: marketplace_credential},
    )


def _alkahest_addresses_path() -> Optional[str]:
    """Locate the dev chain's Alkahest address book shipped with the Alkahest kit.

    The kit is installed into the e2e-tests venv, so this resolves without
    runtime config.
    """
    try:
        return str(anvil_address_book_path())
    except Exception:
        return None


@pytest.fixture(scope="session")
def buyer_cli_binary() -> Path:
    """Locate the ``market`` console script or skip with instructions."""
    p = _resolve_market_binary()
    if p is None:
        pytest.skip(
            "`market` binary not found. Build the buyer's environment from this "
            "checkout's wheels (`make init-buyer` at the repository root) so "
            "$REPO/domains/vms/buyer/.venv/bin/market exists, or set "
            "MARKET_CLI_BIN to a `market` installed from them, such as "
            "e2e-tests/.venv/bin/market after `make dist-ci` and "
            "`make -C e2e-tests init`."
        )
    try:
        result = subprocess.run(
            [str(p), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"market binary at {p} is not executable: {exc}")
    if result.returncode != 0:
        pytest.skip(
            f"`{p} --version` exited {result.returncode}: "
            f"{(result.stderr or result.stdout)[:300]}"
        )
    log.info("[buyer_cli] using market binary at %s", p)
    return p


@pytest.fixture(scope="module")
def buyer_cli(buyer_cli_binary: Path, tmp_path_factory) -> BuyerCli:
    """A VM buyer composed over the shared domain-neutral profile fixture."""
    private_key = str(settings.BUYER.PRIVATE_KEY or "")
    wallet_address = str(settings.BUYER.WALLET_ADDRESS or "")
    if not private_key or not wallet_address:
        pytest.skip("BUYER.PRIVATE_KEY / BUYER.WALLET_ADDRESS not configured")
    marketplace_credential = str(
        getattr(settings.BUYER, "MARKETPLACE_CREDENTIAL", None) or ""
    )
    if not marketplace_credential:
        pytest.skip("BUYER.MARKETPLACE_CREDENTIAL not configured")

    ssh_public_key = str(
        getattr(settings.BUYER, "SSH_PUBLIC_KEY", None)
        or "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKeyForE2E test@e2e"
    )
    rpc_url = (
        str(settings.BUYER.CHAIN_RPC_URL or "").strip()
        or str(settings.RPC.URL or "").strip()
        or "ws://localhost:8545"
    )
    if rpc_url.startswith("http://"):
        rpc_url = "ws://" + rpc_url[len("http://"):]
    elif rpc_url.startswith("https://"):
        rpc_url = "wss://" + rpc_url[len("https://"):]

    alkahest_path = _alkahest_addresses_path()
    if not alkahest_path:
        pytest.skip(
            "Could not locate alkahest_anvil_addresses.json in the Alkahest "
            "kit — is arkhai-kit-alkahest installed?"
        )
    registry_url = str(settings.REGISTRY.API_URL or "http://localhost:8080")
    sections = (
        "[wallet]",
        f"address     = {_toml_quote(wallet_address)}",
        f"private_key = {_toml_quote(private_key)}",
        "",
        "[provisioning]",
        f"ssh_public_key = {_toml_quote(ssh_public_key)}",
        "",
        "[chains.anvil]",
        f"rpc_url = {_toml_quote(rpc_url)}",
        "",
        "[negotiation]",
        'policies = ["buyer_escrow_shape_guard", "bisection"]',
        "",
        # A mechanism the buyer has installed is not one it will use: the
        # section's `enabled` defaults to false, so an absent [Settlement]
        # leaves every advertised option incompatible and the CLI refuses with
        # "listing has no installed, enabled, compatible settlement option".
        # The buyer's own configuration is what makes a mechanism selectable,
        # which is the point of configuring them explicitly.
        "[Settlement]",
        "schema_version = 1",
        'priority = ["alkahest.v1"]',
        "",
        "[Settlement.alkahest]",
        "enabled = true",
        # The anvil chain's address book, which every Alkahest read on that
        # chain resolves through this table.
        f"address_books = {{ anvil = {_toml_quote(alkahest_path)} }}",
        'release_models = ["recipient"]',
        "trusted_oracle_addresses = []",
        "interruptible_oracle_addresses = []",
        "",
    )
    yield create_profiled_buyer_cli(
        binary=buyer_cli_binary,
        base=tmp_path_factory.mktemp("buyer_cli"),
        domain_identity="vms.compute",
        marketplace_scheme=IdentityScheme.EIP191,
        marketplace_credential=marketplace_credential,
        registries=(registry_url,),
        registry_authorities={
            registry_url.rstrip("/"): {
                "authority": str(settings.REGISTRY.get("authority_id", "") or ""),
                "identities": [
                    {
                        "scheme": "eip191",
                        "identifier": str(settings.REGISTRY.get("identifier", "") or ""),
                    }
                ],
            }
        },
        toml_sections=sections,
        credential_variable="ARKHAI_E2E_BUYER_MARKETPLACE_CREDENTIAL",
    )
