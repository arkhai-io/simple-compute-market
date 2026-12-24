# ssh-access-probe

An SSH access probe. It connects to a server, checks the key the server presents
against keys pinned in advance, and then asks, without a signature, whether a given
public key would be accepted for a user: the `publickey` authentication request with
its signature flag false, which a server answers `SSH_MSG_USERAUTH_PK_OK` only for a
key it would accept (RFC 4252, section 7).

The component depends on [asyncssh](https://asyncssh.readthedocs.io/), an
established SSH client, and Python 3.10 or later, and imports as `ssh_access_probe`.
This README is its interface.

## Operations

```python
from ssh_access_probe import Endpoint, KeyAnswer, probe, probe_blocking

observation = await probe(
    Endpoint(address="192.0.2.10", port=22, user="ubuntu"),
    pinned_server_keys=["ssh-ed25519 AAAA..."],   # OpenSSH public-key lines
    public_key="ssh-ed25519 AAAA...",              # the key to ask about
    timeout=10.0,
)
observation.server_key.fingerprint   # "SHA256:..." of the key the server presented
observation.pinned                   # whether it matched a pin
observation.answer                   # a KeyAnswer
```

`probe_blocking` is `probe` for a caller with no running event loop.

A server holding several host keys presents the one the client prefers, so the pinned
keys' algorithms are asked for ahead of the client's others, and a server holding a
pinned key presents it. A key still passes only as an exact match of a pin.

| `answer` | Meaning |
|---|---|
| `ACCEPTED` | The server answered `USERAUTH_PK_OK`: it would accept the key for the user |
| `REFUSED` | The server answered the query with an authentication failure |
| `NO_ANSWER` | The connection ended or the timeout passed before the server answered |
| `NOT_ASKED` | The presented key matched no pin, so no query was sent |

| Error | Raised when |
|---|---|
| `KeyFormatError` | A key is not an OpenSSH public-key line, or no pin was given |
| `ProbeError` | The server presented no key: it could not be reached, or the connection failed before key exchange ended |

## What a probe proves

- The server at the address presented one of the pinned keys, and its fingerprint.
- The server's answer, at that moment, to whether it would accept the given public
  key for the given user.

## What it never does

- It holds no private key, so it never signs, authenticates, opens a session or a
  channel, or runs a command; a server's log records a connection that began
  authentication and ended before it completed.
- It never accepts a server key that matches no pin: the connection ends at key
  exchange, the key's fingerprint is reported, and no query is sent.
- It reads no SSH configuration file, agent or default key, and tries no
  authentication method but the query.
- It proves nothing about what the key's holder can do once logged in, or about the
  network path from anywhere but where the probe runs.

## Tests

`make test` type-checks the package and runs its unit tests, which include the
structure test holding its boundary: it imports the standard library and asyncssh
alone and names no concept of a system it serves, then its integration tests over
loopback sockets. The integration tests that start a real `sshd` skip where `sshd` is
absent; `make test-sshd` runs them alone and fails if any skips or none runs.
