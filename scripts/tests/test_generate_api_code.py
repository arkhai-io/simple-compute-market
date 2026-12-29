"""A generated folder is replaced whole when an input or one of its files changed, and
otherwise left alone; and what the pinned generators write of a specification."""

from __future__ import annotations

import ast
import fcntl
import json
import os
import subprocess
import threading
import zipfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import generate_api_code
from api_service_fixtures import SHELF, edit_document, need_openapi_generator, shelf_document, shelf_tree
from generate_api_code import (
    STAMP_FILE,
    GenerationError,
    Kind,
    Outcome,
    Target,
    generate,
    input_files,
    inputs_digest,
    is_current,
    refresh,
    refresh_all,
    targets,
)
from install_openapi_generator import Installed

SCRIPTS = Path(generate_api_code.__file__).parent
CLASSES = Target(SHELF, Kind.CLASSES)
CLIENT = Target(SHELF, Kind.CLIENT)


class StandIn:
    """A generator that writes the specification's version, counting its runs."""

    def __init__(self) -> None:
        self.runs: list[Target] = []

    def __call__(self, target: Target, root: Path, into: Path) -> None:
        self.runs.append(target)
        document = json.loads((root / target.service.specification).read_bytes())
        (into / "nested").mkdir()
        (into / "nested" / "code.py").write_text(f"VERSION = {document['info']['version']!r}\n", encoding="utf-8")


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    return shelf_tree(tmp_path / "tree")


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    return tmp_path / "cache"


def _state(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {path.relative_to(folder).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in folder.rglob("*") if path.is_file()}


def test_nothing_runs_and_nothing_is_written_when_nothing_changed(tree: Path, cache: Path) -> None:
    stand_in = StandIn()
    assert refresh(CLASSES, root=tree, cache=cache, generate=stand_in) is Outcome.GENERATED
    before = _state(tree / CLASSES.folder)
    # Python writes its bytecode beside the modules it imports.
    (tree / CLASSES.folder / "nested" / "__pycache__").mkdir()
    (tree / CLASSES.folder / "nested" / "__pycache__" / "code.pyc").touch()

    assert refresh(CLASSES, root=tree, cache=cache, generate=stand_in) is Outcome.CURRENT

    after = _state(tree / CLASSES.folder)
    assert {name: after[name] for name in before} == before
    assert stand_in.runs == [CLASSES]


def test_a_changed_specification_replaces_its_classes_and_its_client(tree: Path, cache: Path) -> None:
    stand_in = StandIn()
    refresh_all(root=tree, wanted=targets((SHELF,)), cache=cache, generate=stand_in)

    edit_document(tree, lambda document: document["info"].update(version="0.2.0"))
    outcomes = refresh_all(root=tree, wanted=targets((SHELF,)), cache=cache, generate=stand_in)

    assert outcomes == {CLASSES.folder: Outcome.GENERATED, CLIENT.folder: Outcome.GENERATED}
    for target in (CLASSES, CLIENT):
        assert (tree / target.folder / "nested" / "code.py").read_text("utf-8") == "VERSION = '0.2.0'\n"


@pytest.mark.parametrize("damage", [
    lambda folder: (folder / "nested" / "code.py").write_text("VERSION = 'mine'\n", encoding="utf-8"),
    lambda folder: (folder / "nested" / "code.py").unlink(),
    lambda folder: (folder / "added.py").touch(),
    lambda folder: (folder / STAMP_FILE).unlink(),
    lambda folder: (folder / STAMP_FILE).write_text("{", encoding="utf-8"),
])
def test_a_folder_edited_by_hand_is_replaced_from_the_cache(tree: Path, cache: Path, damage) -> None:
    stand_in, folder = StandIn(), tree / CLASSES.folder
    refresh(CLASSES, root=tree, cache=cache, generate=stand_in)
    made = {name: content for name, (content, _) in _state(folder).items()}

    damage(folder)

    assert refresh(CLASSES, root=tree, cache=cache, generate=stand_in) is Outcome.CACHED
    assert {name: content for name, (content, _) in _state(folder).items()} == made
    assert len(stand_in.runs) == 1


def test_another_checkout_is_filled_from_the_cache_and_an_altered_cache_is_not_used(tmp_path: Path, cache: Path) -> None:
    stand_in = StandIn()
    first, second, third = (shelf_tree(tmp_path / name) for name in ("first", "second", "third"))
    refresh(CLASSES, root=first, cache=cache, generate=stand_in)

    assert refresh(CLASSES, root=second, cache=cache, generate=stand_in) is Outcome.CACHED

    (kept,) = cache.glob("*/nested/code.py")
    kept.write_text("VERSION = 'altered'\n", encoding="utf-8")
    assert refresh(CLASSES, root=third, cache=cache, generate=stand_in) is Outcome.GENERATED
    assert (third / CLASSES.folder / "nested" / "code.py").read_text("utf-8") == "VERSION = '0.1.0'\n"


def test_what_determines_each_folder_is_its_specification_its_generators_pins_and_the_script(tree: Path) -> None:
    script = Path(generate_api_code.__file__)

    assert input_files(CLASSES, tree) == [
        tree / SHELF.specification, script, tree / SHELF.class_mapping, SCRIPTS / "class-generator" / "uv.lock"]
    assert input_files(CLIENT, tree) == [tree / SHELF.specification, script, SCRIPTS / "openapi-generator-pins.toml"]
    assert all(path.is_file() for target in (CLASSES, CLIENT) for path in input_files(target, tree))


def test_a_changed_mapping_replaces_the_classes_alone(tree: Path, cache: Path) -> None:
    stand_in = StandIn()
    refresh_all(root=tree, wanted=targets((SHELF,)), cache=cache, generate=stand_in)

    (tree / SHELF.class_mapping).write_text("[classes]\n", encoding="utf-8")

    assert refresh_all(root=tree, wanted=targets((SHELF,)), cache=cache, generate=stand_in) == {
        CLASSES.folder: Outcome.GENERATED, CLIENT.folder: Outcome.CURRENT}


def test_a_run_that_fails_leaves_the_folder_as_it_was(tree: Path, cache: Path) -> None:
    refresh(CLASSES, root=tree, cache=cache, generate=StandIn())
    before = _state(tree / CLASSES.folder)
    edit_document(tree, lambda document: document["info"].update(version="0.2.0"))

    def interrupted(target: Target, root: Path, into: Path) -> None:
        (into / "half.py").touch()
        raise GenerationError("interrupted")

    with pytest.raises(GenerationError):
        refresh(CLASSES, root=tree, cache=cache, generate=interrupted)

    assert _state(tree / CLASSES.folder) == before
    assert not list(tree.rglob("half.py")) and not list(cache.rglob("half.py"))
    assert not [path for path in (tree / SHELF.package).iterdir() if path.name.startswith(".generated-")]


def test_two_builds_at_once_generate_once_and_both_end_with_the_whole_folder(tree: Path, cache: Path) -> None:
    generating, second_is_stale = threading.Event(), threading.Event()
    stand_in = StandIn()

    def slow(target: Target, root: Path, into: Path) -> None:
        # The lock is held for as long as this runs, and the second build has found the
        # folder stale before it ends.
        with open(cache / "lock", "w") as lock, pytest.raises(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        generating.set()
        assert second_is_stale.wait(timeout=10)
        stand_in(target, root, into)

    with ThreadPoolExecutor(max_workers=2) as builds:
        first = builds.submit(refresh, CLASSES, root=tree, cache=cache, generate=slow)
        assert generating.wait(timeout=10)
        second = builds.submit(refresh, CLASSES, root=tree, cache=cache, generate=slow, stale=second_is_stale.set)

        assert first.result(timeout=10) is Outcome.GENERATED
        assert second.result(timeout=10) is Outcome.CURRENT

    assert stand_in.runs == [CLASSES]
    assert is_current(tree / CLASSES.folder, inputs_digest(CLASSES, tree))


def test_a_project_refreshes_its_own_folders_alone(tree: Path, cache: Path) -> None:
    outcomes = refresh_all(root=tree, project=tree / "shelf-client", wanted=targets((SHELF,)), cache=cache, generate=StandIn())

    assert outcomes == {CLIENT.folder: Outcome.GENERATED}
    assert not (tree / CLASSES.folder).exists()


# -- the pinned generators, run ------------------------------------------------------


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A tree whose classes and client the pinned generators wrote. The specification
    tags an operation, which must not divide the client, and holds a boolean to one
    value, which the client must send."""

    need_openapi_generator()
    root = shelf_tree(tmp_path_factory.mktemp("generated"))
    edit_document(root, lambda document: document["components"]["schemas"]["ItemCreate"]["properties"].update(
        due={"type": "string", "format": "date-time"}, agreed={"type": "boolean", "const": True}))
    edit_document(root, lambda document: document["paths"]["/items"]["get"].update(tags=["Items"]))
    refresh_all(root=root, wanted=targets((SHELF,)), cache=tmp_path_factory.mktemp("cache"), generate=generate)
    return root


def _python(root: Path, program: str) -> str:
    done = subprocess.run(
        ["uv", "run", "--no-project", "--with", "httpx", "--with", "pydantic>=2", "--with", "python-dateutil",
         "--with", "typing-extensions", "python", "-c", program],
        env={**os.environ, "PYTHONPATH": f"{root / 'shelf/src'}{os.pathsep}{root / 'shelf-client/src'}"},
        capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_a_second_run_starts_neither_generator(generated: Path, tmp_path: Path) -> None:
    def started(target: Target, root: Path, into: Path) -> None:
        pytest.fail(f"generated {target.folder} again")

    outcomes = refresh_all(root=generated, wanted=targets((SHELF,)), cache=tmp_path, generate=started)

    assert set(outcomes.values()) == {Outcome.CURRENT}


def test_a_mapped_schema_is_imported_and_every_other_is_generated(generated: Path) -> None:
    module = ast.parse((generated / CLASSES.folder / "models.py").read_text("utf-8"))
    imported = {(node.module, alias.name) for node in module.body if isinstance(node, ast.ImportFrom) for alias in node.names}
    classes = {node.name for node in module.body if isinstance(node, ast.ClassDef)}

    assert ("shelf_service.items", "Item") in imported
    assert classes == set(shelf_document()["components"]["schemas"]) - {"Item"}


def test_a_generated_class_converts_nothing_and_keeps_what_it_does_not_name(generated: Path) -> None:
    printed = _python(generated, """
from pydantic import ValidationError
from shelf_service.generated.models import ItemCreate
print(ItemCreate.model_validate({"item": "a", "value": 2**60 + 1, "colour": "red"}).model_dump()["colour"])
print(ItemCreate(item="a", value=2**60 + 1).value == 2**60 + 1)
print(ItemCreate(item="a", value=1, due="2026-01-02T03:04:05Z").model_dump(mode="json")["due"])
for converted in ({"value": "1"}, {"value": 1, "due": 1700000000}):
    try:
        ItemCreate.model_validate({"item": "a", **converted})
    except ValidationError:
        print("refused")
""")

    assert printed.split() == ["red", "True", "2026-01-02T03:04:05Z", "refused", "refused"]


def test_the_client_has_one_class_with_every_operation_in_both_forms(generated: Path) -> None:
    printed = _python(generated, """
import inspect
import shelf_client.generated.api as api
from shelf_client.generated.api.default_api import DefaultApi
print([name for name, value in vars(api).items() if inspect.isclass(value)])
for name, value in vars(DefaultApi).items():
    if not name.startswith("_") and not name.endswith(("_with_http_info", "_without_preload_content")):
        print(name, inspect.iscoroutinefunction(value))
""").splitlines()
    operations = {stated["operationId"] for item in shelf_document()["paths"].values()
                  for stated in item.values() if isinstance(stated, dict)}

    assert printed[0] == "['DefaultApi']"
    assert set(printed[1:]) == ({f"{name} True" for name in operations} | {f"{name}_sync False" for name in operations})


def test_the_clients_two_forms_take_and_give_the_same(generated: Path) -> None:
    printed = _python(generated, """
import inspect
from shelf_client.generated.api.default_api import DefaultApi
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
    operations = {stated["operationId"] for item in shelf_document()["paths"].values()
                  for stated in item.values() if isinstance(stated, dict)}

    assert set(printed) == {f"{name}{kind} True" for name in operations
                            for kind in ("", "_with_http_info", "_without_preload_content")}


def test_the_client_keeps_unknown_fields_and_large_integers_in_both_forms(generated: Path) -> None:
    printed = _python(generated, """
import asyncio, httpx, json
from shelf_client.generated import ApiClient, Configuration, DefaultApi
from shelf_client.generated.models.item_create import ItemCreate
LARGE = 2**60 + 1
def answer(request):
    sent = json.loads(request.content)
    assert (sent["value"], sent["colour"]) == (LARGE, "red"), sent
    return httpx.Response(201, json=sent)
def client():
    api = ApiClient(Configuration(host="https://shelf.invalid"))
    api.rest_client.pool_manager = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return DefaultApi(api)
body = ItemCreate.from_dict({"item": "a", "value": LARGE, "colour": "red"})
for made in (asyncio.run(client().create_item(body)), client().create_item_sync(body)):
    print(made.value == LARGE, made.additional_properties)
""")

    assert printed.splitlines() == ["True {'colour': 'red'}"] * 2


def test_the_client_sends_a_boolean_its_schema_holds_to_one_value(generated: Path) -> None:
    printed = _python(generated, """
from shelf_client.generated.models.item_create import ItemCreate
print(ItemCreate(item="a", value=1, agreed=True).to_dict()["agreed"])
""")

    assert printed.split() == ["True"]


def test_the_client_carries_its_specification(generated: Path) -> None:
    copied = generated / CLIENT.folder / "openapi.json"

    assert copied.read_bytes() == (generated / SHELF.specification).read_bytes()


def test_the_generator_is_handed_no_template(tree: Path, tmp_path: Path) -> None:
    commands: list[list[str]] = []

    def run(command: Sequence[str], directory: Path) -> str:
        commands.append(list(command))
        (directory / "output" / "shelf_client" / "generated").mkdir(parents=True)
        return ""

    generate(CLIENT, tree, tmp_path / "into", run, lambda: Installed(Path("java"), Path("generator.jar")))

    (command,) = commands
    stated = command[command.index("generate") + 1:]
    assert stated[::2] == [
        "--generator-name", "--input-spec", "--output", "--additional-properties", "--global-property"]
    assert stated[1] == "python"


@pytest.mark.parametrize(("project", "target"), [("shelf", CLASSES), ("shelf-client", CLIENT)])
def test_a_wheel_carries_the_generated_files_and_their_stamp(
        generated: Path, tmp_path: Path, project: str, target: Target) -> None:
    # Hatchling reads the ignore file of the repository it finds itself in.
    subprocess.run(["git", "init", "-q", str(generated)], check=True)
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path)], cwd=generated / project, check=True,
                   capture_output=True)
    (wheel,) = tmp_path.glob("*.whl")
    folder = generated / target.folder
    package = folder.parent.name

    held = {name for name in zipfile.ZipFile(wheel).namelist() if name.startswith(f"{package}/generated/")}

    assert held == {f"{package}/generated/{path.relative_to(folder).as_posix()}" for path in folder.rglob("*")
                    if path.is_file() and "__pycache__" not in path.parts}
    assert f"{package}/generated/{STAMP_FILE}" in held


def test_the_command_reports_what_it_could_not_generate(
        tree: Path, cache: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def fail(target: Target, root: Path, into: Path) -> None:
        raise GenerationError("the generator failed")

    assert generate_api_code.main([], root=tree, wanted=targets((SHELF,)), cache=cache, generate=fail) == 1
    assert capsys.readouterr().err == "ERROR: the generator failed\n"
