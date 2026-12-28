# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_server.contract import ContractModel
from tests.contract_bindings.discovery_server.models.listing import Listing


class ListingPage(ContractModel):
    """One page of a search."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "items",
        "count",
        "total_after_filter",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    items: List[Listing]
    count: Annotated[int, Field(strict=True, ge=0)] = Field(description="The number of listings on this page.")
    total_after_filter: Annotated[int, Field(strict=True, ge=0)] = Field(description="The number of listings that match, on every page.")
