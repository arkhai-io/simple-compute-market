# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_server.contract import ContractModel


class ParameterRefusal(ContractModel):
    """A refusal of a parameter's value."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "detail",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    detail: Annotated[List[Dict[str, Any]], Field(min_length=1)]
