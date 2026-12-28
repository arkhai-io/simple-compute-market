# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel
from tests.contract_bindings.discovery_client.models.principal_set import PrincipalSet


class Listing(ContractModel):
    """A published listing. Beside the fields named here it holds the fields its publisher published, in the shape the registry's filter specification gives."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "listing_id",
        "status",
        "publisher_id",
        "updates",
        "created_at",
        "updated_at",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    listing_id: StrictStr = Field(description="The listing's ID on this registry. It may be one that cannot be read on its own.")
    status: StrictStr = Field(description="The listing's status, such as `open`, `closed` or `expired`.")
    publisher_id: StrictInt = Field(description="The registry's own number for the publisher. It means nothing on another registry.")
    publisher_principals: Optional[PrincipalSet] = Field(description="The principals the publisher signs with, or null when the registry holds none.")
    publication: Optional[Dict[str, Any]] = Field(description="The publisher's signed request as the registry keeps it, or null when it keeps none.")
    updates: Dict[str, Any] = Field(description="The signed request of the last update of each updated field, by field name.")
    created_at: StrictStr = Field(description="The UTC time the listing was first published, in ISO 8601 with no offset.")
    updated_at: StrictStr = Field(description="The UTC time the listing last changed, in ISO 8601 with no offset.")
