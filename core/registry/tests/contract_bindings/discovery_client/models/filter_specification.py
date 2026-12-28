# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel
from tests.contract_bindings.discovery_client.models.filter_declaration import FilterDeclaration
from tests.contract_bindings.discovery_client.models.listing_schema_identity import ListingSchemaIdentity


class FilterSpecification(ContractModel):
    """What a listing holds and how listings are searched on one registry."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "version",
        "etag",
        "listing_shape",
        "filters",
        "schema",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    version: Annotated[int, Field(strict=True, ge=1)]
    etag: StrictStr = Field(description="A hash of the specification's content. It changes exactly when the specification does.")
    listing_shape: Dict[str, Any] = Field(description="The JSON Schema (draft 2020-12) of a publishable listing.")
    filters: List[FilterDeclaration]
    var_schema: Optional[ListingSchemaIdentity] = Field(default=None, alias="schema")
