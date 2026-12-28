# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel


class ListingSchemaIdentity(ContractModel):
    """The listing schema's identity. Absent when the registry declares none."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "id",
        "version",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    id: Annotated[str, Field(min_length=1, strict=True)]
    version: Annotated[int, Field(strict=True, ge=1)]
