# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel


class Principal(ContractModel):
    """A signing principal."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "scheme",
        "identifier",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
        "scheme": frozenset({ 'ed25519', 'eip191' }),
    }

    scheme: StrictStr
    identifier: StrictStr = Field(description="For `ed25519`, the public key in unpadded base64url; for `eip191`, the lower-case address.")
