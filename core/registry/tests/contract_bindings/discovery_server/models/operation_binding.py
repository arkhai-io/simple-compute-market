# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_server.contract import ContractModel


class OperationBinding(ContractModel):
    """With `operation_mismatch`, the operation and resource the request states, or those its route binds."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "operation",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    operation: StrictStr
    resource: Optional[StrictStr] = Field(description="The resource, or null for none.")
