# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_server.contract import ContractModel


class RfqRetention(ContractModel):
    """How long the registry keeps an introduction's contacts. Present exactly when it offers requests for quotes."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "window_seconds",
        "basis",
        "scope",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    window_seconds: Annotated[int, Field(strict=True, ge=1)]
    basis: Annotated[str, Field(min_length=1, strict=True, max_length=64)]
    scope: Annotated[str, Field(min_length=1, strict=True, max_length=64)]
