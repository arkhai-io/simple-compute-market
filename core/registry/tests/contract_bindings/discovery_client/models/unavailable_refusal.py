# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel


class UnavailableRefusal(ContractModel):
    """A refusal that concludes nothing about the request."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "code",
        "detail",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
        "code": frozenset({ 'admission_unavailable' }),
    }

    code: StrictStr
    detail: StrictStr
