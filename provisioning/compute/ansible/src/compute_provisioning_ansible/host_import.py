"""Importing hosts from an Ansible inventory file.

Host import belongs to the Ansible implementation rather than the family's host
routes: it takes an INI inventory, a format only this implementation reads, so
a domain served by another executor never sees it in the family contract.
"""

from __future__ import annotations

from compute_provisioning.hosts.service import HostAuthority, PoolChangeRefusedError
from compute_provisioning.route_errors import ProvisioningRouteError
from compute_provisioning_contracts import HostListResponse

from .inventory import parse_inventory_ini


class AnsibleHostImportRouteService:
    """Import hosts from an uploaded INI inventory, without a web framework.

    Upsert, append-only: every host the file lists is inserted or updated,
    whatever section lists it, and a host the file does not list is untouched.
    The import is one transaction: a pool move a pool-change hook refuses
    answers 409 and leaves every host as it was.
    """

    def __init__(self, host_authority: HostAuthority) -> None:
        self._hosts = host_authority

    def import_hosts(self, content: bytes, ssh_key_type: str = "path") -> HostListResponse:
        try:
            ini_text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProvisioningRouteError(400, f"Could not read uploaded file: {exc}") from exc
        try:
            hosts = list(
                self._hosts.apply_inventory(parse_inventory_ini(ini_text, key_material=ssh_key_type))
            )
        except PoolChangeRefusedError as exc:
            raise ProvisioningRouteError(409, str(exc)) from exc
        except ValueError as exc:
            raise ProvisioningRouteError(400, str(exc)) from exc
        return HostListResponse(hosts=hosts, total=len(hosts))


__all__ = ["AnsibleHostImportRouteService"]
