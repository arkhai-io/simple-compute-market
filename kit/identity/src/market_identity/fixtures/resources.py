"""The published examples of deriving a signed resource, for consumers' tests."""

from __future__ import annotations

import json
from importlib import resources
from typing import Any


def load_signed_resource_examples() -> list[dict[str, Any]]:
    """Each example: its ``name``, its ``template``, one ``request``'s ``path``
    parameters, ``query`` string and ``body`` text, and the ``resource`` derived or the
    expressions ``refused``."""

    text = resources.files("market_identity.fixtures").joinpath("signed_resources.json").read_text("utf-8")
    cases: list[dict[str, Any]] = json.loads(text)["cases"]
    return cases
