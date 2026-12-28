# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel


class RegistryAccess(ContractModel):
    """The registry's read gate."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "posture",
        "acquisitionPointer",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
        "posture": frozenset({ 'public', 'key-gated' }),
    }

    posture: StrictStr = Field(description="`key-gated` when the `registry.read-key` policy asks for a key, `public` when it asks nothing.")
    acquisition_pointer: Optional[Annotated[str, Field(strict=True, max_length=2048)]] = Field(default=None, description="Where to ask for a key. Present exactly when the posture is `key-gated`.", alias="acquisitionPointer")
