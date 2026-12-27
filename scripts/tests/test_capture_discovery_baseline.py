"""The discovery capture: what it records of the application a test injects, and when
it refuses to write or to agree."""

from __future__ import annotations

import asyncio
import json
import subprocess
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest

import capture_discovery_baseline as capture


class _Registry:
    """A registry answering each request with what it received and how it was started."""

    def __init__(self, document: Mapping[str, Any] | None = None) -> None:
        self.document = document or {}
        self.requests = 0

    def openapi(self) -> Mapping[str, Any]:
        return self.document

    @asynccontextmanager
    async def serving(self, configuration: capture.Configuration) -> AsyncIterator[Any]:
        async def app(scope: Mapping[str, Any], receive: Any, send: Any) -> None:
            body = json.dumps({
                "path": scope["path"], "query": scope["query_string"].decode(),
                "read_gate": configuration.read_gate, "rfqs": configuration.rfqs, "wide": 2**60, "é": None,
            }, ensure_ascii=False).encode()
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"etag", b'"abc"'), (b"signature", b"s%d" % self.requests)]})
            await send({"type": "http.response.body", "body": body})

        yield app

    def sign(self, case: capture.Case) -> capture.Signed:
        self.requests += 1
        return capture.Signed(
            {"Market-Operation": case.read.signed_operation, "Market-Request-ID": f"id-{self.requests}"},
            self.requests,
        )

    def verify(self, signed: capture.Signed, answer: httpx.Response) -> Mapping[str, Any]:
        assert answer.headers["signature"] == f"s{signed.binding}"
        return {"code": "verified"}


def _exchanges(registry: _Registry, *cases: capture.Case) -> list[dict[str, Any]]:
    return asyncio.run(capture.exchange_records(registry, cases or capture.CASES))


def test_an_exchange_records_the_exact_request_and_answer() -> None:
    case = capture.Case("page", capture.SEARCH, query="status=&limit=10",
                        configuration=capture.Configuration(read_gate=True))

    (record,) = _exchanges(_Registry(), case)

    assert record == {
        "case": "page",
        "configuration": {"read_gate": True, "rfqs": False},
        "request": {
            "method": "GET", "path": "/listings", "query": "status=&limit=10",
            "headers": {"Market-Operation": "listing.list", "Market-Request-ID": "id-1"}, "body": "",
        },
        "answer": {
            "status": 200, "headers": [["etag", '"abc"'], ["signature", "s1"]],
            "body": '{"path": "/listings", "query": "status=&limit=10", "read_gate": true, "rfqs": false, '
                    '"wide": 1152921504606846976, "é": null}',
        },
        "verified": {"code": "verified"},
    }


def test_a_detail_names_its_listing_in_the_path() -> None:
    (record,) = _exchanges(_Registry(), capture.Case("one", capture.DETAIL, resource="listing-1"))

    assert record["request"]["path"] == "/listings/listing-1"
    assert json.loads(record["answer"]["body"])["path"] == "/listings/listing-1"


def test_the_cases_cover_each_read_and_each_descriptor_configuration() -> None:
    records = _exchanges(_Registry())

    assert {r["request"]["headers"]["Market-Operation"] for r in records} == {
        read.signed_operation for read in capture.READS}
    descriptors = [r["configuration"] for r in records if r["request"]["path"] == capture.DESCRIPTOR_PATH]
    assert descriptors == [{"read_gate": False, "rfqs": False}, {"read_gate": True, "rfqs": False},
                           {"read_gate": False, "rfqs": True}]


def test_a_read_the_document_omits_is_recorded_with_no_operation_id() -> None:
    document = {"paths": {
        "/listings": {"get": {"operationId": "query_listings"}, "post": {"operationId": "publish"}},
        "/listings/{listing_id}": {"put": {"operationId": "update"}},
    }}

    records = {r["signed_operation"]: r for r in capture.operation_records(document)}

    assert records["listing.list"] == {"method": "GET", "path": "/listings", "signed_operation": "listing.list",
                                       "operation_id": "query_listings"}
    assert records["listing.get"]["operation_id"] is None
    assert records["filter.get"]["operation_id"] is None


def test_a_capture_is_not_written_over_another(tmp_path: Path) -> None:
    capture.write_capture(tmp_path, {"operations": []}, {"exchanges": []})
    (tmp_path / capture.OPERATIONS_FILE).unlink()
    before = (tmp_path / capture.EXCHANGES_FILE).read_bytes()

    with pytest.raises(capture.CaptureError, match="already holds a capture"):
        capture.write_capture(tmp_path, {"operations": []}, {"exchanges": [1]})

    assert (tmp_path / capture.EXCHANGES_FILE).read_bytes() == before
    assert not (tmp_path / capture.OPERATIONS_FILE).exists()


def test_two_captures_agree_up_to_request_ids_and_signatures(tmp_path: Path) -> None:
    registry, operations = _Registry(), {"operations": []}
    capture.write_capture(tmp_path, operations, {"exchanges": _exchanges(registry)})
    again = {"exchanges": _exchanges(registry)}

    capture.compare_capture(tmp_path, operations, again)

    again["exchanges"][0]["answer"]["body"] += " "
    with pytest.raises(capture.CaptureError, match="exchanges.json differs"):
        capture.compare_capture(tmp_path, operations, again)
    with pytest.raises(capture.CaptureError, match="operations.json differs"):
        capture.compare_capture(tmp_path, {"operations": [1]}, {"exchanges": []})


def test_only_an_unmodified_checkout_of_the_release_is_captured(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            capture_output=True, text=True, check=True)
        return done.stdout.strip()

    git("init", "-q")
    (tmp_path / "served.txt").write_text("released")
    git("add", ".")
    git("commit", "-qm", "released")
    git("tag", "v1")
    released = git("rev-parse", "HEAD")

    assert capture.release_commit(tmp_path, "v1") == released

    (tmp_path / "served.txt").write_text("changed")
    with pytest.raises(capture.CaptureError, match="differs from v1"):
        capture.release_commit(tmp_path, "v1")
    git("commit", "-qam", "later")
    with pytest.raises(capture.CaptureError, match="is not at v1"):
        capture.release_commit(tmp_path, "v1")
