"""Print the bind port of an installed frps configuration, and nothing else.

Usage: bind_port.py CONFIG

The configuration holds the relay's admission token, so only the port is
printed. Exactly one top-level ``bindPort`` must be written as an integer;
anything else ends the run, since the port frps listens on is then unknown.
"""

import re
import sys
from pathlib import Path


def bind_port(text):
    top = re.split(r"^\s*\[", text, maxsplit=1, flags=re.M)[0]
    lines = re.findall(r"^\s*bindPort\s*=(.*)$", top, flags=re.M)
    if len(lines) != 1 or not re.fullmatch(r"\s*[0-9]{1,5}\s*", lines[0]):
        raise ValueError("no single bindPort")
    port = int(lines[0])
    if not 0 < port <= 65535:
        raise ValueError("no single bindPort")
    return port


if __name__ == "__main__":
    try:
        print(bind_port(Path(sys.argv[1]).read_text()))
    except (OSError, ValueError):
        raise SystemExit("the bind port cannot be read")
