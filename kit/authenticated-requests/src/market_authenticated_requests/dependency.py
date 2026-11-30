"""The dependency form: a route that admits its requests inside the application.

A route takes its declaration as a dependency,
``Depends(RouteAdmission(core, operation=..., roles=..., exact_retry=...))``, and
receives the :class:`Admitted` request; a refusal never reaches its handler. A route
whose operation acts on one object names how it derives that object's identifier as
``resource=``; one given none declares that its operation has no target. A public
operation's route takes ``Depends(PublicAdmission(core, operation=...))`` instead,
and receives the request identity its answer is signed over. A route serving
several operations under one method and path -- told apart by the query, say --
takes ``Depends(ContractAdmission(core, bind=...))``, whose ``bind`` derives the
whole :class:`RouteBinding` from each request through the route's contract. The
route inventory finds every route taking any of these through the framework's own
dependency tree.

The module's annotations are evaluated as it is defined, with no postponed
evaluation: the framework reads a dependency's ``request: Request`` parameter
from the signature of the instance's ``__call__``, which a framework release that
does not resolve postponed annotations on an instance would take for a query
parameter named ``request``.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import NoReturn

from market_identity import ExactRetry
from starlette.exceptions import HTTPException
from starlette.requests import Request

from market_authenticated_requests.application import ADMITTED_KEY, ANSWER_KEY, BODY_KEY, received_query
from market_authenticated_requests.core import Admitted, AdmissionCore, Answer, PublicAdmitted
from market_authenticated_requests.routes import PublicBinding, ResourceOf, ResourceUnbound, RouteBinding


@dataclass(frozen=True)
class BoundRequest:
    """What a route's contract binds a request from: its method, path parameters,
    raw query suffix (``?`` and the query as received, or empty) and exact body."""

    method: str
    path_params: dict[str, str]
    query: str
    body: bytes


class RouteAdmission:
    """One route's declaration, admitting each of its requests when called."""

    def __init__(
        self,
        core: AdmissionCore,
        *,
        operation: str,
        roles: Iterable[str],
        exact_retry: ExactRetry,
        resource: ResourceOf | None = None,
    ) -> None:
        # Validated here, where the route is declared, so a route missing its
        # resolution fails as its module is imported.
        RouteBinding(operation=operation, resource=None, roles=frozenset(roles), exact_retry=exact_retry)
        self.core = core
        self.operation = operation
        self.roles = frozenset(roles)
        self.exact_retry = exact_retry
        self._resource = resource

    async def __call__(self, request: Request) -> Admitted:
        return _admit(self.core, request, self.operation, self._binding, unbound_operation=self.operation)

    def _binding(self, bound: BoundRequest) -> RouteBinding:
        resource = None if self._resource is None else self._resource(dict(bound.path_params), bound.body)
        return RouteBinding(
            operation=self.operation, resource=resource, roles=self.roles, exact_retry=self.exact_retry
        )

class ContractAdmission:
    """A route whose contract binds each request's operation and resource.

    ``bind`` returns the request's :class:`RouteBinding`, whose declaration it
    takes from the contract, or raises
    :class:`~market_authenticated_requests.routes.ResourceUnbound` for a request
    the contract cannot bind, which is refused signed with 400. ``label`` names
    the route in the errors of a misconfigured composition.
    """

    def __init__(self, core: AdmissionCore, *, bind: Callable[[BoundRequest], RouteBinding], label: str) -> None:
        self.core = core
        self.label = label
        self._bind = bind

    async def __call__(self, request: Request) -> Admitted:
        return _admit(self.core, request, self.label, self._bind, unbound_operation=None)


def _admit(
    core: AdmissionCore,
    request: Request,
    label: str,
    bind: Callable[[BoundRequest], RouteBinding],
    *,
    unbound_operation: str | None,
) -> Admitted:
    state = request.scope.get("state", {})
    if BODY_KEY not in state:
        raise RuntimeError(
            f"route {label} admits through the admission core, "
            "but the core's application wrapper is not installed"
        )
    body: bytes = state[BODY_KEY]
    query = received_query(request.scope)
    try:
        binding = bind(BoundRequest(request.method, dict(request.path_params), query, body))
    except ResourceUnbound as unbound:
        refused = core.verify(request.method, request.headers, body, query=query)
        _refuse(
            state,
            refused
            if isinstance(refused, Answer)
            else core.refuse_unbound(refused, unbound, operation=unbound_operation),
        )
    verified = core.verify(request.method, request.headers, body, query=query, route=binding)
    if isinstance(verified, Answer):
        _refuse(state, verified)
    admitted = core.admit(verified, binding)
    if isinstance(admitted, Answer):
        _refuse(state, admitted)
    state[ADMITTED_KEY] = admitted
    return admitted


class PublicAdmission:
    """A public operation's route, admitting each of its requests when called.

    The operation acts on no target and admits no role: its request carries a
    request identity and no signature, audience, origin or content digest, and
    nothing is reserved.
    """

    def __init__(self, core: AdmissionCore, *, operation: str) -> None:
        self.core = core
        self.binding = PublicBinding(operation)

    async def __call__(self, request: Request) -> PublicAdmitted:
        state = request.scope.get("state", {})
        if BODY_KEY not in state:
            raise RuntimeError(
                f"public route {self.binding.operation} admits through the admission core, "
                "but the core's application wrapper is not installed"
            )
        admitted = self.core.admit_public(request.method, request.headers, self.binding)
        if isinstance(admitted, Answer):
            _refuse(state, admitted)
        state[ADMITTED_KEY] = admitted
        return admitted


def _refuse(state: dict[str, object], answer: Answer) -> NoReturn:
    # The application wrapper sends the signed answer in place of whatever the
    # framework renders for this exception.
    state[ANSWER_KEY] = answer
    raise HTTPException(status_code=answer.status)
