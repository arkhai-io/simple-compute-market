# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel
from tests.contract_bindings.discovery_client.models.rfq_retention import RfqRetention


class RfqOffer(ContractModel):
    """Whether the registry offers requests for quotes."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "offered",
        "retention",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    offered: StrictBool
    retention: Optional[RfqRetention] = None
