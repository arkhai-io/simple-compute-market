# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_server.contract import ContractModel
from tests.contract_bindings.discovery_server.models.descriptor_schema import DescriptorSchema
from tests.contract_bindings.discovery_server.models.registry_access import RegistryAccess
from tests.contract_bindings.discovery_server.models.registry_authority import RegistryAuthority
from tests.contract_bindings.discovery_server.models.rfq_offer import RfqOffer
from tests.contract_bindings.discovery_server.models.write_admission import WriteAdmission


class RegistryDescriptor(ContractModel):
    """Who the registry is, what it lists, and how it admits requests."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "access",
        "authority",
        "baseUrl",
        "displayName",
        "operatorIdentity",
        "schema",
        "accountIssuers",
        "writeAdmission",
        "rfqs",
        "recommendedDisputeAuthorities",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
    }

    access: RegistryAccess
    authority: RegistryAuthority
    base_url: Annotated[str, Field(strict=True, max_length=2048)] = Field(description="The registry's own base URL.", alias="baseUrl")
    display_name: Annotated[str, Field(min_length=1, strict=True, max_length=256)] = Field(alias="displayName")
    operator_identity: Annotated[str, Field(min_length=1, strict=True, max_length=256)] = Field(description="The operator's name for itself.", alias="operatorIdentity")
    var_schema: DescriptorSchema = Field(alias="schema")
    account_issuers: Annotated[List[Annotated[str, Field(strict=True, max_length=2048)]], Field(max_length=64)] = Field(description="The issuers the registry authenticates accounts from, empty when it trusts none.", alias="accountIssuers")
    write_admission: WriteAdmission = Field(alias="writeAdmission")
    rfqs: RfqOffer
    recommended_dispute_authorities: Optional[Annotated[List[Dict[str, Any]], Field(min_length=1)]] = Field(default=None, description="Dispute authorities the operator recommends, each in its own interface's form. Absent when it recommends none.", alias="recommendedDisputeAuthorities")
