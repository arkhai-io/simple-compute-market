"""The registry write-key check: each registry key judged without a write.

Each key the storefront's ``[registry.auth]`` holds is presented, signed as the
storefront, to its registry's write-key check, which judges it as a write would
be judged and writes nothing. Only the registry's own refusal of the key is
definitive: it is the issuer's word about the key, and the registry states it by
its body code, ``key_refused`` for a key it does not know or has revoked and
``key_not_write_scoped`` for one granting no write. Any other 401 or 403 is the
registry's admission refusing the request — its proof, its clock or its role —
before the key is judged, and says nothing about the key. A registry that does not serve
the check answers it as an unknown route, 404 or 405, and its key is reported
installed but not verified, naming the registry: nothing is known of the key
there. Every other failure — a server error, throttling, an answer that fails its
signature, or no answer — is an unknown, which says nothing about the key. So is
a success that does not state a granted write key: the check passes only on an
answer whose ``granted`` is true and whose ``scope`` is ``write``.

The registry is named by the URL the configuration names it by, without any part
of it that may carry a credential; the key is never reported, nor any text of the
registry's answer.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from urllib.parse import urlsplit, urlunsplit

import httpx
from market_config.registry_url import normalize_registry_url
from market_identity import Signer
from registry_client import (
    KEY_NOT_WRITE_SCOPED as REGISTRY_KEY_NOT_WRITE_SCOPED,
    KEY_REFUSED as REGISTRY_KEY_REFUSED,
    RegistryClientError,
    SyncRegistryClient,
    WriteAccessCheckResponse,
)

from core_storefront.connection.checks import (
    CONFIGURATION,
    KEY_NOT_WRITE_SCOPED,
    KEY_REFUSED,
    NOT_APPLICABLE,
    OK,
    REFUSED,
    REGISTRY_CHECK_UNAVAILABLE,
    SERVICE_ERROR,
    UNREACHABLE,
    CheckResult,
    CheckStatus,
    RegistryCheck,
)
from core_storefront.multi_registry_client import RegistryAuthorityTrust

RegistryClientFactory = Callable[[str, str, RegistryAuthorityTrust], SyncRegistryClient]
"""Builds the client presenting a key, ``(url, key, trust)``, to one registry."""

#: How long one registry's check may take, in seconds.
REGISTRY_CHECK_TIMEOUT_SECONDS = 10.0

#: What names a registry whose configured URL cannot be printed safely.
_UNPRINTABLE_REGISTRY = "(a registry URL that cannot be shown)"


def seller_registry_clients(
    signer: Signer,
    *,
    transport: httpx.BaseTransport | None = None,
    timeout: float = REGISTRY_CHECK_TIMEOUT_SECONDS,
) -> RegistryClientFactory:
    """The clients the check presents each key through: signed as the storefront,
    in the ``seller`` role, accepting only answers its registry's pinned
    principals sign."""

    def build(url: str, key: str, trust: RegistryAuthorityTrust) -> SyncRegistryClient:
        return SyncRegistryClient(
            url,
            signer=signer,
            caller_role="seller",
            expected_registries=trust.principals,
            registry_authority=trust.authority,
            timeout=timeout,
            transport=transport,
            api_key=key,
        )

    return build


def registry_identifier(url: str) -> str:
    """``url`` as a result or a refusal names its registry: without the user information, query
    and fragment, any of which may carry a credential. A URL whose parts cannot be
    told apart with certainty, such as one whose password holds an unencoded
    slash, is not printed at all."""

    try:
        parts = urlsplit(url)
        parts.port  # raises ValueError for a port that is not a number
    except ValueError:
        return _UNPRINTABLE_REGISTRY
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or "@" in parts.path + parts.query + parts.fragment
    ):
        return _UNPRINTABLE_REGISTRY
    host = parts.netloc.rpartition("@")[2]
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def classify_write_access(
    registry: str, check: Callable[[], WriteAccessCheckResponse]
) -> RegistryCheck:
    """``registry``'s answer to ``check``, the write-key check of one key."""

    try:
        answer = check()
    except RegistryClientError as exc:
        status = exc.status_code
        if status == 401 and exc.code == REGISTRY_KEY_REFUSED:
            return RegistryCheck(
                registry, "failed", KEY_REFUSED,
                f"the registry at {registry} does not know its key, or has revoked it: "
                "replace the key in [registry.auth]",
                definitive=True,
            )
        if status == 403 and exc.code == REGISTRY_KEY_NOT_WRITE_SCOPED:
            return RegistryCheck(
                registry, "failed", KEY_NOT_WRITE_SCOPED,
                f"the registry at {registry} grants its key no write: "
                "replace it in [registry.auth] with a write key",
                definitive=True,
            )
        if status in (401, 403):
            return RegistryCheck(
                registry, "failed", REFUSED,
                f"the registry at {registry} refused the check's request with HTTP {status} "
                "before judging its key: check the storefront's signing identity, its clock "
                "and its role, and run the check again",
            )
        if status in (404, 405):
            return RegistryCheck(
                registry, "not_run", REGISTRY_CHECK_UNAVAILABLE,
                f"the registry at {registry} serves no write-key check: "
                "its key is installed, and cannot be verified there",
            )
        return RegistryCheck(
            registry, "failed", SERVICE_ERROR,
            f"the registry at {registry} answered the check with HTTP {status}, "
            "which does not judge the key: run the check again",
        )
    except httpx.HTTPError:
        return RegistryCheck(
            registry, "failed", UNREACHABLE,
            f"the registry at {registry} did not answer: check that it is reachable "
            "and run the check again",
        )
    except (KeyError, TypeError, ValueError):
        return _no_grant(registry)
    if answer.granted is not True or answer.scope != "write":
        return _no_grant(registry)
    return RegistryCheck(registry, "ok", OK, write_key_required=answer.write_key_required)


def _no_grant(registry: str) -> RegistryCheck:
    return RegistryCheck(
        registry, "failed", SERVICE_ERROR,
        f"the registry at {registry} answered the check without stating a granted "
        "write key, which does not judge the key: run the check again",
    )


def check_registry_write(
    keys: Mapping[str, str],
    authorities: Mapping[str, RegistryAuthorityTrust],
    *,
    client: RegistryClientFactory,
) -> CheckResult:
    """The ``registry_write`` check of every key in ``keys``, by registry URL.

    ``authorities`` pins each registry by its normalized URL. A key whose
    registry is not pinned cannot be checked, since no answer from it could be
    verified, and fails as configuration. The check is ``failed`` when any
    registry's is, definitive when any such failure is, its code then the first
    definitive failure's and otherwise the first failure's; else ``not_run``
    when any registry could not check its key; else ``ok``. The action leads
    with the registry whose answer gives the code. With no key, it does not
    apply.
    """

    pins = {normalize_registry_url(url): trust for url, trust in authorities.items()}
    entries: list[RegistryCheck] = []
    for url, key in keys.items():
        if not key:
            continue
        shown = registry_identifier(url)
        trust = pins.get(normalize_registry_url(url))
        if trust is None:
            entries.append(
                RegistryCheck(
                    shown, "failed", CONFIGURATION,
                    f"[registry.auth] holds a key for {shown}, which [registry.authorities] "
                    "does not pin: pin the registry, or remove the key",
                )
            )
            continue

        def present(url: str = url, key: str = key, trust: RegistryAuthorityTrust = trust):
            with client(url, key, trust) as registry:
                return registry.check_write_access()

        entries.append(classify_write_access(shown, present))
    if not entries:
        return CheckResult.not_run("registry_write", NOT_APPLICABLE)
    status: CheckStatus = "ok"
    for candidate in ("failed", "not_run"):
        if any(entry.status == candidate for entry in entries):
            status = candidate
            break
    # A definitive refusal leads: the check's code, and the action's first
    # registry, are the failure no retry changes.
    leading = next(
        (entry for entry in entries if entry.definitive),
        next((entry for entry in entries if entry.status == status), entries[0]),
    )
    others = [entry for entry in entries if entry is not leading]
    actions = "; ".join(entry.action for entry in (leading, *others) if entry.action)
    return CheckResult(
        name="registry_write",
        status=status,
        code=leading.code,
        action=actions or None,
        definitive=leading.definitive,
        registries=tuple(entries),
    )


__all__ = [
    "REGISTRY_CHECK_TIMEOUT_SECONDS",
    "RegistryClientFactory",
    "check_registry_write",
    "classify_write_access",
    "registry_identifier",
    "seller_registry_clients",
]
