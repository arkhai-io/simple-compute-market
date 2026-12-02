"""Bare-metal runtime entry point consumed by service composition."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from compute_provisioning.hosts import ExecutionHost
from compute_provisioning import TeardownRerunPolicy
from compute_provisioning.job_fulfillment import JobFulfillmentProvider
from compute_provisioning.jobs.submission import JobSubmissionService
from compute_provisioning_ansible import AnsibleJobExecutor, MockAnsibleRunner
from compute_provisioning_ansible.runner import AnsibleRunner

from bare_metal_provisioning_adapter.bundle import (
    DEFAULT_DELIVERY_DEADLINE,
    HOST_REQUIREMENT,
    OPERATOR_REPAIRABLE_FAILURES,
    build_bare_metal_adapter_bundle,
)
from bare_metal_provisioning_adapter.codec import BareMetalAnsibleCodec
from bare_metal_provisioning_adapter.services.bare_metal_fulfillment_plan import (
    BareMetalFulfillmentPlan,
)
from bare_metal_provisioning_adapter.services.bare_metal_pool_config_handler import (
    BareMetalPoolConfigHandler,
)
from bare_metal_provisioning_adapter.services.mock_output import bare_metal_mock_output


@dataclass
class BareMetalProvisioningRuntime:
    fulfillment_provider: JobFulfillmentProvider
    pool_config_handler: BareMetalPoolConfigHandler
    # Runs the bare-metal access playbook: the real Ansible runner, or under
    # the mock profile this adapter's own mock.
    ansible_service: Any
    playbook_path: Any
    settings: Any
    relay_resolver: Any = None
    adopt_host_key: Callable[[ExecutionHost, str], ExecutionHost] | None = None

    def job_executor(self) -> AnsibleJobExecutor:
        """What runs both bare-metal access actions."""
        return AnsibleJobExecutor(
            self.ansible_service,
            BareMetalAnsibleCodec(relay_resolver=self.relay_resolver),
            self.playbook_path,
            timeout_seconds=self.settings.ansible_timeout_seconds,
            adopt_host_key=self.adopt_host_key,
            additional_non_retryable_errors=self.settings.additional_non_retryable_errors,
        )

    @property
    def mock_executor(self):
        """This adapter's mock runner, or ``None`` outside the mock profile."""
        if isinstance(self.ansible_service, MockAnsibleRunner):
            return self.ansible_service
        return None

    def adapter_bundle(self):
        return build_bare_metal_adapter_bundle(
            fulfillment_provider=self.fulfillment_provider,
            pool_config_handler=self.pool_config_handler,
            job_executor=self.job_executor(),
        )


def build_bare_metal_runtime(
    *,
    job_engine,
    job_submission: JobSubmissionService,
    config,
    teardown_rerun_policy: TeardownRerunPolicy,
    relay_port_allocator=None,
    relay_resolver=None,
    connection_codecs=None,
    adopt_host_key: Callable[[ExecutionHost, str], ExecutionHost] | None = None,
) -> BareMetalProvisioningRuntime:
    """The bare-metal runtime over the service's one job authority, and its one
    teardown rerun policy, which the release status reads too."""
    active = [
        profile.strip()
        for profile in os.environ.get("ACTIVE_PROFILES", "").split(",")
        if profile.strip()
    ]
    if "mock" in active:
        ansible_service = MockAnsibleRunner(default_output=bare_metal_mock_output)
    else:
        ansible_service = AnsibleRunner(config)
    return BareMetalProvisioningRuntime(
        fulfillment_provider=JobFulfillmentProvider(
            plan=BareMetalFulfillmentPlan(
                playbook_path=config.resolved_bare_metal_playbook_path,
                reclaim_policy=getattr(config, "bare_metal_reclaim_policy", None),
                working_data_policy_id=getattr(config, "bare_metal_working_data_policy_id", None),
                port_allocator=relay_port_allocator,
            ),
            submission=job_submission,
            jobs=job_engine,
            rerun_policy=teardown_rerun_policy,
        ),
        pool_config_handler=BareMetalPoolConfigHandler(
            settings=config, connection_codecs=connection_codecs
        ),
        ansible_service=ansible_service,
        playbook_path=config.resolved_bare_metal_playbook_path,
        settings=config,
        relay_resolver=relay_resolver,
        adopt_host_key=adopt_host_key,
    )
