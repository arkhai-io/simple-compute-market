"""The names the shared relay roles set are reserved from provider options.

A provider's extra variable outranks what a role registers, sets, names as a
loop variable or gives a task, so a provider option with one of those names
would replace the role's own result. Each such name in the four relay roles'
tasks and handlers, and in the client check playbook's tasks, must be reserved.
The scan reads those forms only: Ansible's default loop variable ``item``, role
defaults, play variables and facts a module sets are outside it. The roles are
read as data from the compute family's IaC tree.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from compute_provisioning.relays.variables import RELAY_JOB_RESERVED_VARIABLES

IAC = Path(__file__).resolve().parents[3] / "iac/ansible"
ROLES = ("frp-binary", "relay-client", "relay-proxy", "relay-server")
NESTED = ("block", "rescue", "always")


def _tasks(document):
    for task in document or []:
        yield task
        for key in NESTED:
            yield from _tasks(task.get(key))


def _names(task):
    names = [task["register"]] if "register" in task else []
    for module in ("ansible.builtin.set_fact", "set_fact"):
        names += [name for name in task.get(module) or {} if name != "cacheable"]
    names += list(task.get("vars") or {})
    loop = task.get("loop_control") or {}
    names += [loop[key] for key in ("loop_var", "index_var") if key in loop]
    return names


def _files():
    for role in ROLES:
        for directory in ("tasks", "handlers"):
            yield from sorted((IAC / "roles" / role / directory).rglob("*.yml"))


def _set_names():
    found: dict[str, set[str]] = {}
    for path in _files():
        for task in _tasks(yaml.safe_load(path.read_text())):
            for name in _names(task):
                found.setdefault(name, set()).add(str(path.relative_to(IAC)))
    playbook = IAC / "playbooks/relay-client-check.yaml"
    for play in yaml.safe_load(playbook.read_text()):
        for task in _tasks(play.get("tasks")):
            for name in _names(task):
                found.setdefault(name, set()).add(str(playbook.relative_to(IAC)))
    return found


def test_every_name_the_relay_roles_set_is_reserved():
    found = _set_names()

    assert len(found) > 40
    assert {name: sorted(where) for name, where in found.items()
            if name not in RELAY_JOB_RESERVED_VARIABLES} == {}


def test_the_scan_reads_each_form_a_role_sets_a_name_in():
    names = _names({"register": "a", "ansible.builtin.set_fact": {"b": 1, "cacheable": True}, "set_fact": {"c": 1},
                    "vars": {"d": 1}, "loop_control": {"loop_var": "e", "index_var": "f"}})

    assert names == ["a", "b", "c", "d", "e", "f"]
    assert [task["name"] for task in _tasks([{"name": "1", "block": [{"name": "2"}],
                                             "rescue": [{"name": "3"}], "always": [{"name": "4"}]}])] == [
        "1", "2", "3", "4"]
