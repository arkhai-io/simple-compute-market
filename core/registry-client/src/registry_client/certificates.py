"""The account certificate a client carries, and the refusal of a write for want of a
grant, told with what the client knew of its certificate."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Protocol

import httpx
from market_signed_http import RefusalError

#: The code a registry refuses a gated write with when it presents no grant.
ADMISSION_REQUIRED = "admission_required"


@dataclass(frozen=True)
class NoCertificate:
    """Why a certificate source has no certificate to give: ``reason`` says so in
    words its caller can show, such as the issuer being unreachable or no session
    being live."""

    reason: str


class CertificateSource(Protocol):
    """Gives the account certificate a client carries in ``Market-Account``.

    Asked before each signed request, so a retry carries whatever certificate the
    source holds then; it answers the compact certificate, or :class:`NoCertificate`,
    and the request is then signed without one.
    """

    def certificate(self) -> str | NoCertificate:
        """The certificate to carry, or why there is none."""
        ...


class AdmissionRequiredError(RefusalError):
    """A gated write the registry refused because it presented no grant its operation accepts.

    ``accepts`` is what the operation grants on, as the registry named it: ``write_key``,
    and ``account`` where it grants to accounts. ``certificate_sent`` says whether the
    request carried an account certificate, and ``no_certificate`` is the certificate
    source's reason when it gave none, ``None`` where it gave one or the client has no
    source; so a caller explains the refusal, and names its remedy, without reading the
    client.
    """

    def __init__(
        self,
        refusal: RefusalError,
        *,
        accepts: tuple[str, ...],
        certificate_sent: bool,
        no_certificate: NoCertificate | None,
    ) -> None:
        super().__init__(
            str(refusal),
            operation_id=refusal.operation_id,
            status=refusal.status,
            body=refusal.body,
            code=refusal.code,
        )
        self.accepts = accepts
        self.certificate_sent = certificate_sent
        self.no_certificate = no_certificate


#: What the source gave the request being sent. Each request is sent within one task, so
#: requests sent at once do not read one another's.
_given: ContextVar[str | NoCertificate | None] = ContextVar("registry_client_certificate", default=None)


def carried_from(source: CertificateSource) -> str | None:
    """The certificate ``source`` gives the request being signed, kept for its refusal."""

    given = source.certificate()
    _given.set(given)
    return given if isinstance(given, str) else None


class ExplainedAdmission(httpx.AsyncBaseTransport):
    """Raises ``signing``'s refusals, and :class:`AdmissionRequiredError` for one that asks
    for a grant."""

    def __init__(self, signing: httpx.AsyncBaseTransport) -> None:
        self._signing = signing

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        _given.set(None)
        try:
            return await self._signing.handle_async_request(request)
        except RefusalError as refusal:
            match refusal.body:
                case {"code": code, "accepts": [*accepts]} if code == ADMISSION_REQUIRED:
                    given = _given.get()
                    raise AdmissionRequiredError(
                        refusal,
                        accepts=tuple(accepts),
                        certificate_sent=isinstance(given, str),
                        no_certificate=given if isinstance(given, NoCertificate) else None,
                    ) from refusal
            raise

    async def aclose(self) -> None:
        await self._signing.aclose()
