"""The bare-metal storefront's configuration, read through its configuration files.

The storefront reads its settings as every storefront does. The packaged
``settings.toml`` supplies each default, then the files under
``$XDG_CONFIG_HOME/arkhai/`` layer over it: ``storefront.toml`` (an operator's
own file), ``storefront.json`` (the public document a chart renders), and the
Secret overlay ``storefront.secrets.toml``, a later file winning on a
conflicting key. Above them sits the loader's environment override layer,
``STOREFRONT_<KEY>`` with ``__`` between nesting levels, the VM storefront's
prefix: the two storefronts never share a process, so one prefix states one
override the same way for either (prefix a value with ``@str`` to keep one
Dynaconf would read as TOML, such as a hex identifier, a string). That layer is
an operator's escape hatch and is never
refused: whether a deployment supplies a value through its environment is a
compliance check of its charts and Compose files, not a decision the storefront
makes at startup (docs/guidance/engineering/configuration.md, "The configuration
system carries every value"). See docs/development/DEPLOYMENT_AND_CONFIG.md for
how the storefronts' files are mounted.

The signing credential never enters these settings: ``[Identity] credential_file``
names the file holding it, which is read only to build the signer.

Keys are the ones the VM storefront uses for the same concepts. Section and key
names are read in any case, as Dynaconf reads them; the names inside a table
keyed by name (sites, service peers, administrators, chains, registry URLs)
keep their spelling. A key the storefront does not read is ignored, as VM's
loader ignores one, so a release still starts on configuration a newer release
wrote; a chart's generated values schema is what refuses a misspelled key.
"""

from __future__ import annotations

import functools
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any

from core_storefront.admission import AUTHENTICATED_REQUESTS_SECTION, authenticated_requests_settings
from core_storefront.administrator_signing import (
    AdministratorConfig,
    AdministratorSigning,
    administrator_signing,
    refuse_seller_command,
    seller_signer,
)
from core_storefront.connection.registry_write import registry_identifier
from core_storefront.connection_config import StorefrontConnectionConfig
from core_storefront.identity_config import (
    AdministratorConfigurationError,
    AdministratorTrust,
    IdentityConfig,
    administrator_trust,
    resolve_storefront_signer,
)
from core_storefront.multi_registry_client import RegistryAuthorityTrust
from core_storefront.service_peers import ServicePeerConfigs
from dynaconf import Dynaconf
from market_alkahest import retired_address_book_keys, retired_address_book_refusal
from market_authenticated_requests import AuthenticatedRequestsSettings
from market_config.explicit_layers import StorefrontLayers, storefront_settings
from market_config.registry_url import normalize_registry_url
from market_config.setting_types import PositiveSeconds, positive_seconds
from market_contact_exchange_storefront import INTRODUCTION_REKEY_INTERVAL_SECONDS
from market_identity import Identity, Signer, TrustedIdentitySet
from market_resource_pools_contracts import UtcAvailability
from market_settlement_runtime.rate_publication import (
    DEFAULT_PREMATURE_STOP_PENALTY_PERIODS,
    PenaltyPeriods,
)
from market_storefront_kit import TimeSourceSetting
from market_storefront_kit import configured_time_source as kit_configured_time_source
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    field_validator,
    model_validator,
)

#: The environment override layer's prefix and its nesting separator.
ENVVAR_PREFIX = "STOREFRONT"
ENVVAR_SEPARATOR = "__"

_DEFAULTS_FILE = Path(__file__).with_name("settings.toml")
#: How many poll intervals an unstated source-confirmation window spans.
_CONFIRMATION_POLL_INTERVALS = 3


class BareMetalConfigurationError(ValueError):
    """The storefront's configuration cannot be read, naming each key at fault.

    Its message names keys and reasons, never a configured value, so it is safe
    to report where an operator reads it.
    """


def _principal_keys_in_any_case(value: Any) -> Any:
    # A principal's own keys, `scheme` and `identifier`, are keys like any
    # other: the override layer states them in upper case.
    if isinstance(value, Mapping):
        return {str(key).lower(): item for key, item in value.items()}
    return value


#: A canonical principal, its keys read in any case.
Principal = Annotated[Identity, BeforeValidator(_principal_keys_in_any_case)]


def _lowered(value: Any) -> Any:
    """Every key lowercased, at every depth, as the settlement kit reads its root."""
    if isinstance(value, Mapping):
        return {str(key).lower(): _lowered(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_lowered(item) for item in value]
    return value


def _detached(value: Any) -> Any:
    """Plain mappings and lists in place of Dynaconf's, keeping key spelling."""
    if hasattr(value, "items"):
        return {str(key): _detached(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_detached(item) for item in value]
    return value


class _Section(BaseModel):
    """A typed section: its own keys read in any case, any other key ignored.

    Its JSON Schema is closed nonetheless. The loader ignores a key it does not
    read, so a release still starts on configuration a newer one wrote; the
    chart's values schema, generated from these models, refuses one, so a
    misspelled key is caught where the configuration is written.
    """

    model_config = ConfigDict(
        extra="ignore", frozen=True, json_schema_extra={"additionalProperties": False}
    )

    @model_validator(mode="before")
    @classmethod
    def _keys_in_any_case(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            return value
        folded: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key).lower()
            if name in folded:
                raise ValueError(f"{key!r} is stated in two spellings")
            folded[name] = item
        return folded


class AdministratorSettings(_Section):
    """One ``[Identity.administrators.<subject>]``: the principals it signs as."""

    principals: list[Principal] = Field(min_length=1, max_length=2)


class ServicePeerSettings(_Section):
    """One ``[Identity.service_peers.<peer>]``: the site it is bound to and its
    principals."""

    role: str
    site_id: str = Field(min_length=1)
    principals: list[Principal] = Field(min_length=1, max_length=2)


class StorefrontIdentitySettings(_Section):
    """``[Identity]``: the storefront's own public principal, the path of the file
    holding its signing credential, its administrators, and the service peers its
    sites are trusted through. The credential itself is never a setting."""

    principal: Principal | None = None
    credential_file: str | None = None
    administrators: dict[str, AdministratorSettings] = Field(default_factory=dict)
    service_peers: dict[str, ServicePeerSettings] = Field(default_factory=dict)


class RegistryAuthoritySettings(_Section):
    """One ``[registry.authorities."<url>"]``: the registry's authority and the
    principals its responses are signed by."""

    authority: str = Field(min_length=1)
    principals: list[Principal] = Field(min_length=1, max_length=2)


class RegistrySettings(_Section):
    """``[registry]``: every registry the storefront publishes to, each pinned.

    ``auth`` maps a registry's URL to the bearer token a registry that gates
    writes requires, sent beside the storefront's signature, never in place of
    it. It is secret, so it belongs in the Secret overlay, and the chart's
    values schema refuses it in public configuration.
    """

    urls: list[str] = Field(default_factory=list)
    authorities: dict[str, RegistryAuthoritySettings] = Field(default_factory=dict)
    auth: dict[str, str] = Field(
        default_factory=dict, repr=False, json_schema_extra={"secret": True}
    )


class CapacitySettings(_Section):
    """``[capacity]``: the sites, how reservations are placed among them, the
    projection poll and publication intervals, and how long a poll's
    confirmation lets the opening recheck confirm a listing."""

    sites: dict[str, str] = Field(default_factory=dict)
    placement: str
    poll_interval: PositiveSeconds
    publication_interval_seconds: PositiveSeconds
    source_confirmation_seconds: PositiveSeconds | None = None

    @model_validator(mode="after")
    def _derived_window_is_usable(self) -> "CapacitySettings":
        # An unstated window is three poll intervals, which can exceed what a
        # timedelta holds although the interval itself does not; unrefused here,
        # the opening recheck would raise at every comparison instead.
        if self.source_confirmation_seconds is not None:
            return self
        try:
            positive_seconds(_CONFIRMATION_POLL_INTERVALS * self.poll_interval)
        except ValueError as exc:
            reason = str(exc)
        else:
            return self
        raise ValueError(
            "poll_interval sets source_confirmation_seconds when it is not "
            f"stated, to {_CONFIRMATION_POLL_INTERVALS} poll intervals, which {reason}"
        )

    @property
    def confirmation_window_seconds(self) -> float:
        """The source-confirmation window: as stated, else three poll intervals."""
        if self.source_confirmation_seconds is not None:
            return self.source_confirmation_seconds
        return _CONFIRMATION_POLL_INTERVALS * self.poll_interval


class ModelPricingSettings(_Section):
    """One ``[pricing.defaults.gpu.<model>]``: the publication clauses for the
    listings of machines with that GPU model, replacing ``[pricing].settlements``
    for them as a whole list; absent defers to it."""

    settlements: list[dict[str, Any]] | None = None

    @field_validator("settlements", mode="before")
    @classmethod
    def _clauses_in_any_case(cls, value: Any) -> Any:
        return _lowered(value)


class PricingDefaultsSettings(_Section):
    """``[pricing.defaults]``: configured terms per GPU model, keyed by the model
    as a machine's shape names it."""

    gpu: dict[str, ModelPricingSettings] = Field(default_factory=dict)


class PricingSettings(_Section):
    """``[pricing]``: the storefront's publication clauses, default lease bounds,
    and default premature-stop penalty multiple.

    A listing's clauses resolve through the pool's override, the pool's hint for
    its GPU model and then for the whole pool, ``[pricing.defaults.gpu.<model>]``,
    and last ``settlements`` here; a pool's override or hint may supply every
    clause, so none is required here. A pool whose maximum lease duration
    resolves to nothing positive publishes with no relative limit. An on-demand
    option whose clause states no premature-stop penalty is published with its
    per-period price times ``default_premature_stop_penalty_periods``; a
    clause's own penalty, even ``"0"``, wins.
    """

    settlements: list[dict[str, Any]] = Field(default_factory=list)
    defaults: PricingDefaultsSettings = Field(default_factory=PricingDefaultsSettings)
    default_max_duration_seconds: StrictInt | None = None
    default_available_until_utc: UtcAvailability | None = None
    default_premature_stop_penalty_periods: PenaltyPeriods = DEFAULT_PREMATURE_STOP_PENALTY_PERIODS

    @field_validator("settlements", mode="before")
    @classmethod
    def _clauses_in_any_case(cls, value: Any) -> Any:
        return _lowered(value)


class NegotiationSettings(_Section):
    """``[negotiation]``: the seller policy chain after the required guards, in
    any form the policy kit normalizes; absent selects the default chain."""

    policies: Any = None


class WalletSettings(_Section):
    """``[Wallet]``: the seller's EVM address, and its key from the Secret overlay."""

    address: str = ""
    private_key: str = Field(default="", repr=False, json_schema_extra={"secret": True})


class IntroductionCustodySettings(_Section):
    """``[introduction_custody]``: introduction custody's keyset and re-encryption cadence.

    The keyset is custody's cleartext Tink keyset, from the Secret overlay;
    custody refuses it absent or malformed, naming the setting, while contact
    exchange is configured. ``rekey_interval_seconds`` is how often the
    re-encryption loop runs.
    """

    keyset: str | None = Field(default=None, repr=False, json_schema_extra={"secret": True})
    rekey_interval_seconds: PositiveSeconds = INTRODUCTION_REKEY_INTERVAL_SECONDS


class TimeSettings(_Section):
    """``[Time]``: the process's time source, ``"wall"`` unless set ``"injected"``.

    Startup installs it before anything reads the time, through
    :func:`configured_time_source`, and refuses any other value naming it.
    """

    source: TimeSourceSetting = "wall"


def configured_authenticated_requests(source: Dynaconf | None = None) -> AuthenticatedRequestsSettings:
    """The ``[authenticated_requests]`` section, its defaults where it is absent.

    Read alone, ahead of the whole model, since the admission core is built
    with the application.
    """
    raw = (source or settings_source()).get(AUTHENTICATED_REQUESTS_SECTION)
    return authenticated_requests_settings({} if raw is None else raw)


def configured_time_source(source: Dynaconf | None = None) -> Any:
    """The value ``[Time] source`` states, or ``None`` when unset.

    Read alone, ahead of the whole model, since the source is installed before
    the application is built.
    """
    return kit_configured_time_source(source or settings_source())


class ChainSettings(_Section):
    """One ``[Chains.<name>]``: an EVM chain the storefront settles Alkahest on.

    Its Alkahest address book is named in ``[Settlement.alkahest.address_books]``;
    the settings model refuses the retired key a chain table once stated it.
    """

    rpc_url: str = Field(min_length=1)
    chain_id: StrictInt | None = None


class BareMetalStorefrontSettings(_Section):
    """Every setting the bare-metal storefront reads.

    The packaged ``settings.toml`` supplies each scalar default, so a field with
    no default here is one the defaults always state.
    """

    base_url: str = Field(min_length=1)
    db_path: str = Field(min_length=1)
    port: StrictInt = Field(ge=1, le=65535)
    negotiation_timeout_seconds: PositiveSeconds
    negotiation_watchdog_interval: PositiveSeconds
    settlement_servicing_interval_seconds: PositiveSeconds
    payment_reconciliation_interval: PositiveSeconds
    #: The kit's servicing cycle's interval; unstated, ``payment_reconciliation_interval``.
    deal_servicing_interval_seconds: PositiveSeconds | None = None
    #: The delivery re-drive's interval; unstated, ``payment_reconciliation_interval``.
    delivery_recovery_interval_seconds: PositiveSeconds | None = None
    identity: StorefrontIdentitySettings = Field(default_factory=StorefrontIdentitySettings)
    # The payments key and the dispute credentials' tokens sit in these two when
    # the overlay states them.
    settlement: dict[str, Any] = Field(default_factory=dict, repr=False)
    dispute: list[dict[str, Any]] = Field(default_factory=list)
    disputecredential: list[dict[str, Any]] = Field(default_factory=list, repr=False)
    use_registry_dispute_authorities: bool = True
    registry: RegistrySettings = Field(default_factory=RegistrySettings)
    capacity: CapacitySettings
    pricing: PricingSettings = Field(default_factory=PricingSettings)
    negotiation: NegotiationSettings = Field(default_factory=NegotiationSettings)
    # Its sinks' credentials sit here when the overlay states them.
    delivery: dict[str, Any] | None = Field(default=None, repr=False)
    wallet: WalletSettings = Field(default_factory=WalletSettings)
    chains: dict[str, ChainSettings] = Field(default_factory=dict)
    time: TimeSettings = Field(default_factory=TimeSettings)
    introduction_custody: IntroductionCustodySettings = Field(
        default_factory=IntroductionCustodySettings
    )
    #: The admission core's settings: the retention of recorded outcomes and
    #: the sweep's interval, each 86400 seconds unless stated.
    authenticated_requests: AuthenticatedRequestsSettings = Field(
        default_factory=AuthenticatedRequestsSettings
    )
    #: ``[StorefrontConnection]``: the connection service's pinned document, the
    #: payout probe's settings, and the connection the secret overlay holds.
    storefrontconnection: StorefrontConnectionConfig = Field(
        default_factory=StorefrontConnectionConfig
    )
    #: A CLI's client-only ``[Administrator]``: the operator's own credential,
    #: on the operator's machine. The server reads nothing from it, and the
    #: chart's values schema refuses it.
    administrator: AdministratorConfig = Field(default_factory=AdministratorConfig)

    @field_validator("administrator", mode="before")
    @classmethod
    def _administrator_in_any_case(cls, value: Any) -> Any:
        return {} if value is None else _lowered(value)

    @field_validator("authenticated_requests", mode="before")
    @classmethod
    def _authenticated_requests_in_any_case(cls, value: Any) -> Any:
        return authenticated_requests_settings(value)

    @field_validator("storefrontconnection", mode="before")
    @classmethod
    def _storefront_connection_in_any_case(cls, value: Any) -> Any:
        return {} if value is None else _lowered(value)

    @field_validator("settlement", mode="before")
    @classmethod
    def _settlement_in_any_case(cls, value: Any) -> Any:
        return {} if value is None else _lowered(value)

    @model_validator(mode="before")
    @classmethod
    def _refuse_retired_address_book_keys(cls, value: Any) -> Any:
        # Unrefused, a key the storefront no longer reads would leave its chain
        # without the book the operator meant it to use.
        if not isinstance(value, Mapping):
            return value
        sections = {str(key).lower(): item for key, item in value.items()}
        settlement = sections.get("settlement")
        chains = sections.get("chains")
        retired = retired_address_book_keys(
            settlement if isinstance(settlement, Mapping) else None,
            chains if isinstance(chains, Mapping) else None,
        )
        if retired:
            raise ValueError("; ".join(map(retired_address_book_refusal, retired)))
        return value

    @property
    def storefront_url(self) -> str:
        """The storefront's public URL, ``base_url``, without a trailing slash."""
        return self.base_url.rstrip("/")

    def identity_config(self) -> IdentityConfig:
        """The storefront's ``[Identity.principal]`` and the path of its
        credential file."""
        principal = self.identity.principal
        if principal is None:
            raise BareMetalConfigurationError(
                "[Identity.principal] is required: the storefront's public principal"
            )
        return IdentityConfig(
            scheme=principal.scheme,
            identifier=principal.identifier,
            credential_file=self.identity.credential_file,
        )

    def signer(self) -> Signer:
        """The storefront's marketplace signer, from ``[Identity.principal]`` and
        the file ``[Identity] credential_file`` names, refused unless the
        credential it holds owns that principal."""
        return resolve_storefront_signer(self.identity_config())

    def administrator_signing(self) -> AdministratorSigning:
        """What an administrator command signs with: the operator's credential
        ``[Administrator.credential]`` names, else the storefront's own; either
        way accepting only answers ``[Identity.principal]`` signs."""
        return administrator_signing(self.identity_config(), self.administrator)

    def seller_signer(self, command: str) -> Signer:
        """The storefront's own signer for the seller command ``command``,
        refused where ``[Administrator.credential]`` names an operator's
        credential."""
        return seller_signer(self.identity_config(), self.administrator, command=command)

    def refuse_seller_command(self, command: str) -> None:
        """Refuse the seller command ``command`` where ``[Administrator.credential]``
        names an operator's credential, for a command that does other work first."""
        refuse_seller_command(self.administrator, command=command)

    def administrator_trust(self) -> AdministratorTrust:
        """The administrators ``[Identity.administrators]`` names, any number of
        subjects of one or two principals each, admitted as configured.

        A bare-metal administrator holds no durable state: its subject names the
        old and the new principal while both are to be admitted, and a principal
        is admitted only while the configuration it started with names it.
        """
        try:
            return administrator_trust(
                {
                    subject: tuple(settings.principals)
                    for subject, settings in self.identity.administrators.items()
                }
            )
        except AdministratorConfigurationError as exc:
            raise BareMetalConfigurationError(str(exc)) from None

    def service_peer_configs(self) -> ServicePeerConfigs:
        """Each configured service peer as core's service-peer state reads it:
        its role, its site, and its principals."""
        configs: dict[str, tuple[str, str, TrustedIdentitySet]] = {}
        for peer_id, peer in self.identity.service_peers.items():
            try:
                principals = TrustedIdentitySet(identities=tuple(peer.principals))
            except ValidationError:
                raise BareMetalConfigurationError(
                    f"[Identity.service_peers.{peer_id}].principals must be distinct"
                ) from None
            configs[peer_id] = (peer.role, peer.site_id, principals)
        return configs

    def registry_authorities(self) -> dict[str, RegistryAuthorityTrust]:
        """Each ``[registry].urls`` entry, normalized, with its authority pin.

        The pins must name exactly the configured URLs: a registry without one
        could not be verified, and a pin for no configured registry is a
        mistake to report rather than ignore.
        """
        urls = [normalize_registry_url(url) for url in self.registry.urls]
        if len(set(urls)) != len(urls):
            raise BareMetalConfigurationError(
                "[registry].urls are duplicated after normalization"
            )
        pins: dict[str, RegistryAuthoritySettings] = {}
        for raw_url, pin in self.registry.authorities.items():
            url = normalize_registry_url(raw_url)
            if url in pins:
                raise BareMetalConfigurationError(
                    f"[registry.authorities] pins {url!r} twice"
                )
            pins[url] = pin
        missing = sorted(set(urls) - set(pins))
        unexpected = sorted(set(pins) - set(urls))
        if missing or unexpected:
            raise BareMetalConfigurationError(
                "[registry.authorities] must pin exactly the [registry].urls "
                f"(missing={missing}, unexpected={unexpected})"
            )
        authorities: dict[str, RegistryAuthorityTrust] = {}
        for url in urls:
            pin = pins[url]
            try:
                principals = TrustedIdentitySet(identities=tuple(pin.principals))
            except ValidationError:
                raise BareMetalConfigurationError(
                    f"[registry.authorities.{url!r}].principals must be distinct"
                ) from None
            authorities[url] = RegistryAuthorityTrust(
                authority=pin.authority, principals=principals
            )
        return authorities

    def registry_auth(self) -> dict[str, str]:
        """Each ``[registry.auth]`` token by its normalized registry URL.

        A token must name a configured registry: one naming none, by a typo or
        a stale URL, would otherwise be dropped silently and its registry's
        writes refused. An empty token is no token. Refusals name the URL and
        never the token.
        """
        urls = {normalize_registry_url(url) for url in self.registry.urls}
        tokens: dict[str, str] = {}
        for raw_url, token in self.registry.auth.items():
            url = normalize_registry_url(raw_url)
            if url in tokens:
                raise BareMetalConfigurationError(
                    f"[registry.auth] names {url!r} twice"
                )
            if url not in urls:
                raise BareMetalConfigurationError(
                    f"[registry.auth] names {url!r}, which is not one of [registry].urls"
                )
            tokens[url] = token
        return {url: token for url, token in tokens.items() if token}


def settings_source(layers: StorefrontLayers | None = None) -> Dynaconf:
    """The layered settings as Dynaconf merges them, read from disk now.

    Built afresh on each call, so a process or a test reads the files present
    when it asks rather than when this module was imported. ``layers`` names
    the configuration files, and may hold the secret overlay in memory, in
    place of the fixed files a running storefront reads; they merge as the
    fixed files do.
    """
    return storefront_settings(
        defaults_file=_DEFAULTS_FILE,
        envvar_prefix=ENVVAR_PREFIX,
        envvar_separator=ENVVAR_SEPARATOR,
        layers=layers,
    )


@functools.cache
def packaged_settings() -> BareMetalStorefrontSettings:
    """The settings the packaged ``settings.toml`` states, before any file or the
    override layer: every default in one place, for whatever composes a
    runtime without reading configuration files."""
    with _DEFAULTS_FILE.open("rb") as defaults:
        return _validated(tomllib.load(defaults))


def _error_location(location: tuple[Any, ...]) -> str:
    parts = [str(part) for part in location]
    # These two tables are keyed by registry URL, which may carry a credential.
    if len(parts) > 2 and parts[:2] in (["registry", "authorities"], ["registry", "auth"]):
        parts[2] = registry_identifier(parts[2])
    return ".".join(parts) or "configuration"


def load_storefront_settings(source: Dynaconf | None = None) -> BareMetalStorefrontSettings:
    """Read and validate the storefront's settings, naming every key at fault."""
    active = settings_source() if source is None else source
    return _validated(_detached(active.as_dict()))


def _validated(raw: Mapping[str, Any]) -> BareMetalStorefrontSettings:
    raw = {str(key).lower(): value for key, value in raw.items()}
    try:
        return BareMetalStorefrontSettings.model_validate(raw)
    except ValidationError as exc:
        problems = "; ".join(
            f"{_error_location(error['loc'])}: {error['msg']}" for error in exc.errors()
        )
    # Raised outside the handler: the ValidationError keeps the values it
    # refused, a wallet key among them, so the refusal carries no context.
    raise BareMetalConfigurationError(
        f"the storefront's configuration cannot be read: {problems}"
    )


__all__ = [
    "ENVVAR_PREFIX",
    "AdministratorSettings",
    "BareMetalConfigurationError",
    "BareMetalStorefrontSettings",
    "CapacitySettings",
    "ChainSettings",
    "IntroductionCustodySettings",
    "NegotiationSettings",
    "PricingSettings",
    "RegistryAuthoritySettings",
    "RegistrySettings",
    "ServicePeerSettings",
    "StorefrontIdentitySettings",
    "WalletSettings",
    "load_storefront_settings",
    "packaged_settings",
    "settings_source",
]
