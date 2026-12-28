# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel
from tests.contract_bindings.discovery_client.models.principal import Principal


class RegistryAuthority(ContractModel):
    """The authority that signs the registry's answers."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "name",
        "principals",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    name: Annotated[str, Field(min_length=1, strict=True, max_length=64)]
    principals: Annotated[List[Principal], Field(min_length=1, max_length=2)] = Field(description="The principals an answer may be signed by, in order: two while a key is being replaced.")
