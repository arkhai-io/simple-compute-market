"""The README's settings examples are ones the reader takes."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from openapi_build.settings import Kind, parse

README = (Path(__file__).resolve().parents[2] / "README.md").read_text("utf-8")
EXAMPLES = re.findall(r"^```toml\n(.*?)^```", README, re.MULTILINE | re.DOTALL)


def test_each_settings_example_is_read_and_together_they_state_every_key() -> None:
    settings = [parse(example, Path("/repository")) for example in EXAMPLES if "[compare]" in example]

    assert [[service.name for service in each.services] for each in settings] == [["orders"], ["orders"]]
    assert settings[0].services[0].outputs == ()
    assert [output.kind for output in settings[1].services[0].outputs] == list(Kind)
    assert settings[1].services[0].outputs[0].mapping
    assert settings[1].test_clients
    assert settings[1].rules_module == "shop_rules"


def test_every_other_example_is_toml() -> None:
    others = [tomllib.loads(example) for example in EXAMPLES if "[compare]" not in example]

    assert [next(iter(each)) for each in others] == ["classes", "project"]
