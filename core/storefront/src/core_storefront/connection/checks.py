"""The storefront's readiness checks, run through a port each CLI fills.

Six checks are named, always reported in this order: ``payments`` and
``mediation``, the Payments and Mediation access checks; ``settlement``, the
settlement preflight; ``registry_write``, the registry write-key check;
``endpoint``, the storefront endpoint's reachability; and ``payout``, the
payout status of a paid connection. None of them changes any authority's
state; a signed check, such as the registry write-key check, leaves only the
replay record the authority's admission keeps of every signed request. The lifecycle knows no mechanism, so each storefront's composition
supplies the operations, each a thin adapter over a call its CLI already makes,
as a mapping from a check's name to an operation returning its typed result.

A check the composition does not supply, or that does not apply to the
storefront, is ``not_run``, never ``ok``: a check that was not run says nothing
about what it would have checked. An operation that raises is ``failed``, with
a code and no text of the exception, which may carry a credential the check
presented.

The run is printed as one JSON document carrying every check and a ``report``
entry. Run bare, the report is ``not_requested``: the run writes nothing of
its own anywhere. Any failed check makes the run failed, and its command exits 1
having printed every check.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, get_args

from core_storefront.connection_config import InstalledConnection

CheckName = Literal["payments", "mediation", "settlement", "registry_write", "endpoint", "payout"]

#: Every check, in the order the document reports them.
CHECK_NAMES: tuple[CheckName, ...] = get_args(CheckName)

#: The checks that apply only to a storefront taking Arkhai payments: neither an
#: ``introductions`` connection nor a storefront configuring no Arkhai payments
#: holds a Payments or Mediation key.
PAID_CHECKS: tuple[CheckName, ...] = ("payments", "mediation")

CheckStatus = Literal["ok", "failed", "not_run"]

# The codes a check reports. A code says what the check found; its action, what
# the seller does about it.

#: ``ok``: the check passed.
OK = "ok"
#: ``not_run``: the storefront's command line supplies no such check.
NOT_SUPPLIED = "not_supplied"
#: ``not_run``: the check does not apply to this storefront, such as the Payments
#: check of a storefront taking no Arkhai payments, or the registry write-key
#: check of one holding no registry key.
NOT_APPLICABLE = "not_applicable"
#: ``not_run``: the check needs an input the command was not given, such as the
#: payee account the Payments check reads.
INPUT_NOT_GIVEN = "input_not_given"
#: ``not_run``: a registry serves no write-key check, so its key is installed but
#: cannot be verified there.
REGISTRY_CHECK_UNAVAILABLE = "registry_check_unavailable"
#: ``failed``: the storefront's configuration for the check cannot be read, or
#: is incomplete or invalid.
CONFIGURATION = "configuration"
#: ``failed``: the credential the configuration names cannot be read where the
#: command runs, such as an unset environment variable.
CREDENTIAL = "credential"
#: ``failed``, definitive: the registry does not know the write key, or has
#: revoked it.
KEY_REFUSED = "key_refused"
#: ``failed``, definitive: the registry knows the key, which grants no write.
KEY_NOT_WRITE_SCOPED = "key_not_write_scoped"
#: ``failed``: the authority refused the check's request, not judging the
#: credential itself: a refusal of the request's proof, its clock, or its role.
REFUSED = "refused"
#: ``failed``: the authority answered with an error that does not judge the
#: credential, such as a server error or throttling, or outside its contract.
SERVICE_ERROR = "service_error"
#: ``failed``: no answer came over a trusted connection.
UNREACHABLE = "unreachable"
#: ``failed``: an enabled settlement mechanism is not ready.
NOT_READY = "not_ready"
#: ``failed``: the check stopped before it could report what it found.
CHECK_ERROR = "check_error"

#: The report entry of a run that was not asked to report.
REPORT_NOT_REQUESTED: Mapping[str, Any] = {"status": "not_requested"}

_CHECK_ERROR_ACTION = (
    "the check stopped before it could report; run it again, and read the "
    "command's own diagnostics if it stops again"
)


@dataclass(frozen=True, slots=True)
class RegistryCheck:
    """One registry's answer to the write-key check, named by its URL without any
    credential it carries.

    ``definitive`` is true only for a refusal the registry attributes to the key
    itself: an unknown or revoked key, or one that grants no write.
    ``write_key_required`` is the registry's mode where it granted the key, and
    ``None`` otherwise.
    """

    registry: str
    status: CheckStatus
    code: str
    action: str | None = None
    definitive: bool = False
    write_key_required: bool | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "registry": self.registry,
            "status": self.status,
            "code": self.code,
            "action": self.action,
            "write_key_required": self.write_key_required,
        }


@dataclass(frozen=True, slots=True)
class CheckResult:
    """What one check found: its name, status, code and action, and no secret.

    ``definitive`` is true only for a failure the credential's authority
    attributes to the credential itself, which no retry changes; any other
    failure is an unknown, which changes nothing. ``registries`` carries each
    registry's answer for ``registry_write``.
    """

    name: CheckName
    status: CheckStatus
    code: str
    action: str | None = None
    definitive: bool = False
    registries: tuple[RegistryCheck, ...] = ()

    def __post_init__(self) -> None:
        if self.definitive and self.status != "failed":
            raise ValueError("only a failed check is definitive")

    @classmethod
    def ok(cls, name: CheckName, *, action: str | None = None) -> CheckResult:
        return cls(name=name, status="ok", code=OK, action=action)

    @classmethod
    def failed(
        cls, name: CheckName, code: str, action: str, *, definitive: bool = False
    ) -> CheckResult:
        return cls(name=name, status="failed", code=code, action=action, definitive=definitive)

    @classmethod
    def not_run(cls, name: CheckName, code: str, action: str | None = None) -> CheckResult:
        return cls(name=name, status="not_run", code=code, action=action)

    def to_json(self) -> dict[str, Any]:
        document: dict[str, Any] = {
            "name": self.name,
            "status": self.status,
            "code": self.code,
            "action": self.action,
        }
        if self.name == "registry_write":
            document["registries"] = [entry.to_json() for entry in self.registries]
        return document


CheckOperation = Callable[[], CheckResult]
"""One check, as a composition supplies it."""


@dataclass(frozen=True, slots=True)
class CheckRun:
    """Every check's result, in order, and the report entry."""

    results: tuple[CheckResult, ...]
    report: Mapping[str, Any]

    @property
    def failed(self) -> bool:
        return any(result.status == "failed" for result in self.results)

    def result(self, name: CheckName) -> CheckResult:
        return next(result for result in self.results if result.name == name)

    def document(self) -> dict[str, Any]:
        """The JSON document ``check`` prints."""
        return {
            "checks": [result.to_json() for result in self.results],
            "report": dict(self.report),
        }


def run_checks(
    checks: Mapping[CheckName, CheckOperation],
    *,
    not_applicable: Collection[CheckName] = (),
) -> CheckRun:
    """Run each supplied check in order, reporting every check named.

    A check named in ``not_applicable`` is not run, supplied or not. An
    operation that raises is reported ``failed`` as ``check_error``. Raises
    ``ValueError`` for a name that is not a check's, or an operation answering
    for another check than its own, which are the composition's mistakes.
    """

    unknown = sorted(set(checks) - set(CHECK_NAMES))
    if unknown:
        raise ValueError(f"not a check: {', '.join(unknown)}")
    results: list[CheckResult] = []
    for name in CHECK_NAMES:
        operation = checks.get(name)
        if name in not_applicable:
            results.append(CheckResult.not_run(name, NOT_APPLICABLE))
            continue
        if operation is None:
            results.append(CheckResult.not_run(name, NOT_SUPPLIED))
            continue
        try:
            result = operation()
        except Exception:
            # The exception's text is not reported: it may carry what the check
            # presented, a credential among it.
            result = CheckResult.failed(name, CHECK_ERROR, _CHECK_ERROR_ACTION)
        if result.name != name:
            raise ValueError(f"the {name} check answered as {result.name}")
        results.append(result)
    return CheckRun(results=tuple(results), report=REPORT_NOT_REQUESTED)


def not_applicable_checks(
    installed: InstalledConnection | None, *, takes_payments: bool
) -> tuple[CheckName, ...]:
    """The checks that do not apply to a storefront, as ``run_checks`` takes them.

    ``PAID_CHECKS`` do not apply to an ``introductions`` connection, nor, with no
    connection, to a storefront taking no Arkhai payments: a storefront
    configured by hand is judged by its configuration alone. They apply to a
    ``paid`` connection whatever its configuration says, since a paid
    connection without Arkhai payments is misconfigured
    (:func:`run_storefront_checks` reports it). ``payout`` applies only where an
    installed connection says it is ``paid``, since only a paid connection has a
    payout.
    """

    if installed is None:
        excluded: list[CheckName] = [] if takes_payments else list(PAID_CHECKS)
    elif installed.case == "paid":
        excluded = []
    else:
        excluded = list(PAID_CHECKS)
    if installed is None or installed.case != "paid":
        excluded.append("payout")
    return tuple(excluded)


_PAID_WITHOUT_PAYMENTS_ACTION = (
    "the storefront is connected as paid, which needs Arkhai payments: configure and "
    "enable [Settlement.arkhai_payments], or reconnect for introductions"
)


def run_storefront_checks(
    checks: Mapping[CheckName, CheckOperation],
    *,
    installed: InstalledConnection | None,
    takes_payments: bool,
) -> CheckRun:
    """Run a storefront's checks with the applicability its connection and
    configuration give (:func:`not_applicable_checks`).

    A ``paid`` connection on a storefront taking no Arkhai payments fails
    ``PAID_CHECKS`` as ``configuration`` without running them: no Payments or
    Mediation access is configured for the payments the connection takes.
    """

    if installed is not None and installed.case == "paid" and not takes_payments:
        checks = dict(checks)
        for name in PAID_CHECKS:
            checks[name] = lambda name=name: CheckResult.failed(
                name, CONFIGURATION, _PAID_WITHOUT_PAYMENTS_ACTION
            )
    return run_checks(
        checks, not_applicable=not_applicable_checks(installed, takes_payments=takes_payments)
    )


class AccessOutcome(Protocol):
    """What an access check of a Payments or Mediation kit reports: whether it
    passed, the step that failed, and a detail composed of fixed text and public
    configuration, never of a credential."""

    @property
    def ok(self) -> bool: ...

    @property
    def step(self) -> str | None: ...

    @property
    def detail(self) -> str | None: ...


#: An access check's failed step, by the code it is reported as, and what the
#: seller does about it.
_ACCESS_STEPS: Mapping[str, tuple[str, str]] = {
    "configuration": (CONFIGURATION, "correct the storefront's configuration"),
    "credential": (CREDENTIAL, "make the credential the configuration names readable here"),
    "transport": (
        UNREACHABLE,
        "check the service's origin, that it answers, and the trust the storefront has in it",
    ),
    "refused": (REFUSED, "check the credential and the account or authority it is bound to"),
}


def access_result(name: CheckName, outcome: AccessOutcome) -> CheckResult:
    """An access check's outcome as the check ``name``'s result.

    No refusal is reported definitive here: which of an authority's refusals
    judge the credential itself is the authority's contract to say.
    """

    if outcome.ok:
        return CheckResult.ok(name)
    code, remedy = _ACCESS_STEPS[outcome.step or "configuration"]
    detail = outcome.detail or code
    return CheckResult.failed(name, code, f"{detail}: {remedy}")


class MechanismStatus(Protocol):
    """One settlement mechanism's readiness, as the settlement runtime reports it."""

    @property
    def mechanism(self) -> str: ...

    @property
    def enabled(self) -> bool: ...

    @property
    def ready(self) -> bool: ...

    @property
    def blockers(self) -> Sequence[Any]: ...


def settlement_result(statuses: Sequence[MechanismStatus], *, inspect: str) -> CheckResult:
    """The settlement preflight's statuses as the ``settlement`` check: ``ok``
    with every enabled mechanism ready. ``inspect`` names the command that shows
    each blocker."""

    enabled = [status for status in statuses if status.enabled]
    if not enabled:
        return CheckResult.not_run("settlement", NOT_APPLICABLE)
    unready = [status for status in enabled if not status.ready]
    if unready:
        named = "; ".join(
            f"{status.mechanism} ({', '.join(blocker.code for blocker in status.blockers) or 'unready'})"
            for status in unready
        )
        return CheckResult.failed(
            "settlement", NOT_READY, f"not ready: {named}: run `{inspect}` for each blocker"
        )
    return CheckResult.ok("settlement")


def combined_result(name: CheckName, results: Sequence[CheckResult]) -> CheckResult:
    """One check run against several targets as one result: the first failure,
    else the first that was not run, else ``ok``. With no target at all, the
    check does not apply."""

    for status in ("failed", "not_run"):
        for result in results:
            if result.status == status:
                return result
    if not results:
        return CheckResult.not_run(name, NOT_APPLICABLE)
    return CheckResult.ok(name)


__all__ = [
    "CHECK_ERROR",
    "CHECK_NAMES",
    "CONFIGURATION",
    "CREDENTIAL",
    "INPUT_NOT_GIVEN",
    "KEY_NOT_WRITE_SCOPED",
    "KEY_REFUSED",
    "NOT_APPLICABLE",
    "NOT_READY",
    "NOT_SUPPLIED",
    "OK",
    "PAID_CHECKS",
    "REFUSED",
    "REGISTRY_CHECK_UNAVAILABLE",
    "REPORT_NOT_REQUESTED",
    "SERVICE_ERROR",
    "UNREACHABLE",
    "AccessOutcome",
    "CheckName",
    "CheckOperation",
    "CheckResult",
    "CheckRun",
    "CheckStatus",
    "MechanismStatus",
    "RegistryCheck",
    "access_result",
    "combined_result",
    "not_applicable_checks",
    "run_checks",
    "run_storefront_checks",
    "settlement_result",
]
