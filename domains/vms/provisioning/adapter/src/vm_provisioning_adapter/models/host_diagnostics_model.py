"""What a host diagnostics job takes, and the units it always reports."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import Field, field_validator

from vm_provisioning_adapter.models.vm_request_model import VmActionRequest

#: The units every host diagnostics job reports: the hypervisor daemon, and the
#: relay client that carries buyers' connections to relayed guests.
LIBVIRTD_UNIT = "libvirtd.service"
RELAY_CLIENT_UNIT = "frpc-buyers.service"

# systemd's unit-name syntax (systemd.unit(5)) for a service: a prefix of
# letters, digits, ":", "-", "_", "." and "\", an optional "@" and instance of
# the same characters, then ".service", 255 characters at most. The name
# reaches the host as an argument to systemctl, so nothing outside this set
# may. Only a service has the main PID and restart count a diagnostics read
# reports; for any other unit type systemctl reports neither, and the job's
# result would be malformed.
_SERVICE_UNIT_NAME = re.compile(r"[A-Za-z0-9:_.\\-]+(?:@[A-Za-z0-9:_.\\-]*)?\.service")
_UNIT_NAME_MAX = 255


def check_service_unit_name(name: str) -> str:
    """Return ``name`` if it is a systemd service unit name; raise ``ValueError`` otherwise."""
    if len(name) > _UNIT_NAME_MAX or not _SERVICE_UNIT_NAME.fullmatch(name):
        raise ValueError(f"{name!r} is not a systemd service unit name")
    return name


class HostDiagnosticsRequest(VmActionRequest):
    """The inputs of a host diagnostics job, beside the shared overrides.

    ``management_unit`` names one more service to report, the operator's own
    management client, whose name this repository does not know. One that is
    not a systemd service unit name is refused here, so the route
    answers 422 before any job is queued.
    """

    management_unit: Optional[str] = Field(
        default=None,
        description="A further systemd service to report, such as the operator's management client",
    )

    @field_validator("management_unit")
    @classmethod
    def _unit_name(cls, value: Optional[str]) -> Optional[str]:
        return value if value is None else check_service_unit_name(value)
