"""The probe: a pinned-key check, then an unsigned public-key query (RFC 4252, section 7).

The query is the `publickey` authentication request with its signature flag false: a
server answers `SSH_MSG_USERAUTH_PK_OK` only for a key it would accept for that user,
and a failure otherwise. The probe never signs, because it holds no private key: the
key pair it hands the SSH client has a public half and a `sign` that refuses, so the
client's own step after an acceptance, the signed request, cannot be sent. It opens no
channel and attempts no other authentication method.
"""

from __future__ import annotations

import asyncio
import enum
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import asyncssh
from asyncssh.public_key import SSHKeyPair, get_default_public_key_algs


class ProbeError(Exception):
    """The probe could not reach a server key: the connection failed or no key was presented."""


class KeyFormatError(ValueError):
    """A key given to the probe is not one OpenSSH public-key line."""


class KeyAnswer(enum.Enum):
    """What the server said to the public-key query."""

    ACCEPTED = "accepted"
    """`USERAUTH_PK_OK`: the server would accept the key for the user."""

    REFUSED = "refused"
    """The server answered the query with an authentication failure."""

    NO_ANSWER = "no_answer"
    """The connection ended or the timeout passed before the server answered."""

    NOT_ASKED = "not_asked"
    """The server's key did not match a pin, so no query was sent."""


@dataclass(frozen=True)
class Endpoint:
    """Where and as whom the query is made."""

    address: str
    port: int
    user: str


@dataclass(frozen=True)
class ServerKey:
    """The key a server presented."""

    algorithm: str
    fingerprint: str
    """OpenSSH's `SHA256:` form."""


@dataclass(frozen=True)
class Observation:
    """What a probe saw, and nothing it inferred."""

    server_key: ServerKey
    pinned: bool
    answer: KeyAnswer


class _Withheld(ValueError):
    """The client reached the point of signing, which the probe never does.

    A `ValueError` is what the SSH client treats as a key it cannot use, so it ends
    the attempt without sending a request.
    """


class _UnsignedKeyPair(SSHKeyPair):
    """A public key as an SSH client's key pair, whose signature is always refused."""

    _key_type = "public-only"

    def __init__(self, key: asyncssh.SSHKey, accepted: asyncio.Event) -> None:
        super().__init__(
            key.algorithm, key.algorithm, key.sig_algorithms, key.sig_algorithms,
            key.public_data, None,
        )
        self._accepted = accepted

    def sign(self, data: bytes) -> bytes:
        # The client signs only once the server answered the query with `USERAUTH_PK_OK`.
        self._accepted.set()
        raise _Withheld("the probe holds no private key")


class _Run(asyncssh.SSHClient):
    """One connection's observations, recorded as the SSH client reaches them."""

    def __init__(self, pins: Sequence[asyncssh.SSHKey], accepted: asyncio.Event) -> None:
        self.pins = pins
        self.accepted = accepted
        self.presented: asyncssh.SSHKey | None = None
        self.pinned = False

    def validate_host_public_key(self, host: str, addr: str, port: int, key: asyncssh.SSHKey) -> bool:
        self.presented = key
        self.pinned = any(_same_key(key, pin) for pin in self.pins)
        return self.pinned


def _same_key(a: asyncssh.SSHKey, b: asyncssh.SSHKey) -> bool:
    return a.algorithm == b.algorithm and a.public_data == b.public_data


def _parse_public_key(line: str) -> asyncssh.SSHKey:
    line = line.strip()
    # The importer also reads a private key's public half, which is no public-key line.
    if "\n" in line or line.startswith("-----"):
        raise KeyFormatError("not an OpenSSH public-key line")
    try:
        return asyncssh.import_public_key(line)
    except (asyncssh.KeyImportError, ValueError) as error:
        raise KeyFormatError(f"not an OpenSSH public key: {error}") from error


def _pinned_first(pins: Sequence[asyncssh.SSHKey]) -> str | None:
    """The client's host-key algorithms with those of the pinned keys ahead of the rest.

    A server holding several host keys presents the one the client prefers, so a
    pinned key is asked for first. The others are still offered, so a server
    holding no pinned key presents one and is reported unpinned. `None`, leaving
    the client's own order, where it offers no algorithm of any pinned key.
    """
    offered = set(get_default_public_key_algs())
    preferred = dict.fromkeys(
        algorithm.decode("ascii") for pin in pins for algorithm in pin.sig_algorithms if algorithm in offered
    )
    return "^" + ",".join(preferred) if preferred else None


def _server_key(key: asyncssh.SSHKey) -> ServerKey:
    return ServerKey(algorithm=key.algorithm.decode("ascii"), fingerprint=key.get_fingerprint("sha256"))


def observe(
    presented: asyncssh.SSHKey | None,
    pinned: bool,
    accepted: bool,
    outcome: BaseException | None,
) -> Observation:
    """Map what a connection did to an observation.

    `outcome` is what ended the connection: `None` for none, a `PermissionDenied` when
    the server answered the query with a failure, and any other error or a timeout
    when the connection ended without an answer.
    """
    if presented is None:
        raise ProbeError("no server key was presented") from outcome
    key = _server_key(presented)
    if not pinned:
        return Observation(key, pinned=False, answer=KeyAnswer.NOT_ASKED)
    if accepted:
        return Observation(key, pinned=True, answer=KeyAnswer.ACCEPTED)
    if isinstance(outcome, asyncssh.PermissionDenied):
        return Observation(key, pinned=True, answer=KeyAnswer.REFUSED)
    return Observation(key, pinned=True, answer=KeyAnswer.NO_ANSWER)


async def probe(
    endpoint: Endpoint,
    pinned_server_keys: Sequence[str],
    public_key: str,
    *,
    timeout: float = 10.0,
) -> Observation:
    """Check the server's key against `pinned_server_keys` and, when it matches one,
    ask whether `public_key` would be accepted for `endpoint.user`.

    Both keys are OpenSSH public-key lines. A server key that matches no pin is
    reported with its fingerprint, and no query is sent. Raises `KeyFormatError` for a
    key that is not a public-key line or an empty pin list, and `ProbeError` when the
    server presented no key.
    """
    if not pinned_server_keys:
        raise KeyFormatError("no pinned server key was given")
    pins = [_parse_public_key(line) for line in pinned_server_keys]
    asked = _parse_public_key(public_key)

    accepted = asyncio.Event()
    run = _Run(pins, accepted)
    options: dict[str, Any] = dict(
        username=endpoint.user,
        client_keys=[_UnsignedKeyPair(asked, accepted)],
        client_factory=lambda: run,
        preferred_auth="publickey",
        password_auth=False,
        kbdint_auth=False,
        gss_auth=False,
        agent_path=None,
        known_hosts=([], [], []),
        config=None,
        connect_timeout=timeout,
        login_timeout=timeout,
    )
    if (preferred := _pinned_first(pins)) is not None:
        options["server_host_key_algs"] = preferred
    outcome: BaseException | None = None
    try:
        connection = await asyncio.wait_for(asyncssh.connect(endpoint.address, endpoint.port, **options), timeout)
    except (asyncssh.Error, OSError, asyncio.TimeoutError) as error:
        outcome = error
    else:
        connection.abort()
    return observe(run.presented, run.pinned, accepted.is_set(), outcome)


def probe_blocking(
    endpoint: Endpoint,
    pinned_server_keys: Sequence[str],
    public_key: str,
    *,
    timeout: float = 10.0,
) -> Observation:
    """`probe` for a caller with no running event loop, such as a worker thread."""
    return asyncio.run(probe(endpoint, pinned_server_keys, public_key, timeout=timeout))
