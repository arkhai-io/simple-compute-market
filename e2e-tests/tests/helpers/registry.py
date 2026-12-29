"""Builds every registry client the harness uses."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from market_identity import Identity, TrustedIdentitySet, create_signer
from market_signed_http import NetworkTransport
from market_signed_http.fixtures.answer_check import AnswerCheck
from registry_client import RegistryClient, signed_client, specification


def checked_registry_client(url: str, **options: Any) -> RegistryClient:
    """A client of the registry at ``url`` that holds every whole answer to the registry's
    API specification. ``options`` are ``signed_client``'s: the signer, its role, the
    principals trusted to answer, and any keys."""

    return signed_client(
        url, transport=AnswerCheck(NetworkTransport(), specification(), url), **options
    )


def settings_registry_client(
    registry: Mapping[str, Any], buyer: Mapping[str, Any]
) -> RegistryClient:
    """The buyer's client of the registry the run's settings name, given the
    ``registry_settings`` and ``buyer_settings`` fixtures."""

    credential, identifier = buyer.get("marketplace_credential"), registry.get("identifier")
    if not credential or not identifier:
        pytest.fail("reading the registry requires a buyer credential and the registry's identifier")
    return checked_registry_client(
        str(registry["api_url"]).rstrip("/"),
        signer=create_signer("eip191", credential),
        role="buyer",
        trusted=TrustedIdentitySet(identities=(Identity(scheme="eip191", identifier=identifier),)),
    )
