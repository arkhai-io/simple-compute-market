"""An in-memory approval store for the gate's and the refusal path's unit tests."""

from __future__ import annotations

from market_capacity_publication import TermsDocument, WithdrawalState


class MemoryStore:
    """The approval record in memory, with the store's epoch semantics, its
    retention aside (``prune``)."""

    def __init__(self) -> None:
        self.states: dict[str, WithdrawalState] = {}
        self.rows: set[tuple[str, str, int]] = set()
        self.raises: list[tuple[str, bool]] = []
        self.cleared: list[str] = []

    async def withdrawal(self, derivation_key: str) -> WithdrawalState:
        return self.states.get(derivation_key, WithdrawalState())

    async def current_epochs(self) -> dict[str, int]:
        return {key: state.epoch for key, state in self.states.items()}

    async def raise_epoch(self, derivation_key: str, *, close: bool = False) -> WithdrawalState:
        state = self.states.get(derivation_key, WithdrawalState())
        self.states[derivation_key] = WithdrawalState(state.epoch + 1, close, "now")
        self.raises.append((derivation_key, close))
        return self.states[derivation_key]

    async def clear_closed(self, derivation_key: str) -> None:
        state = self.states[derivation_key]
        self.states[derivation_key] = WithdrawalState(state.epoch, False, state.withdrawn_at)
        self.cleared.append(derivation_key)

    async def approved(self, derivation_key: str, terms_digest: str) -> bool:
        epoch = self.states.get(derivation_key, WithdrawalState()).epoch
        return (derivation_key, terms_digest, epoch) in self.rows

    async def prune(self, retention_seconds: int | None) -> int:
        """Prunes nothing: the gate's tests never age a row, and the store's
        retention rule is proven against SQLite."""
        return 0

    def approve(self, derivation_key: str, terms: TermsDocument) -> None:
        epoch = self.states.get(derivation_key, WithdrawalState()).epoch
        self.rows.add((derivation_key, terms.digest, epoch))
