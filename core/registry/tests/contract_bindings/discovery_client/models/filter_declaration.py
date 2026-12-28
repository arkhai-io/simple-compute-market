# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel


class FilterDeclaration(ContractModel):
    """One filter a search may name."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "name",
        "path",
        "query_aliases",
        "op",
        "value_type",
        "on_missing",
        "indexed",
        "requires",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    name: Annotated[str, Field(min_length=1, strict=True)] = Field(description="The query parameter's name.")
    path: Annotated[str, Field(min_length=1, strict=True)] = Field(description="The JSONPath (RFC 9535) of the values compared.")
    query_name: Optional[StrictStr] = Field(default=None, description="The field name a client's search language may offer for the filter.")
    query_aliases: Optional[List[StrictStr]] = None
    op: StrictStr = Field(description="How values are compared, such as `in`, `range`, `not_in` or `exists`.")
    value_type: StrictStr = Field(description="The compared values' type, such as `string`, `integer` or `decimal_text`.")
    alias_kind: Optional[StrictStr] = Field(default=None, description="`lower_bound` or `upper_bound` for a filter that is one end of a range.")
    on_missing: StrictStr = Field(description="Whether a listing without the value passes: `fail` or `pass`.")
    indexed: Optional[StrictBool] = None
    requires: Optional[List[StrictStr]] = Field(default=None, description="The filters that must accompany this one. Absent when there are none.")
