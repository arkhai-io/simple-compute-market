"""POST each event as JSON to one configured endpoint.

Covers a chat webhook, an automation runner, a seller's own API, or a personal
bot without the marketplace learning any of their formats. Failures report a
status code and never the URL, which commonly carries the operator's own token.

With ``sign = true`` the request is signed with the process's marketplace
signer under ``kit/identity``'s version 3 profile, as the role and operation the
composition building the sink states, so the receiving API can verify the sender
against the principal it already trusts rather than relying on the secrecy of its
URL. A delivery's receiver is an endpoint known only by its URL, not a marketplace
authority with a principal, so the signature covers the configured URL as its
target URI in place of an audience: a delivery made for one endpoint fails
verification at any other. The signed resource is the deliverable's reference, and
the signed body the bytes sent, the same JSON an unsigned instance sends.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from typing import Any

import injected_time
from market_identity import MarketRequest, Signer, sign_market_request
from pydantic import Field

from ..sinks import (
    DeclaredSink,
    Deliverable,
    DeliveryError,
    DeliverySink,
    SigningAs,
    SinkSettings,
)


class WebhookSinkSettings(SinkSettings):
    url: str = Field(
        min_length=1,
        repr=False,
        json_schema_extra={"secret": True},
    )
    headers: dict[str, str] = Field(
        default_factory=dict,
        repr=False,
        json_schema_extra={"secret": True},
    )
    send: str = "json"
    sign: bool = False


def _signature_headers(
    signer: Signer, signing: SigningAs, data: bytes, resource: str, url: str
) -> dict[str, str]:
    now = injected_time.now()
    signed = sign_market_request(
        signer=signer,
        request=MarketRequest(
            method="POST",
            role=signing.role,
            operation=signing.operation,
            resource=resource,
            request_id=uuid.uuid4().hex,
            origin=now,
        ),
        body=data,
        created=now,
        target_uri=url,
    )
    return signed.headers


def build_webhook_sink(
    settings: Mapping[str, Any],
    *,
    signer: Signer | None = None,
    signing: SigningAs | None = None,
) -> DeliverySink:
    """Configure the POST-to-an-endpoint sink.

    A signing webhook signs with ``signer`` as ``signing`` names, both given by
    the composition building it.
    """

    config = WebhookSinkSettings.model_validate(dict(settings))
    if config.sign and signer is None:
        raise ValueError("a signing webhook requires the process's marketplace signer")
    if config.sign and signing is None:
        raise ValueError(
            "a signing webhook requires the role and operation its composition signs as"
        )
    if not config.url.startswith(("http://", "https://")):
        raise ValueError("webhook sink url must be an http or https URL")
    if config.send not in {"json", "text"}:
        raise ValueError("webhook sink send must be 'json' or 'text'")
    timeout = config.timeout_seconds

    def deliver_to_webhook(event: Deliverable) -> None:
        if config.send == "text":
            body: Any = {"text": event.rendered}
        else:
            body = event.payload()
        data = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
        signed_headers: dict[str, str] = {}
        if config.sign and signer is not None and signing is not None:
            signed_headers = _signature_headers(signer, signing, data, event.reference, config.url)
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            config.url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                **config.headers,
                **signed_headers,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as exc:
            # The URL is deliberately absent: a webhook URL is usually the
            # credential, and this string is written to an operator's log.
            raise DeliveryError(
                f"the configured endpoint returned status {exc.code}"
            ) from exc
        except urllib.error.URLError as exc:
            raise DeliveryError(
                f"the configured endpoint was unreachable ({type(exc.reason).__name__})"
            ) from exc
        except OSError as exc:
            raise DeliveryError(
                f"the configured endpoint could not be reached ({type(exc).__name__})"
            ) from exc
        if status is not None and int(status) >= 400:
            raise DeliveryError(f"the configured endpoint returned status {status}")

    return deliver_to_webhook


#: The installed sink: its factory with the settings model it declares.
WEBHOOK_SINK = DeclaredSink(build_webhook_sink, WebhookSinkSettings)


__all__ = [
    "WEBHOOK_SINK",
    "WebhookSinkSettings",
    "build_webhook_sink",
]
