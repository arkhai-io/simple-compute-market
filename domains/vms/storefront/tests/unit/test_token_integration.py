"""Token metadata resolves from ``market_alkahest.token``; the storefront keeps no token registry."""
import pytest


def test_erc20_token_metadata_resolves_from_service():
    """ERC20TokenMetadata in pydantic_models is the same class as in market_alkahest.token."""
    from arkhai_vms_listings.models import ERC20TokenMetadata as CoreMeta
    from market_alkahest.token import ERC20TokenMetadata as ServiceMeta
    assert CoreMeta is ServiceMeta


def test_core_token_registry_module_removed():
    """The storefront has no ``token_registry`` module."""
    with pytest.raises(ModuleNotFoundError):
        import market_storefront.utils.token_registry  # noqa: F401
