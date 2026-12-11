"""VM executor and Ansible provider contribution bundle."""

from __future__ import annotations

from types import MappingProxyType

from compute_provisioning import (
    ExecutorAdapterBundle,
    ExecutorAdapterContribution,
    JobExecutor,
)
from compute_provisioning.job_fulfillment import JobFulfillmentProvider

from vm_provisioning_adapter.inventory_views import AnsiblePoolDefaultsViews
from vm_provisioning_adapter.services.ansible_pool_config_handler import (
    AnsiblePoolConfigHandler,
)


#: The provider identity this bundle registers.
ANSIBLE_PROVIDER = "vm.ansible"

#: What this bundle's providers declare about needing a host, keyed by
#: provider identity. Read from the provider classes so composition can hand it
#: to the site ledger, which is built before any provider instance exists;
#: composition refuses to start if it disagrees with the registered instances.
HOST_REQUIREMENT = MappingProxyType(
    {ANSIBLE_PROVIDER: JobFulfillmentProvider.needs_host}
)

#: The delivery deadline, in seconds, a pool of this bundle's provider resolves
#: when it states none of its own, keyed by provider identity. Composition
#: hands it to the pool-facts reader as it does the host requirement. Not
#: measured: it equals the deadline the shipped payments clause example states,
#: so a deal accepted at that example's value fits within it, and a site's admin
#: sets any pool's own value through its `delivery_deadline_seconds` tag.
DEFAULT_DELIVERY_DEADLINE = MappingProxyType({ANSIBLE_PROVIDER: 1800})

#: Every action a VM job runs, whether submitted through the operator VM and
#: host routes or by fulfillment create and teardown.
VM_JOB_ACTIONS = frozenset(
    {
        "create",
        "list",
        "start",
        "shutdown",
        "destroy",
        "reboot",
        "undefine",
        "monitor",
        "reset_password",
        "vm_remove",
        "check",
        "diagnose",
    }
)


def build_vm_adapter_bundle(
    *,
    fulfillment_provider: JobFulfillmentProvider,
    pool_config_handler: AnsiblePoolConfigHandler,
    job_executor: JobExecutor,
) -> ExecutorAdapterBundle:
    """VM's contribution. Its relay ports are the family's: their release
    effect, definitions document, and reconciliation compose beside it."""
    return ExecutorAdapterBundle(
        name="vm",
        executors=(
            ExecutorAdapterContribution(
                offering_mode="vm",
                job_executors={action: job_executor for action in VM_JOB_ACTIONS},
            ),
        ),
        fulfillment_providers={ANSIBLE_PROVIDER: fulfillment_provider},
        pool_config_handlers={ANSIBLE_PROVIDER: pool_config_handler},
        inventory_views=(AnsiblePoolDefaultsViews(provider=ANSIBLE_PROVIDER),),
    )
