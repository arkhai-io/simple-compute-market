"""What the pinned generators write of a specification, used by a program of its own."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from openapi_build.generate import generate
from openapi_build.settings import Output, Service, Settings
from tests.fixtures.orders import CLASSES, CLIENT, TEST_CLIENT, orders_document, orders_repository
from tests.fixtures.programs import need_openapi_generator

SCHEMAS = set(orders_document()["components"]["schemas"])
OPERATIONS = {stated["operationId"] for item in orders_document()["paths"].values()
              for stated in item.values() if isinstance(stated, dict)}


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """A repository whose classes and clients the pinned generators wrote."""

    need_openapi_generator()
    settings = orders_repository(tmp_path_factory.mktemp("generated"))
    generate(settings, cache=tmp_path_factory.mktemp("cache"))
    return settings


def _python(settings: Settings, program: str) -> str:
    paths = ("services/orders/src", "clients/orders/src", "clients/orders/tests")
    done = subprocess.run(
        [sys.executable, "-c", program],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(str(settings.root / path) for path in paths)},
        capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_a_second_run_starts_neither_generator(generated: Settings, tmp_path: Path) -> None:
    def started(root: Path, service: Service, output: Output, into: Path) -> None:
        pytest.fail(f"generated {output.folder} again")

    assert generate(generated, cache=tmp_path, write=started).notes == []


def test_the_classes_take_no_setting_from_a_folder_above_them(generated: Settings, tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.black]\nline-length = 40\n[tool.isort]\nforce_single_line = true\n"
        "[tool.datamodel-codegen]\nclass-name-prefix = 'Shop'\n", encoding="utf-8")
    (tmp_path / ".isort.cfg").write_text("[settings]\nforce_single_line = true\n", encoding="utf-8")
    settings = orders_repository(tmp_path / "shop")

    generate(settings, within=settings.root / CLASSES, cache=tmp_path / "cache")

    assert (settings.root / CLASSES / "models.py").read_bytes() == (generated.root / CLASSES / "models.py").read_bytes()


def test_a_mapped_schema_is_imported_and_every_other_is_generated(generated: Settings) -> None:
    module = ast.parse((generated.root / CLASSES / "models.py").read_text("utf-8"))
    imported = {(node.module, alias.name) for node in module.body if isinstance(node, ast.ImportFrom) for alias in node.names}
    classes = {node.name for node in module.body if isinstance(node, ast.ClassDef)}

    assert ("orders_service.lines", "Line") in imported
    assert SCHEMAS - {"Line"} <= classes and "Line" not in classes


def test_a_generated_class_converts_nothing_and_keeps_what_it_does_not_name(generated: Settings) -> None:
    printed = _python(generated, """
from pydantic import ValidationError
from orders_service.generated.models import OrderDraft
print(OrderDraft.model_validate({"item": "a", "quantity": 2**60 + 1, "colour": "red"}).model_dump()["colour"])
print(OrderDraft(item="a", quantity=2**60 + 1).quantity == 2**60 + 1)
print(OrderDraft(item="a", quantity=1, due="2026-01-02T03:04:05Z").model_dump(mode="json")["due"])
for converted in ({"quantity": "1"}, {"quantity": 1, "due": 1700000000}):
    try:
        OrderDraft.model_validate({"item": "a", **converted})
    except ValidationError:
        print("refused")
""")

    assert printed.split() == ["red", "True", "2026-01-02T03:04:05Z", "refused", "refused"]


def test_a_closed_schemas_class_refuses_an_unknown_field_naming_it(generated: Settings) -> None:
    printed = _python(generated, """
from pydantic import ValidationError
from orders_service.generated.models import OrderChange
try:
    OrderChange.model_validate({"note": "a", "colour": "red"})
except ValidationError as refused:
    print([(error["loc"], error["type"]) for error in refused.errors()])
""")

    assert printed.strip() == "[(('colour',), 'extra_forbidden')]"


def test_a_member_left_out_is_missing_and_one_that_may_not_be_null_refuses_it(generated: Settings) -> None:
    printed = _python(generated, """
from pydantic import MISSING, ValidationError
from orders_service.generated.models import OrderChange
left_out = OrderChange.model_validate({})
print(left_out.status is MISSING, left_out.note is MISSING, left_out.model_dump(), left_out.model_dump_json())
print(OrderChange.model_validate({"note": None}).model_dump())
try:
    OrderChange.model_validate({"status": None})
except ValidationError as refused:
    print({error["loc"][0] for error in refused.errors()})
""")

    assert printed.splitlines() == ["True True {} {}", "{'note': None}", "{'status'}"]


def test_the_client_has_one_class_with_every_operation_in_both_forms(generated: Settings) -> None:
    printed = _python(generated, """
import inspect
import orders_client.generated.api as api
from orders_client.generated.api.default_api import DefaultApi
print([name for name, value in vars(api).items() if inspect.isclass(value)])
for name, value in vars(DefaultApi).items():
    if not name.startswith("_") and not name.endswith(("_with_http_info", "_without_preload_content")):
        print(name, inspect.iscoroutinefunction(value))
""").splitlines()

    assert printed[0] == "['DefaultApi']"
    assert set(printed[1:]) == ({f"{name} True" for name in OPERATIONS} | {f"{name}_sync False" for name in OPERATIONS})


def test_the_clients_two_forms_take_and_give_the_same(generated: Settings) -> None:
    printed = _python(generated, """
import inspect
from orders_client.generated.api.default_api import DefaultApi
def surface(name):
    signature = inspect.signature(getattr(DefaultApi, name))
    # An annotation is compared as written: two that say the same need not be equal.
    return [(each.name, str(each.kind), repr(each.default), str(each.annotation))
            for each in signature.parameters.values()], str(signature.return_annotation)
KINDS = ("_sync", "_sync_with_http_info", "_sync_without_preload_content")
for name in vars(DefaultApi):
    if kind := next((kind for kind in KINDS if name.endswith(kind)), None):
        twin = name.removesuffix(kind) + kind.removeprefix("_sync")
        print(twin, surface(name) == surface(twin))
""").splitlines()

    assert set(printed) == {f"{name}{kind} True" for name in OPERATIONS
                            for kind in ("", "_with_http_info", "_without_preload_content")}


def test_the_client_keeps_unknown_fields_and_large_integers_in_both_forms(generated: Settings) -> None:
    printed = _python(generated, """
import asyncio, httpx, json
from orders_client.generated import ApiClient, Configuration, DefaultApi
from orders_client.generated.models.order_draft import OrderDraft
LARGE = 2**60 + 1
def answer(request):
    sent = json.loads(request.content)
    assert (sent["quantity"], sent["colour"]) == (LARGE, "red"), sent
    return httpx.Response(201, json={"order": "1", "lines": [], **sent})
def client():
    api = ApiClient(Configuration(host="https://orders.invalid"))
    api.rest_client.pool_manager = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return DefaultApi(api)
body = OrderDraft.from_dict({"item": "a", "quantity": LARGE, "colour": "red"})
for made in (asyncio.run(client().place_order(body)), client().place_order_sync(body)):
    print(made.quantity == LARGE, made.additional_properties["colour"])
""")

    assert printed.splitlines() == ["True red"] * 2


def test_the_client_sends_a_boolean_its_schema_holds_to_one_value(generated: Settings) -> None:
    printed = _python(generated, """
from orders_client.generated.models.order_draft import OrderDraft
print(OrderDraft(item="a", quantity=1, agreed=True).to_dict()["agreed"])
""")

    assert printed.split() == ["True"]


def test_a_client_outside_a_src_folder_imports_its_own_modules(generated: Settings) -> None:
    printed = _python(generated, """
from prices_client.generated import DefaultApi
print(DefaultApi.__module__)
""")

    assert printed.split() == ["prices_client.generated.api.default_api"]
    assert (generated.root / TEST_CLIENT / "openapi.json").is_file()
    assert (generated.root / CLIENT / "openapi.json").is_file()
