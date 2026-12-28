# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel


class ConflictRefusal(ContractModel):
    """A refusal of a request ID already used."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "code",
        "detail",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
        "code": frozenset({ 'request_in_progress' }),
    }

    code: Optional[StrictStr] = None
    detail: StrictStr
