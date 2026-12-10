import json
from collections.abc import Mapping

from market_core import MAX_ACCOUNT_ISSUERS
from market_identity import AccountIssuer
from market_introduction_custody import load_keyset
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core_registry.settings_source import (
    DEFAULT_DATABASE_URL,
    DEFAULT_ENV_FILES,
    profile_env_files,
    settings_env_files,
)

__all__ = [
    "ACCOUNT_ISSUERS_SETTING",
    "DEFAULT_ENV_FILES",
    "INTRODUCTION_CUSTODY_KEYSET_SETTING",
    "INTRODUCTION_RETENTION_SETTING",
    "RFQ_DEADLINE_INTERVAL_SETTING",
    "RFQ_DEFAULT_DEADLINE_SECONDS",
    "RFQ_MAX_HORIZON_SETTING",
    "RFQ_MAX_OPEN_SETTING",
    "RFQ_MAX_PENDING_SETTING",
    "RFQ_RETENTION_SETTING",
    "Settings",
    "load_settings",
    "profile_env_files",
    "settings",
]


class AuthenticatedRequests(BaseModel):
    """How long the registry's recorded outcomes answer exact retries, and how
    often its expired replay rows are swept, each in seconds and 24 hours when
    unset. Stated in a profile env file as
    ``AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS`` and
    ``AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS``; the admission core
    holds them to its own settings model
    (``market_authenticated_requests.AuthenticatedRequestsSettings``)."""

    model_config = ConfigDict(extra="forbid")

    recorded_outcome_retention_seconds: PositiveInt = 86_400
    replay_prune_interval_seconds: PositiveInt = 86_400


#: The setting naming the account issuers the registry authenticates accounts from.
ACCOUNT_ISSUERS_SETTING = "REGISTRY_ACCOUNT_ISSUERS"


#: The setting giving how long an introduction's contacts are kept once revealed.
INTRODUCTION_RETENTION_SETTING = "REGISTRY_INTRODUCTION_RETENTION_SECONDS"

#: Thirty days: the introduction retention a registry states unless configured.
DEFAULT_INTRODUCTION_RETENTION_SECONDS = 2_592_000

#: The setting holding introduction custody's keyset, a secret the registry's
#: secret profile carries, read only with RFQs on.
INTRODUCTION_CUSTODY_KEYSET_SETTING = "REGISTRY_INTRODUCTION_CUSTODY_KEYSET"

#: The setting giving how often the RFQ deadline worker runs, in seconds.
RFQ_DEADLINE_INTERVAL_SETTING = "REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS"
#: Five minutes: so a held contact is gone well within an hour of its deadline.
DEFAULT_RFQ_DEADLINE_INTERVAL_SECONDS = 300

#: The setting giving how far past its creation an RFQ's deadline may ever lie.
RFQ_MAX_HORIZON_SETTING = "REGISTRY_RFQ_MAX_HORIZON_SECONDS"
#: Thirty days: the deadline an RFQ stating none is given, after its creation.
RFQ_DEFAULT_DEADLINE_SECONDS = 2_592_000
#: Ninety days: the horizon a registry allows unless configured.
DEFAULT_RFQ_MAX_HORIZON_SECONDS = 7_776_000
#: The setting giving how many open RFQs one principal may hold.
RFQ_MAX_OPEN_SETTING = "REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL"
DEFAULT_RFQ_MAX_OPEN_PER_PRINCIPAL = 100
#: The setting giving how many pending responses one principal may hold.
RFQ_MAX_PENDING_SETTING = "REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL"
DEFAULT_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL = 100
#: The setting giving how long an ended RFQ, its responses and its records are
#: kept before the deadline worker purges them.
RFQ_RETENTION_SETTING = "REGISTRY_RFQ_RETENTION_SECONDS"
#: Ninety days after an RFQ ends.
DEFAULT_RFQ_RETENTION_SECONDS = 7_776_000


def _parse_introduction_retention(value: object) -> object:
    """A retention window is a positive number of seconds; the registry offers no
    indefinite window, so contacts it holds always have a time they are redacted.
    The positive integer itself is the field's own check."""

    if isinstance(value, str) and not value.strip().isdigit():
        raise ValueError(
            f"{INTRODUCTION_RETENTION_SETTING} must be a positive number of seconds; "
            "the registry keeps no introduction indefinitely"
        )
    return value


def _entry_label(index: int, entry: object) -> str:
    """Names an issuer entry by its position and, where it states one, its issuer."""

    issuer = entry.get("issuer") if isinstance(entry, dict) else None
    return f"entry {index}" + (f" ({json.dumps(issuer)})" if isinstance(issuer, str) else "")


def _reasons(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in detail['loc']) or 'entry'}: {detail['msg']}"
        for detail in error.errors()
    )


def _parse_account_issuers(value: object) -> tuple[AccountIssuer, ...]:
    """The issuer entries of ``REGISTRY_ACCOUNT_ISSUERS``, decoded from its JSON list.

    Each entry is the identity kit's :class:`~market_identity.AccountIssuer`, which
    refuses a non-``https`` issuer, a key that is not an Ed25519 JWK, a ``kid``
    repeated within the entry, a member it does not know, and a
    ``max_lifetime_seconds`` that is not an integer of at least 2100. An issuer
    names one entry, since a certificate is verified against the one entry its
    ``iss`` selects. A refusal names the entry, so the operator finds it.
    """

    # A list decoded from the setting's JSON, or the field's default, which the
    # settings validate too.
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{ACCOUNT_ISSUERS_SETTING} must be a JSON list of issuer entries")
    if len(value) > MAX_ACCOUNT_ISSUERS:
        raise ValueError(f"{ACCOUNT_ISSUERS_SETTING} names more than the {MAX_ACCOUNT_ISSUERS} issuers a descriptor states")
    issuers: list[AccountIssuer] = []
    for index, entry in enumerate(value):
        label = _entry_label(index, entry)
        try:
            issuer = AccountIssuer.model_validate(entry)
        except ValidationError as error:
            raise ValueError(f"{ACCOUNT_ISSUERS_SETTING} {label} is refused: {_reasons(error)}") from None
        if any(earlier.issuer == issuer.issuer for earlier in issuers):
            raise ValueError(f"{ACCOUNT_ISSUERS_SETTING} {label} repeats an issuer an earlier entry names")
        issuers.append(issuer)
    return tuple(issuers)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILES,
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        case_sensitive=False,
        # Tolerate unknown env vars (e.g. stale cross-service entries in
        # shared-env/.env) so the registry boots cleanly.
        extra="ignore",
    )

    database_url: str = DEFAULT_DATABASE_URL

    # Server Configuration
    port: int = 8080
    host: str = "0.0.0.0"
    # root_path: set to the gateway path prefix for this service (e.g. "/registry").
    # Used by FastAPI to generate correct OpenAPI schema URLs when behind a
    # reverse proxy that strips the prefix. A deployment states it as ROOT_PATH
    # in a profile env file; the registry chart renders it from config.rootPath.
    root_path: str = ""

    registry_authority_id: str | None = Field(
        default=None,
        validation_alias="REGISTRY_AUTHORITY_ID",
    )
    registry_authority_scheme: str | None = Field(
        default=None,
        validation_alias="REGISTRY_AUTHORITY_SCHEME",
    )
    registry_authority_identifier: str | None = Field(
        default=None,
        validation_alias="REGISTRY_AUTHORITY_IDENTIFIER",
    )
    registry_authority_credential_file: str | None = Field(
        default=None,
        validation_alias="REGISTRY_AUTHORITY_CREDENTIAL_FILE",
    )
    registry_descriptor_base_url: str | None = Field(
        default=None,
        validation_alias="REGISTRY_DESCRIPTOR_BASE_URL",
    )
    registry_descriptor_display_name: str | None = Field(
        default=None,
        validation_alias="REGISTRY_DESCRIPTOR_DISPLAY_NAME",
    )
    registry_descriptor_operator_identity: str | None = Field(
        default=None,
        validation_alias="REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY",
    )
    registry_descriptor_access_acquisition_pointer: str | None = Field(
        default=None,
        validation_alias="REGISTRY_DESCRIPTOR_ACCESS_ACQUISITION_POINTER",
    )

    registry_descriptor_recommended_dispute_authorities: list[dict] = Field(
        default_factory=list,
        validation_alias="REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES",
    )

    # The filter specification this registry serves; unset, the packaged
    # filter-spec.yaml.
    registry_filter_spec_path: str | None = Field(
        default=None,
        validation_alias="REGISTRY_FILTER_SPEC_PATH",
    )

    # Optional ZeroTier configuration (used by deployment/Makefile, not by app logic)
    zerotier_network: str | None = Field(default=None, env="ZEROTIER_NETWORK")

    # API key authentication, gated independently for read and write
    # access (both opt-in; off by default). Read routes (discovery,
    # lookups, system diagnostics) require any active key when
    # ``require_read_api_key`` is set; write routes (publish / update /
    # delete listings, heartbeat) require a *write*-scoped key when
    # ``require_write_api_key`` is set. The two toggles compose:
    #   both off  → fully public registry
    #   write on  → open discovery, gated publishing (vetted sellers)
    #   both on   → private registry (buyers hold read keys, sellers write)
    # Keys carry a scope; a write key implies read. Operators mint and
    # revoke keys via ``POST /admin/api-keys`` etc., gated by the
    # ``admin_api_key`` env var (separate from the api_keys table).
    require_read_api_key: bool = Field(
        default=False,
        validation_alias="REGISTRY_REQUIRE_READ_API_KEY",
    )
    require_write_api_key: bool = Field(
        default=False,
        validation_alias="REGISTRY_REQUIRE_WRITE_API_KEY",
    )
    admin_api_key: str | None = Field(
        default=None,
        validation_alias="REGISTRY_ADMIN_API_KEY",
    )
    # Optional bootstrap secret. When set AND the api_keys table is
    # empty at startup, the registry seeds a single row with this raw
    # value (hashed). Lets a private registry come up with one
    # operator-known key without an admin orchestration step. After
    # the first run, the env var can stay set or be removed — the
    # row persists across restarts.
    bootstrap_api_key: str | None = Field(
        default=None,
        validation_alias="REGISTRY_BOOTSTRAP_API_KEY",
    )

    # The account services whose certificates the registry authenticates accounts
    # from, each with its pinned public keys: public configuration, never a
    # secret. None by default, so a certificate any request carries is refused.
    account_issuers: tuple[AccountIssuer, ...] = Field(
        default=(),
        validation_alias=ACCOUNT_ISSUERS_SETTING,
    )

    # Whether the registry offers RFQs: off unless a deployment turns it on. Off,
    # the RFQ routes are not served and the descriptor says RFQs are not offered.
    rfqs_enabled: bool = Field(default=False, validation_alias="REGISTRY_RFQS_ENABLED")

    # How long an introduction's contacts are kept once revealed, in seconds,
    # which the descriptor discloses before any party commits a contact.
    introduction_retention_seconds: PositiveInt = Field(
        default=DEFAULT_INTRODUCTION_RETENTION_SECONDS,
        validation_alias=INTRODUCTION_RETENTION_SETTING,
    )

    # Introduction custody's keyset, a cleartext Tink keyset in Tink's JSON
    # format, a secret carried in the registry's secret profile as its
    # administrator key is. Read only with RFQs on: a registry winding down with
    # them off runs nothing that needs it. Never shown in the settings' repr.
    introduction_custody_keyset: str | None = Field(
        default=None,
        validation_alias=INTRODUCTION_CUSTODY_KEYSET_SETTING,
        repr=False,
    )

    # How often the RFQ deadline worker discards the contacts of responses whose
    # RFQ's deadline passed, in seconds.
    rfq_deadline_interval_seconds: PositiveInt = Field(
        default=DEFAULT_RFQ_DEADLINE_INTERVAL_SECONDS,
        validation_alias=RFQ_DEADLINE_INTERVAL_SETTING,
    )

    # How far past its creation an RFQ's deadline may lie, in seconds: fixed at
    # creation as the RFQ's latest deadline. Never shorter than the deadline an
    # RFQ stating none is given, so every default deadline is one it may keep.
    rfq_max_horizon_seconds: PositiveInt = Field(
        default=DEFAULT_RFQ_MAX_HORIZON_SECONDS,
        validation_alias=RFQ_MAX_HORIZON_SETTING,
    )
    # How many open RFQs one principal may hold, checked as each is created.
    rfq_max_open_per_principal: PositiveInt = Field(
        default=DEFAULT_RFQ_MAX_OPEN_PER_PRINCIPAL,
        validation_alias=RFQ_MAX_OPEN_SETTING,
    )
    # How many pending responses one principal may hold across RFQs, checked as
    # each is created.
    rfq_max_pending_responses_per_principal: PositiveInt = Field(
        default=DEFAULT_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL,
        validation_alias=RFQ_MAX_PENDING_SETTING,
    )
    # How long an ended RFQ is kept, with its responses and records, before it
    # is purged. Never shorter than the introduction retention, so with both
    # workers running no purge waits on a live introduction.
    rfq_retention_seconds: PositiveInt = Field(
        default=DEFAULT_RFQ_RETENTION_SECONDS,
        validation_alias=RFQ_RETENTION_SETTING,
    )

    # The process's time source: unset or "wall" for the wall clock, "injected"
    # for a time the administrator sets through POST /admin/time. The
    # composition root installs it, refusing any other value naming it.
    time_source: str | None = Field(default=None, validation_alias="TIME_SOURCE")

    authenticated_requests: AuthenticatedRequests = Field(default_factory=AuthenticatedRequests)

    # Logging
    log_level: str = "info"

    @field_validator("introduction_retention_seconds", mode="before")
    @classmethod
    def validate_introduction_retention(cls, value: object) -> object:
        return _parse_introduction_retention(value)

    @field_validator("rfq_max_horizon_seconds")
    @classmethod
    def validate_rfq_max_horizon(cls, value: int) -> int:
        if value < RFQ_DEFAULT_DEADLINE_SECONDS:
            raise ValueError(
                f"{RFQ_MAX_HORIZON_SETTING} must be at least {RFQ_DEFAULT_DEADLINE_SECONDS} seconds, "
                "the deadline an RFQ stating none is given"
            )
        return value

    @model_validator(mode="after")
    def validate_rfq_retention(self) -> "Settings":
        if self.rfq_retention_seconds < self.introduction_retention_seconds:
            raise ValueError(
                f"{RFQ_RETENTION_SETTING} ({self.rfq_retention_seconds}) must be at least "
                f"{INTRODUCTION_RETENTION_SETTING} ({self.introduction_retention_seconds})"
            )
        return self

    @model_validator(mode="after")
    def validate_introduction_custody_keyset(self) -> "Settings":
        # With RFQs on, a missing keyset or one custody does not admit refuses
        # the settings, naming the setting and never its value.
        self.custody_keyset()
        return self

    def custody_keyset(self):
        """Introduction custody's keyset, loaded as custody's ``load_keyset``
        loads it, with RFQs on; ``None`` with them off, when no keyset is read.
        A missing or unusable keyset is refused by custody's
        ``KeysetConfigurationError``, naming the setting and never its value."""

        if not self.rfqs_enabled:
            return None
        return load_keyset(self.introduction_custody_keyset, setting=INTRODUCTION_CUSTODY_KEYSET_SETTING)

    @field_validator("account_issuers", mode="before")
    @classmethod
    def validate_account_issuers(cls, value: object) -> tuple[AccountIssuer, ...]:
        return _parse_account_issuers(value)

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql://")

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite://")


def load_settings(environment: Mapping[str, str] | None = None) -> Settings:
    """Build the registry's settings from its dotenv files and selected profiles.

    The profile files follow the default dotenv files in one list, so a profile
    overrides every default file, a later profile an earlier one, and the
    process environment every file; a listed file that does not exist is
    skipped, as a missing default file is. ``environment`` supplies only the
    resolver variables, the process environment by default.
    """
    return Settings(_env_file=settings_env_files(environment))


settings = load_settings()
