#!/usr/bin/env python3
"""Capture a marketplace release's discovery answers, for compatibility checks.

The capture runs inside a worktree of the release, in that tree's registry
environment, and drives the released registry application in process. It writes two
files: `operations.json`, each discovery read's served OpenAPI `operationId` beside
its signed operation, and `exchanges.json`, the exact requests and answers of the
cases in `CASES`.

Time is held at `INSTANT` and every key is a test signer's, so two captures of one
release differ only in the values `masked` blanks. `--check` captures again and
compares with the files already written.

How to run it is the README beside each capture.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx

OPERATIONS_FILE = "operations.json"
EXCHANGES_FILE = "exchanges.json"
BASE_URL = "http://test"
#: 2026-01-01T00:00:00Z, the instant every captured request and answer is made at.
INSTANT = 1_767_225_600
MASK = "<varies>"
#: A request ID is random, and every signature covers one.
VARYING_HEADERS = frozenset({"market-request-id", "signature"})

DESCRIPTOR_PATH = "/.well-known/arkhai/registry-descriptor.json"
OPEN_LISTINGS = 17
CLOSED_LISTINGS = 2


class CaptureError(Exception):
    """The release could not be captured, or a capture disagrees with another."""


@dataclass(frozen=True)
class Read:
    """A discovery read: its route, and the operation its request is signed for."""

    method: str
    path: str
    signed_operation: str


DESCRIPTOR = Read("GET", DESCRIPTOR_PATH, "registry.descriptor.read")
FILTER_SPEC = Read("GET", "/filter-spec", "filter.get")
SEARCH = Read("GET", "/listings", "listing.list")
DETAIL = Read("GET", "/listings/{listing_id}", "listing.get")
READS = (DESCRIPTOR, FILTER_SPEC, SEARCH, DETAIL)


@dataclass(frozen=True)
class Configuration:
    """How the released registry is started for a case."""

    read_gate: bool = False
    rfqs: bool = False


@dataclass(frozen=True)
class Case:
    name: str
    read: Read
    query: str = ""
    resource: str | None = None
    configuration: Configuration = field(default_factory=Configuration)

    @property
    def path(self) -> str:
        return self.read.path.replace("{listing_id}", self.resource or "")


CASES = (
    Case("descriptor", DESCRIPTOR),
    Case("descriptor-read-gate-on", DESCRIPTOR, configuration=Configuration(read_gate=True)),
    Case("descriptor-rfqs-on", DESCRIPTOR, configuration=Configuration(rfqs=True)),
    Case("filter-spec", FILTER_SPEC),
    Case("search-ten-of-seventeen", SEARCH, query="limit=10"),
    Case("search-empty-page", SEARCH, query=f"limit=10&offset={OPEN_LISTINGS}"),
    Case("search-status-omitted", SEARCH),
    Case("search-status-empty", SEARCH, query="status="),
    Case("detail-found", DETAIL, resource="baseline-open-01"),
    Case("detail-missing", DETAIL, resource="baseline-absent"),
)


@dataclass(frozen=True)
class Signed:
    """A request's profile headers, and the binding its answer is verified against."""

    headers: Mapping[str, str]
    binding: Any


class Registry(Protocol):
    """A registry the capture drives, and the keys it signs and verifies with."""

    def openapi(self) -> Mapping[str, Any]: ...

    def serving(self, configuration: Configuration) -> AbstractAsyncContextManager[Any]:
        """The ASGI application, started in `configuration`."""
        ...

    def sign(self, case: Case) -> Signed: ...

    def verify(self, signed: Signed, answer: httpx.Response) -> Mapping[str, Any]:
        """The verified outcome of an answer: its code and the principal it names."""
        ...


def operation_records(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each read's identities; `operation_id` is null where the document omits the route."""

    paths = document.get("paths", {})
    return [
        {
            "method": read.method,
            "path": read.path,
            "signed_operation": read.signed_operation,
            "operation_id": paths.get(read.path, {}).get(read.method.lower(), {}).get("operationId"),
        }
        for read in READS
    ]


async def exchange_record(registry: Registry, client: httpx.AsyncClient, case: Case) -> dict[str, Any]:
    signed = registry.sign(case)
    url = case.path + (f"?{case.query}" if case.query else "")
    answer = await client.request(case.read.method, url, headers=dict(signed.headers))
    return {
        "case": case.name,
        "configuration": {"read_gate": case.configuration.read_gate, "rfqs": case.configuration.rfqs},
        "request": {
            "method": answer.request.method,
            "path": case.path,
            "query": answer.request.url.query.decode("ascii"),
            "headers": dict(signed.headers),
            "body": answer.request.content.decode("utf-8"),
        },
        "answer": {
            "status": answer.status_code,
            "headers": [[name.decode("latin-1"), value.decode("latin-1")] for name, value in answer.headers.raw],
            "body": answer.content.decode("utf-8"),
        },
        "verified": dict(registry.verify(signed, answer)),
    }


async def exchange_records(registry: Registry, cases: Sequence[Case] = CASES) -> list[dict[str, Any]]:
    records = []
    for case in cases:
        async with registry.serving(case.configuration) as app:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as client:
                records.append(await exchange_record(registry, client, case))
    return records


def rendered(document: Any) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def masked(exchanges: Mapping[str, Any]) -> Any:
    """The exchanges with every value that differs between two captures blanked."""

    def header(name: str, value: str) -> str:
        return MASK if name.lower() in VARYING_HEADERS else value

    copy = json.loads(json.dumps(exchanges))
    for exchange in copy["exchanges"]:
        exchange["request"]["headers"] = {n: header(n, v) for n, v in exchange["request"]["headers"].items()}
        exchange["answer"]["headers"] = [[n, header(n, v)] for n, v in exchange["answer"]["headers"]]
    return copy


def write_capture(directory: Path, operations: Mapping[str, Any], exchanges: Mapping[str, Any]) -> None:
    refuse_existing(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / OPERATIONS_FILE).write_text(rendered(operations), encoding="utf-8")
    (directory / EXCHANGES_FILE).write_text(rendered(exchanges), encoding="utf-8")


def refuse_existing(directory: Path) -> None:
    """A released answer never changes, so a capture is written once."""

    for name in (OPERATIONS_FILE, EXCHANGES_FILE):
        if (directory / name).exists():
            raise CaptureError(f"{directory / name} already holds a capture; nothing was written")


def compare_capture(directory: Path, operations: Mapping[str, Any], exchanges: Mapping[str, Any]) -> None:
    if (directory / OPERATIONS_FILE).read_text("utf-8") != rendered(operations):
        raise CaptureError(f"{directory / OPERATIONS_FILE} differs from this capture")
    if masked(json.loads((directory / EXCHANGES_FILE).read_text("utf-8"))) != masked(exchanges):
        raise CaptureError(f"{directory / EXCHANGES_FILE} differs from this capture in a value that does not vary")


class ReleasedRegistry:
    """The registry of a release's tree, under its suite's startup and test signers.

    Its packages exist only in the release's own environment, and the released
    application opens its engine as it is imported, so they are imported here, once
    `DATABASE_URL` names the capture's database, rather than with this module.

    Every key and address is a deterministic development value, never to be used on a
    public network.
    """

    def __init__(self, tree: Path, scratch: Path) -> None:
        self._scratch = scratch
        self._database = f"sqlite:///{scratch / 'registry.db'}"
        os.environ["DATABASE_URL"] = self._database
        sys.path.insert(0, str(tree / "core" / "registry"))
        # Importing the application opens its engine on the database named above.
        import injected_time  # Lazy: the release's environment alone has it.
        import market_identity  # Lazy: the release's environment alone has it.
        import pytest  # Lazy: the release's environment alone has it.
        from core_registry import main as registry_main  # Lazy: the release's environment alone has it.
        from tests.integration import conftest  # Lazy: the release's environment alone has it.

        self._suite = conftest
        self._main = registry_main
        self._identity = market_identity
        self._monkeypatch = pytest.MonkeyPatch
        source = Path(self._main.__file__).resolve()
        if not source.is_relative_to(tree.resolve()):
            raise CaptureError(f"the registry imported is {source}, not the release's in {tree}")
        # The seed whose credential the suite's `configure_startup` writes; startup
        # refuses a credential of any other principal.
        self._authority = self._identity.Ed25519Signer(bytes(range(1, 33)))
        self._audience = self._identity.TrustedIdentitySet(identities=(self._authority.identity,))
        injected_time.install(injected_time.InjectedTime(start=INSTANT))
        self._suite.migrate_database(self._database)

    def openapi(self) -> Mapping[str, Any]:
        return self._main.api.openapi()

    @asynccontextmanager
    async def serving(self, configuration: Configuration) -> AsyncIterator[Any]:
        overrides: dict[str, Any] = {
            "require_read_api_key": configuration.read_gate,
            "rfqs_enabled": configuration.rfqs,
        }
        if configuration.read_gate:
            overrides["registry_descriptor_access_acquisition_pointer"] = "https://registry.example/access"
        if configuration.rfqs:
            overrides["introduction_custody_keyset"] = self._suite.new_keyset_text()
        with self._monkeypatch.context() as patch:
            self._suite.configure_startup(self._scratch, patch, self._database, self._authority, **overrides)
            async with self._main.lifespan(self._main.api):
                yield self._main.app

    def _signed(self, signer: Any, role: str, method: str, operation: str, *, request_id: str,
                resource: str | None = None, query: str = "", body: bytes = b"") -> Signed:
        request = self._identity.MarketRequest(
            method=method, role=role, operation=operation, resource=resource,
            request_id=request_id, origin=INSTANT,
        )
        signed = self._identity.sign_market_request(
            signer=signer, request=request, body=body, created=INSTANT,
            query=f"?{query}" if query else "", audience=self._audience,
        )
        return Signed(signed.headers, request.binding)

    def sign(self, case: Case) -> Signed:
        if case.read is DESCRIPTOR:
            public = self._identity.build_public_request(method=case.read.method, operation=case.read.signed_operation)
            return Signed(public.headers, public.binding)
        caller = self._identity.Ed25519Signer(self._suite.ED25519_SECRET)
        return self._signed(caller, "buyer", case.read.method, case.read.signed_operation,
                            request_id=os.urandom(16).hex(), resource=case.resource, query=case.query)

    def verify(self, signed: Signed, answer: httpx.Response) -> Mapping[str, Any]:
        outcome = self._identity.verify_market_response(
            status=answer.status_code, headers=answer.headers, body=answer.content, request=signed.binding,
            expected_principals=self._audience, now=INSTANT, max_skew=0,
        )
        if not outcome.verified:
            raise CaptureError(f"the released answer does not verify: {outcome.code}")
        return {"code": outcome.code.value, "principal": outcome.principal.model_dump(mode="json")}

    async def publish_listings(self) -> None:
        """Publish the listings the cases read, through the release's own routes.

        A listing's answer carries its publication, request ID and signature
        included, so each publication's request ID is derived from its listing's ID:
        a random one would make every search and detail differ between captures.
        """

        seller = self._identity.Eip191Signer(self._suite.MAKER_SECRET)
        names = [(f"baseline-open-{n:02}", "open") for n in range(1, OPEN_LISTINGS + 1)]
        names += [(f"baseline-closed-{n:02}", "closed") for n in range(1, CLOSED_LISTINGS + 1)]
        async with self.serving(Configuration()) as app:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as client:
                for listing_id, status in names:
                    body = json.dumps(_listing(listing_id, status), separators=(",", ":")).encode()
                    signed = self._signed(seller, "seller", "POST", "listing.publish",
                                          request_id=hashlib.sha256(listing_id.encode()).hexdigest()[:32], body=body)
                    answer = await client.post(
                        "/listings", content=body, headers={**signed.headers, "Content-Type": "application/json"}
                    )
                    if answer.status_code != 201:
                        raise CaptureError(f"publishing {listing_id} answered {answer.status_code}: {answer.text}")


def _listing(listing_id: str, status: str) -> dict[str, Any]:
    return {
        "listing_id": listing_id,
        "storefront_url": "http://seller.example",
        "status": status,
        "listing_resource": {"gpu_model": "H200", "region": "us-west", "offering_mode": "vm"},
        "accepted_escrows": [
            {
                "chain_name": "anvil",
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "0x" + "22" * 20},
            }
        ],
    }


def _git(tree: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def release_commit(tree: Path, release: str) -> str:
    """The release's commit, refused unless `tree` is an unmodified checkout of it."""

    commit = _git(tree, "rev-parse", f"{release}^{{commit}}")
    if _git(tree, "rev-parse", "HEAD") != commit:
        raise CaptureError(f"{tree} is not at {release} ({commit})")
    if changed := _git(tree, "status", "--porcelain"):
        raise CaptureError(f"{tree} differs from {release}:\n{changed}")
    return commit


async def _capture(tree: Path, scratch: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    registry = ReleasedRegistry(tree, scratch)
    await registry.publish_listings()
    return operation_records(registry.openapi()), await exchange_records(registry)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tree", type=Path, required=True, help="a worktree at the release")
    parser.add_argument("--release", required=True, help="the release's tag")
    parser.add_argument("--output", type=Path, required=True, help="the directory of the capture")
    parser.add_argument("--check", action="store_true", help="compare with the capture in --output; write nothing")
    args = parser.parse_args(argv)
    try:
        if not args.check:
            refuse_existing(args.output)
        commit = release_commit(args.tree, args.release)
        with tempfile.TemporaryDirectory() as scratch:
            operations, exchanges = asyncio.run(_capture(args.tree, Path(scratch)))
        source = {"release": args.release, "commit": commit}
        record = compare_capture if args.check else write_capture
        record(args.output, {**source, "operations": operations}, {**source, "exchanges": exchanges})
    except (CaptureError, OSError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {args.output} {'matches' if args.check else 'holds'} {args.release}'s discovery answers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
