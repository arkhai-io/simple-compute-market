# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

"""What answers each of the contract's operations, once its request is admitted.

`admitted` is what the composer's admission dependency gave for the request. A handler
returns the answer as its route serves it: a JSON value or a response.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Optional, Protocol

from fastapi import Request


class GetRegistryDescriptorHandler(Protocol):
    """Read who the registry is and how it admits requests."""

    async def __call__(
        self,
        request: Request,
        admitted: Any,
    ) -> Any: ...


class GetFilterSpecHandler(Protocol):
    """Read the listing shape and the filters the registry honours."""

    async def __call__(
        self,
        request: Request,
        admitted: Any,
    ) -> Any: ...


class ListListingsHandler(Protocol):
    """Search the registry's listings."""

    async def __call__(
        self,
        request: Request,
        admitted: Any,
        *,
        status: str,
        publisher_scheme: Optional[str],
        publisher_identifier: Optional[str],
        limit: int,
        offset: int,
        filter_spec_etag: Optional[str],
        filters: Mapping[str, str],
    ) -> Any: ...


class GetListingHandler(Protocol):
    """Read one listing."""

    async def __call__(
        self,
        request: Request,
        admitted: Any,
        *,
        listing_id: str,
    ) -> Any: ...
