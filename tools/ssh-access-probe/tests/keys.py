"""Keys for the tests, generated as a test needs them."""

from __future__ import annotations

import asyncssh


def new_key(algorithm: str = "ssh-ed25519") -> asyncssh.SSHKey:
    return asyncssh.generate_private_key(algorithm)


def public_line(key: asyncssh.SSHKey) -> str:
    """The key's OpenSSH public-key line."""
    return key.export_public_key("openssh").decode("ascii").strip()
