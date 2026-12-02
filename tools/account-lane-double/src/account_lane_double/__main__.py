"""Serve the double over HTTPS: ``python -m account_lane_double``."""

from __future__ import annotations

import logging
import os

import uvicorn

from account_lane_double.app import create_app
from account_lane_double.fixture import load_fixture
from account_lane_double.settings import Settings, install_time_source


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_environment(os.environ)
    source = install_time_source(settings)
    app = create_app(load_fixture(settings.fixture_file), source=source)
    # The account service contract serves its metadata and every endpoint over
    # https, so the double serves HTTPS only, under the lane CA its callers trust.
    uvicorn.run(app, host=settings.host, port=settings.port,
                ssl_certfile=str(settings.certificate_file),
                ssl_keyfile=str(settings.key_file))


if __name__ == "__main__":
    main()
