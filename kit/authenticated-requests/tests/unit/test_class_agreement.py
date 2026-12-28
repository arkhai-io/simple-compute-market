"""A hand-written class and the schema it stands in for, held to one another."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from market_authenticated_requests.fixtures.class_agreement import class_disagreements, disagreements

DOCUMENT: dict[str, Any] = {
    "components": {
        "schemas": {
            "Listing": {
                "type": "object",
                "required": ["name", "count", "state"],
                "properties": {
                    "name": {"type": "string", "minLength": 1, "maxLength": 8},
                    "count": {"type": "integer", "minimum": 0},
                    "state": {"enum": ["open", "closed"]},
                    "note": {"type": ["string", "null"]},
                    "parts": {"type": "array", "maxItems": 3, "items": {"$ref": "#/components/schemas/Part"}},
                },
            },
            "Part": {"type": "object", "required": ["size"], "properties": {"size": {"type": "integer"}}},
            "Coded": {"type": "object", "required": ["code"], "properties": {"code": {"type": "string", "pattern": "^c-"}}},
        }
    }
}


class Part(BaseModel):
    size: StrictInt


class Listing(BaseModel):
    name: StrictStr = Field(min_length=1, max_length=8)
    count: StrictInt = Field(ge=0)
    state: Literal["open", "closed"]
    note: StrictStr | None = None
    parts: list[Part] = Field(default=[], max_length=3)


def test_a_class_that_agrees_has_no_disagreement() -> None:
    assert class_disagreements(DOCUMENT, "Listing", Listing) == []


class MoreRequired(Listing):
    colour: StrictStr


class LessRequired(Listing):
    count: StrictInt = Field(default=0, ge=0)


class Converting(Listing):
    count: int = Field(ge=0)


class Narrower(Listing):
    name: StrictStr = Field(min_length=1, max_length=5)


class Wider(Listing):
    name: StrictStr = Field(min_length=1)


class FewerStates(Listing):
    state: Literal["open"]


class Closed(Listing):
    model_config = ConfigDict(extra="forbid")


class FewerParts(Listing):
    parts: list[Part] = Field(default=[], max_length=2)


class MoreParts(Listing):
    parts: list[Part] = []


class ConvertingPart(BaseModel):
    size: int


class WithConvertingPart(Listing):
    parts: list[ConvertingPart] = Field(default=[], max_length=3)


class Renaming(Listing):
    count: StrictInt = Field(ge=0, validation_alias="count", serialization_alias="total")


@pytest.mark.parametrize(
    ("model", "problem"),
    [
        (MoreRequired, "MoreRequired: colour is refused by the class and not by the schema: Field required"),
        (LessRequired, "LessRequired: itself is refused by the schema and not by the class: 'count' is a required"),
        (Converting, "Converting: count is refused by the schema and not by the class"),
        (Narrower, "Narrower: name is refused by the class and not by the schema: String should have at most 5"),
        (Wider, "Wider: name is refused by the schema and not by the class"),
        (FewerStates, "FewerStates: state is refused by the class and not by the schema"),
        (Closed, "Closed: unstated is refused by the class and not by the schema: Extra inputs"),
        (FewerParts, "FewerParts: parts is refused by the class and not by the schema"),
        (MoreParts, "MoreParts: parts is refused by the schema and not by the class"),
        (WithConvertingPart, "WithConvertingPart: parts.0.size is refused by the schema and not by the class"),
        (Renaming, "Renaming: itself is serialized as the schema refuses: 'count' is a required property"),
    ],
)
def test_a_difference_names_the_class_and_the_field(model: type[BaseModel], problem: str) -> None:
    found = class_disagreements(DOCUMENT, "Listing", model)

    assert [each for each in found if each.startswith(problem)], found
    assert all(each.startswith(f"{model.__name__}: ") for each in found)


def test_a_schema_no_instance_can_be_made_of_asks_for_an_example() -> None:
    class Coded(BaseModel):
        code: StrictStr = Field(pattern="^c-")

    with_example = json.loads(json.dumps(DOCUMENT))
    with_example["components"]["schemas"]["Coded"]["examples"] = [{"code": "c-1"}]

    assert class_disagreements(DOCUMENT, "Coded", Coded) == [
        "Coded: no instance of Coded could be made; give the schema an example that satisfies it"
    ]
    assert class_disagreements(with_example, "Coded", Coded) == []


def test_a_packages_mapping_is_read_beside_its_specification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "mapped_service"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "openapi.json").write_text(json.dumps(DOCUMENT), encoding="utf-8")
    (package / "api-classes.toml").write_text(
        f'[classes]\nListing = "{__name__}.Listing"\nPart = "{__name__}.ConvertingPart"\n'
        f'Lost = "{__name__}.Part"\nCoded = "{__name__}.Closed"\n',
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    found = disagreements("mapped_service", Listing, ConvertingPart, Part)

    assert not [each for each in found if each.startswith("Listing")]
    assert "Part: the specification has no schema Lost" in found
    assert f"{__name__}.Closed: is mapped to Coded, and was not given to compare" in found
    assert [each for each in found if each.startswith("ConvertingPart: size")]
