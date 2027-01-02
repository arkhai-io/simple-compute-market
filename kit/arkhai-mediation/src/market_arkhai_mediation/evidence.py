"""Packages one evidence item in the envelope a filing or an append carries."""

import base64
import hashlib

from market_identity import Identity
from pydantic import JsonValue

#: The kind of an item whose bytes are the canonical JSON of a deal-lifecycle ``EvidenceItem``.
MARKET_EVIDENCE = "arkhai.market-evidence.v1"


def evidence_item(kind: str, *, producer: Identity, at: int, body: bytes) -> dict[str, JsonValue]:
    """The envelope of ``body``, exactly as given: its hash, its unpadded base64url,
    its instant ``at``, and ``producer``, the party that produced those bytes, as
    ``scheme:identifier``.

    Only the caller knows whose bytes they are: the authority records the envelope as
    the submitter's claim, and a party may submit another service's signed document.
    """
    return {
        "kind": kind,
        "producer": f"{producer.scheme.value}:{producer.identifier}",
        "at": at,
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": base64.urlsafe_b64encode(body).decode().rstrip("="),
    }
