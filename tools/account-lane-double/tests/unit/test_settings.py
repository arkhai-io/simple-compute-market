"""Where the double reads its fixture, TLS material, port and time source from."""

from __future__ import annotations

from pathlib import Path

import pytest
from injected_time import InvalidTimeSource

from account_lane_double.settings import IMAGE_ROOT, Settings


def test_the_image_paths_wall_time_and_port_8443_are_the_defaults() -> None:
    settings = Settings.from_environment({})

    assert settings.fixture_file == IMAGE_ROOT / "fixtures" / "service.toml"
    assert (settings.certificate_file, settings.key_file) == (
        IMAGE_ROOT / "tls" / "double.pem", IMAGE_ROOT / "tls" / "double.key.pem")
    assert (settings.port, settings.time_source) == (8443, "wall")


def test_the_environment_moves_the_files_the_port_and_the_time_source() -> None:
    settings = Settings.from_environment({
        "ACCOUNT_LANE_DOUBLE_FIXTURES": "/f", "ACCOUNT_LANE_DOUBLE_TLS": "/t",
        "ACCOUNT_LANE_DOUBLE_PORT": "9443", "ACCOUNT_LANE_DOUBLE_TIME_SOURCE": "injected"})

    assert (settings.fixtures, settings.tls, settings.port, settings.time_source) == (
        Path("/f"), Path("/t"), 9443, "injected")


@pytest.mark.parametrize("port", ["0", "65536", "http"])
def test_a_port_that_is_no_tcp_port_refuses_startup(port: str) -> None:
    with pytest.raises(ValueError, match="ACCOUNT_LANE_DOUBLE_PORT"):
        Settings.from_environment({"ACCOUNT_LANE_DOUBLE_PORT": port})


def test_an_unknown_time_source_refuses_startup_naming_the_setting() -> None:
    with pytest.raises(InvalidTimeSource, match="ACCOUNT_LANE_DOUBLE_TIME_SOURCE"):
        Settings.from_environment({"ACCOUNT_LANE_DOUBLE_TIME_SOURCE": "lane"})
