"""What a call to a site's client raises when it does not succeed, and how that is told."""

from __future__ import annotations

import httpx
from market_signed_http import RefusalError
from pydantic import ValidationError

#: An answer that is not a verified success; no answer, or one that cannot be decoded; and
#: a verified one whose members its specification does not describe.
SITE_ERRORS = (RefusalError, httpx.RequestError, ValidationError)


def site_reason(exc: Exception) -> str:
    """Why a site call failed: a refusal in the site's own words where it stated any."""

    return (exc.reason if isinstance(exc, RefusalError) else str(exc)) or type(exc).__name__
