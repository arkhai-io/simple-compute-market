"""Administration of tunnel rendezvous points.

A relay is a first-class resource rather than pool configuration because its
address, allocation window, and admission token are shared by every pool that
points at it. Held per pool, the window could differ between two pools drawing
from one listening namespace, and the token would be duplicated state whose
rotation is one write per pool with a missed one failing asynchronously in a
tunnel client's log.

The token and the relay's grant-signing private keys are encrypted at rest
under the deployment's ``ssh_decryption_key``, the same key that protects
embedded host key material. Nothing here returns either: callers learn whether
a token is configured, never what it is, and see a key only by its id and
public half.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Optional

import injected_time
from market_config import encrypt_secret
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..hosts.connection import ConnectionCodecs
from .allocator import RelayPortAllocator
from .db import Relay, RelayPortLease, RelayRetiredGrantKey
from .keys import GrantKey, GrantKeyError
from .rebinding import (
    check_relay_address_against_hosts,
    check_relay_endpoint_change,
    check_relay_token_rotation,
)


class _Unset:
    """Distinguishes "not supplied" from an explicit ``None``.

    A partial update needs both: omitting a label leaves it alone, while
    supplying ``None`` clears it. Collapsing the two would make a field
    impossible to clear, and a reconciliation that cannot reach the state its
    document declares reports the same row changed on every pass without ever
    converging.
    """

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<unset>"


UNSET = _Unset()


def _utcnow() -> datetime:
    """The process time source's instant, as the relay tables store times: UTC
    with no zone."""
    return injected_time.now_datetime().replace(tzinfo=None)


def _grants_valid_until(
    key: RelayRetiredGrantKey, held: Iterable[RelayPortLease]
) -> datetime | None:
    # Times are whole seconds, so a lease allocated in the second its key was
    # retired may hold a grant that key signed: it counts, keeping the key
    # valid for that grant rather than refusing a grant already installed.
    expiries = [
        lease.grant_expires_at
        for lease in held
        if lease.grant_expires_at is not None and lease.created_at <= key.retired_at
    ]
    return max(expiries, default=None)


class RelayNotFoundError(LookupError):
    """No relay with the requested identifier."""


class RelayEndpointConflictError(ValueError):
    """Another relay already records this rendezvous.

    The unique constraint would catch it, but a constraint violation surfacing
    as a server error is not an administration surface, so the conflict is
    detected and reported with both identifiers named.
    """


class RelayValidationError(ValueError):
    """A supplied relay field is unusable."""


class RelayExistsError(ValueError):
    """A relay is already recorded under the identifier a create names."""


class RelayGrantKeyNotStagedError(LookupError):
    """The key an activation names is not the relay's staged grant key."""


@dataclass(frozen=True)
class ActiveGrantKeyView:
    kid: str
    public_key: str
    activated_at: datetime


@dataclass(frozen=True)
class StagedGrantKeyView:
    kid: str
    public_key: str


@dataclass(frozen=True)
class RetiredGrantKeyView:
    """A retired key, and until when grants it may have signed stay valid.

    ``grants_valid_until`` is the latest grant expiry among the relay's
    unreleased leases allocated before the key was retired, or None when none
    remains, and the key can leave the relay's plugin. A grant is signed on
    every attempt of a job, so a lease whose job was retried across a rotation
    may have grants from this key and its successor on its host; a record of
    one key per lease could call this key removable while a host still holds
    its grant. The bound is never short: every grant the key signed was for a
    lease allocated before its retirement, and a lease's grant expiry is fixed
    at allocation. Released leases are left out, since teardown revokes.
    """

    kid: str
    retired_at: datetime
    grants_valid_until: datetime | None


@dataclass(frozen=True)
class GrantKeysView:
    """A relay's grant keys by id and public half: never a private key."""

    active: ActiveGrantKeyView | None
    staged: StagedGrantKeyView | None
    retired: tuple[RetiredGrantKeyView, ...]


@dataclass(frozen=True)
class RelayView:
    """What a caller may see of a relay.

    Deliberately not the ORM row: neither ``relay_token_encrypted`` nor any
    encrypted grant key has a member here, so no serializer added later can
    reach a credential through this type. ``token_configured`` answers the
    question an operator actually has — is this relay usable — without
    disclosing the value.

    ``drained`` is true exactly when the relay is disabled and holds no active
    lease. It is stable once true: the allocator leases no port on a disabled
    relay to a new owner, so a drained relay's active leases cannot grow back.
    It does not wait for a released lease's grant to expire: a lease is
    released only with its capacity, once nothing it admitted remains, and a
    grant is verified only by its own relay's keys, which go with the server.
    Both are computed from the leases, so nothing is stored.
    """

    id: str
    label: str | None
    relay_addr: str
    relay_port: int
    vm_port_range_start: int
    vm_port_range_count: int
    enabled: bool
    token_configured: bool
    active_lease_count: int
    drained: bool
    grant_keys: GrantKeysView

    @classmethod
    def of(
        cls,
        row: Relay,
        retired: Iterable[RelayRetiredGrantKey] = (),
        held: Iterable[RelayPortLease] = (),
        *,
        active_lease_count: int,
    ) -> "RelayView":
        """The view of a relay row, with its retired keys, its held leases, and
        how many leases it holds.

        ``held`` serves the retired keys' validity and may be left empty when
        the relay has none; ``active_lease_count`` is always the relay's own.
        """
        held = tuple(held)
        active = None
        if row.grant_key_id is not None:
            active = ActiveGrantKeyView(
                kid=row.grant_key_id,
                public_key=row.grant_key_public,
                activated_at=row.grant_key_activated_at,
            )
        staged = None
        if row.staged_grant_key_id is not None:
            staged = StagedGrantKeyView(
                kid=row.staged_grant_key_id, public_key=row.staged_grant_key_public
            )
        return cls(
            id=row.id,
            label=row.label,
            relay_addr=row.relay_addr,
            relay_port=row.relay_port,
            vm_port_range_start=row.vm_port_range_start,
            vm_port_range_count=row.vm_port_range_count,
            enabled=bool(row.enabled),
            token_configured=bool(row.relay_token_encrypted),
            active_lease_count=active_lease_count,
            drained=not row.enabled and active_lease_count == 0,
            grant_keys=GrantKeysView(
                active=active,
                staged=staged,
                retired=tuple(
                    RetiredGrantKeyView(
                        kid=key.key_id,
                        retired_at=key.retired_at,
                        grants_valid_until=_grants_valid_until(key, held),
                    )
                    for key in retired
                ),
            ),
        )


@dataclass(frozen=True)
class RelayLeaseRecord:
    """One lease row a relay holds or held, as an administrator may see it."""

    lease_id: str
    remote_port: int
    host_id: str | None
    pool_id: str | None
    owner_kind: str
    owner_id: str
    allocated_at: datetime
    released_at: datetime | None
    grant_expires_at: datetime | None
    grant_key_id: str | None

    @classmethod
    def of(cls, row: RelayPortLease) -> "RelayLeaseRecord":
        return cls(
            lease_id=row.id,
            remote_port=row.remote_port,
            host_id=row.host_id,
            pool_id=row.pool_id,
            owner_kind=row.owner_kind,
            owner_id=row.owner_id,
            allocated_at=row.created_at,
            released_at=row.released_at,
            grant_expires_at=row.grant_expires_at,
            grant_key_id=row.grant_key_id,
        )


class RelayService:
    def __init__(
        self,
        session_factory: Any,
        settings: Any | None = None,
        *,
        connection_codecs: ConnectionCodecs,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        # The host authority's codecs, through which moving a relay reads the
        # connection addresses of the hosts it serves.
        self._connection_codecs = connection_codecs
        # Set only on a view returned by ``joining``.
        self._joined: Session | None = None

    # ------------------------------------------------------------------
    # Transaction handling
    # ------------------------------------------------------------------
    #
    # Each operation below owns its transaction. A caller that needs several of
    # them to land together — a document import applying many relays and
    # recording which document it applied — asks for a view bound to its
    # session:
    #
    #     joined = relay_service.joining(db)
    #     joined.create_relay(...)
    #     joined.update_relay(...)
    #
    # Bound explicitly rather than through an optional ``db=`` on every method.
    # An optional parameter is silently omissible, and omitting it inside a
    # caller's transaction opens a second one that commits independently —
    # which is exactly the failure the composition exists to prevent, in a form
    # that looks correct at the call site.

    def joining(self, db: Session) -> "RelayService":
        """A view whose operations run in *db* and do not commit."""
        bound = RelayService(
            session_factory=self._session_factory,
            settings=self._settings,
            connection_codecs=self._connection_codecs,
        )
        bound._joined = db
        return bound

    @contextmanager
    def _write(self):
        if self._joined is not None:
            yield self._joined
            return
        with self._session_factory() as owned, owned.begin():
            yield owned

    @contextmanager
    def _read(self):
        if self._joined is not None:
            yield self._joined
            return
        with self._session_factory() as owned:
            yield owned

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def list_relays(self) -> list[RelayView]:
        with self._read() as session:
            rows = session.query(Relay).order_by(Relay.id).all()
            retired: dict[str, list[RelayRetiredGrantKey]] = {}
            for key in session.query(RelayRetiredGrantKey).order_by(
                RelayRetiredGrantKey.retired_at, RelayRetiredGrantKey.key_id
            ):
                retired.setdefault(key.relay_id, []).append(key)
            held: dict[str, list[RelayPortLease]] = {}
            if retired:
                for lease in session.query(RelayPortLease).filter(
                    RelayPortLease.released_at.is_(None)
                ):
                    held.setdefault(lease.relay_id, []).append(lease)
            # Every relay's active leases counted in one grouped query, rather
            # than one count per relay.
            counts: dict[str, int] = dict(
                session.query(RelayPortLease.relay_id, func.count(RelayPortLease.id))
                .filter(RelayPortLease.released_at.is_(None))
                .group_by(RelayPortLease.relay_id)
                .all()
            )
            return [
                RelayView.of(
                    row,
                    retired.get(row.id, ()),
                    held.get(row.id, ()),
                    active_lease_count=counts.get(row.id, 0),
                )
                for row in rows
            ]

    def get_relay(self, relay_id: str) -> RelayView:
        with self._read() as session:
            return self._view(session, self._require(session, relay_id))

    def list_leases(self, relay_id: str) -> list[RelayLeaseRecord]:
        """Every lease row the relay has, held or released, by remote port.

        Released rows are included: they are how an operator sees that a
        delivery's port went back, and the record of that release.
        """
        with self._read() as session:
            self._require(session, relay_id)
            rows = (
                session.query(RelayPortLease)
                .filter(RelayPortLease.relay_id == relay_id)
                .order_by(RelayPortLease.remote_port)
                .all()
            )
            return [RelayLeaseRecord.of(row) for row in rows]

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    def create_relay(
        self,
        *,
        relay_id: str,
        relay_addr: str,
        relay_port: int,
        vm_port_range_start: int,
        vm_port_range_count: int,
        label: str | None = None,
        token: str | None = None,
        enabled: bool = True,
        grant_key: GrantKey | None = None,
    ) -> RelayView:
        """Record a relay, with an active grant-signing key from the start.

        ``grant_key`` is that key; with none supplied, the service generates
        one. A generated key never leaves the
        service, so it survives only with the database, and the operator
        configures the relay's plugin with the public half the read returns.

        A relay already recorded under ``relay_id`` refuses the create, before
        the endpoint is compared: a repeated create whose relay has since moved
        is refused under its identifier, never recorded a second time.
        """
        with self._write() as db:
            addr = self._validated_addr(relay_addr)
            self._validate_window(vm_port_range_start, vm_port_range_count)
            if db.get(Relay, relay_id) is not None:
                raise RelayExistsError(f"Relay '{relay_id}' already exists")
            self._reject_duplicate_endpoint(db, addr, relay_port, excluding=None)
            key = grant_key or GrantKey.generate()
            self._reject_used_key(db, key.kid)
            row = Relay(
                id=relay_id,
                label=label,
                relay_addr=addr,
                relay_port=int(relay_port),
                vm_port_range_start=int(vm_port_range_start),
                vm_port_range_count=int(vm_port_range_count),
                enabled=enabled,
                grant_key_encrypted=self._encrypt(key.profile_form()),
                grant_key_id=key.kid,
                grant_key_public=key.public_key,
                grant_key_activated_at=_utcnow(),
            )
            if token:
                row.relay_token_encrypted = self._encrypt(token)
            db.add(row)
            db.flush()
            # A relay just created holds no lease.
            return RelayView.of(row, active_lease_count=0)

    def update_relay(
        self,
        relay_id: str,
        *,
        label: str | None | _Unset = UNSET,
        relay_addr: str | None = None,
        relay_port: int | None = None,
        vm_port_range_start: int | None = None,
        vm_port_range_count: int | None = None,
        enabled: bool | None = None,
    ) -> RelayView:
        """Change a relay's location, window, or availability.

        An omitted field is unchanged. There is deliberately no token parameter:
        rotation is its own operation, because it is the one write whose effect
        is invisible in every subsequent read and should be requested rather
        than carried along by an edit to something else.
        """
        with self._write() as db:
            row = self._require(db, relay_id)
            addr = row.relay_addr if relay_addr is None else self._validated_addr(relay_addr)
            port = row.relay_port if relay_port is None else int(relay_port)
            if addr != row.relay_addr or port != row.relay_port:
                self._reject_duplicate_endpoint(db, addr, port, excluding=row.id)
                # A relay serves every pool referencing it, so moving one moves
                # every buyer on it at once. Refused while it carries tunnels.
                check_relay_endpoint_change(
                    db, relay=row, new_addr=addr, new_port=port
                )
            if addr != row.relay_addr:
                check_relay_address_against_hosts(
                    db, relay=row, new_addr=addr, codecs=self._connection_codecs
                )
            start = (
                row.vm_port_range_start
                if vm_port_range_start is None
                else int(vm_port_range_start)
            )
            count = (
                row.vm_port_range_count
                if vm_port_range_count is None
                else int(vm_port_range_count)
            )
            self._validate_window(start, count)

            row.relay_addr = addr
            row.relay_port = port
            row.vm_port_range_start = start
            row.vm_port_range_count = count
            if not isinstance(label, _Unset):
                row.label = label
            if enabled is not None:
                row.enabled = enabled
            db.flush()
            return self._view(db, row)

    def rotate_token(self, relay_id: str, token: str) -> RelayView:
        """Replace a relay's admission token.

        Refused while the relay carries tunnels, under the same rule as an
        endpoint change: rotation does not change the address or port a buyer
        holds, but a host adopts a new token only by restarting its tunnel
        client, because `auth` is not among the sections a reload applies — and
        that restart closes the control connection, so the relay tears down
        every proxy the client registered.

        The relay itself makes this unavoidable rather than merely awkward.
        `frps` admits on one token, so the moment it is rotated every client
        still holding the old one is invalid at its next reconnect. A shared
        bearer token cannot be rotated for one host at a time, which is what
        "rotate without disruption" would require.

        There is no way to clear a token through this interface. Clearing one
        disables every buyer path on that relay, so it is not something a
        partial write should be able to express by omission.
        """
        if not token or not token.strip():
            raise RelayValidationError("relay token must be a non-empty string")
        with self._write() as db:
            row = self._require(db, relay_id)
            check_relay_token_rotation(db, relay=row)
            row.relay_token_encrypted = self._encrypt(token)
            db.flush()
            return self._view(db, row)

    def set_enabled(self, relay_id: str, enabled: bool) -> RelayView:
        return self.update_relay(relay_id, enabled=enabled)

    def stage_grant_key(
        self, relay_id: str, private_key: str | None = None
    ) -> StagedGrantKeyView:
        """Stage the relay's next grant-signing key, and return its public half.

        ``private_key``, when supplied, is in the profile's form: an operator
        who keeps a relay's key in the secrets profile stages that same key, so
        a reinstall from an empty database recreates the relay with the key its
        plugin knows. With none supplied the service generates one. A key
        already staged is replaced. The staged key stays staged until it is
        activated, so the operator adds its public half to the relay's plugin
        first.
        """
        if private_key is None:
            key = GrantKey.generate()
        else:
            try:
                key = GrantKey.from_profile_form(private_key)
            except GrantKeyError as exc:
                raise RelayValidationError(str(exc)) from None
        with self._write() as db:
            row = self._require(db, relay_id)
            self._reject_used_key(db, key.kid)
            row.staged_grant_key_encrypted = self._encrypt(key.profile_form())
            row.staged_grant_key_id = key.kid
            row.staged_grant_key_public = key.public_key
            db.flush()
            return StagedGrantKeyView(kid=key.kid, public_key=key.public_key)

    def activate_grant_key(self, relay_id: str, kid: str) -> RelayView:
        """Make the staged key ``kid`` the active one, retiring the active one.

        ``kid`` must be the key staged now. An activation naming any other key
        activates nothing and is refused with that key's state, so a repeated
        activation arriving after a later staging leaves the later key staged
        until its own activation: its public half may not be in the relay's
        plugin yet.

        The retired key is kept by id with its retirement time, so the relay
        read tells the operator which key the relay's plugin still holds and
        since when it has been retired.
        """
        with self._write() as db:
            row = self._require(db, relay_id)
            if row.staged_grant_key_id != kid:
                raise RelayGrantKeyNotStagedError(self._not_staged(db, row, kid))
            now = _utcnow()
            if row.grant_key_id is not None:
                db.add(
                    RelayRetiredGrantKey(
                        relay_id=row.id, key_id=row.grant_key_id, retired_at=now
                    )
                )
            row.grant_key_encrypted = row.staged_grant_key_encrypted
            row.grant_key_id = row.staged_grant_key_id
            row.grant_key_public = row.staged_grant_key_public
            row.grant_key_activated_at = now
            row.staged_grant_key_encrypted = None
            row.staged_grant_key_id = None
            row.staged_grant_key_public = None
            db.flush()
            return self._view(db, row)

    # ------------------------------------------------------------------
    # Seeding support
    # ------------------------------------------------------------------

    def grant_key_conflict(self, kid: str) -> str | None:
        """Why a key with this id cannot be given to a relay, or None if it can.

        Lets a caller creating several relays refuse a held key before it
        writes any of them; ``create_relay`` and ``stage_grant_key`` refuse it
        themselves all the same.
        """
        with self._read() as db:
            return self._key_conflict(db, kid)

    def find_by_endpoint(
        self, db: Session, relay_addr: str, relay_port: int
    ) -> Optional[Relay]:
        return (
            db.query(Relay)
            .filter(
                Relay.relay_addr == Relay.normalize_addr(relay_addr),
                Relay.relay_port == int(relay_port),
            )
            .one_or_none()
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @classmethod
    def _reject_used_key(cls, db: Session, kid: str) -> None:
        """Refuse a grant key any relay holds or has held.

        A key belongs to one relay, once. Shared by two relays, one leak would
        let its holder sign grants for both; made active again by a relay that
        retired it, its retirement time would no longer say when the relay's
        plugin may drop it.
        """
        conflict = cls._key_conflict(db, kid)
        if conflict is not None:
            raise RelayValidationError(conflict)

    @staticmethod
    def _key_conflict(db: Session, kid: str) -> str | None:
        holder = (
            db.query(Relay)
            .filter(or_(Relay.grant_key_id == kid, Relay.staged_grant_key_id == kid))
            .first()
        )
        if holder is not None:
            return f"grant key '{kid}' is already held by relay '{holder.id}'"
        retired = (
            db.query(RelayRetiredGrantKey)
            .filter(RelayRetiredGrantKey.key_id == kid)
            .first()
        )
        if retired is not None:
            return f"grant key '{kid}' was retired by relay '{retired.relay_id}'"
        return None

    @staticmethod
    def _not_staged(db: Session, row: Relay, kid: str) -> str:
        """Why ``kid`` cannot be activated on ``row``: the key's state and the
        relay's staged key."""
        if row.grant_key_id == kid:
            state = "is its active key"
        elif (
            db.query(RelayRetiredGrantKey)
            .filter(
                RelayRetiredGrantKey.relay_id == row.id,
                RelayRetiredGrantKey.key_id == kid,
            )
            .first()
            is not None
        ):
            state = "was retired by it"
        else:
            state = "is not one it holds or held"
        staged = (
            "it has no staged key"
            if row.staged_grant_key_id is None
            else f"its staged key is '{row.staged_grant_key_id}'"
        )
        return (
            f"Relay '{row.id}' cannot activate grant key '{kid}': the key {state}, "
            f"and {staged}"
        )

    @staticmethod
    def _view(db: Session, row: Relay) -> RelayView:
        retired = (
            db.query(RelayRetiredGrantKey)
            .filter(RelayRetiredGrantKey.relay_id == row.id)
            .order_by(RelayRetiredGrantKey.retired_at, RelayRetiredGrantKey.key_id)
            .all()
        )
        if retired:
            held = RelayPortAllocator.active_leases_for_relay(db, row.id)
            count = len(held)
        else:
            held = []
            count = RelayPortAllocator.count_held(db, row.id)
        return RelayView.of(row, retired, held, active_lease_count=count)

    @staticmethod
    def _require(db: Session, relay_id: str) -> Relay:
        row = db.get(Relay, relay_id)
        if row is None:
            raise RelayNotFoundError(f"Relay '{relay_id}' not found")
        return row

    @staticmethod
    def _validated_addr(relay_addr: str) -> str:
        if not isinstance(relay_addr, str) or not relay_addr.strip():
            raise RelayValidationError("relay_addr must be a non-empty string")
        return Relay.normalize_addr(relay_addr)

    @staticmethod
    def _validate_window(start: Any, count: Any) -> None:
        for name, value in (("vm_port_range_start", start), ("vm_port_range_count", count)):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise RelayValidationError(f"{name} must be a positive integer")
        if int(start) + int(count) - 1 > 65535:
            raise RelayValidationError(
                "vm_port_range_start and vm_port_range_count describe ports above 65535"
            )

    def _reject_duplicate_endpoint(
        self, db: Session, addr: str, port: int, *, excluding: str | None
    ) -> None:
        existing: Iterable[Relay] = (
            db.query(Relay)
            .filter(Relay.relay_addr == addr, Relay.relay_port == int(port))
            .all()
        )
        for row in existing:
            if row.id != excluding:
                raise RelayEndpointConflictError(
                    f"Relay '{row.id}' already records rendezvous {addr}:{port}"
                )

    def _encrypt(self, token: str) -> str:
        secret = str(getattr(self._settings, "ssh_decryption_key", "") or "")
        return encrypt_secret(token, secret)


__all__ = [
    "UNSET",
    "ActiveGrantKeyView",
    "GrantKeysView",
    "RelayEndpointConflictError",
    "RelayExistsError",
    "RelayGrantKeyNotStagedError",
    "RelayLeaseRecord",
    "RelayNotFoundError",
    "RelayService",
    "RelayValidationError",
    "RelayView",
    "RetiredGrantKeyView",
    "StagedGrantKeyView",
]
