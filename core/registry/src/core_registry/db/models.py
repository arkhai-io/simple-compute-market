import json
from datetime import datetime, timezone
from typing import Any

import injected_time
from market_core import format_utc_instant
from sqlalchemy import (
    Boolean,
    Column,
    String,
    Integer,
    DateTime,
    Double,
    Text,
    JSON,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    UniqueConstraint,
    and_,
    text,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.types import TypeDecorator
import enum


Base = declarative_base()


class UtcDateTime(TypeDecorator):
    """A UTC instant, written with its zone and read back with none on every database.

    SQLite keeps no zone, so it reads a stored instant back naive; PostgreSQL's
    ``timestamp with time zone`` reads it back aware. Read naive on both, the
    registry compares and serves its times alike whichever database it runs on.
    A naive value is UTC, and is written as such, so PostgreSQL never reads it in
    its session's zone.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        if value is None or value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc).replace(tzinfo=None)


def wire_instant(stored: datetime) -> str:
    """A stored naive UTC time as a UTC instant on the wire."""

    return format_utc_instant(stored.replace(tzinfo=timezone.utc))


def utcnow() -> datetime:
    """The process time source's instant as the model defaults and the stored
    deadlines take it: UTC with no zone. Stored times are compared later — a
    replay lease's expiry, a rotation's overlap deadline — and listings are
    ordered by them. An API key's times are written aware by its store."""
    return injected_time.now_datetime().replace(tzinfo=None)


class Publisher(Base):
    """A stable subject that owns listings through principal bindings."""

    __tablename__ = "publishers"

    publisher_id = Column(Integer, primary_key=True, autoincrement=True)
    # Where buyers reach this publisher's storefront to negotiate. Set from
    # the publish payload on first sighting.
    storefront_url = Column(Text, nullable=True)
    created_at = Column(
        UtcDateTime(), nullable=False, default=utcnow
    )
    updated_at = Column(
        UtcDateTime(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    identities = relationship(
        "PublisherIdentity", back_populates="publisher", cascade="all, delete-orphan"
    )
    listings = relationship(
        "Listing", back_populates="publisher", cascade="all, delete-orphan"
    )
    rotations = relationship(
        "PublisherIdentityRotation",
        back_populates="publisher",
        cascade="all, delete-orphan",
    )


class PublisherIdentity(Base):
    """A canonical principal binding retained through its full lifecycle."""

    __tablename__ = "identities"

    id = Column(Integer, primary_key=True, autoincrement=True)
    publisher_id = Column(
        Integer,
        ForeignKey("publishers.publisher_id", ondelete="CASCADE"),
        nullable=False,
    )
    scheme = Column(String, nullable=False)
    identifier = Column(String, nullable=False)
    status = Column(String, nullable=False, default="primary", server_default="primary")
    active_until = Column(UtcDateTime(), nullable=True)
    retired_at = Column(UtcDateTime(), nullable=True)
    disabled_at = Column(UtcDateTime(), nullable=True)
    created_at = Column(
        UtcDateTime(), nullable=False, default=utcnow
    )

    publisher = relationship("Publisher", back_populates="identities")

    __table_args__ = (
        Index("ux_identities_scheme_identifier", "scheme", "identifier", unique=True),
        Index("idx_identities_publisher_id", "publisher_id"),
        Index(
            "ux_identities_one_primary_per_publisher",
            "publisher_id",
            unique=True,
            sqlite_where=text("status = 'primary'"),
            postgresql_where=text("status = 'primary'"),
        ),
    )


class PublisherIdentityRotation(Base):
    """Idempotent two-proof transition between publisher principals."""

    __tablename__ = "publisher_identity_rotations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    publisher_id = Column(
        Integer,
        ForeignKey("publishers.publisher_id", ondelete="CASCADE"),
        nullable=False,
    )
    nonce = Column(String, nullable=False)
    intent_hash = Column(String, nullable=False)
    current_scheme = Column(String, nullable=False)
    current_identifier = Column(String, nullable=False)
    replacement_scheme = Column(String, nullable=False)
    replacement_identifier = Column(String, nullable=False)
    overlap_seconds = Column(Integer, nullable=False)
    expires_at = Column(Integer, nullable=False)
    status = Column(String, nullable=False)
    applied_at = Column(
        UtcDateTime(), nullable=False, default=utcnow
    )
    retire_at = Column(UtcDateTime(), nullable=True)
    retired_at = Column(UtcDateTime(), nullable=True)

    publisher = relationship("Publisher", back_populates="rotations")

    __table_args__ = (
        UniqueConstraint(
            "publisher_id",
            "nonce",
            name="uq_publisher_rotation_nonce",
        ),
        Index("idx_publisher_rotations_publisher_id", "publisher_id"),
    )


class OrderStatusEnum(str, enum.Enum):
    open = "open"
    closed = "closed"
    expired = "expired"


class Listing(Base):
    __tablename__ = "listings"

    listing_id = Column(String, primary_key=True)
    publisher_id = Column(
        Integer,
        ForeignKey("publishers.publisher_id", ondelete="CASCADE"),
        nullable=False,
    )
    # The document and seller evidence share the publication transaction:
    # ``publication`` is the seller's signed publication, and ``updates`` maps
    # each field a signed update changed to that update, each as the body bytes
    # and the record of the seller's signed request.
    published_document = Column(JSON, nullable=True)
    publication = Column(JSON, nullable=True)
    updates = Column(JSON, nullable=True)
    listing_resource = Column(
        JSON, nullable=False
    )  # registry-specific shape (e.g. ComputeResource)
    accepted_escrows = Column(
        JSON, nullable=True
    )  # settlement-schema blob; opaque to the indexer
    settlement_options = Column(
        JSON, nullable=True
    )  # mechanism-neutral settlement choices
    demands = Column(
        JSON, nullable=True
    )  # listing-level arbiter demand blob; opaque to the indexer
    # Optional ceiling on lease duration (seconds). NULL = unlimited.
    # Buyers supply the actual duration at negotiation init.
    max_duration_seconds = Column(Integer, nullable=True)
    oracle_address = Column(Text, nullable=True)
    status = Column(
        SQLEnum(OrderStatusEnum, name="liststatusenum"),
        nullable=False,
        default=OrderStatusEnum.open,
    )
    created_at = Column(
        UtcDateTime(), nullable=False, default=utcnow
    )
    updated_at = Column(
        UtcDateTime(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    publisher = relationship("Publisher", back_populates="listings")

    __table_args__ = (
        Index("idx_listings_publisher_id", "publisher_id"),
        Index("idx_listings_status", "status"),
        Index("idx_listings_created_at", "created_at"),
    )


class Rfq(Base):
    """A buyer's request for compute.

    ``body`` is the create's body exactly as signed, the RFQ's only copy: it is
    text because a JSON column may reformat the bytes the owner's signature
    covers, and it is parsed when served, the registry's own fields laid over it
    from the columns. Its state is derived from the columns and the registry's
    clock: taken down, closed, expired once ``respond_by`` has passed, or open.
    Times are naive UTC.
    """

    __tablename__ = "rfqs"

    rfq_id = Column(String(64), primary_key=True)
    owner_principal = Column(String(256), nullable=False)
    buyer_reference = Column(String(64), nullable=False, unique=True)
    body = Column(Text, nullable=False)
    respond_by = Column(DateTime, nullable=False)
    latest_respond_by = Column(DateTime, nullable=False)
    version = Column(Integer, nullable=False)
    closed_at = Column(DateTime, nullable=True)
    taken_down_at = Column(DateTime, nullable=True)
    replacement_rfq_id = Column(String(64), nullable=True)
    ended_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False)

    __table_args__ = (
        Index("idx_rfqs_owner_principal", "owner_principal", "created_at"),
        Index("idx_rfqs_created_at", "created_at", "rfq_id"),
    )

    @classmethod
    def open_at(cls, now: datetime) -> Any:
        """The condition an RFQ open at ``now``, a naive UTC instant, meets."""

        return and_(cls.closed_at.is_(None), cls.taken_down_at.is_(None), cls.respond_by > now)

    def published_request(self) -> dict[str, Any]:
        """The published request: the stored body without its note, the
        registry's deadline laid over it."""

        published = json.loads(self.body)
        published.pop("note", None)
        published["respond_by"] = wire_instant(self.respond_by)
        return published


class RfqPrincipalLock(Base):
    """One of a fixed set of lock stripes, seeded by the RFQ revision: a write
    locks the stripe its principal hashes to before counting what the principal
    holds, so a per-principal cap holds when two of its writes race. No row names
    a principal."""

    __tablename__ = "rfq_principal_locks"

    stripe = Column(Integer, primary_key=True, autoincrement=False)


class RfqResponse(Base):
    """A respondent's response to an RFQ; one is pending per respondent and RFQ,
    held by a partial unique index rather than a check before an insert."""

    __tablename__ = "rfq_responses"

    response_id = Column(String(64), primary_key=True)
    rfq_id = Column(String(64), ForeignKey("rfqs.rfq_id", ondelete="CASCADE"), nullable=False)
    respondent_principal = Column(String(256), nullable=False)
    respondent_reference = Column(String(64), nullable=False, unique=True)
    node_count = Column(Integer, nullable=True)
    state = Column(String(16), nullable=False)
    introduction_id = Column(String(64), nullable=True)
    settled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False)

    __table_args__ = (
        Index("idx_rfq_responses_rfq_id", "rfq_id", "created_at"),
        Index("idx_rfq_responses_respondent", "respondent_principal", "created_at"),
        Index(
            "ux_rfq_responses_one_pending",
            "rfq_id",
            "respondent_principal",
            unique=True,
            sqlite_where=text("state = 'pending'"),
            postgresql_where=text("state = 'pending'"),
        ),
    )


class RfqWriteRecord(Base):
    """The request record of an RFQ's create, every value the owner's signature
    covered, against which the stored body verifies offline."""

    __tablename__ = "rfq_write_records"

    rfq_id = Column(String(64), ForeignKey("rfqs.rfq_id", ondelete="CASCADE"), primary_key=True)
    request = Column(JSON, nullable=False)


class RfqConsentRecord(Base):
    """The registry's record of a consenting response or selection: who signed,
    the request, the counterparty named and the disclosure echoed. It holds no
    body, and so no contact, which makes it the registry's attestation rather
    than an offline-verifiable proof."""

    __tablename__ = "rfq_consent_records"

    response_id = Column(
        String(64), ForeignKey("rfq_responses.response_id", ondelete="CASCADE"), primary_key=True
    )
    kind = Column(String(16), primary_key=True)
    principal = Column(String(256), nullable=False)
    account_issuer = Column(String(512), nullable=True)
    account_subject = Column(String(512), nullable=True)
    request_id = Column(String(128), nullable=False)
    signed_at = Column(Integer, nullable=False)
    counterparty = Column(String(64), nullable=False)
    disclosed = Column(JSON, nullable=False)
    consent = Column(Boolean, nullable=False)


class RfqSearchValue(Base):
    """One RFQ search value: a value the filter evaluator's path resolution
    yields at ``path`` from an RFQ's published body, in the column its filter's
    value type compares it in. It is derived from the evaluator's reading and
    never decides a match. Text is indexed by ``text_key``, the SHA-256 hex of
    its UTF-8 bytes, since a PostgreSQL index entry cannot hold a long text.

    The rows carry no foreign-key cascade the purge relies on: the registry's
    SQLite connections enforce no foreign key, so the purge deletes them itself."""

    __tablename__ = "rfq_search_values"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rfq_id = Column(String(64), ForeignKey("rfqs.rfq_id"), nullable=False)
    path = Column(String(256), nullable=False)
    text_value = Column(Text, nullable=True)
    text_key = Column(String(64), nullable=True)
    number_value = Column(Double, nullable=True)
    instant_value = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_rfq_search_values_text", "path", "text_key"),
        Index("idx_rfq_search_values_number", "path", "number_value"),
        Index("idx_rfq_search_values_instant", "path", "instant_value"),
        Index("idx_rfq_search_values_rfq_id", "rfq_id"),
    )


class RfqSearchState(Base):
    """The one row naming the declaration ETag the search values were built
    under; null until they are first built."""

    __tablename__ = "rfq_search_state"

    id = Column(Integer, primary_key=True, autoincrement=False)
    declaration_etag = Column(String(64), nullable=True)


class ApiKey(Base):
    """Bearer-token credential for accessing a private registry.

    Operators mint a key via ``POST /admin/api-keys`` (gated by the
    ``REGISTRY_ADMIN_API_KEY`` env var). The raw secret is shown to
    the operator exactly once at creation time; only its sha256 hash
    is stored, so a DB leak does not expose live tokens. Revocation
    sets ``revoked_at`` rather than deleting the row, preserving the
    audit trail.

    ``scope`` is ``read`` or ``write``; a write key implies read. Read
    routes (discovery, lookups) accept any active key; write routes
    (publish / update / delete listings) require a write key. New keys
    default to ``read`` (least privilege).

    Auth gating is opt-in per direction: when
    ``settings.require_read_api_key`` / ``require_write_api_key`` are
    False (the default) that direction is open and the table goes
    unconsulted for it. When set, the matching route dependency requires
    ``Authorization: Bearer <raw-key>`` and verifies via hash lookup.
    """

    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)  # human label e.g. "alice-buyer"
    key_hash = Column(String, nullable=False, unique=True)  # sha256(raw_key)
    scope = Column(String, nullable=False, server_default="read")  # "read" | "write"
    created_at = Column(
        UtcDateTime(), nullable=False, default=utcnow
    )
    revoked_at = Column(UtcDateTime(), nullable=True)

    __table_args__ = (Index("idx_api_keys_revoked_at", "revoked_at"),)


class ApiKeyIssuance(Base):
    """An issuance id a caller named, and the one key it minted, if any.

    The record holds no secret, hash, name, scope or copy of the request; the
    key it names holds those. ``key_id`` is unique, so a key belongs to at most
    one issuance, and null for an id withdrawn before it minted. ``withdrawn_at``
    is the id's withdrawal time, null until it is withdrawn.
    """

    __tablename__ = "api_key_issuances"

    issuance_id = Column(String(128), primary_key=True)
    key_id = Column(Integer, ForeignKey("api_keys.id"), nullable=True, unique=True)
    created_at = Column(UtcDateTime(), nullable=False)
    withdrawn_at = Column(UtcDateTime(), nullable=True)
