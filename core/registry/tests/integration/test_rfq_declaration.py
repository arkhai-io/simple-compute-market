"""The RFQ declaration as the registry serves it, and the switch serving it.

Application integration: the running registry, in process, through the typed
client. A registry offering RFQs mounts their routes when it starts, which this
suite's process does not, so a test reading the declaration mounts them as such
a registry would (``rfqs_offered``); the composition root's own mounting is shown
by starting it in a process of its own.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from registry_client import RegistryClientError

from core_registry.api.filter_spec import compute_etag, get_loaded_spec
from core_registry.rfq_declaration import current_rfq_declaration
from tests.integration.conftest import new_keyset_text


async def test_a_registry_offering_rfqs_serves_the_declaration_it_derived(registry_client, rfqs_offered) -> None:
    declaration = await registry_client.get_rfq_filter_spec()

    spec = get_loaded_spec()
    assert declaration.derived_from.id == spec.schema_identity.id
    assert declaration.derived_from.version == spec.version
    assert declaration.derived_from.etag == compute_etag(spec)
    assert declaration.etag == current_rfq_declaration().etag
    assert declaration.rfq_shape["additionalProperties"] is False
    assert "gpu_count" in declaration.rfq_shape["properties"]["requirements"]["properties"]
    assert {"region", "start_from", "sla_min"} <= {item["name"] for item in declaration.filters}


async def test_a_registry_not_offering_rfqs_does_not_serve_the_declaration(registry_client) -> None:
    with pytest.raises(RegistryClientError) as refused:
        await registry_client.get_rfq_filter_spec()

    assert refused.value.status_code == 404
    assert json.loads(refused.value.body) == {"code": "operation_not_served", "operation": "rfq.filter.get"}


@pytest.mark.parametrize(("enabled", "mounted"), (("true", "True"), ("false", "False")))
def test_the_composition_mounts_the_rfq_routes_only_with_rfqs_on(enabled, mounted) -> None:
    """The composition root itself, started in a process of its own with
    ``REGISTRY_RFQS_ENABLED`` set, and the keyset its settings then require: its
    app serves ``/rfqs/filter-spec`` only when on."""

    started = subprocess.run(
        [
            sys.executable,
            "-c",
            "import core_registry.main as m; "
            "print(any(getattr(r, 'path', None) == '/rfqs/filter-spec' for r in m.api.routes))",
        ],
        env={**os.environ, "REGISTRY_RFQS_ENABLED": enabled, "REGISTRY_INTRODUCTION_CUSTODY_KEYSET": new_keyset_text()},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode == 0, started.stderr
    assert started.stdout.strip().splitlines()[-1] == mounted
