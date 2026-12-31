"""The examples the registry package carries of reading listings, replayed.

Application integration on SQLite and on PostgreSQL: each case runs through the
registry's client against registries holding what the examples say they hold, each on a
database of its own. An altered copy shows that a replay reads what a case expects.
"""

from __future__ import annotations

import copy
import json
from importlib.resources import files
from string import Template
from typing import Any

import httpx
import pytest
import pytest_asyncio
from market_identity import CapturedEnvelope, Eip191Signer, Identity, ResponseRecord, TrustedIdentitySet
from registry_client import RefusalError, signed_client
from registry_client.generated.models.listing_update import ListingUpdate

from tests.integration.conftest import client_of, served

EXAMPLES = json.loads((files("core_registry") / "examples.json").read_text(encoding="utf-8"))
CASES = {case["name"]: case for case in EXAMPLES["cases"]}
EXPECTATIONS = {"status", "listings", "listing", "count", "total_after_filter", "detail"}


class Buyer:
    """The examples' caller, which keeps what it signed and sent."""

    def __init__(self, signer: Eip191Signer) -> None:
        self._signer = signer
        self._registry = served()
        self.signed: list[bytes] = []
        self.sent: list[httpx.Request] = []

    @property
    def identity(self) -> Identity:
        return self._signer.identity

    def sign(self, message: bytes) -> bytes:
        self.signed.append(message)
        return self._signer.sign(message)

    async def send(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        return await self._registry.handle_async_request(request)


def _bind(value: Any, bindings: dict[str, str]) -> Any:
    if isinstance(value, str):
        return Template(value).substitute(bindings)
    if isinstance(value, dict):
        return {key: _bind(each, bindings) for key, each in value.items()}
    return value


def _held(answer: Any) -> list[dict[str, Any]]:
    """The listings an answer's body holds: a page's, or the one read."""

    if "items" in answer:
        return answer["items"]
    return [answer["listing"]] if "listing" in answer else []


def _observed(status: int, body: dict[str, Any]) -> dict[str, Any]:
    """What an answer says, under the names an example expects it by."""

    observed = {"status": status, **{name: body[name] for name in ("count", "total_after_filter", "detail") if name in body}}
    if "items" in body:
        observed["listings"] = [listing["listing_id"] for listing in body["items"]]
    if "listing" in body:
        observed["listing"] = body["listing"]["listing_id"]
    return observed


@pytest_asyncio.fixture
async def replay(registry_pair, maker_signer, taker_signer):
    """Replays a case against the two registries, holding what the examples state."""

    pair, serving = registry_pair
    stated = EXAMPLES["registries"]
    registries = dict(zip(stated, pair, strict=True))
    named = {registry.authority: stated[name]["authority"] for name, registry in registries.items()}
    for name, registry in registries.items():
        with serving(registry):
            async with client_of(maker_signer, registry.signer) as seller:
                for listing in stated[name]["listings"]:
                    await seller.publish_listing(EXAMPLES["terms"] | listing["publication"])
                    if listing["status"] != "open":
                        await seller.update_listing(
                            listing["publication"]["listing_id"], ListingUpdate(status=listing["status"])
                        )

    async def run(case: dict[str, Any]) -> None:
        bindings: dict[str, str] = {}
        publications: dict[tuple[str, str], dict[str, Any]] = {}
        for number, step in enumerate(case["steps"]):
            name = step.get("registry", "a")
            address = step.get("address", stated[name]["addresses"][0])
            assert address in stated[name]["addresses"]
            buyer, answers = Buyer(taker_signer), []
            with serving(registries[name]):
                async with signed_client(
                    address,
                    signer=buyer,
                    role="buyer",
                    trusted=TrustedIdentitySet(identities=(registries[name].signer.identity,)),
                    transport=httpx.MockTransport(buyer.send),
                    capture=answers.append,
                ) as client:
                    call = getattr(client, f"{step['operation']}_with_http_info")
                    inputs = _bind(step["inputs"], bindings)
                    if step["request"] is None:
                        with pytest.raises(ValueError):
                            await call(**inputs)
                        assert (buyer.signed, buyer.sent) == ([], []), f"step {number} was signed or sent"
                        continue
                    try:
                        answer = await call(**inputs)
                        status, body = answer.status_code, answer.data.to_dict()
                    except RefusalError as refusal:
                        assert refusal.unverified is None, refusal
                        status, body = refusal.status, refusal.body

            (sent,) = buyer.sent
            path = _bind(step["request"]["path"], bindings)
            assert (sent.method, str(sent.url), sent.content) == (step["request"]["method"], address + path, b"")
            expected = _bind(step["expect"], bindings)
            assert set(expected) <= EXPECTATIONS
            assert _observed(status, body) == expected, f"step {number} is answered otherwise"
            bindings |= {binding: body[field] for binding, field in step.get("capture", {}).items()}

            for listing in _held(body):
                authority = named[_answering(answers)]
                publication = publications.setdefault(
                    (authority, listing["listing_id"]),
                    {
                        "authority": authority,
                        "listing_id": listing["listing_id"],
                        "storefront_url": listing["storefront_url"],
                        "read_from": [],
                    },
                )
                assert publication["storefront_url"] == listing["storefront_url"]
                publication["read_from"].append(address)
        if "publications" in case:
            assert list(publications.values()) == case["publications"], "the publications read are others"

    return run


def _answering(answers: list[CapturedEnvelope]) -> str:
    """The principal that signed the one answer among ``answers``."""

    (answer,) = (each.envelope for each in answers if isinstance(each.envelope, ResponseRecord))
    return answer.principal


@pytest.mark.parametrize("name", CASES)
async def test_an_example_replays(replay, name):
    await replay(CASES[name])


async def test_a_changed_total_fails_the_replay(replay):
    altered = copy.deepcopy(CASES["page_shorter_than_its_total"])
    altered["steps"][0]["expect"]["total_after_filter"] = altered["steps"][0]["expect"]["count"]

    with pytest.raises(AssertionError, match="step 0 is answered otherwise"):
        await replay(altered)


@pytest.mark.parametrize("missing", [0, 1])
async def test_a_missing_publication_fails_the_replay(replay, missing):
    altered = copy.deepcopy(CASES["one_listing_id_at_two_registries"])
    del altered["publications"][missing]

    with pytest.raises(AssertionError, match="the publications read are others"):
        await replay(altered)
