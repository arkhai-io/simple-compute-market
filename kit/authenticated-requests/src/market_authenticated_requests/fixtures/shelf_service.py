"""The shelf service, over items held in memory: its specification declares an
operation of each access, a resource bound from the path, the query and the body, both
retry rules, and two conditions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import injected_time
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict

from market_authenticated_requests.service_routes import Handler, ServiceRoutes
from market_authenticated_requests.specification import Specification, load_specification

#: The operation that sets the shelf service's time, as its admission core is given it.
TIME_SETTING_OPERATION = "time_set"


class ItemCreate(BaseModel):
    model_config = ConfigDict(extra="allow")

    item: str
    value: int
    note: str | None = None


class ItemRaise(BaseModel):
    value: int


def load_shelf_specification() -> Specification:
    return load_specification("market_authenticated_requests.fixtures")


@dataclass
class ShelfService:
    """The service's items, and what a test reads of its handlers: each operation
    dispatched, and the admitted request each signed one was given."""

    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    dispatched: list[str] = field(default_factory=list)
    admitted: list[Any] = field(default_factory=list)

    def routes(self, *, archive: bool = False, time_is_injected: bool = False) -> ServiceRoutes:
        return ServiceRoutes(
            load_shelf_specification(),
            self.handlers(),
            conditions={"archive": archive, "injected-time": time_is_injected},
        )

    def handlers(self) -> dict[str, Handler]:
        return {
            "list_items": self.list_items,
            "create_item": self.create_item,
            "read_item": self.read_item,
            "describe_search": self.describe_search,
            "raise_item": self.raise_item,
            "read_shelf_entry": self.read_shelf_entry,
            "read_archive": self.read_archive,
            "set_time": self.set_time,
        }

    async def list_items(self) -> dict[str, Any]:
        self.dispatched.append("list_items")
        return {"items": list(self.items.values()), "total": len(self.items)}

    async def create_item(self, body: ItemCreate, request: Request) -> dict[str, Any]:
        self._dispatch("create_item", request)
        if body.item in self.items:
            raise HTTPException(409, "the item exists")
        self.items[body.item] = body.model_dump()
        return self.items[body.item]

    async def read_item(self, item: str, request: Request) -> dict[str, Any]:
        self._dispatch("read_item", request)
        return self._held(item)

    async def describe_search(self) -> dict[str, list[str]]:
        self.dispatched.append("describe_search")
        return {"fields": ["item", "value"]}

    async def raise_item(self, item: str, body: ItemRaise, request: Request) -> dict[str, Any]:
        self._dispatch("raise_item", request)
        held = self._held(item)
        held["value"] = max(held["value"], body.value)
        return held

    async def read_shelf_entry(self, shelf: str, item: str, request: Request) -> dict[str, str]:
        self._dispatch("read_shelf_entry", request)
        return {"shelf": shelf, "item": item}

    async def read_archive(self, request: Request) -> dict[str, Any]:
        self._dispatch("read_archive", request)
        return {"items": [], "total": 0}

    async def set_time(self, request: Request) -> dict[str, Any]:
        self._dispatch("set_time", request)
        return injected_time.TimeRouteService(injected_time.installed()).set_time(await request.body())

    def _dispatch(self, operation_id: str, request: Request) -> None:
        self.dispatched.append(operation_id)
        # Absent where the service is composed with no admission core.
        self.admitted.append(getattr(request.state, "authenticated_request", None))

    def _held(self, item: str) -> dict[str, Any]:
        if item not in self.items:
            raise HTTPException(404, "no such item")
        return self.items[item]
