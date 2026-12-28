"""Preserve proxy blocks while maintaining one root-only client baseline."""

import json
import os
from pathlib import Path
import re
import secrets
import sys

#: Beside the baseline, the record that a restart of the client is owed.
PENDING_SUFFIX = ".restart-pending"
PASSWORD = re.compile(r'^webServer.password = "([a-f0-9]+)"$', re.M)


def split(original):
    """The configuration's baseline and its proxy blocks, in that order."""
    # TOML dotted keys must stay above array tables, or they become proxy fields.
    boundary = original.find("[[proxies]]")
    if boundary < 0:
        return original, ""
    # Keep the marker with its proxy, rather than inserting inside its block.
    marker = original.rfind("# BEGIN ", 0, boundary)
    boundary = marker if marker >= 0 else boundary
    return original[:boundary], original[boundary:]


def fields(values, password):
    """Every top-level field the baseline holds, in the order prepare writes them."""
    # The service records a relay address trimmed and lowercased, and a grant
    # passes that spelling.
    values = {**values, "serverAddr": values["serverAddr"].strip().lower()}
    return {
        **values,
        "auth.method": "token",
        "transport.tls.enable": True,
        "webServer.addr": "127.0.0.1",
        "webServer.user": "admin",
        "webServer.password": password,
        "log.to": "/var/log/frp/frpc-buyers.log",
        "log.level": "info",
        "log.maxDays": 30,
    }


def line(key, value):
    return key + " = " + json.dumps(value, ensure_ascii=False)


def pattern(key):
    return r"^" + re.escape(key) + r"\s*=.*$"


def prepare(path, values):
    original = path.read_text() if path.exists() else ""
    password = PASSWORD.search(original)
    baseline, proxies = split(original)
    for key, value in fields(values, password.group(1) if password else secrets.token_hex(32)).items():
        if re.search(pattern(key), baseline, re.M):
            baseline = re.sub(pattern(key), lambda match: line(key, value), baseline, flags=re.M)
        else:
            baseline += line(key, value) + "\n"
    updated = baseline + proxies
    # Open with a restrictive mode before writing any credential bytes.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        if updated != original:
            with os.fdopen(descriptor, "w") as stream:
                descriptor = None
                stream.write(updated)
                stream.truncate()
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return updated != original


def check(path, values):
    """The baseline fields prepare would rewrite for these values, by name.

    Reads only: an empty list means prepare would leave the file as it is, and
    None that there is no file. A field is named, never its value, since the
    values include the relay's admission token. The admin password differs only
    when prepare would generate a new one.
    """
    if not path.exists():
        return None
    original = path.read_text()
    baseline, _ = split(original)
    password = PASSWORD.search(original)
    differing = []
    for key, value in fields(values, password.group(1) if password else None).items():
        found = re.findall(pattern(key), baseline, re.M)
        if not found or value is None or any(text != line(key, value) for text in found):
            differing.append(key)
    return differing


def relay(path):
    """The relay the installed baseline dials: its address and port, never its token."""
    baseline, _ = split(path.read_text())
    result = {}
    for key in ("serverAddr", "serverPort"):
        match = re.search(r"^" + re.escape(key) + r"\s*=\s*(.+)$", baseline, re.M)
        if match is None:
            raise ValueError("Client baseline names no relay " + key)
        result[key] = json.loads(match.group(1))
    if not isinstance(result["serverAddr"], str) or not result["serverAddr"]:
        raise ValueError("Client baseline relay address is invalid")
    if isinstance(result["serverPort"], bool) or not isinstance(result["serverPort"], int) \
            or not 0 < result["serverPort"] <= 65535:
        raise ValueError("Client baseline relay port is invalid")
    return result


def pending_path(path):
    return path.with_name(path.name + PENDING_SUFFIX)


def unique_keys(pairs):
    """A JSON object's pairs as a dict, refusing a repeated key."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Client pending-restart record is invalid")
    return result


def pending_endpoints(path):
    """The relays the client may still dial while a restart of it is pending.

    Empty when nothing is pending or no baseline existed when it was recorded.
    A record that is not exactly what ``mark`` writes is refused, so a damaged
    one never narrows what a maintenance window has to prove.
    """
    record = pending_path(path)
    if not record.exists():
        return []
    value = json.loads(record.read_text(), object_pairs_hook=unique_keys)
    if not (isinstance(value, dict) and set(value) == {"version", "endpoints"}
            and type(value["version"]) is int and value["version"] == 1
            and isinstance(value["endpoints"], list)):
        raise ValueError("Client pending-restart record is invalid")
    for entry in value["endpoints"]:
        if not (isinstance(entry, dict) and set(entry) == {"serverAddr", "serverPort"}
                and isinstance(entry["serverAddr"], str) and entry["serverAddr"]
                and type(entry["serverPort"]) is int and 0 < entry["serverPort"] <= 65535):
            raise ValueError("Client pending-restart record is invalid")
    return value["endpoints"]


def dialled(path):
    """Every relay the running client may dial: the baseline's, then any other
    a pending restart records."""
    current = relay(path)
    return [current] + [entry for entry in pending_endpoints(path) if entry != current]


def mark(path):
    """Record that a restart is pending, keeping every endpoint recorded before
    and adding the baseline's, written before the baseline changes. The record
    holds relay addresses and ports only."""
    endpoints = pending_endpoints(path)
    if path.exists():
        current = relay(path)
        if current not in endpoints:
            endpoints = endpoints + [current]
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = path.with_name(path.name + PENDING_SUFFIX + ".new")
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(json.dumps({"version": 1, "endpoints": endpoints}) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(staged, pending_path(path))


def credentials(path):
    text = path.read_text()
    result = {}
    for key in ("webServer.password", "webServer.port"):
        match = re.search(r"^" + re.escape(key) + r"\s*=\s*(.+)$", text, re.M)
        if match is None:
            raise ValueError("Client admin configuration is incomplete")
        result[key] = json.loads(match.group(1))
    if not re.fullmatch(r"[a-f0-9]{64}", result["webServer.password"]):
        raise ValueError("Client admin password is invalid")
    if not 0 < result["webServer.port"] < 1024:
        raise ValueError("Client admin port is not privileged")
    return result


if __name__ == "__main__":
    action, filename = sys.argv[1:]
    config = Path(filename)
    if action == "prepare":
        print("changed" if prepare(config, json.load(sys.stdin)) else "unchanged")
    elif action == "check":
        differing = check(config, json.load(sys.stdin))
        print("absent" if differing is None else ", ".join(differing) or "match")
    elif action == "dialled":
        print(json.dumps(dialled(config)))
    elif action == "mark":
        mark(config)
    elif action == "credentials":
        print(json.dumps(credentials(config)))
    else:
        raise ValueError("Unknown client configuration action")
