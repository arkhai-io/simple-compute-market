"""The commands: `render` writes each source's export beside it, and `check` reports
each export that is not what its source draws.

Each exits 0 with one line beginning `OK:` on stdout, or 1 with every problem on
stderr, one to a line beginning `REFUSED:`. A run that refuses writes nothing.
`graph` prints the graph one source's data states, as JSON, and refuses as they do.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from drawio_svg.render import Refused, graph, render

EXPORT_SUFFIX = ".svg"


def export_of(source: Path) -> Path:
    """The export's path: the source's, with its last suffix replaced."""
    return source.with_suffix(EXPORT_SUFFIX)


def _drawn(sources: Sequence[Path]) -> tuple[dict[Path, str], list[str]]:
    """Each source's drawing, and the problems of those that have none."""
    drawn: dict[Path, str] = {}
    problems: list[str] = []
    for source in sources:
        try:
            drawn[source] = render(source.read_bytes())
        except OSError as error:
            problems.append(f"{source}: unreadable: {error.strerror}")
        except Refused as refused:
            problems.extend(f"{source}: {refusal}" for refusal in refused.refusals)
    return drawn, problems


def _report(problems: list[str], done: str) -> int:
    if problems:
        for problem in problems:
            print(f"REFUSED: {problem}", file=sys.stderr)
        return 1
    print(f"OK: {done}")
    return 0


def render_command(sources: Sequence[Path]) -> int:
    drawn, problems = _drawn(sources)
    if not problems:
        for source, drawing in drawn.items():
            export_of(source).write_text(drawing, encoding="utf-8")
    return _report(problems, f"rendered {len(drawn)} export(s) beside their sources")


def check_command(sources: Sequence[Path]) -> int:
    drawn, problems = _drawn(sources)
    for source, drawing in drawn.items():
        export = export_of(source)
        if not export.is_file():
            problems.append(f"{export}: missing: its source has no export beside it")
        elif export.read_bytes() != drawing.encode("utf-8"):
            problems.append(f"{export}: differs: it is not what its source draws; render it again")
    return _report(problems, f"{len(drawn)} export(s) are what their sources draw")


def graph_command(source: Path) -> int:
    """Print the graph a source's data states, as JSON."""
    try:
        stated = graph(source.read_bytes())
    except OSError as error:
        return _report([f"{source}: unreadable: {error.strerror}"], "")
    except Refused as refused:
        return _report([f"{source}: {refusal}" for refusal in refused.refusals], "")
    json.dump({"boxes": {box: list(lines) for box, lines in stated.boxes.items()},
               "edges": [{"from": edge.start, "to": edge.end, "lines": list(edge.lines)}
                         for edge in stated.edges]},
              sys.stdout, indent=2, ensure_ascii=False)
    print()
    return 0


def main(arguments: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="drawio_svg", description="Render draw.io sources to their SVG exports.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, summary in (("render", "write each source's export beside it"),
                          ("check", "fail where an export is not what its source draws")):
        command = commands.add_parser(name, help=summary)
        command.add_argument("sources", nargs="+", type=Path, metavar="SOURCE")
    stated = commands.add_parser("graph", help="print the graph a source's data states, as JSON")
    stated.add_argument("source", type=Path, metavar="SOURCE")
    parsed = parser.parse_args(arguments)
    if parsed.command == "graph":
        return graph_command(parsed.source)
    run = render_command if parsed.command == "render" else check_command
    return run(parsed.sources)
