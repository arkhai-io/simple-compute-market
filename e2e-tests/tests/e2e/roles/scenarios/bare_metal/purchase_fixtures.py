"""What the bare-metal purchases share of their purchase profile.

Each bare-metal purchase — the payment deal, the recurring purchase, the rate
servicing, watchdog and dispute rows, and the live modules — buys through a
purchase profile of its own (``purchase_cli``), which its module or conftest
provides. Each re-exports the profile's fulfillment transport and registry
client (``purchase_fulfillment``, ``purchase_registry``) and gives its driver
a buyer configuration naming a fresh SSH public key (``buyer_ssh_config``).
The rate servicing rows and the live modules also build their
``purchase_cleanup`` from ``purchase_cleanup_steps``; the others' cleanups
have steps of their own.
"""

from __future__ import annotations

import base64
import os
from typing import Any

import pytest
from arkhai_bare_metal_buyer.fulfillment import BareMetalFulfillmentTransport
from market_identity import Ed25519Signer

from tests.e2e.roles.helpers.cleanup import CleanupStep
from tests.e2e.roles.helpers.recurring_purchase_stages import recurring_purchase_cleanup
from tests.e2e.roles.scenarios.bare_metal.purchase_driver import (
    purchase_fulfillment_transport,
    purchase_registry_client,
)

#: The OpenSSH wire prefix of an Ed25519 public key: its length-prefixed type
#: name, then the length of the 32-byte key that follows.
_SSH_ED25519_PREFIX = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"


@pytest.fixture(scope="module")
def purchase_fulfillment(purchase_cli) -> BareMetalFulfillmentTransport:
    """The purchase profile's own fulfillment transport."""
    return purchase_fulfillment_transport(purchase_cli)


@pytest.fixture(scope="module")
def purchase_registry(purchase_cli):
    """The registry, signed as the purchase profile rather than the lane buyer."""
    client = purchase_registry_client(purchase_cli)
    yield client
    client.close()


def buyer_ssh_config() -> dict[str, str]:
    """A buyer configuration naming a fresh Ed25519 SSH public key, in its
    OpenSSH form. Only the public key leaves this function's memory: mock
    access never dials it, so its private half is never needed."""
    public = Ed25519Signer(os.urandom(32)).identity.identifier
    public_bytes = base64.urlsafe_b64decode(public + "=" * (-len(public) % 4))
    blob = _SSH_ED25519_PREFIX + public_bytes
    return {"ssh_public_key": "ssh-ed25519 " + base64.b64encode(blob).decode("ascii")}


def purchase_cleanup_steps(purchase_cli: Any, deal_driver: Any, deal_state: Any,
                           provisioning_test_client: Any, *,
                           withdraw_machine: bool = False) -> list[CleanupStep]:
    """Whatever the stages left: a held job, a purchase command still running,
    an approved deal no ending began to end, ended by the buyer's own stop,
    the gates' rules, a provisioning job still running, and the pool override.

    The gates are opened first, since a removed rule leaves a job it holds
    waiting. With ``withdraw_machine``, the driver's ``withdraw_machine``
    takes the machine it declared out of publication, once provisioning has
    drained and before the pool override is removed. That place carries no
    invariant: a disabled host refuses only a new delivery's submission, so a
    job already dispatched, which the drain waits for, and a later reclaim run
    on it either way; removing the pool override runs no publication; and
    each step runs whether or not an earlier one failed (``run_cleanup``).
    """
    rules = provisioning_test_client.bare_metal_rules
    return [
        ("open the row's mock gates", deal_driver.open_gates),
        *recurring_purchase_cleanup(purchase_cli, deal_driver, deal_state),
        ("remove the access-grant mock rule",
         lambda: rules.delete_rule(deal_driver.create_rule_id)),
        ("remove the access-reclaim mock rule",
         lambda: rules.delete_rule(deal_driver.teardown_rule_id)),
        ("drain provisioning", lambda: provisioning_test_client.drain(timeout=30)),
        *([("withdraw the machine from publication", deal_driver.withdraw_machine)]
          if withdraw_machine else []),
        ("remove the pool override", deal_driver.remove_pool_override),
    ]
