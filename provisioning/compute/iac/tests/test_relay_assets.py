"""Static role contracts supplement execution tests; they prove asset structure."""

from pathlib import Path
import re
import tomllib

import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "ansible/roles"


def tasks(role, name="main"):
    return yaml.safe_load((ROLES / role / "tasks" / (name + ".yml")).read_text())


def flatten(document):
    for task in document:
        yield task
        for key in ("block", "rescue", "always"):
            yield from flatten(task.get(key, []))


def leaves(role, name="main"):
    """A task file's tasks, those inside blocks included, each with the no_log
    its blocks give it; the blocks themselves are left out."""
    def walk(document, inherited):
        for task in document:
            if "block" in task:
                suppressed = {**inherited, **{key: task[key] for key in ("no_log",) if key in task}}
                for key in ("block", "rescue", "always"):
                    yield from walk(task.get(key, []), suppressed)
            else:
                yield {**inherited, **task}

    return list(walk(tasks(role, name), {}))


def test_roles_have_named_parseable_tasks():
    for role in ("frp-binary", "relay-client", "relay-proxy", "relay-server"):
        for path in (ROLES / role / "tasks").glob("*.yml"):
            for task in flatten(yaml.safe_load(path.read_text())):
                assert isinstance(task, dict) and task.get("name"), path


def test_the_parse_only_playbook_reaches_every_family_task_file():
    """A syntax check follows static imports only, so each task file is imported
    by the parse-only playbook or statically by a file that is."""
    playbook = yaml.safe_load((ROOT / "ansible/playbooks/relay-task-files.yaml").read_text())
    pending = [(role["name"], role.get("tasks_from", "main")) for role in
               (task.get("ansible.builtin.import_role") for task in playbook[0]["tasks"]) if role]
    reached = set()
    while pending:
        role, name = pending.pop()
        if (role, name) in reached:
            continue
        reached.add((role, name))
        pending += [(role, task["ansible.builtin.import_tasks"].removesuffix(".yml"))
                    for task in flatten(tasks(role, name)) if "ansible.builtin.import_tasks" in task]
    every = {(role, path.stem) for role in ("frp-binary", "relay-client", "relay-proxy", "relay-server")
             for path in (ROLES / role / "tasks").glob("*.yml")}
    assert every - reached == set()


def test_the_role_pins_and_the_admission_plugin_pins_agree():
    pins = yaml.safe_load((ROLES / "frp-binary/files/frp-pins.yml").read_text())
    tool = ROOT.parents[2] / "tools/frp-grant-admission"
    plugin = tomllib.loads((tool / "frp-pins.toml").read_text())
    assert pins["version"] == plugin["version"] == "0.61.1"
    assert set(pins["archives"]) == set(plugin["archives"]) == {"linux_amd64", "linux_arm64"}
    for platform, archive in pins["archives"].items():
        assert set(archive) == {"url", "sha256", "binaries"}, platform
        assert {key: archive[key] for key in ("url", "sha256")} == plugin["archives"][platform]
        assert archive["url"] == (
            f"https://github.com/fatedier/frp/releases/download/v{pins['version']}/"
            f"frp_{pins['version']}_{platform}.tar.gz"
        )
        assert set(archive["binaries"]) == {"frpc", "frps"}, platform
        for digest in (archive["sha256"], *archive["binaries"].values()):
            assert re.fullmatch("[0-9a-f]{64}", digest), platform
    # The tool's README shows the whole pins file as its example.
    readme = (tool / "README.md").read_text()
    section = readme.split("## The frp it is tested against", 1)[1]
    example = section.split("```toml\n", 1)[1].split("```", 1)[0]
    assert tomllib.loads(example) == plugin


def test_the_role_takes_no_pin_from_a_variable():
    defaults = yaml.safe_load((ROLES / "frp-binary/defaults/main.yml").read_text())
    assert defaults == {"frp_install_root": "/usr/local/lib/frp"}
    assert not (ROLES / "frp-binary/vars").exists()


def test_secret_bearing_tasks_are_suppressed():
    names = {
        "relay-client": ["Require the relay address and admission token", "Synchronize the client baseline and retain its per-host password"],
        "relay-server": ["Require the supplied relay admission token"],
        "relay-proxy": [],
    }
    for role, required in names.items():
        found = {task["name"]: task for task in leaves(role)}
        for name in required:
            assert found[name].get("no_log") is True
    # frps's configuration carries the relay's admission token, wherever it is
    # rendered, compared or written.
    for name in ("frps-gate", "frps"):
        for task in leaves("relay-server", name):
            if "ansible.builtin.template" in task and "frps.toml" in str(task):
                assert task.get("no_log") is True, (name, task["name"])
    # Every task of the client's preparation and check that carries the token,
    # the admin password or the credentials read.
    # The check is read by its top-level tasks: its block suppresses them, and one
    # refusal in it prints its fixed message on purpose.
    for document in (leaves("relay-client"), tasks("relay-client", "check")):
        for task in document:
            text = str(task)
            if any(secret in text for secret in ("frp_auth_token", "credentials", "url_password")):
                assert task.get("no_log") is True, task["name"]
    for document in (tasks("relay-proxy", "add"), tasks("relay-proxy", "remove")):
        for task in document:
            if "ansible.builtin.include_role" not in task:
                assert task.get("no_log") is True, task["name"]


def test_admin_api_is_authenticated_and_privileged():
    defaults = yaml.safe_load((ROLES / "relay-client/defaults/main.yml").read_text())
    assert 0 < defaults["frp_admin_port"] < 1024
    assert any("ip_unprivileged_port_start" in str(task) for task in tasks("relay-client"))
    calls = [task["ansible.builtin.uri"] for task in tasks("relay-proxy", "add") if "ansible.builtin.uri" in task]
    assert len(calls) == 2
    for call in calls:
        assert "127.0.0.1:" in call["url"]
        assert call["url_username"] == "admin"
        assert "webServer.password" in call["url_password"]
        assert call["force_basic_auth"] is True
        assert call["use_proxy"] is False


def test_proxy_is_tcp_has_a_grant_and_removal_never_restarts():
    add = tasks("relay-proxy", "add")
    block = next(task["ansible.builtin.blockinfile"]["block"] for task in add if "ansible.builtin.blockinfile" in task)
    assert 'type = "tcp"' in block
    assert "metadatas.grant" in block
    assert "loadBalancer" not in block and "group" not in block
    removal = (ROLES / "relay-proxy/files/remove_proxy.sh").read_text()
    assert "--config -" in removal
    assert "systemctl" not in removal
    assert "restarted" not in str(tasks("relay-proxy", "remove"))


def test_relay_server_refuses_before_it_changes_anything():
    """The architecture refusal precedes the plugin and every package, binary
    and file task; the restart gate follows the plugin, whose check sets the
    admission listener frps's configuration names, precedes every firewall and
    frps task, and writes nothing."""
    main = tasks("relay-server")
    imports = [task.get("ansible.builtin.import_tasks") for task in main]
    assert imports.index("platform.yml") < imports.index("bind_port.yml") < imports.index("plugin.yml") \
        < imports.index("frps-gate.yml")
    gate = imports.index("frps-gate.yml")
    assert imports.index("frps.yml") == len(main) - 1
    writes = ("ansible.builtin.package", "ansible.builtin.template", "community.general.ufw", "ansible.builtin.systemd")
    for index, task in enumerate(main):
        if any(module in task for module in writes):
            assert index > gate, task["name"]
    platform = tasks("relay-server", "platform")
    assert len(platform) == 2
    assert platform[0]["ansible.builtin.include_role"] == {"name": "frp-binary", "tasks_from": "preflight"}
    assert platform[1]["ansible.builtin.assert"]["that"] == ["frp_selected_platform == 'linux_amd64'"]
    for task in tasks("relay-server", "frps-gate"):
        assert not any(module in task for module in ("ansible.builtin.copy", "ansible.builtin.file",
                                                     "ansible.builtin.systemd", "ansible.builtin.package")), task["name"]
        assert "notify" not in task, task["name"]
        if "ansible.builtin.template" in task:
            assert task["check_mode"] is True, task["name"]


def test_relay_server_discloses_nothing_and_uses_one_port_window():
    document = leaves("relay-server") + leaves("relay-server", "frps") + leaves("relay-server", "frps-gate") \
        + leaves("relay-server", "platform") + leaves("relay-server", "bind_port") \
        + leaves("relay-server", "before_effect")
    for task in document:
        assert "delegate_to" not in task
        assert not any(key in task for key in ("ansible.builtin.set_stats", "ansible.builtin.reboot"))
        # A debug task only marks a change: it prints a fixed message.
        if "ansible.builtin.debug" in task:
            assert set(task["ansible.builtin.debug"]) == {"msg"}
            assert "{" not in task["ansible.builtin.debug"]["msg"], task["name"]
    text = str(document).lower()
    assert not any(word in text for word in ("certbot", "nginx", "dashboard"))
    assert "frp_auth_token" not in (ROLES / "relay-server/defaults/main.yml").read_text()
    templates = ROLES / "relay-server/templates"
    assert "frp_proxy_ports" in (templates / "frps.toml.j2").read_text()
    assert "frp_proxy_ports" in (templates / "fail2ban.conf.j2").read_text()
    firewall = next(task for task in document if task["name"] == "Allow every configured proxy range")
    assert firewall["loop"] == "{{ frp_proxy_ports }}"
    for filename in ("frps.service.j2",):
        unit = (templates / filename).read_text()
        assert "ExecStart={{ frp_binary_path }}" in unit
    client = (ROLES / "relay-client/templates/frpc-buyers.service.j2").read_text()
    assert "ExecStart={{ frp_binary_path }}" in client


def test_family_roles_are_available_in_repository_and_image():
    repository = ROOT.parents[2]
    config = (repository / "domains/vms/provisioning/iac/ansible/ansible.cfg").read_text()
    line = next(line for line in config.splitlines() if line.startswith("roles_path ="))
    relative = line.split("=", 1)[1].strip().split(":")[0]
    assert (repository / "domains/vms/provisioning/iac/ansible" / relative).resolve() == ROLES
    dockerfile = (repository / "provisioning/compute/service/Dockerfile").read_text()
    assert "provisioning/compute/iac /opt/provisioning/compute/iac" in dockerfile
    settings = tomllib.loads((
        repository / "provisioning/compute/service/src/compute_provisioning_service/settings.toml"
    ).read_text())
    assert settings["ansible_roles_path"] == "/opt/provisioning/compute/iac/ansible/roles"


def test_a_proxy_is_added_only_after_the_read_only_client_check():
    """A delivery's port is leased on its declaration's pool's relay, whatever
    pool the host is placed in, so the job adding its proxy first checks that
    the host's one buyer client points at that relay, through relay-client's
    check entry, before the block is written or the client reloaded. The check
    changes nothing: no write, start, restart or handler, so a grant never
    rewrites a baseline or restarts a client carrying other buyers' sessions."""
    add = tasks("relay-proxy", "add")
    names = [task["name"] for task in add]
    (include,) = [
        index for index, task in enumerate(add)
        if task.get("ansible.builtin.include_role", {}).get("name") == "relay-client"
    ]
    assert add[include]["ansible.builtin.include_role"]["tasks_from"] == "check"
    proxy = next(
        index for index, task in enumerate(add) if "ansible.builtin.blockinfile" in task
    )
    assert include < proxy, names
    assert include < names.index("Reload the buyer client with authentication")

    check = list(flatten(tasks("relay-client", "check")))
    sync = next(task for task in check if task["name"] == "Compare the client baseline with this run's relay inputs")
    stdin = sync["ansible.builtin.command"]["stdin"]
    for field, variable in (
        ("'serverAddr'", "frp_server_addr"),
        ("'serverPort'", "frp_server_port"),
        ("'auth.token'", "frp_auth_token"),
    ):
        assert f"{field}: {variable}" in stdin
    assert sync["ansible.builtin.command"]["argv"][3] == "check"
    writes = ("ansible.builtin.copy", "ansible.builtin.file", "ansible.builtin.systemd",
              "ansible.builtin.service", "ansible.builtin.blockinfile", "ansible.builtin.lineinfile")
    for task in check:
        assert not any(module in task for module in writes), task["name"]
        assert "notify" not in task, task["name"]
        if "ansible.builtin.template" in task:
            assert task["check_mode"] is True, task["name"]
        if "ansible.builtin.include_role" in task:
            assert task["ansible.builtin.include_role"] == {"name": "frp-binary", "tasks_from": "check"}
        if "ansible.builtin.include_tasks" in task:
            assert task["ansible.builtin.include_tasks"] == "stability.yml"
    stability = list(flatten(tasks("relay-client", "stability")))
    assert [list(task)[1] for task in stability] == [
        "ansible.builtin.command", "ansible.builtin.assert", "ansible.builtin.assert"]
    assert "unit_stability.py" in str(stability[0]["ansible.builtin.command"]["argv"])
    script = (ROLES / "relay-client/files/unit_stability.py").read_text()
    assert '["systemctl", "show", unit, "--property="' in script
    assert script.count("subprocess.run(") == 1


def test_the_maintenance_read_stays_on_the_controller_and_prints_nothing():
    (read,) = [task for task in leaves("relay-client", "maintenance_read") if "ansible.builtin.command" in task]
    assert read["delegate_to"] == "localhost"
    assert read["become"] is False and read["no_log"] is True and read["changed_when"] is False
    # The command is given the credential's file, never a value read from it.
    assert "relay_maintenance_credential_file" in read["ansible.builtin.command"]["argv"]
    assert "lookup" not in str(tasks("relay-client", "maintenance_read"))


def test_teardown_reaches_neither_the_client_nor_its_binary():
    for name in ("main", "remove", "helper"):
        text = str(tasks("relay-proxy", name))
        assert "relay-client" not in text and "frp-binary" not in text, name


def test_every_proxy_attempt_installs_the_root_owned_shared_helper_first():
    main = tasks("relay-proxy")
    names = [task["name"] for task in main]
    before = names.index("Ensure the shared teardown helper is available on every attempt")
    assert before < names.index("Add the buyer proxy")
    assert before < names.index("Remove the buyer proxy")
    helper = tasks("relay-proxy", "helper")
    for task in helper[:2]:
        module = task.get("ansible.builtin.file", task.get("ansible.builtin.copy"))
        assert module["owner"] == module["group"] == "root"
        assert module["mode"] == "0700"
    defaults = yaml.safe_load((ROLES / "relay-proxy/defaults/main.yml").read_text())
    assert defaults["relay_proxy_library_path"] == "/usr/local/lib/arkhai-relay/remove_proxy.sh"
    shell = tasks("relay-proxy", "remove")[0]["ansible.builtin.shell"]
    assert "source {{ relay_proxy_teardown_library | quote }}" in shell
    assert "set -euo pipefail" in shell


def test_the_relay_roles_host_files_are_root_owned():
    """The native tests run an unprivileged copy of these tasks without their
    root ownership; this holds the shipped tasks to it."""
    for role, name in (("relay-client", "main"), ("relay-client", "check"), ("relay-proxy", "helper"),
                       ("relay-server", "frps"), ("relay-server", "frps-gate"), ("relay-server", "before_effect")):
        for task in flatten(tasks(role, name)):
            for module in ("ansible.builtin.file", "ansible.builtin.copy", "ansible.builtin.template"):
                if module in task:
                    assert (task[module]["owner"], task[module]["group"]) == ("root", "root"), task["name"]
