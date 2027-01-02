"""A module's holds are released after the module's other cleanup.

A hold keeps a shared service's timers stopped while its module's cleanup runs,
so no timer cycle observes a half-cleaned deployment, such as a storefront whose
reservations are being released fleet-wide. pytest finalises module fixtures in
the reverse of the order it set them up, so the cleanup must be set up after the
holds. That order is pytest's, not the source's, so it is read from
``pytest --setup-plan`` over the real lane conftests and scenario modules, which
resolves every fixture without running one.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.helpers.provisioning import checked_provisioning_client
from tests.helpers.registry import checked_registry_client
from tests.unit.test_scenario_holds import HOLD_FIXTURE_NAMES

TESTS = Path(__file__).resolve().parents[1]
PROJECT = TESTS.parent
SCENARIOS = TESTS / "e2e" / "roles" / "scenarios"
HELPERS = TESTS / "e2e" / "roles" / "helpers"
LANES = ("vms", "bare_metal")

#: The VM lane's module cleanup, which every mock-provisioned VM scenario module
#: takes.
VM_CLEANUP = ("ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources")
#: The real-provisioning VM module, and its cleanup in place of the lane's.
REAL_VM_MODULE = SCENARIOS / "vms" / "test_real_provisioning_deal.py"
REAL_VM_CLEANUP = ("ensure_storefront_resumed", "recover_failed_run")
#: The guest-isolation proof, which extends the real VM deal on its fixtures.
GUEST_ISOLATION_MODULE = SCENARIOS / "vms" / "test_vm_guest_isolation.py"
#: Every VM module against the real-provisioning target, and the cleanup each
#: takes in place of the lane's.
REAL_VM_MODULES = {
    REAL_VM_MODULE: REAL_VM_CLEANUP,
    GUEST_ISOLATION_MODULE: REAL_VM_CLEANUP,
    SCENARIOS / "vms" / "test_vm_qualification.py": (
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "purchase_cleanup",
    ),
    SCENARIOS / "vms" / "test_real_provisioning_reapply.py": ("ensure_storefront_resumed",),
}
#: The qualification modules, and the fixtures that check their targets and
#: their services' executions, which each sets up before any hold.
QUALIFICATION_GATES = {
    SCENARIOS / "vms" / "test_vm_qualification.py": (
        "payments_config", "real_vm_target", "real_vm_execution",
    ),
    SCENARIOS / "bare_metal" / "test_bare_metal_qualification.py": (
        "payments_config", "real_bare_metal_target", "real_bare_metal_execution",
    ),
    SCENARIOS / "vms" / "test_real_provisioning_reapply.py": (
        "payments_config", "real_vm_target", "real_bare_metal_target", "real_executions",
    ),
}

#: The live verification modules of each compute domain, and the prerequisites
#: each checks before any hold: the payments target, for a module filing a case
#: the mediation target and the rule system its deal names, for the paid-out
#: case its short filing window, the provenance, mock provisioning and the
#: payer its deal pays from.
LIVE = SCENARIOS / "vms" / "live"
BARE_METAL_LIVE = SCENARIOS / "bare_metal" / "live"
LIVE_DIRECTORIES = (LIVE, BARE_METAL_LIVE)
_LIVE_PREREQUISITES = ("payments_config", "live_provenance", "mock_provisioning")
_LIVE_DISPUTE_PREREQUISITES = (
    "payments_config", "mediation_target", "rule_system", "live_provenance",
    "mock_provisioning",
)
LIVE_GATES = {
    LIVE / "test_buyer_stop.py": (*_LIVE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_funds_exhausted.py": (*_LIVE_PREREQUISITES, "funded_rate_payer"),
    LIVE / "test_preemption.py": (*_LIVE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_term_end.py": (*_LIVE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_notice_buyer_stop.py": (*_LIVE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_maximum_term_late_start.py": (*_LIVE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_seller_filing.py": (*_LIVE_DISPUTE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_buyer_contested_case.py": (*_LIVE_DISPUTE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_undelivered.py": (*_LIVE_DISPUTE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_setup_alone_held.py": (*_LIVE_DISPUTE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_earlier_evidence.py": (*_LIVE_DISPUTE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_site_end_unheard.py": (*_LIVE_DISPUTE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_contested_evidence.py": (*_LIVE_DISPUTE_PREREQUISITES, "funded_buyer"),
    LIVE / "test_paid_out_case.py": (
        "payments_config", "mediation_target", "rule_system", "short_filing_window",
        "live_provenance", "mock_provisioning", "funded_buyer",
    ),
    BARE_METAL_LIVE / "test_buyer_stop.py": (*_LIVE_PREREQUISITES, "funded_buyer"),
    BARE_METAL_LIVE / "test_preemption.py": (*_LIVE_PREREQUISITES, "funded_buyer"),
}

_FIXTURE_LINE = re.compile(r"^\s+(SETUP|TEARDOWN)\s+M (\S+)(?: \(fixtures used: (.*)\))?$")
_TEST_LINE = re.compile(r"^\s{8}(\S+\.py)::")


def module_plans(plan: str) -> dict[str, dict]:
    """Each module's module-scoped setups (with the fixtures each uses) and
    teardowns, in pytest's order, from ``--setup-plan`` output."""
    modules: dict[str, dict] = {}
    pending: list[tuple[str, list[str]]] = []
    current: str | None = None
    for line in plan.splitlines():
        if match := _TEST_LINE.match(line):
            current = match.group(1)
            entry = modules.setdefault(current, {"setup": [], "teardown": []})
            entry["setup"].extend(pending)
            pending = []
        elif match := _FIXTURE_LINE.match(line):
            phase, name, used = match.groups()
            # pytest labels parametrized fixtures with their selected value.
            # Their finalizer behavior belongs to the underlying fixture.
            name = name.split("[", 1)[0]
            if phase == "SETUP":
                pending.append((name, [u.strip() for u in (used or "").split(",") if u.strip()]))
            else:
                assert current is not None, line
                modules[current]["teardown"].append(name)
    return modules


def _closes_only(yielded: ast.expr | None, statements: list[ast.stmt]) -> bool:
    """Whether a finaliser's statements only close the object the fixture
    yielded, called on the very name it yielded; anything else is cleanup."""
    if not isinstance(yielded, ast.Name):
        return False
    return all(
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Call)
        and not statement.value.args
        and not statement.value.keywords
        and isinstance(statement.value.func, ast.Attribute)
        and statement.value.func.attr == "close"
        and isinstance(statement.value.func.value, ast.Name)
        and statement.value.func.value.id == yielded.id
        for statement in statements
    )


#: The harness's client builders whose client a fixture yields from a ``with``.
CHECKED_CLIENTS = {checked_provisioning_client.__name__, checked_registry_client.__name__}


def _yields_a_checked_client(statement: ast.stmt) -> bool:
    """Whether the statement is a ``with`` over one of the harness's checked clients that
    only yields it: leaving it closes the client's connections and nothing else."""
    if not isinstance(statement, ast.With) or len(statement.items) != 1:
        return False
    (item,) = statement.items
    return (
        isinstance(item.context_expr, ast.Call)
        and ast.unparse(item.context_expr.func) in CHECKED_CLIENTS
        and isinstance(item.optional_vars, ast.Name)
        and [ast.unparse(inner) for inner in statement.body] == [f"yield {item.optional_vars.id}"]
    )


def _cleans_up(node: ast.FunctionDef) -> bool:
    if any(isinstance(inner, ast.Attribute) and inner.attr == "addfinalizer" for inner in ast.walk(node)):
        return True
    for index, statement in enumerate(node.body):
        if any(isinstance(inner, (ast.Yield, ast.YieldFrom)) for inner in ast.walk(statement)):
            if _yields_a_checked_client(statement):
                return bool(node.body[index + 1:])
            if not (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Yield)):
                # A yield inside any other `with` or `try`, or a `yield from`,
                # finalises through it.
                return True
            return not _closes_only(statement.value.value, node.body[index + 1:])
    return False


def fixtures_with_finalisers(paths: list[Path]) -> dict[str, bool]:
    """Whether each fixture these files define cleans up when it is finalised:
    a generator fixture with work after its ``yield`` beyond closing its own
    clients, or one registering ``addfinalizer``."""
    found: dict[str, bool] = {}
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            if not isinstance(node, ast.FunctionDef):
                continue
            if not any("fixture" in ast.unparse(d) for d in node.decorator_list):
                continue
            # A name defined in several files, a helper's fixture and a
            # conftest's of the same name, cleans up if any definition does.
            found[node.name] = found.get(node.name, False) or _cleans_up(node)
    return found


def released_too_early(module: dict, finalisers: dict[str, bool]) -> list[str]:
    """Fixtures with a finaliser that tear down after the module's first hold is
    released and are neither holds nor something a hold is built on. A fixture
    no file here defines is taken to have a finaliser."""
    uses = dict(module["setup"])
    hold_inputs: set[str] = set()
    stack = [name for name in uses if name in HOLD_FIXTURE_NAMES]
    while stack:
        for used in uses.get(stack.pop(), []):
            if used not in hold_inputs:
                hold_inputs.add(used)
                stack.append(used)
    teardown = module["teardown"]
    first = next((i for i, name in enumerate(teardown) if name in HOLD_FIXTURE_NAMES), None)
    if first is None:
        return []
    return [
        name
        for name in teardown[first:]
        if name not in HOLD_FIXTURE_NAMES
        and name not in hold_inputs
        and finalisers.get(name, True)
    ]


def _scenario_modules() -> list[Path]:
    # A lane's modules may sit in a package of their own under its directory.
    return [path for lane in LANES for path in sorted((SCENARIOS / lane).rglob("test_*.py"))]


@pytest.fixture(scope="module")
def plans() -> dict[str, dict]:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--setup-plan", "-q", "-p", "no:cacheprovider",
         *(str(path.relative_to(PROJECT)) for path in _scenario_modules())],
        cwd=PROJECT, capture_output=True, text=True, check=False,
    )
    assert result.returncode in (0, 5), result.stdout[-4000:] + result.stderr[-4000:]
    return module_plans(result.stdout)


@pytest.fixture(scope="module")
def finalisers() -> dict[str, bool]:
    # A conftest may re-export fixtures a helper module, or a module beside
    # the scenarios, defines.
    return fixtures_with_finalisers([*TESTS.rglob("conftest.py"), *HELPERS.glob("*.py"),
                                     *SCENARIOS.rglob("*.py")])


@pytest.mark.parametrize("path", _scenario_modules(), ids=lambda path: str(path.relative_to(SCENARIOS)))
def test_holds_are_released_after_the_modules_other_cleanup(path, plans, finalisers):
    module = plans.get(str(path.relative_to(PROJECT)))
    assert module is not None, f"{path.name} collected no test in the setup plan"
    early = released_too_early(module, finalisers)
    assert not early, (
        f"{path.name} releases its holds before {early}; list the module's cleanup "
        "fixtures after its holds in `usefixtures`, and make none autouse"
    )


@pytest.mark.parametrize(
    "path",
    sorted(path for path in (SCENARIOS / "vms").rglob("test_*.py") if path not in REAL_VM_MODULES),
    ids=lambda path: str(path.relative_to(SCENARIOS)),
)
def test_every_vm_module_still_runs_the_lane_cleanup(path, plans):
    set_up = {name for name, _ in plans[str(path.relative_to(PROJECT))]["setup"]}
    assert set(VM_CLEANUP) <= set_up, (path.name, sorted(set(VM_CLEANUP) - set_up))


@pytest.mark.parametrize("path", sorted(REAL_VM_MODULES), ids=lambda path: path.name)
def test_a_real_vm_module_cleans_up_its_own_and_releases_nothing_fleet_wide(path, plans):
    """A real-provisioning module tears down only its own deals' guests. A
    fleet-wide release would return the host's capacity to the market while a
    failed run's guest may still run on it."""
    set_up = {name for name, _ in plans[str(path.relative_to(PROJECT))]["setup"]}
    cleanup = REAL_VM_MODULES[path]
    assert set(cleanup) <= set_up, sorted(set(cleanup) - set_up)
    assert "release_reserved_resources" not in set_up


@pytest.mark.parametrize("path", sorted(QUALIFICATION_GATES), ids=lambda path: path.name)
def test_a_qualification_module_checks_both_targets_before_any_hold(path, plans):
    """A hold pauses a shared service when it is set up, so a qualification
    module writes nothing to the stack only if its payments target, its
    real-provisioning target and its services' executions are checked first:
    without a target, the first of them is a blocked skip."""
    order = [name for name, _ in plans[str(path.relative_to(PROJECT))]["setup"]]
    holds = [order.index(name) for name in order if name in HOLD_FIXTURE_NAMES]
    assert holds, order
    gates = [order.index(name) for name in QUALIFICATION_GATES[path]]
    assert gates == sorted(gates) and max(gates) < min(holds), order


def test_every_live_module_is_held_to_the_gate_check() -> None:
    assert set(LIVE_GATES) == {path for directory in LIVE_DIRECTORIES
                               for path in directory.glob("test_*.py")}


@pytest.mark.parametrize("path", sorted(LIVE_GATES),
                         ids=lambda path: str(path.relative_to(SCENARIOS)))
def test_a_live_module_checks_its_prerequisites_before_any_hold(path, plans):
    """A hold pauses a shared service when it is set up, and the module buys
    only after its holds, so a topology that misses a requirement leaves the
    observation unproven, with nothing bought at the live target, only if every
    prerequisite is checked first."""
    order = [name for name, _ in plans[str(path.relative_to(PROJECT))]["setup"]]
    holds = [order.index(name) for name in order if name in HOLD_FIXTURE_NAMES]
    assert holds, order
    gates = [order.index(name) for name in LIVE_GATES[path]]
    assert gates == sorted(gates) and max(gates) < min(holds), order


@pytest.mark.parametrize("module", [REAL_VM_MODULE, GUEST_ISOLATION_MODULE],
                         ids=lambda path: path.name)
def test_each_real_vm_deal_module_checks_its_target_and_execution_before_any_hold(plans, module):
    """A hold pauses a shared service when it is set up, so the module writes
    nothing to the stack only if its target is validated and its VM execution
    found real first."""
    order = [name for name, _ in plans[str(module.relative_to(PROJECT))]["setup"]]
    holds = [order.index(name) for name in order if name in HOLD_FIXTURE_NAMES]
    assert holds, order
    assert order.index("real_vm_target") < order.index("real_vm_execution") < min(holds), order


def _planted(setups: list[str], teardowns: list[str]) -> str:
    return (
        "".join(f"    SETUP    M {line}\n" for line in setups)
        + "        tests/m.py::test_a\n"
        + "".join(f"    TEARDOWN M {name}\n" for name in teardowns)
    )


def test_the_check_names_cleanup_released_after_a_hold():
    finalisers = {"client": True, "storefront_loops_held": True, "cleanup": True, "noop": False}
    held_first = module_plans(_planted(
        ["client", "noop", "cleanup (fixtures used: client)",
         "storefront_loops_held (fixtures used: client)"],
        ["storefront_loops_held", "cleanup", "noop", "client"],
    ))["tests/m.py"]
    cleanup_first = module_plans(_planted(
        ["client", "noop", "storefront_loops_held (fixtures used: client)",
         "cleanup (fixtures used: client)"],
        ["cleanup", "storefront_loops_held", "noop", "client"],
    ))["tests/m.py"]

    assert released_too_early(held_first, finalisers) == ["cleanup"]
    assert released_too_early(cleanup_first, finalisers) == []


def test_closing_a_client_is_not_cleanup_and_other_finalisers_are():
    source = (
        "import pytest\n"
        "@pytest.fixture\n"
        "def client():\n"
        "    c = make()\n"
        "    yield c\n"
        "    c.close()\n"
        "@pytest.fixture\n"
        "def release(client):\n"
        "    yield\n"
        "    client.release_everything()\n"
        "@pytest.fixture\n"
        "def held(client):\n"
        "    with hold(client) as h:\n"
        "        yield h\n"
        "@pytest.fixture\n"
        "def plain():\n"
        "    return 1\n"
    )
    tree = ast.parse(source)
    found = {node.name: _cleans_up(node) for node in tree.body if isinstance(node, ast.FunctionDef)}

    assert found == {"client": False, "release": True, "held": True, "plain": False}


@pytest.mark.parametrize("built_by", sorted(CHECKED_CLIENTS))
def test_leaving_a_checked_client_is_not_cleanup_and_anything_beside_it_is(built_by):
    source = (
        "@pytest.fixture\n"
        "def client():\n"
        f"    with {built_by}(url) as c:\n"
        "        yield c\n"
        "@pytest.fixture\n"
        "def then_more():\n"
        f"    with {built_by}(url) as c:\n"
        "        yield c\n"
        "    release_everything()\n"
        "@pytest.fixture\n"
        "def more_within():\n"
        f"    with {built_by}(url) as c:\n"
        "        yield c\n"
        "        c.release_everything()\n"
    )
    found = {node.name: _cleans_up(node) for node in ast.parse(source).body}

    assert found == {"client": False, "then_more": True, "more_within": True}


def test_only_closing_the_yielded_client_is_exempt():
    """A ``close()`` on anything but the object the fixture yielded is cleanup:
    a fixture yielding nothing, or another object, that closes something shared
    acts on more than its own connection."""
    source = (
        "import pytest\n"
        "@pytest.fixture\n"
        "def yields_nothing(client):\n"
        "    yield\n"
        "    client.close()\n"
        "@pytest.fixture\n"
        "def closes_another(shared):\n"
        "    c = make()\n"
        "    yield c\n"
        "    shared.close()\n"
        "@pytest.fixture\n"
        "def closes_own_then_more():\n"
        "    c = make()\n"
        "    yield c\n"
        "    c.close()\n"
        "    c.release_everything()\n"
        "@pytest.fixture\n"
        "def closes_own_attribute():\n"
        "    c = make()\n"
        "    yield c\n"
        "    c.session.close()\n"
        "@pytest.fixture\n"
        "def closes_own():\n"
        "    c = make()\n"
        "    yield c\n"
        "    c.close()\n"
    )
    tree = ast.parse(source)
    found = {node.name: _cleans_up(node) for node in tree.body if isinstance(node, ast.FunctionDef)}

    assert found == {
        "yields_nothing": True,
        "closes_another": True,
        "closes_own_then_more": True,
        "closes_own_attribute": True,
        "closes_own": False,
    }


def test_real_bare_metal_validates_before_holds_and_recovers_only_own_lease(plans):
    module = SCENARIOS / "bare_metal" / "test_real_provisioning_deal.py"
    setup = plans[str(module.relative_to(PROJECT))]["setup"]
    order = [name for name, _used in setup]
    holds = [order.index(name) for name in order if name in HOLD_FIXTURE_NAMES]
    assert holds
    assert order.index("real_bare_metal_target") < order.index("real_bare_metal_execution") < min(holds)
    assert "recover_failed_run" in order
    assert "release_reserved_resources" not in order
    assert "provisioning_test_client" not in order


def test_setup_plan_parameter_values_do_not_become_unknown_finalizers():
    plan = _planted(["cycle['first']", "storefront_loops_held"],
                    ["storefront_loops_held", "cycle['first']"])
    parsed = module_plans(plan)["tests/m.py"]
    assert parsed["setup"][0][0] == "cycle"
    assert released_too_early(parsed, {"cycle": False, "storefront_loops_held": True}) == []
