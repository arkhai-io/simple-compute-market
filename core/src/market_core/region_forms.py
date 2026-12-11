"""The form of a region value: a country, a UN M49 area, or an opaque region token.

A region is a bare string whose form gives its kind. Two letters claim an
ISO 3166-1 alpha-2 country and three digits a UN M49 area; any other trimmed
text of 1 to 64 characters with no control character is an opaque region token,
a provider's own name for where its compute is, such as ``eu-central-1`` or
``Northern Virginia``, which matches only itself. This module knows forms only.
Which countries and areas exist, and which contains which, is the registry's
packaged table, so a client refuses a malformed value before sending it and only
the registry expands containment.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

RegionKind = Literal["country", "area", "token"]

#: The longest region a value may state, in characters.
MAX_REGION_LENGTH = 64

_COUNTRY = re.compile(r"[A-Za-z]{2}")
_AREA = re.compile(r"[0-9]{3}")


def region_kind(value: str) -> RegionKind:
    """The kind ``value``'s form claims, whether or not it is well formed."""

    if _COUNTRY.fullmatch(value):
        return "country"
    if _AREA.fullmatch(value):
        return "area"
    return "token"


def region_form_problem(value: object) -> str | None:
    """Why ``value`` does not have a region's form, or ``None`` when it does.

    The message names no part of the value, so a refusal carrying it discloses
    nothing a caller did not send.
    """

    if not isinstance(value, str):
        return "a region is a string"
    if not value or len(value) > MAX_REGION_LENGTH:
        return f"a region is 1 to {MAX_REGION_LENGTH} characters"
    if value != value.strip():
        return "a region has no surrounding whitespace"
    if any(unicodedata.category(character) == "Cc" for character in value):
        return "a region has no control character"
    return None


__all__ = ["MAX_REGION_LENGTH", "RegionKind", "region_form_problem", "region_kind"]
