#!/usr/bin/env python3
"""The steps of a first seller or registry deployment: its keys, its Secrets, its
charts' releases, and the checks and key minting that follow.

The quickstarts under `docs/` run each step through its root Makefile target, on a
directory outside the checkout holding the operator's values and secret files. A key
or a Secret that exists is kept as it is, so a step that stopped partway is run
again. Every step reads and checks all it needs before it changes anything.
"""

from __future__ import annotations

import argparse
import http.client
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
CHARTS = REPO_ROOT / "helm" / "charts"

Run = Callable[..., subprocess.CompletedProcess]
Which = Callable[[str], str | None]

#: The storefronts' CLIs, either of which generates a signing key.
STOREFRONT_CLIS = ("market-storefront", "bare-metal-storefront")

SSH_KEY = "keys/id_ed25519"
PROVISIONING_SETTINGS = "config-provisioning-secrets.yml"
REGISTRY_SETTINGS = "config-secret.env"
ADMIN_KEY = "REGISTRY_ADMIN_API_KEY"


class Refused(Exception):
    """The step stopped, for the reason given, which says whether anything may have
    changed."""


class Secret(NamedTuple):
    name: str
    key: str
    file: str


class Release(NamedTuple):
    name: str
    chart: str
    values: str


#: The marketplace principals each role signs as, a key for each.
PRINCIPALS = {
    "seller": ("storefront", "provisioning", "administrator"),
    "registry": ("registry",),
}

#: Each role's Secrets, as the quickstarts' values files name them.
SECRETS = {
    "seller": (
        Secret("storefront-identity", "credential", "keys/storefront.credential"),
        Secret("storefront-runtime", "storefront.secrets.toml", "storefront.secrets.toml"),
        Secret("provisioning-identity", "credential", "keys/provisioning.credential"),
        Secret("provisioning-runtime", PROVISIONING_SETTINGS, PROVISIONING_SETTINGS),
        Secret("provisioning-ssh", "id_ed25519", SSH_KEY),
    ),
    "registry": (
        Secret("registry-identity", "credential", "keys/registry.credential"),
        Secret("registry-secret-profile", REGISTRY_SETTINGS, REGISTRY_SETTINGS),
    ),
}

#: What each kind of deployment installs, in order, the provisioning service first.
RELEASES = {
    "vm": (
        Release("vm-provisioning", "provisioning", "provisioning-values.yaml"),
        Release("vm-storefront", "storefront", "storefront-values.yaml"),
    ),
    "bare-metal": (
        Release("site-provisioning", "provisioning", "site-values.yaml"),
        Release("seller", "bare-metal-storefront", "storefront-values.yaml"),
    ),
    "registry": (Release("registry", "registry", "registry-values.yaml"),),
}

SELLERS = ("vm", "bare-metal")

#: Run in the provisioning container as `sh -c <this> sh <host> <port> <user> <pin>`,
#: so no value is read as shell. The pin is a `known_hosts` line, in a file of its own
#: since Ansible refuses a host whose key it does not know, and `ControlPath=none` has
#: each check open its own connection: Ansible otherwise reuses one an earlier check
#: left open, which compares no key.
CHECK_HOST = """
known=$(mktemp) || exit 1
printf '%s\\n' "$4" > "$known"
ansible all -i "$1," -e "ansible_port=$2" -u "$3" --private-key /home/appuser/.ssh/id_ed25519 \
  --ssh-common-args="-o UserKnownHostsFile=$known -o ControlPath=none" -m ping
status=$?
rm -f "$known"
exit $status
"""


def _required(**given: str) -> None:
    missing = [name.upper() for name, value in given.items() if not value]
    if missing:
        raise Refused(f"{', '.join(missing)} not given; nothing was changed")


def _seller(kind: str) -> str:
    if kind not in SELLERS:
        raise Refused(f"SELLER is {' or '.join(SELLERS)}, not {kind!r}")
    return kind


def _ssh_port(given: str) -> int:
    """The port given, or the one a host's registered connection has when it states none."""
    if not given:
        return 22
    port = int(given) if given.isascii() and given.isdigit() else 0
    if not 1 <= port <= 65535:
        raise Refused(f"HOST_PORT is a port from 1 to 65535, not {given!r}")
    return port


def _directory(given: str) -> Path:
    """The operator's directory, refused inside the checkout, whose files Git would
    offer to commit."""
    directory = Path(given).expanduser().resolve()
    if not directory.is_dir():
        raise Refused(f"{directory} is not a directory")
    if directory.is_relative_to(REPO_ROOT):
        raise Refused(f"{directory} is inside the checkout; keys and secrets stay outside it")
    return directory


def _tool(which: Which, *names: str) -> str:
    for name in names:
        if which(name):
            return name
    raise Refused(f"{' or '.join(names)} is not installed")


def _present(directory: Path, names: Sequence[str]) -> None:
    missing = [name for name in names if not (directory / name).is_file()]
    if missing:
        raise Refused(f"{directory} holds no {', '.join(missing)}; nothing was changed")


class Cluster:
    """`kubectl` and `helm` on one namespace of one context, the current one where
    none is given."""

    def __init__(self, run: Run, namespace: str, context: str) -> None:
        self._run = run
        if not context:
            current = run(["kubectl", "config", "current-context"],
                          check=True, capture_output=True, text=True)
            context = current.stdout.strip()
        self._kubectl = ["kubectl", "--context", context, "--namespace", namespace]
        self._helm = ["helm", "--kube-context", context, "--namespace", namespace]
        print(f"Namespace {namespace} of context {context}", flush=True)

    def secrets_among(self, names: Sequence[str]) -> set[str]:
        found = self._run(
            [*self._kubectl, "get", "secret", *names, "--ignore-not-found", "--output", "name"],
            check=True, capture_output=True, text=True,
        )
        return {line.removeprefix("secret/") for line in found.stdout.split()}

    def create_secret(self, name: str, source: str) -> None:
        self._run([*self._kubectl, "create", "secret", "generic", name, source], check=True)

    def apply(self, release: Release, values: Path) -> None:
        """Install the release, or upgrade the one installed, and wait for its
        Deployments."""
        self._run(
            [*self._helm, "upgrade", "--install", release.name, str(CHARTS / release.chart),
             "--values", str(values)],
            check=True,
        )
        selector = f"app.kubernetes.io/instance={release.name}"
        rollout = self._run(
            [*self._kubectl, "rollout", "status", "deployment", "--selector", selector]
        )
        if rollout.returncode:
            raise Refused(
                f"{release.name} did not start; its log says why: "
                f"{' '.join(self._kubectl)} logs --selector {selector} --all-containers"
            )

    def execute(self, deployment: str, command: Sequence[str]) -> int:
        return self._run(
            [*self._kubectl, "exec", f"deployment/{deployment}", "--", *command]
        ).returncode


def create_keys(role: str, given: str, *, run: Run, which: Which) -> None:
    """Generate the role's signing keys, and a seller's SSH key, that do not exist."""
    _required(dir=given)
    directory = _directory(given)
    cli = _tool(which, *STOREFRONT_CLIS)
    if role == "seller":
        _tool(which, "ssh-keygen")
    keys = directory / "keys"
    keys.mkdir(mode=0o700, exist_ok=True)
    for name in PRINCIPALS[role]:
        path = keys / f"{name}.credential"
        if path.exists():
            print(f"{path} exists; kept", flush=True)
            continue
        print(f"The {name} principal's key, {path}:", flush=True)
        run([cli, "administrator", "create-key", "--reference", f"secret_file.v1:{path}"],
            check=True)
    if role == "seller":
        path = directory / SSH_KEY
        if path.exists():
            print(f"{path} exists; kept", flush=True)
            return
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "provisioning",
             "-f", str(path)], check=True)
        print(f"The provisioning service's SSH key, {path}; its public key is {path}.pub")


def create_secrets(
    role: str, given: str, namespace: str, context: str, *, run: Run, which: Which
) -> None:
    """Create the role's Secrets that do not exist from the operator's files."""
    _required(dir=given, namespace=namespace)
    directory = _directory(given)
    _tool(which, "kubectl")
    wanted = SECRETS[role]
    # The provisioning service's secret settings are optional; its Secret is not.
    _present(directory, [item.file for item in wanted if item.file != PROVISIONING_SETTINGS])
    cluster = Cluster(run, namespace, context)
    existing = cluster.secrets_among([item.name for item in wanted])
    for item in wanted:
        if item.name in existing:
            print(f"secret/{item.name} exists; kept. Delete it to create it again")
            continue
        path = directory / item.file
        if path.is_file():
            cluster.create_secret(item.name, f"--from-file={item.key}={path}")
        else:
            cluster.create_secret(item.name, f"--from-literal={item.key}={{}}")


def install(
    role: str, seller: str, given: str, namespace: str, context: str,
    *, run: Run, which: Which,
) -> None:
    """Install or upgrade the deployment's releases from the operator's values."""
    if role == "seller":
        _required(seller=seller, dir=given, namespace=namespace)
        releases = RELEASES[_seller(seller)]
    else:
        _required(dir=given, namespace=namespace)
        releases = RELEASES[role]
    directory = _directory(given)
    _tool(which, "kubectl")
    _tool(which, "helm")
    _present(directory, [release.values for release in releases])
    cluster = Cluster(run, namespace, context)
    for release in releases:
        cluster.apply(release, directory / release.values)


def check_host(
    seller: str, namespace: str, context: str, host: str, port: str, user: str, key: str,
    *, run: Run, which: Which,
) -> int:
    """Reach a host over SSH from the provisioning container, with its mounted key."""
    _required(seller=seller, namespace=namespace, host=host, host_user=user, host_key=key)
    deployment = RELEASES[_seller(seller)][0].name
    ssh_port = _ssh_port(port)
    # The name OpenSSH records a host's key under: bare at port 22, with its port at others.
    endpoint = host if ssh_port == 22 else f"[{host}]:{ssh_port}"
    _tool(which, "kubectl")
    cluster = Cluster(run, namespace, context)
    return cluster.execute(
        deployment, ["sh", "-c", CHECK_HOST, "sh", host, str(ssh_port), user, f"{endpoint} {key}"]
    )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the administrator key to whatever host it names."""

    def redirect_request(self, *_: object) -> None:
        return None


def _administrator_key(settings: Path) -> str:
    for line in settings.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and name.strip() == ADMIN_KEY and value.strip().strip("'\""):
            return value.strip().strip("'\"")
    raise Refused(f"{settings} states no {ADMIN_KEY}")


def _is_http(url: str) -> bool:
    try:
        parts = urlsplit(url)
        # Reading the port refuses one that is not a number.
        return parts.scheme in ("http", "https") and bool(parts.hostname) and parts.port != 0
    except ValueError:
        return False


def mint_key(given: str, url: str, name: str, scope: str) -> None:
    """Mint a registry API key and print the registry's answer, which holds it."""
    _required(dir=given, url=url, name=name, scope=scope)
    if scope not in ("read", "write"):
        raise Refused(f"SCOPE is read or write, not {scope!r}")
    if not _is_http(url):
        raise Refused(f"URL is an http or https URL, not {url!r}")
    directory = _directory(given)
    _present(directory, [REGISTRY_SETTINGS])
    request = urllib.request.Request(
        f"{url.rstrip('/')}/admin/api-keys",
        data=json.dumps({"name": name, "scope": scope}).encode(),
        headers={
            "Authorization": f"Bearer {_administrator_key(directory / REGISTRY_SETTINGS)}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=30) as answer:
            print(answer.read().decode())
    except urllib.error.HTTPError as error:
        raise Refused(f"{url} answered {error.code}: {error.read().decode(errors='replace')}") from error
    except urllib.error.URLError as error:
        raise Refused(f"{url} could not be reached: {error.reason}") from error
    except (OSError, http.client.HTTPException) as error:
        raise Refused(
            f"{url} was sent the request and gave no whole answer ({error}), so it may have "
            f"minted a key named {name!r}: list its keys at /admin/api-keys before trying again"
        ) from error


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    steps = parser.add_subparsers(dest="step", required=True)

    def step(name: str, *options: str) -> argparse.ArgumentParser:
        command = steps.add_parser(name)
        for option in options:
            command.add_argument(f"--{option}", default="")
        return command

    step("keys", "dir").add_argument("role", choices=PRINCIPALS)
    step("secrets", "dir", "namespace", "context").add_argument("role", choices=SECRETS)
    step("install", "dir", "namespace", "context", "seller").add_argument(
        "role", choices=PRINCIPALS
    )
    step("check-host", "seller", "namespace", "context", "host", "host-port", "host-user",
         "host-key")
    step("mint-key", "dir", "url", "name", "scope")
    return parser


def main(
    argv: Sequence[str] | None = None, *, run: Run = subprocess.run, which: Which = shutil.which
) -> int:
    given = _parser().parse_args(argv)
    try:
        if given.step == "keys":
            create_keys(given.role, given.dir, run=run, which=which)
        elif given.step == "secrets":
            create_secrets(given.role, given.dir, given.namespace, given.context,
                           run=run, which=which)
        elif given.step == "install":
            install(given.role, given.seller, given.dir, given.namespace, given.context,
                    run=run, which=which)
        elif given.step == "check-host":
            return check_host(given.seller, given.namespace, given.context, given.host,
                              given.host_port, given.host_user, given.host_key,
                              run=run, which=which)
        else:
            mint_key(given.dir, given.url, given.name, given.scope)
    except Refused as refusal:
        print(f"ERROR: {refusal}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or "").strip()
        print(f"ERROR: {' '.join(error.cmd[:1])} exited {error.returncode}"
              f"{': ' + detail if detail else ''}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
