# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_client.contract import ContractModel


class AuthenticationRefusal(ContractModel):
    """A refusal of a request's proof, account certificate or read key."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "code",
        "detail",
        "check",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
        "code": frozenset({ 'account_certificate_refused' }),
    }

    code: Optional[StrictStr] = None
    detail: Optional[StrictStr] = None
    check: Optional[StrictStr] = Field(default=None, description="With `account_certificate_refused`, the check that failed.")
