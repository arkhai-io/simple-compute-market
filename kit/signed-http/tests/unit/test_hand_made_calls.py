"""What counts as a request made by hand, over packages written for each case."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from market_signed_http.fixtures.hand_made_calls import hand_made_calls

DOCUMENT = {"paths": {"/api/v1/orders/{order_id}/lines": {}, "/health": {}}}


def _package(root: Path, source: str) -> ModuleType:
    """The package at ``root`` whose module ``calls`` holds ``source``."""

    (root / "__init__.py").write_text("", encoding="utf-8")
    (root / "calls.py").write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("shop", root / "__init__.py")
    assert spec is not None
    return importlib.util.module_from_spec(spec)


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ('url = base + "/health"\n', ["calls.py:1: /health"]),
        ('\nurl = f"{base}/api/v1/orders/{order}/lines"\n', ["calls.py:2: /api/v1/orders"]),
        ("from market_identity import sign_market_request\n", ["calls.py:1: sign_market_request"]),
        ("import market_signed_http\nmarket_signed_http.SigningTransport()\n", ["calls.py:2: SigningTransport"]),
        ('client.get_order("order-1")\nurl = "https://shop.example/api/v1/baskets"\n', []),
    ],
    ids=["a-path", "a-path-with-parameters", "an-imported-signer", "a-transport", "a-client-s-call"],
)
def test_a_request_made_by_hand_is_found_where_it_is_written(tmp_path: Path, source: str, found: list[str]) -> None:
    assert hand_made_calls(_package(tmp_path, source), DOCUMENT) == found
