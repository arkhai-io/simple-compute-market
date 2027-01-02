"""Lifecycle dispute adapter; only the named authority decides and applies remedies."""

import base64
from collections.abc import Callable, Sequence
import hashlib
import json

import injected_time
from jsonschema.exceptions import ValidationError as SchemaValidationError
from market_deal_lifecycle.adapters import DeliveryEndIntent, DisputeBinding, InterfaceRequest
from market_deal_lifecycle.respondent import RespondentCase, RespondentPage
from market_deal_lifecycle.operations import OperationKeys, OperationStore
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_contracts.models import (
    Accepted, AuthorityView, CaseRecord, DeliveryEndEffect, DisputeEvent, EvidenceItem,
    Effect as LifecycleEffect, FilingAnswer as LifecycleFilingAnswer, LifecycleCommand, LifecycleOutcome,
    PartEffect, PartHold, Pending, Rejected, Unknown,
)
from market_identity import Identity, Signer, canonical_json
from pydantic import JsonValue, ValidationError

from .client import (
    MediationAPIError, MediationClient, MediationError, MediationProtocolError,
    MediationTransportError,
)
from .claims import sign_claim, verify_claim
from .contract import INTERFACE, validate, wire
from .evidence import MARKET_EVIDENCE, evidence_item
from .models import (
    Append, DeliveryEndClaim, Effect, Filing, ReadAfter, RespondentAfter, SignedDeliveryEndClaim, SignedRecordEntry,
)
from .records import RecordVerificationError


#: How far from a ``delivery_end`` claim's end, on the filer's clock, the
#: authority's ``invalid_request`` refusal is still read as "not yet": the
#: tolerance signed exchanges allow between two parties' clocks. It bounds how
#: long a refused claim is sent again, and orders no two clocks.
CLAIM_RESEND_SECONDS = 300


class MediationAdapter:
    supported_commands = frozenset({"dispute", "delivery_end", "append"})
    supported_intents = frozenset({"delivery_end"})

    def __init__(
        self, binding: DisputeBinding, agreement: dict, client: MediationClient | None = None, *,
        clock: Callable[[], int] = injected_time.now,
        concurrence: SignedDeliveryEndClaim | None = None,
    ):
        if client is not None and client.authority != binding.authority:
            raise ValueError("client does not address the Agreement's authority")
        selected = agreement.get("settlement", {})
        authorities = [
            section["adjudication"]["dispute"]
            for section in (selected.get("lifecycle") or {},)
            if "adjudication" in section
        ]
        if len(authorities) != 1 or DisputeAuthority.model_validate(authorities[0]) != binding.authority:
            raise ValueError("binding differs from the exact Agreement's authority")
        validate("Sha256Hex", binding.commitment_ref)
        self.binding = binding
        self._agreement = json.loads(canonical_json(agreement))
        self.agreement_digest = hashlib.sha256(canonical_json(agreement)).hexdigest()
        self._client = client
        self.clock = clock
        self._concurrence = concurrence.model_copy(deep=True) if concurrence is not None else None

    @property
    def client(self) -> MediationClient:
        if self._client is None:
            raise MediationError("Agreement mediation client is unavailable; receipt claims remain local")
        return self._client

    def sign_delivery_end(self, intent: DeliveryEndIntent, signer: Signer) -> dict[str, JsonValue]:
        if signer.identity != Identity.model_validate(self._agreement["seller"]):
            raise ValueError("delivery claim signer is not the Agreement seller")
        return wire(sign_claim(
            agreement=self.agreement_digest, signer=signer,
            claim=DeliveryEndClaim.model_validate(intent.model_dump(mode="json")),
        ))

    def verify_delivery_end(self, signed: dict[str, JsonValue], intent: DeliveryEndIntent) -> bool:
        try:
            return verify_claim(
                SignedDeliveryEndClaim.model_validate(signed), agreement=self.agreement_digest,
                seller=Identity.model_validate(self._agreement["seller"]),
                claim=DeliveryEndClaim.model_validate(intent.model_dump(mode="json")),
            )
        except (ValueError, ValidationError):
            return False

    def concurrent_request(
        self, intent: DeliveryEndIntent, signed: dict[str, JsonValue] | None,
    ) -> InterfaceRequest | Rejected:
        if signed is not None and not self.verify_delivery_end(signed, intent):
            return Rejected(reason="concurrence does not bind the Agreement seller and exact claim")
        return self.delivery_end_request(
            intent, concurrence=SignedDeliveryEndClaim.model_validate(signed) if signed is not None else None,
        )

    def build_request(self, intent: DeliveryEndIntent) -> InterfaceRequest | Rejected:
        return self.delivery_end_request(intent, concurrence=self._concurrence)

    def delivery_end_request(
        self, intent: DeliveryEndIntent, *, concurrence: SignedDeliveryEndClaim | None = None,
        claim: str = "End delivery under the Agreement.", items: Sequence[dict] = (),
    ) -> InterfaceRequest | Rejected:
        """Attach a verified receipt claim without selecting or computing remedies."""
        value = intent.model_dump(mode="json")
        payload: dict[str, JsonValue] = {"request": value, "claim": claim, "items": list(items)}
        if concurrence is not None:
            if not verify_claim(
                concurrence, agreement=self.agreement_digest,
                seller=Identity.model_validate(self._agreement["seller"]),
                claim=DeliveryEndClaim.model_validate(value),
            ):
                return Rejected(reason="concurrence does not bind the Agreement seller and exact claim")
            payload["concurrence"] = wire(concurrence)
        request = InterfaceRequest(interface=INTERFACE, payload=payload)
        return self.validate_request(request) or request

    def effects_request(
        self, effects: Sequence[Effect | dict], *, claim: str, items: Sequence[dict] = (),
    ) -> InterfaceRequest:
        """Construct a free-form request, not a locally computed monetary remedy."""
        request = InterfaceRequest(
            interface=INTERFACE,
            payload={
                "request": {"kind": "effects", "effects": [
                    wire(effect) if isinstance(effect, Effect) else effect for effect in effects
                ]},
                "claim": claim, "items": list(items),
            },
        )
        refusal = self.validate_request(request)
        if refusal is not None:
            raise ValueError(refusal.reason)
        return request

    def build_append(
        self, case_ref: str, items: list[EvidenceItem], *, producer: Identity,
    ) -> dict[str, JsonValue] | Rejected:
        """Package exact bodies with their proof headers and verification context.

        The outer evidence is an export ``producer`` made, not a new signature on
        the inner bytes. Its original body and authentication context remain
        available together for the authority to verify independently.
        """
        value = {"case_ref": case_ref, "items": [
            evidence_item(MARKET_EVIDENCE, producer=producer, at=item.recorded_at, body=canonical_json(item))
            for item in items
        ]}
        try:
            return validate("Append", value)
        except (ValueError, ValidationError, SchemaValidationError):
            return Rejected(reason="case append requires valid evidence")

    async def respondent(self, after: str = "", limit: int = 100) -> RespondentPage:
        page = await self.client.respondent(RespondentAfter(after=after, limit=limit))
        cases = []
        for pending in page.cases:
            value = wire(pending)
            # Listing is discovery, not signed evidence. Bind it to the filed
            # entry from that Agreement before a seller signs any concurrence.
            cursor = 0
            filed = None
            while True:
                records = await self.client.read_record(ReadAfter.model_validate({
                    "agreement": value["agreement"], "after": cursor, "limit": 1000,
                }), transaction=value["transaction"])
                filed = next((wire(entry)["entry"] for entry in records.entries
                              if wire(entry)["entry"]["record_ref"] == value["filed_record_ref"]), None)
                if filed is not None or not records.has_more:
                    break
                cursor = records.next_after
            if (filed is None or filed["kind"] != "filed" or filed["case_ref"] != value["case_ref"]
                    or filed["filing"]["request"] != value["request"] or filed["at"] != value["filed_at"]):
                raise MediationProtocolError("respondent case differs from its signed filed record")
            intent = (DeliveryEndIntent.model_validate(value["request"])
                      if value["request"]["kind"] == "delivery_end" else None)
            cases.append(RespondentCase(
                case_ref=value["case_ref"], agreement_ref=value["agreement"],
                commitment_ref=value["transaction"], filed_at=value["filed_at"],
                filed_record_ref=value["filed_record_ref"], intent=intent,
            ))
        return RespondentPage(cases=cases, next_after=page.next_after, has_more=page.has_more)

    def build_answer(
        self, case: RespondentCase, *, matching: bool, items: list[EvidenceItem], signer: Signer,
    ) -> dict[str, JsonValue] | Rejected:
        if (case.agreement_ref != self.agreement_digest or case.commitment_ref != self.binding.commitment_ref
                or signer.identity != Identity.model_validate(self._agreement["seller"])):
            return Rejected(reason="respondent answer differs from the exact Agreement or seller")
        if not matching or case.intent is None:
            # The signer, which the check above holds to the Agreement's seller.
            return self.build_append(case.case_ref, items, producer=signer.identity)
        signed = self.sign_delivery_end(case.intent, signer)
        return validate("Append", {"case_ref": case.case_ref, "concurrence": signed})

    def validate_request(self, request: InterfaceRequest) -> Rejected | None:
        try:
            self._filing(request)
        except (ValueError, ValidationError, SchemaValidationError) as exc:
            return Rejected(reason=f"invalid mediation request: {type(exc).__name__}")
        return None

    def _filing(self, request: InterfaceRequest) -> Filing:
        if request.interface != INTERFACE:
            raise ValueError("request names another interface")
        value = {
            **request.payload, "transaction": self.binding.commitment_ref,
            "agreement": self._agreement,
        }
        # Whether a ``delivery_end`` claim's end has come is the authority's to
        # judge, on its own clock, so this clock refuses none.
        validate("Filing", value)
        for effect in value["request"].get("effects", []):
            if effect["kind"] == "award":
                raise ValueError("bond awards are reserved")
            if effect["kind"] == "end_delivery" and effect["at"] > self.clock():
                raise ValueError("delivery end cannot be in the future")
        _check_items(value["items"])
        return Filing.model_validate(value)

    async def submit(
        self, command: LifecycleCommand, request: InterfaceRequest | None, keys: OperationKeys,
    ) -> LifecycleOutcome:
        if (
            command.negotiation_id != self.binding.negotiation_id
            or keys.negotiation_id != command.negotiation_id
            or keys.operation_key != command.operation_key
            or command.kind not in self.supported_commands
        ):
            return Rejected(reason="unsupported command or mismatched mediation binding")
        sent = False
        try:
            if command.kind == "append":
                append_value = validate("Append", dict(command.payload))
                _check_items(append_value.get("items", []))
                append = Append.model_validate(append_value)
                sent = True
                append_answer = await self.client.append(
                    append, idempotency_key=keys.append(str(append_value["case_ref"])),
                    agreement=self.agreement_digest, transaction=self.binding.commitment_ref,
                )
                raw = wire(append_answer)
                if raw["status"] == "accepted":
                    return Accepted(records=[self._event(SignedRecordEntry.model_validate(raw["record"]))])
                return _failure(raw)
            if request is None:
                return Rejected(reason="mediation filing request is missing")
            filing = self._filing(request)
            filing_key = keys.filing()
            if wire(filing)["request"]["kind"] == "delivery_end":
                fixed = wire(filing)["request"]
                identity = hashlib.sha256(canonical_json({
                    "commitment": self.binding.commitment_ref, "agreement": self.agreement_digest,
                    "authority": self.binding.authority.model_dump(mode="json"),
                })).hexdigest()
                view = await self.read()
                if not isinstance(view.outcome, Accepted):
                    return view.outcome
                filed = _filed_delivery_ends(view.disputes)
                # A claim equal to one already filed, by either party, adopts
                # that case; any other claim is a case of its own, which the
                # authority orders against the Agreement's earlier cases.
                equal = next((case_ref for case_ref, claim in reversed(filed) if claim == fixed), None)
                if equal is not None:
                    answer = wire(await self.client.case(
                        equal, agreement=self.agreement_digest, transaction=self.binding.commitment_ref,
                    ))
                    if answer["status"] != "accepted":
                        return _failure(answer)
                    return await self._filing_answer(answer["case"])
                if keys.store is None:
                    return Pending(reason="delivery-end filing must resolve its writer before it is sent")
                claim = hashlib.sha256(canonical_json([identity, fixed])).hexdigest()
                owner = hashlib.sha256(canonical_json({
                    "operation_key": command.operation_key, "filing": wire(filing),
                })).hexdigest()
                if await _earlier_claim_unresolved(
                    keys.store, command.negotiation_id, identity, claim, owner,
                    [hashlib.sha256(canonical_json([identity, earlier])).hexdigest() for _, earlier in filed],
                ):
                    return Pending(reason="an earlier delivery-end filing must resolve before this claim is filed")
                # Only the claim's first caller may write it while its result is
                # uncertain; another caller adopts the signed case once it is filed.
                if not await keys.store.check_and_record(
                    command.negotiation_id, "mediation-delivery-end:" + claim, owner,
                ):
                    return Pending(reason="this claim's original filing must resolve before adoption")
                filing_key = claim
            sent = True
            try:
                answer = wire(await self.client.file(filing, idempotency_key=filing_key))
            except MediationAPIError as exc:
                if self._claimed_end_may_not_have_come(exc, wire(filing)["request"]):
                    return Pending(reason=(
                        "the authority refused the claim close to its claimed end, which its clock "
                        "may not have reached; send it again under the same key"
                    ))
                raise
            if answer["status"] != "accepted":
                return _failure(answer)
            return await self._filing_answer(answer["case"])
        except (ValueError, ValidationError, SchemaValidationError) as exc:
            if sent:
                return Unknown(reason="mediation write response failed verification; read before acting")
            return Rejected(reason=f"invalid mediation command: {type(exc).__name__}")
        except MediationError as exc:
            return _boundary_failure(exc)

    def _claimed_end_may_not_have_come(self, refusal: MediationAPIError, request: dict) -> bool:
        """Whether ``refusal`` may say only that the authority's clock has not
        reached the claim's end.

        The authority refuses such a claim 400 ``invalid_request``, the code a
        malformed filing gets too, and records nothing under its key, so the
        identical request is accepted once its clock passes that end. Every
        filing is checked against the contract before it is sent, so near its
        end the clock is the likely cause; further from it, the refusal is final.
        """
        return (
            refusal.status == 400 and refusal.code == "invalid_request"
            and request["kind"] == "delivery_end"
            and abs(self.clock() - request["ended_at"]) < CLAIM_RESEND_SECONDS
        )

    async def _filing_answer(self, case: dict) -> LifecycleOutcome:
        if case["agreement"] != self.agreement_digest or case["transaction"] != self.binding.commitment_ref:
            raise MediationProtocolError("filing answer names another deal")
        # A filing answer has no signed record reference. Obtain it from the
        # authority record before returning a usable lifecycle acknowledgement.
        view = await self.read()
        if not isinstance(view.outcome, Accepted):
            return Pending(reason=f"case {case['case_ref']} accepted; signed record unavailable")
        filed = next((
            event for event in view.disputes
            if event.case_ref == case["case_ref"] and event.kind == "filed"
        ), None)
        if filed is None:
            return Pending(reason=f"case {case['case_ref']} accepted; filed record pending")
        return Accepted(
            filing=LifecycleFilingAnswer(
                case_ref=case["case_ref"], record_ref=filed.record_ref,
                parts=[PartHold(
                    part=str(part["part"]), status=part["status"],
                    reason=part.get("reason", "extension accepted"),
                    extension_ref=str(part["extension_ref"]) if part["status"] == "held" else None,
                ) for part in case["parts"]],
            ),
            records=[filed],
        )

    async def read(self) -> AuthorityView:
        after = 0
        pages = 0
        try:
            events: list[DisputeEvent] = []
            cases: dict[str, CaseRecord] = {}
            while True:
                page = await self.client.read_record(ReadAfter.model_validate({
                    "agreement": self.agreement_digest, "after": after, "limit": 1000,
                }), transaction=self.binding.commitment_ref)
                pages += 1
                for signed in page.entries:
                    entry = wire(signed)["entry"]
                    case = entry["case_ref"]
                    if (entry["kind"] == "filed") == (case in cases):
                        raise MediationProtocolError("record case association is not contiguous")
                    event = self._event(signed)
                    events.append(event)
                    cases[case] = CaseRecord(
                        case_ref=case, state=event.kind, record_ref=event.record_ref, outcome=event.outcome,
                    )
                after = page.next_after
                if not page.has_more:
                    break
            # Hold extensions belong to the payments record. Case protection is
            # not a claim that a finite extension is still open.
            return AuthorityView(outcome=Accepted(), disputes=events, cases=list(cases.values()))
        except (RecordVerificationError, SchemaValidationError, ValidationError, MediationError, ValueError) as exc:
            # The authority learns an Agreement from its first filing and answers
            # a first-page read of one nobody has filed on 404 invalid_request: an
            # empty record, no dispute and no case. It gives a reader who is no
            # party the same answer, and no published route says which account a
            # token authenticates, so this read rests on the credential
            # authenticating the Agreement's party, a premise the contract cannot
            # check. Under a credential for another account every unfiled deal,
            # and any case filed before the first accepted read, reads as none.
            # A 404 after a page was read is a failure.
            if (pages == 0 and isinstance(exc, MediationAPIError)
                    and exc.status == 404 and exc.code == "invalid_request"):
                return AuthorityView(outcome=Accepted())
            if isinstance(exc, MediationError):
                outcome = _boundary_failure(exc)
            else:
                outcome = Rejected(reason="mediation record verification failed")
            return AuthorityView(outcome=outcome)

    def _event(self, signed: SignedRecordEntry) -> DisputeEvent:
        raw = wire(signed)
        entry = raw["entry"]
        effects: list[LifecycleEffect] = []
        for item in entry.get("outcome", []):
            effect = item["effect"]
            common = {"effect_id": item["id"], "applied": item["state"] == "applied"}
            if effect["kind"] == "end_delivery":
                effects.append(DeliveryEndEffect(**common, kind="delivery_end", at=effect["at"]))
            elif effect["kind"] in {"reverse", "award", "stop"}:
                effects.append(PartEffect.model_validate({
                    **common, "kind": effect["kind"], "part": str(effect["part"]),
                    "amount": effect.get("amount"), "at": effect.get("at"),
                    "settles_through": {
                        "charged": "started_period", "returned": "last_boundary", "prorated": "stop",
                    }.get(effect.get("partialPeriod")),
                }))
            # Aggregate penalties have no part. Preserve the signed authority
            # answer below, never invent a per-part monetary decomposition.
        evidence = EvidenceItem(
            evidence_id=entry["record_ref"], kind="arkhai.mediation.signed-record.v1",
            classification="independent", recorded_at=entry["at"],
            body=base64.b64encode(canonical_json(raw)),
        )
        return DisputeEvent(
            negotiation_id=self.binding.negotiation_id, commitment_ref=self.binding.commitment_ref,
            case_ref=entry["case_ref"], kind=entry["kind"], actor=entry["actor"], at=entry["at"],
            sequence=entry["sequence"], record_ref=entry["record_ref"],
            items=[evidence], outcome=effects,
        )


def _filed_delivery_ends(disputes: list[DisputeEvent]) -> list[tuple[str, dict]]:
    """Each filed ``delivery_end`` case on the Agreement with its claim, in the
    authority's record order; ``read`` keeps each signed entry as its event's
    one item."""
    filed = []
    for event in disputes:
        if event.kind == "filed":
            request = json.loads(event.items[0].body)["entry"]["filing"]["request"]
            if request["kind"] == "delivery_end":
                filed.append((event.case_ref, request))
    return filed


async def _earlier_claim_unresolved(
    store: OperationStore, negotiation_id: str, identity: str, claim: str, owner: str, filed: list[str],
) -> bool:
    """Whether this caller sent an earlier, different ``delivery_end`` claim on
    the Agreement that the authority's record does not yet show.

    The caller's claims hold numbered slots in its operation store, in the
    order it first sent them. A claim walks the slots until it finds its own
    or takes the first free one; a slot held by another claim is resolved once
    that claim appears among the filed ones (``filed``, by digest). An earlier
    claim of unknown outcome holds back every later one, since one sent after
    it but accepted first would reverse the order in which the authority reads
    them as revisions. The store answers only whether a slot holds a digest,
    so an earlier claim the authority refused outright stays unresolved: the
    refusal is terminal, and the seller's list shows the deal repair required.

    A store that marketplace 0.4.0's adapter wrote holds its one writer per
    Agreement, an operation's owner digest, under
    ``mediation-delivery-end:<identity>``, and no slots. Any other store holds
    ``slotted`` there, written by the first claim to look. That writer's own
    operation goes on to the slots; every other claim waits until a
    ``delivery_end`` is on the record, the store naming no claim to look for.
    A case on the record need not be that writer's, since either party's case
    counts and the record's actors are accounts this adapter cannot tell
    apart. The order then rests on the caller: the storefront's dispatcher
    sends a deal's later filing only once every earlier one is answered, so
    the original's retry takes the first slot before a later claim is sent.
    A caller sending a later claim while its own original is unanswered could
    have it filed first.
    """
    legacy = "mediation-delivery-end:" + identity
    if not await store.check_and_record(negotiation_id, legacy, "slotted"):
        if not await store.check_and_record(negotiation_id, legacy, owner) and not filed:
            return True
    slot = 0
    while True:
        key = f"mediation-delivery-end-order:{identity}:{slot}"
        if await store.check_and_record(negotiation_id, key, claim):
            return False
        # The slot is held, so these probes compare and never write.
        held = [await store.check_and_record(negotiation_id, key, digest) for digest in filed]
        if not any(held):
            return True
        slot += 1


def _check_items(items: list) -> None:
    for item in items:
        encoded = item["bytes"]
        body = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        if hashlib.sha256(body).hexdigest() != item["sha256"]:
            raise ValueError("evidence digest does not match original bytes")


def _failure(answer: dict) -> LifecycleOutcome:
    if answer["status"] == "rejected":
        return Rejected(reason=answer["reason"] + ": " + answer["message"])
    if answer["status"] == "pending":
        return Pending(reason="mediation protection pending for " + answer["case_ref"])
    if answer.get("code") in {"protection_incomplete", "temporarily_unavailable"}:
        return Pending(reason="mediation error: " + answer["code"])
    return Rejected(reason="mediation error: " + answer.get("code", "invalid_response"))


def _boundary_failure(exc: MediationError) -> LifecycleOutcome:
    if isinstance(exc, MediationTransportError):
        return Unknown(reason="mediation transport result is unknown; read or retry the same key")
    if isinstance(exc, MediationProtocolError):
        return Unknown(reason="mediation response violates its contract; repair and read before acting")
    if isinstance(exc, MediationAPIError) and exc.status >= 500:
        return Pending(reason="mediation service unavailable; read or retry the same key")
    return Rejected(reason=str(exc))
