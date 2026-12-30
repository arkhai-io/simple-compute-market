"""The service unit names a host diagnostics request may carry, any other refused by the
request model itself."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from vm_provisioning_adapter.models.host_diagnostics_model import HostDiagnosticsRequest, check_service_unit_name


@pytest.mark.parametrize(
    "name",
    [
        "operator-agent.service",
        "getty@tty1.service",
        "getty@.service",
        "operator-agent@by\\x2dlabel.service",
        "a..b.service",
        "a:b_c.service",
        "x" * 247 + ".service",
    ],
)
def test_a_systemd_service_unit_name_is_accepted(name):
    assert check_service_unit_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        "operator-agent",
        "/etc/systemd/system/agent.service",
        "../agent.service",
        "agent service.service",
        "agent.service; reboot",
        "agent.service\n",
        "agent.unknown",
        "@instance.service",
        "x" * 248 + ".service",
        # Unit names of other types: none reports a main PID or a restart
        # count, so a diagnostics read of one could not be parsed.
        "operator-agent.socket",
        "dev-disk-by\\x2dlabel-data.device",
        "-.mount",
        "machine.slice",
        "a:b_c.timer",
        "multi-user.target",
    ],
)
def test_anything_else_is_refused(name):
    with pytest.raises(ValueError, match="not a systemd service unit name"):
        check_service_unit_name(name)


@pytest.mark.parametrize(
    "name", ["../agent.service", "agent service.service", "", "agent", "agent.socket"]
)
def test_the_request_refuses_a_unit_that_is_not_a_systemd_service_unit_name(name):
    with pytest.raises(ValidationError) as refused:
        HostDiagnosticsRequest(management_unit=name)

    assert refused.value.errors()[0]["loc"] == ("management_unit",)


def test_the_request_names_no_unit_by_default():
    assert HostDiagnosticsRequest().management_unit is None
    assert HostDiagnosticsRequest(management_unit="agent.service").management_unit == "agent.service"
