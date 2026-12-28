# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations


from typing import Annotated, Any, ClassVar, Dict, List, Optional  # noqa: F401

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr  # noqa: F401

from tests.contract_bindings.discovery_server.contract import ContractModel


class AudienceRefusal(ContractModel):
    """A refusal of a request meant for another authority."""

    not_null: ClassVar[frozenset[str]] = frozenset({
        "code",
    })
    one_of: ClassVar[Dict[str, frozenset[str]]] = {
        "code": frozenset({ 'audience_mismatch' }),
    }

    code: StrictStr
