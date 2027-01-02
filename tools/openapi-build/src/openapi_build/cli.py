"""The command line, `openapi-build`."""

from __future__ import annotations

import argparse
import http.client
import sys
import tarfile
from collections.abc import Sequence
from pathlib import Path

from openapi_build import openapi_generator, rules
from openapi_build.compare import compare
from openapi_build.errors import Refused
from openapi_build.generate import generate
from openapi_build.report import Report
from openapi_build.settings import SETTINGS_FILE, Settings, load
from openapi_build.typescript import compile_typescript


def _parser() -> argparse.ArgumentParser:
    settings = argparse.ArgumentParser(add_help=False)
    settings.add_argument("--settings", type=Path, default=Path(SETTINGS_FILE),
                          help="the settings file (default: %(default)s in the working directory)")
    parser = argparse.ArgumentParser(prog="openapi-build", description="Build from a repository's OpenAPI specifications.")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, says: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, parents=[settings], help=says, description=says)

    command("check", "Refuse a specification that is invalid, or that no client can be made from.")
    command("generate", "Make the generated folders current with their specifications.").add_argument(
        "--within", type=Path, metavar="FOLDER", help="only the generated folders beneath this one")
    command("compare", "Refuse an incompatible difference without the version it takes.").add_argument(
        "--base", metavar="BRANCH", help="the branch the change lands on (default: the settings')")
    command("compile-typescript", "Refuse a specification whose TypeScript client does not compile.")
    command("install", "Fetch and verify the OpenAPI Generator and its Java runtime.")
    return parser


def _install() -> Report:
    _, made = openapi_generator.ensure_installed()
    release = openapi_generator.read_pins().release
    return Report(done=f"{release} {'was installed' if made else 'is already installed'}.")


def _run(arguments: argparse.Namespace, settings: Settings) -> Report:
    match arguments.command:
        case "check":
            # Imported here: it alone needs a third-party library, which a machine that
            # only generates has not got.
            from openapi_build.check import check

            return check(settings, rules.load(settings.rules_module))
        case "generate":
            return generate(settings, within=arguments.within)
        case "compare":
            return compare(settings, arguments.base or settings.branch, rules.load(settings.rules_module))
        case "compile-typescript":
            return compile_typescript(settings)
        case _:
            return _install()


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command, and print what it reports: what it did on standard output, and each
    note and refusal on standard error."""

    arguments = _parser().parse_args(argv)
    try:
        report = _run(arguments, load(arguments.settings))
    except (Refused, OSError, ValueError, http.client.HTTPException, tarfile.TarError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for note in report.notes:
        print(note, file=sys.stderr)
    for refusal in report.refusals:
        print(f"ERROR: {refusal}", file=sys.stderr)
    if report.refusals:
        return 1
    print(f"OK: {report.done}")
    return 0
