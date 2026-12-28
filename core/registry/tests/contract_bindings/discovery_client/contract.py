# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

"""What the generated models and operations share: the contract they were generated
from, the declaration each operation carries, and the models' base."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Dict, Optional, Tuple

from pydantic import BaseModel, ConfigDict, model_validator

CONTRACT_VERSION = "0.1.0"
CONTRACT_DIGEST = "7a3d79a609a03afa551d3287005dd3808385d0b88550ec526dcdca3289d7214f"


@dataclass(frozen=True)
class OperationDeclaration:
    """An operation's `x-scm-operation`: how its requests are authenticated and admitted.

    It states the read-key policy by name and enforces nothing of it. `resource` is the
    path parameter whose value a request binds, or None for an operation binding none.
    """

    signed_operation: str
    access: str
    request_profile: str
    response_profile: str
    audience: Optional[str]
    roles: Tuple[str, ...]
    resource: Optional[str]
    credential_policy: Optional[str]
    exact_retry: Optional[str]


class ContractModel(BaseModel):
    """An object of the contract that loses nothing it was read from.

    A field the contract does not name is kept. An absent field and a null one stay
    apart: a null is refused where the contract does not allow it, and `to_wire` writes
    only the fields that were present.
    """

    model_config = ConfigDict(extra="allow", protected_namespaces=())

    not_null: ClassVar[frozenset[str]] = frozenset()
    one_of: ClassVar[Dict[str, frozenset[str]]] = {}

    @model_validator(mode="before")
    @classmethod
    def _refuse_undeclared_values(cls, value: Any) -> Any:
        if isinstance(value, dict):
            for name in cls.not_null:
                if name in value and value[name] is None:
                    raise ValueError(f"{name} is null, which the contract does not allow")
            for name, allowed in cls.one_of.items():
                if isinstance(value.get(name), str) and value[name] not in allowed:
                    raise ValueError(f"{name} is not one of {sorted(allowed)}")
        return value

    def to_wire(self) -> Dict[str, Any]:
        """The JSON object the model was read from."""

        return self.model_dump(mode="python", by_alias=True, exclude_unset=True)
