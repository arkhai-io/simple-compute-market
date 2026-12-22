"""Contract fixtures of the storefront-connection consent wire.

A consumer's test never frames or signs a consent record itself: it draws one from
here, framed by the function the producer's own signing uses. Its keys are the
caller's, which in a test are development values, never for a public network.

``vectors.json`` beside this module holds the wire's synthetic vectors, every key of
them a well-known development value, which :func:`load_vectors` reads from the
installed package.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from importlib import resources
from typing import Any

from market_identity.models import Identity
from market_identity.registry import Signer
from market_identity.storefront_connection_consent import _compact_jws, _record_header


def build_consent_record(
    signer: Signer,
    claims: Mapping[str, Any],
    *,
    consent_signer: Identity | None = None,
    header: Mapping[str, str] | None = None,
) -> str:
    """A compact consent record over ``claims``, signed by ``signer``.

    ``consent_signer`` is the principal the header names, ``signer``'s own unless
    given, and ``header`` replaces or adds header members, so a test can make a
    record a verifier must refuse.
    """

    named = consent_signer if consent_signer is not None else signer.identity
    return _compact_jws(signer, {**_record_header(named), **(header or {})}, dict(claims))


def load_vectors() -> dict[str, Any]:
    """The wire's vectors, read from the package's own data."""

    return json.loads(resources.files(__name__).joinpath("vectors.json").read_text("utf-8"))
