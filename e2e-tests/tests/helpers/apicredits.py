"""Builds every client of the API-credit storefront and of the API-credit service that the
harness uses."""

from __future__ import annotations

from typing import Any

import apicredits_service_client
import apicredits_storefront_client
from apicredits_service_client import CreditsServiceClient
from apicredits_storefront_client import CreditsStorefrontClient
from market_signed_http import NetworkTransport
from market_signed_http.fixtures.answer_check import AnswerCheck


def checked_credits_storefront_client(url: str, **options: Any) -> CreditsStorefrontClient:
    """A client of the API-credit storefront at ``url`` that holds every whole answer to the
    storefront's API specification. ``options`` are its ``signed_client``'s: the signer, its
    role, and the principals trusted to answer."""

    check = AnswerCheck(NetworkTransport(), apicredits_storefront_client.specification(), url)
    return apicredits_storefront_client.signed_client(url, transport=check, **options)


def checked_credits_service_client(url: str, **options: Any) -> CreditsServiceClient:
    """A client of the API-credit service at ``url``, held to the service's API specification
    as ``checked_credits_storefront_client`` is to the storefront's."""

    check = AnswerCheck(NetworkTransport(), apicredits_service_client.specification(), url)
    return apicredits_service_client.signed_client(url, transport=check, **options)
