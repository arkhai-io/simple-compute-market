"""What a settings file may state, and what is refused of one."""

from __future__ import annotations

from pathlib import Path

import pytest

from openapi_build.settings import Kind, Output, Service, Settings, SettingsError, import_name, load, parse

ROOT = Path("/repository")
COMPARE = '[compare]\nbranch = "main"\nrelease-tags = "v{version}"\n'
ORDERS = '[[services]]\nname = "orders"\nspecification = "orders/openapi.json"\n'


def test_a_file_with_every_key_is_read() -> None:
    text = COMPARE + '[rules]\nmodule = "shop_rules"\n' + ORDERS + """
[services.python-classes]
folder = "orders/classes"
mapping = "orders/classes.toml"
[services.python-client]
folder = "client/generated"
[[test-clients]]
name = "prices"
specification = "prices.json"
[test-clients.python-client]
folder = "tests/prices"
"""

    settings = parse(text, ROOT)

    assert settings == Settings(
        ROOT, "main", "v{version}",
        services=(Service("orders", "orders/openapi.json", (
            Output(Kind.PYTHON_CLASSES, "orders/classes", "orders/classes.toml"),
            Output(Kind.PYTHON_CLIENT, "client/generated"))),),
        test_clients=(Service("prices", "prices.json", (Output(Kind.PYTHON_CLIENT, "tests/prices"),)),),
        rules_module="shop_rules")
    assert settings.generated_folders() == [
        ROOT / "orders/classes", ROOT / "client/generated", ROOT / "tests/prices"]


def test_a_service_may_want_no_output_and_a_repository_no_rules() -> None:
    settings = parse(COMPARE + ORDERS, ROOT)

    assert settings.services == (Service("orders", "orders/openapi.json"),)
    assert settings.rules_module is None
    assert settings.generated_folders() == []


@pytest.mark.parametrize(("text", "says"), [
    (COMPARE + ORDERS + '[services.ruby-client]\nfolder = "x"\n', "services orders states ruby-client, which this version"),
    (COMPARE + ORDERS + 'language = "ruby"\n', "services orders states language, which this version"),
    (COMPARE + ORDERS + '[services.python-client]\nfolder = "x"\nmapping = "y"\n',
     "services orders: python-client states mapping, which this version"),
    (COMPARE + '[[test-clients]]\nname = "prices"\nspecification = "x"\n[test-clients.python-classes]\nfolder = "x"\n',
     "test-clients prices states python-classes, which this version"),
    (COMPARE + "[generate]\n", "the file states generate, which this version"),
    (COMPARE + 'remote = "origin"\n', "compare states remote, which this version"),
    (COMPARE + '[rules]\nmodule = "a"\npath = "b"\n', "rules states path, which this version"),
])
def test_what_the_tool_does_not_know_is_refused_by_name(text: str, says: str) -> None:
    with pytest.raises(SettingsError) as refused:
        parse(text, ROOT)

    assert str(refused.value).startswith(says)


@pytest.mark.parametrize(("text", "says"), [
    (COMPARE + '[[services]]\nname = "orders"\n', "services orders states no specification"),
    (COMPARE + '[[services]]\nspecification = "x"\n', "a table of [[services]] states no name"),
    (COMPARE + ORDERS + "[services.python-classes]\n", "services orders: python-classes states no folder"),
    (COMPARE + '[[test-clients]]\nname = "prices"\nspecification = "x"\n', "test-clients prices states no python-client"),
    (COMPARE + ORDERS + '[[test-clients]]\nname = "prices"\nspecification = "x"\n[services.python-client]\nfolder = "y"\n',
     "test-clients prices states no python-client"),
    (COMPARE + ORDERS + "python-client = true\n", "services orders states python-client, which is not a table"),
    (COMPARE + '[services]\nname = "orders"\n', "services is not an array of tables"),
    (COMPARE + 'services = ["orders"]\n', "compare states services, which this version"),
    ('services = ["orders"]\n' + COMPARE, "services holds 'orders', which is not a table"),
    (COMPARE + "[rules]\n", "rules states no module"),
    (COMPARE.replace('"main"', "3"), "compare states branch as 3, which is not text"),
    (ORDERS, "compare states no release-tags"),
    ('[compare]\nrelease-tags = "v{version}"\n', "compare states no branch"),
    (COMPARE.replace("{version}", "1"), "compare states release-tags as 'v1', which does not hold {version} once"),
    ("[compare", "is not TOML: "),
])
def test_what_is_missing_or_malformed_is_refused(text: str, says: str) -> None:
    with pytest.raises(SettingsError) as refused:
        parse(text, ROOT)

    assert str(refused.value).startswith(says)


CLASSES = '[services.python-classes]\nfolder = "{}"\n'


@pytest.mark.parametrize(("folder", "holds"), [
    (".", "the settings file"), ("..", "the settings file"), ("orders/..", "the settings file"),
    ("orders", "orders/openapi.json"), ("./orders/", "orders/openapi.json"), ("maps", "maps/classes.toml"),
])
def test_an_output_that_would_replace_a_file_the_settings_name_is_refused(folder: str, holds: str) -> None:
    text = COMPARE + ORDERS + CLASSES.format(folder) + 'mapping = "maps/classes.toml"\n'

    with pytest.raises(SettingsError) as refused:
        parse(text, ROOT)

    assert str(refused.value) == (
        f"orders: python-classes states the folder {folder}, which holds {holds} and is replaced whole")


@pytest.mark.parametrize("folder", ["made/classes", "made", "made/classes/client", "made/../made/classes"])
def test_two_outputs_in_one_folder_or_one_within_the_other_are_refused(folder: str) -> None:
    text = COMPARE + ORDERS + CLASSES.format("made/classes") + f'[services.python-client]\nfolder = "{folder}"\n'

    with pytest.raises(SettingsError, match="orders: python-client and orders: python-classes state one folder"):
        parse(text, ROOT)


@pytest.mark.parametrize("folder", ["clients/orders-client", "clients/2orders", "clients/import"])
def test_an_output_in_a_folder_that_no_module_is_imported_by_is_refused(folder: str) -> None:
    with pytest.raises(SettingsError, match=f"the folder {folder}, whose name no Python package can have"):
        parse(COMPARE + ORDERS + CLASSES.format(folder), ROOT)


def test_an_output_may_stand_beside_a_specification_and_another_output() -> None:
    text = COMPARE + ORDERS + CLASSES.format("orders/generated") + '[services.python-client]\nfolder = "orders/generated2"\n'

    assert len(parse(text, ROOT).generated_folders()) == 2


def test_a_refusal_names_the_file_and_an_absent_file_is_one(tmp_path: Path) -> None:
    (tmp_path / "mine.toml").write_text(ORDERS, encoding="utf-8")

    with pytest.raises(SettingsError, match=r"mine\.toml: compare states no release-tags"):
        load(tmp_path / "mine.toml")
    with pytest.raises(SettingsError, match=r"openapi-build\.toml cannot be read"):
        load(tmp_path / "openapi-build.toml")


@pytest.mark.parametrize(("folder", "packages", "name"), [
    ("tests/shelf_client/generated", ["tests/shelf_client"], "shelf_client.generated"),
    ("tests/shelf_client/generated", ["tests", "tests/shelf_client"], "tests.shelf_client.generated"),
    ("orders/src/orders/api/generated", ["orders/src/orders/api", "orders/src/orders"], "orders.api.generated"),
    ("orders/src/orders/api/generated", ["orders/src/orders"], "generated"),
    ("generated", [], "generated"),
    ("orders/generated", [".", "orders"], "orders.generated"),
])
def test_an_import_path_goes_up_through_the_folders_that_are_packages(
        tmp_path: Path, folder: str, packages: list[str], name: str) -> None:
    for package in packages:
        (tmp_path / package).mkdir(parents=True, exist_ok=True)
        (tmp_path / package / "__init__.py").touch()

    assert import_name(tmp_path, folder) == name
