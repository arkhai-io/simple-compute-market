# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

"""What a generated operation hands a native transport, and what it gets back.

The transport signs, sends and verifies. The operations sign nothing, send nothing and
read no answer the transport has not verified.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Generic, Optional, Protocol, Type, TypeVar
from urllib.parse import quote

from tests.contract_bindings.discovery_client.contract import ContractModel, OperationDeclaration

T = TypeVar("T")
M = TypeVar("M", bound=ContractModel)


@dataclass(frozen=True)
class OperationRequest:
    """One request, exactly as it is signed and sent.

    `query` is the encoded query without its `?`, empty where there is none, and
    `resource` the value the request binds, or None for an operation binding none.
    """

    operation_id: str
    declaration: OperationDeclaration
    resource: Optional[str]
    method: str
    path: str
    query: str = ""
    body: bytes = b""


@dataclass(frozen=True)
class VerifiedAnswer:
    """An answer whose signature and binding the transport has verified.

    `document` is the body's JSON value, decoded by the transport without loss.
    """

    status: int
    headers: Mapping[str, str]
    body: bytes
    document: Any


class Transport(Protocol):
    async def send(self, request: OperationRequest, read: Callable[[VerifiedAnswer], T]) -> T:
        """Sign and send `request`, verify its raw answer, and only then return what
        `read` makes of it. An answer that does not verify never reaches `read`."""
        ...


@dataclass(frozen=True)
class Result(Generic[M]):
    model: M
    answer: VerifiedAnswer


class OperationRefused(Exception):
    """A verified refusal. `refusal` is its body as the contract's model for the status,
    or None for a status the contract does not declare."""

    def __init__(self, request: OperationRequest, answer: VerifiedAnswer, refusal: Optional[ContractModel]) -> None:
        super().__init__(f"{request.declaration.signed_operation} was refused with status {answer.status}")
        self.request = request
        self.answer = answer
        self.refusal = refusal


def reader(
    request: OperationRequest, success: Type[M], refusals: Mapping[int, Type[ContractModel]]
) -> Callable[[VerifiedAnswer], Result[M]]:
    """What turns a verified answer to `request` into its model, or its refusal."""

    def read(answer: VerifiedAnswer) -> Result[M]:
        if 200 <= answer.status < 300:
            return Result(success.model_validate(answer.document), answer)
        model = refusals.get(answer.status)
        raise OperationRefused(request, answer, model.model_validate(answer.document) if model else None)

    return read


def fill_path(template: str, values: Mapping[str, str]) -> str:
    """`template` with each `{name}` replaced by its value, encoded as one segment."""

    for name, value in values.items():
        template = template.replace("{" + name + "}", quote(value, safe=""))
    return template


def encode_query(
    named: Sequence[tuple[str, Any]], entries: Optional[Mapping[str, str]] = None
) -> str:
    """The query of an operation's parameters, in order, and then its free-form entries.

    A parameter given as None is omitted, and one given as an empty string is sent. An
    entry named as a parameter is refused, since the server would read it as one.
    """

    if reserved := sorted({name for name, _ in named} & set(entries or {})):
        raise ValueError(f"{', '.join(reserved)} is a parameter of the operation, not a filter")
    pairs = [(name, str(value)) for name, value in named if value is not None]
    pairs += (entries or {}).items()
    return "&".join(f"{quote(name, safe='')}={quote(value, safe='')}" for name, value in pairs)
