"""How an answer is written from the class of its schema.

Unit: no application, no request.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from market_authenticated_requests import answer


class _Item(BaseModel):
    item_id: str
    note: str | None = None
    kind: str = Field(default="book", alias="type")


def test_an_answer_leaves_out_what_it_was_not_given_and_keeps_a_null_it_was() -> None:
    assert json.loads(answer(_Item(item_id="a")).body) == {"item_id": "a"}
    assert json.loads(answer(_Item(item_id="a", note=None, type="map")).body) == {
        "item_id": "a",
        "note": None,
        "type": "map",
    }


def test_an_answer_may_be_a_list_with_a_status_and_headers_of_its_own() -> None:
    response = answer([_Item(item_id="a"), _Item(item_id="b")], status_code=202, headers={"Retry-After": "5"})

    assert (response.status_code, response.headers["Retry-After"]) == (202, "5")
    assert json.loads(response.body) == [{"item_id": "a"}, {"item_id": "b"}]
