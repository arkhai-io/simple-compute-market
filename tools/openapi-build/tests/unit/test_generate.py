"""A generated folder is replaced whole when an input or one of its files changed, and
otherwise left alone."""

from __future__ import annotations

import fcntl
import json
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from openapi_build import openapi_generator, writers
from openapi_build.errors import Refused
from openapi_build.generate import STAMP_FILE, Outcome, generate, inputs_digest, is_current, refresh
from openapi_build.programs import ProgramFailed
from openapi_build.settings import Output, Service, Settings
from tests.fixtures.orders import (
    CLASSES,
    CLIENT,
    MAPPING,
    SPECIFICATION,
    TEST_CLIENT,
    edit_specification,
    orders_repository,
    orders_service,
)

CODE = Path("nested") / "code.py"


class StandIn:
    """A generator that writes the specification's version, counting its runs."""

    def __init__(self) -> None:
        self.runs: list[str] = []

    def __call__(self, root: Path, service: Service, output: Output, into: Path) -> None:
        self.runs.append(output.folder)
        document = json.loads((root / service.specification).read_bytes())
        (into / CODE).parent.mkdir()
        (into / CODE).write_text(f"VERSION = {document['info']['version']!r}\n", encoding="utf-8")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return orders_repository(tmp_path / "repository")


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    return tmp_path / "cache"


def _refresh_classes(settings: Settings, cache: Path, write: StandIn, **more: Callable[[], None]) -> Outcome:
    service = orders_service(settings)
    return refresh(settings.root, service, service.outputs[0], cache=cache, write=write, **more)


def _state(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {path.relative_to(folder).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in folder.rglob("*") if path.is_file()}


def _contents(folder: Path) -> dict[str, bytes]:
    return {name: content for name, (content, _) in _state(folder).items()}


def test_every_folder_of_a_service_and_of_a_test_client_is_generated(settings: Settings, cache: Path) -> None:
    write = StandIn()

    report = generate(settings, cache=cache, write=write)

    assert write.runs == [CLASSES, CLIENT, TEST_CLIENT]
    assert report.done == "3 generated folders are current."
    assert report.notes == [f"{folder} was generated" for folder in (CLASSES, CLIENT, TEST_CLIENT)]
    assert report.refusals == ()


def test_nothing_runs_and_nothing_is_written_when_nothing_changed(settings: Settings, cache: Path) -> None:
    write = StandIn()
    assert _refresh_classes(settings, cache, write) is Outcome.GENERATED
    before = _state(settings.root)
    # Python writes its bytecode beside the modules it imports.
    bytecode = settings.root / CLASSES / "nested" / "__pycache__" / "code.pyc"
    bytecode.parent.mkdir()
    bytecode.touch()

    assert _refresh_classes(settings, cache, write) is Outcome.CURRENT

    after = _state(settings.root)
    assert {name: after[name] for name in before} == before
    assert write.runs == [CLASSES]


def test_a_changed_specification_replaces_its_classes_and_its_client(settings: Settings, cache: Path) -> None:
    write = StandIn()
    generate(settings, cache=cache, write=write)

    edit_specification(settings.root, lambda document: None, "0.4.0")

    assert generate(settings, cache=cache, write=write).notes == [f"{CLASSES} was generated", f"{CLIENT} was generated"]
    for folder in (CLASSES, CLIENT):
        assert (settings.root / folder / CODE).read_text("utf-8") == "VERSION = '0.4.0'\n"


@pytest.mark.parametrize("damage", [
    lambda folder: (folder / CODE).write_text("VERSION = 'mine'\n", encoding="utf-8"),
    lambda folder: (folder / CODE).unlink(),
    lambda folder: (folder / "added.py").touch(),
    lambda folder: (folder / STAMP_FILE).unlink(),
    lambda folder: (folder / STAMP_FILE).write_text("{", encoding="utf-8"),
], ids=["edited", "deleted", "added", "no stamp", "a broken stamp"])
def test_a_folder_edited_by_hand_is_replaced_whole_from_the_cache(
        settings: Settings, cache: Path, damage: Callable[[Path], object]) -> None:
    write, folder = StandIn(), settings.root / CLASSES
    _refresh_classes(settings, cache, write)
    made = _contents(folder)

    damage(folder)

    assert _refresh_classes(settings, cache, write) is Outcome.CACHED
    assert _contents(folder) == made
    assert len(write.runs) == 1


def test_another_checkout_is_filled_from_the_cache_and_an_altered_cache_is_not_used(
        tmp_path: Path, cache: Path) -> None:
    write = StandIn()
    first, second, third = (orders_repository(tmp_path / name) for name in ("first", "second", "third"))
    _refresh_classes(first, cache, write)

    assert _refresh_classes(second, cache, write) is Outcome.CACHED

    (kept,) = cache.glob("*/nested/code.py")
    kept.write_text("VERSION = 'altered'\n", encoding="utf-8")
    assert _refresh_classes(third, cache, write) is Outcome.GENERATED
    assert (third.root / CLASSES / CODE).read_text("utf-8") == "VERSION = '0.3.0'\n"


def test_what_determines_each_folder_is_its_specification_its_generator_and_what_runs_it(settings: Settings) -> None:
    service = orders_service(settings)
    classes, client = service.outputs
    package = Path(writers.__file__).parent

    assert writers.input_files(settings.root, service, classes) == [
        settings.root / SPECIFICATION, package / "writers.py", package / "programs.py",
        package / "documents.py", settings.root / MAPPING, package / "class_generator" / "pyproject.toml",
        package / "class_generator" / "uv.lock"]
    assert writers.input_files(settings.root, service, client) == [
        settings.root / SPECIFICATION, package / "writers.py", package / "programs.py",
        package / "documents.py", package / "openapi_generator.py", openapi_generator.PINS_FILE]


@pytest.mark.parametrize("output", [0, 1])
def test_a_changed_byte_of_any_input_is_another_digest(
        settings: Settings, tmp_path: Path, output: int) -> None:
    """The tool's own files are inputs too, so each is changed in a copy of them."""

    service = orders_service(settings)
    wanted = service.outputs[output]
    copies = []
    for path in writers.input_files(settings.root, service, wanted):
        copies.append(tmp_path / "copies" / path.name)
        copies[-1].parent.mkdir(exist_ok=True)
        copies[-1].write_bytes(path.read_bytes())
    digests = [inputs_digest(settings.root, service, wanted, lambda *_: copies)]

    for copy in copies:
        copy.write_bytes(copy.read_bytes() + b"\n")
        digests.append(inputs_digest(settings.root, service, wanted, lambda *_: copies))

    assert len(set(digests)) == len(copies) + 1


def test_inputs_of_one_name_are_told_apart(settings: Settings, tmp_path: Path) -> None:
    service, files = orders_service(settings), []
    for folder in ("one", "two"):
        files.append(tmp_path / folder / "openapi.json")
        files[-1].parent.mkdir()
        files[-1].write_text(folder, encoding="utf-8")
    before = inputs_digest(settings.root, service, service.outputs[0], lambda *_: files)

    files[0].write_text("changed", encoding="utf-8")

    assert inputs_digest(settings.root, service, service.outputs[0], lambda *_: files) != before


def test_a_changed_mapping_replaces_the_classes_alone(settings: Settings, cache: Path) -> None:
    write = StandIn()
    generate(settings, cache=cache, write=write)

    (settings.root / MAPPING).write_text("[classes]\n", encoding="utf-8")

    assert generate(settings, cache=cache, write=write).notes == [f"{CLASSES} was generated"]


def test_a_run_that_fails_leaves_the_folder_as_it_was(settings: Settings, cache: Path) -> None:
    _refresh_classes(settings, cache, StandIn())
    before = _state(settings.root / CLASSES)
    edit_specification(settings.root, lambda document: None, "0.4.0")

    def failing(root: Path, service: Service, output: Output, into: Path) -> None:
        (into / "half.py").touch()
        raise ProgramFailed("the generator failed")

    with pytest.raises(Refused, match=rf"orders \({SPECIFICATION}\): the generator failed"):
        generate(settings, cache=cache, write=failing)

    assert _state(settings.root / CLASSES) == before
    assert not [*settings.root.rglob("half.py"), *cache.rglob("half.py"), *settings.root.rglob(".generated-*")]


def test_an_input_that_is_not_there_is_named(settings: Settings, cache: Path) -> None:
    (settings.root / SPECIFICATION).unlink()

    with pytest.raises(Refused, match=rf"orders \({SPECIFICATION}\): .*{SPECIFICATION} does not exist"):
        generate(settings, cache=cache, write=StandIn())


def test_two_runs_at_once_generate_once_and_both_end_with_the_whole_folder(settings: Settings, cache: Path) -> None:
    generating, second_is_stale = threading.Event(), threading.Event()
    write = StandIn()

    class Slow(StandIn):
        def __call__(self, root: Path, service: Service, output: Output, into: Path) -> None:
            # The lock is held for as long as this runs, and the second run has found the
            # folder stale before it ends.
            with open(cache / "lock", "w") as lock, pytest.raises(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            generating.set()
            assert second_is_stale.wait(timeout=10)
            write(root, service, output, into)

    with ThreadPoolExecutor(max_workers=2) as runs:
        first = runs.submit(_refresh_classes, settings, cache, Slow())
        assert generating.wait(timeout=10)
        second = runs.submit(_refresh_classes, settings, cache, Slow(), stale=second_is_stale.set)

        assert first.result(timeout=10) is Outcome.GENERATED
        assert second.result(timeout=10) is Outcome.CURRENT

    service = orders_service(settings)
    assert write.runs == [CLASSES]
    assert is_current(settings.root / CLASSES, inputs_digest(settings.root, service, service.outputs[0]))


@pytest.mark.parametrize(("within", "folders"), [
    ("services", [CLASSES]), ("clients/orders/src", [CLIENT]), (CLIENT, [CLIENT]), ("clients", [CLIENT, TEST_CLIENT]),
    ("elsewhere", []),
])
def test_a_run_within_a_folder_refreshes_what_is_beneath_it_alone(
        settings: Settings, cache: Path, within: str, folders: list[str]) -> None:
    write = StandIn()

    generate(settings, within=settings.root / within, cache=cache, write=write)

    assert write.runs == folders
    assert {folder for folder in (CLASSES, CLIENT, TEST_CLIENT) if (settings.root / folder).exists()} == set(folders)
