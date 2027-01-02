"""The Ansible configuration the service exports for every playbook it runs.

The profile's ``ansible_cfg`` is passed through verbatim, so an operator's own
configuration, a log file included, is never overridden; without one the
packaged configuration applies. The service never sets a log path itself. The
shared roles' directory is a setting beside it, exported the same way.
Settings and the environment are handed in, so no process state is touched.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from compute_provisioning_ansible import DEFAULT_ANSIBLE_CONFIG

from compute_provisioning_service.app_runtime import apply_ansible_config
from compute_provisioning_service.config import Settings, _load_bootstrap


def test_an_operators_configuration_is_exported_verbatim(tmp_path) -> None:
    operator_config = tmp_path / "operator.cfg"
    operator_config.write_text("[defaults]\nlog_path = /var/log/ansible.log\n", encoding="utf-8")
    environ: dict[str, str] = {}

    apply_ansible_config(SimpleNamespace(ansible_cfg=str(operator_config)), environ)

    assert environ == {"ANSIBLE_CONFIG": str(operator_config)}


@pytest.mark.parametrize(
    "config",
    [
        SimpleNamespace(ansible_cfg=""),
        SimpleNamespace(ansible_cfg="   "),
        SimpleNamespace(ansible_cfg=None),
        SimpleNamespace(),
    ],
    ids=["empty", "blank", "null", "absent"],
)
def test_without_one_the_packaged_configuration_is_exported(config) -> None:
    environ: dict[str, str] = {}

    apply_ansible_config(config, environ)

    assert environ == {"ANSIBLE_CONFIG": str(DEFAULT_ANSIBLE_CONFIG)}


def _exported_under_production(directory: Path, profile: str) -> dict[str, str]:
    """What startup exports with the profiles the chart selects, ``profile``
    being the ConfigMap's and the Secret's stating no Ansible path."""
    (directory / "config-production.yml").write_text(profile, encoding="utf-8")
    (directory / "config-provisioning-secrets.yml").write_text("{}\n", encoding="utf-8")
    loaded = _load_bootstrap(
        config_directory=str(directory), active_profiles="production,provisioning-secrets"
    )
    environ: dict[str, str] = {}
    apply_ansible_config(Settings(loaded.settings), environ)
    return environ


def test_the_production_profiles_export_the_packaged_roles_path(tmp_path) -> None:
    environ = _exported_under_production(tmp_path, "log_level: info\n")
    assert environ["ANSIBLE_ROLES_PATH"] == "/opt/provisioning/compute/iac/ansible/roles"


def test_a_profile_stating_another_roles_path_exports_that_one(tmp_path) -> None:
    environ = _exported_under_production(tmp_path, 'ansible_roles_path: "/srv/roles"\n')
    assert environ["ANSIBLE_ROLES_PATH"] == "/srv/roles"


def test_an_empty_roles_path_exports_none(tmp_path) -> None:
    environ = _exported_under_production(tmp_path, 'ansible_roles_path: ""\n')
    assert "ANSIBLE_ROLES_PATH" not in environ
