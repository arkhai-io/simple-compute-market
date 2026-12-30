"""The buyer's introduction calls over the core storefront client."""

from __future__ import annotations

import inspect
from typing import Any

import pytest
from market_signed_http import RefusalError
from storefront_client import StorefrontClientError

from market_contact_exchange import BuyerIntroductionCalls, DirectIntroductionCalls

REF = "ab" * 32
ANSWER = {"obligation_ref": REF}


class Client:
    """Stands where the core client's ``authenticated_request`` does."""

    def __init__(self, failure: StorefrontClientError | None = None) -> None:
        self.sent: list[tuple[str, str, dict[str, Any]]] = []
        self._failure = failure

    def authenticated_request(self, method: str, path: str, **request: Any) -> dict[str, Any]:
        self.sent.append((method, path, request))
        if self._failure is not None:
            raise self._failure
        return ANSWER


@pytest.mark.parametrize("name", [name for name in vars(BuyerIntroductionCalls) if not name.startswith("_")])
def test_the_calls_fit_what_the_mechanism_states(name) -> None:
    assert inspect.signature(getattr(DirectIntroductionCalls, name)) == inspect.signature(
        getattr(BuyerIntroductionCalls, name)
    )


START = {"negotiation_id": "neg-1", "obligation_ref": REF, "contact_payload": {"email": "b@example.test"}}
END = {"negotiation_id": "neg-1"}


@pytest.mark.parametrize(
    ("call", "arguments", "method", "path", "operation", "body"),
    [
        ("start_introduction", (START,), "POST", "/api/v1/introductions", "introduction_start", {"body": START}),
        ("read_introduction", (REF,), "GET", f"/api/v1/introductions/{REF}", "introduction_read", {}),
        ("end_introduction", (REF, END), "POST", f"/api/v1/introductions/{REF}/end", "introduction_end", {"body": END}),
    ],
)
def test_each_call_is_the_buyer_s_signed_request(call, arguments, method, path, operation, body) -> None:
    client = Client()

    assert getattr(DirectIntroductionCalls(client), call)(*arguments) == ANSWER
    assert client.sent == [(method, path, {"role": "buyer", "operation": operation, "resource": REF, **body})]


def test_a_verified_refusal_is_the_shared_refusal() -> None:
    client = Client(
        StorefrontClientError("GET http://seller returned 410: gone", 410, body={"detail": "gone"})
    )

    with pytest.raises(RefusalError) as refused:
        DirectIntroductionCalls(client).read_introduction(REF)

    assert (refused.value.status, refused.value.body) == (410, {"detail": "gone"})
    assert str(refused.value) == "introduction_read was refused with HTTP 410"


@pytest.mark.parametrize(
    "failure",
    [StorefrontClientError("no answer"), StorefrontClientError("not verified", 410)],
    ids=["no-answer", "unverified"],
)
def test_any_other_failure_is_the_core_client_s(failure) -> None:
    with pytest.raises(StorefrontClientError) as raised:
        DirectIntroductionCalls(Client(failure)).read_introduction(REF)

    assert raised.value is failure
