# Same-package contract fixtures for market-storefront boundary messages.
#
# These are importable as ``tests.fixtures.*`` from any test file within
# ``domains/vms/storefront/`` because pytest adds the package root to
# sys.path.
#
# A message another package produces comes from that package's own ``fixtures``
# module, as the provisioning service's answers come from
# ``compute_provisioning_client.fixtures.service``.
