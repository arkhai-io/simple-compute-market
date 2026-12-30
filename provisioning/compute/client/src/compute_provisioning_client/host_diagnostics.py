"""Reading a succeeded host diagnostics job's result, which the specification leaves untyped."""

from __future__ import annotations

from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError

from compute_provisioning_client.generated.models import ResultEnvelope

#: The units every host diagnostics job reports: the hypervisor daemon, and the
#: relay client that carries buyers' connections to relayed guests.
LIBVIRTD_UNIT = "libvirtd.service"
RELAY_CLIENT_UNIT = "frpc-buyers.service"

#: The ``result_kind`` of a succeeded host diagnostics job's result.
HOST_DIAGNOSTICS_RESULT_KIND = "vm_diagnose"


class HostDiagnosticsError(ValueError):
    """A host diagnostics job's result that is not a well-formed diagnostics fact.

    ``field`` names the missing or malformed field, dotted from the result's
    value (``units.libvirtd.service.restart_count``).
    """

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"host diagnostics field {field!r}: {reason}")
        self.field = field
        self.reason = reason


class UnitDiagnostics(BaseModel):
    """One systemd unit as ``systemctl show`` reports it.

    ``invocation_id`` changes each time the unit starts, so two reads with the
    same one saw the same run; ``restart_count`` counts systemd's automatic
    restarts since the unit was last started by hand. ``invocation_id`` and
    ``active_enter_timestamp`` are empty for a unit not started since boot.
    """

    model_config = ConfigDict(frozen=True)

    active_state: StrictStr
    invocation_id: StrictStr
    main_pid: StrictInt
    restart_count: StrictInt
    active_enter_timestamp: StrictStr
    result: StrictStr


class HostDiagnostics(BaseModel):
    """What a host diagnostics job read on its host.

    Read from a job with ``from_job_result``, which refuses a result lacking
    any field or carrying one of the wrong type, rather than returning part of
    it.
    """

    model_config = ConfigDict(frozen=True)

    host: StrictStr
    timestamp: StrictStr
    boot_id: StrictStr
    uptime_seconds: Annotated[float, Field(strict=True)]
    kernel: StrictStr
    running_guests: StrictInt
    management_unit: Optional[StrictStr]
    units: dict[StrictStr, UnitDiagnostics]

    @classmethod
    def from_job_result(cls, result: ResultEnvelope | None) -> "HostDiagnostics":
        """The diagnostics a succeeded job's result reports.

        Raises ``HostDiagnosticsError`` naming the first field that is missing
        or of the wrong type, the result's kind included; a result reporting no
        entry for ``libvirtd.service``, ``frpc-buyers.service`` or the
        management unit it names is missing that unit.
        """
        if result is None:
            raise HostDiagnosticsError("result", "the job reported no result")
        if result.result_kind != HOST_DIAGNOSTICS_RESULT_KIND:
            raise HostDiagnosticsError(
                "result_kind",
                f"{result.result_kind!r} is not {HOST_DIAGNOSTICS_RESULT_KIND!r}",
            )
        try:
            diagnostics = cls.model_validate(result.value)
        except ValidationError as exc:
            error = exc.errors()[0]
            raise HostDiagnosticsError(
                ".".join(str(part) for part in error["loc"]), error["msg"]
            ) from exc
        for unit in diagnostics.reported_units():
            if unit not in diagnostics.units:
                raise HostDiagnosticsError(f"units.{unit}", "the unit is not reported")
        return diagnostics

    def reported_units(self) -> tuple[str, ...]:
        """The units the job was asked to report, the management unit last."""
        units = (LIBVIRTD_UNIT, RELAY_CLIENT_UNIT)
        return units + (self.management_unit,) if self.management_unit else units

    @property
    def libvirtd(self) -> UnitDiagnostics:
        return self.units[LIBVIRTD_UNIT]

    @property
    def relay_client(self) -> UnitDiagnostics:
        return self.units[RELAY_CLIENT_UNIT]

    @property
    def management(self) -> UnitDiagnostics | None:
        """The management unit's state, or ``None`` when the job named none."""
        return self.units[self.management_unit] if self.management_unit else None
