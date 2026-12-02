import pytest

from market_resource_pools import resolve_delivery_deadline

DEFAULTS = {"vm.ansible": 1800, "bare_metal.ansible": 7200}


@pytest.mark.parametrize("defaults", [DEFAULTS, {}, None])
def test_a_stated_number_resolves_that_number_whatever_the_default(defaults):
    tags = {"delivery_deadline_seconds": 900}

    assert resolve_delivery_deadline(tags, "vm.ansible", defaults) == 900


@pytest.mark.parametrize("defaults", [DEFAULTS, {}, None])
def test_a_stated_none_resolves_none_whatever_the_default(defaults):
    tags = {"delivery_deadline_seconds": "none"}

    assert resolve_delivery_deadline(tags, "vm.ansible", defaults) is None


@pytest.mark.parametrize(
    ("provider", "expected"),
    [("vm.ansible", 1800), ("bare_metal.ansible", 7200), ("api.quota", None)],
)
def test_stating_nothing_resolves_the_providers_default_or_none(provider, expected):
    assert resolve_delivery_deadline({}, provider, DEFAULTS) == expected


def test_stating_nothing_with_no_defaults_supplied_resolves_none():
    assert resolve_delivery_deadline({}, "vm.ansible", None) is None


def test_a_changed_default_reaches_a_pool_stating_nothing_and_no_other():
    changed = {"vm.ansible": 3600}

    assert resolve_delivery_deadline({}, "vm.ansible", changed) == 3600
    assert resolve_delivery_deadline(
        {"delivery_deadline_seconds": 900}, "vm.ansible", changed
    ) == 900


@pytest.mark.parametrize("stored", [0, -1, 1.5, None, True, "1800"])
def test_a_stored_value_every_write_refuses_resolves_as_stating_nothing(stored):
    # Only a pool stored before the tag was read can carry one.
    tags = {"delivery_deadline_seconds": stored}

    assert resolve_delivery_deadline(tags, "vm.ansible", DEFAULTS) == 1800
