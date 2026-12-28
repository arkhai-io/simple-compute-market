# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_server.contract import ContractModel
from tests.contract_bindings.discovery_server.models.operation_binding import OperationBinding


class RequestRefusal(ContractModel):
    """A refusal of a request's form, by its code where it has one."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "code",
        "detail",
        "supported",
        "stated",
        "bound",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
        "code": frozenset({ 'unsupported_protocol', 'operation_mismatch' }),
    }

    code: Optional[StrictStr] = None
    detail: Optional[StrictStr] = None
    supported: Optional[List[StrictStr]] = Field(default=None, description="With `unsupported_protocol`, the request profiles supported.")
    stated: Optional[OperationBinding] = None
    bound: Optional[OperationBinding] = None
