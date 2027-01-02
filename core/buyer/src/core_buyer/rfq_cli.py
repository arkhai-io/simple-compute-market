"""The RFQ commands, ``market rfq``: an owner's create, list, extend, close,
dismiss and select; a respondent's respond, withdraw and responses; anyone's
show and search; and either party's ``introduction show`` and ``end``, at a
configured registry. Respond, withdraw and responses sign as ``seller``, the
introduction commands under the role their caller names, and every other
command as ``buyer``.

Each command first reads the registry's descriptor, the public read it is, and
refuses a registry that does not offer RFQs before signing anything. It then
reads the registry's RFQ declaration and refuses one derived from a listing
schema that no installed buyer domain reads, since the declaration's vocabulary
is that schema's. Only ``show`` renders an RFQ's note; no list carries one.

``respond`` and ``select`` share a contact, so each shows what its sender
consents to -- the counterparty, the registry's retention disclosure, for a
response the RFQ's latest deadline, and the contact -- and asks to confirm
before sending. Without a terminal nothing is asked: the sender names the
counterparty, the contact file and its consent with ``--counterparty``,
``--contact-file`` and ``--consent``, the disclosure read is echoed, and a
missing input is named with nothing sent. A consent the registry finds stale is
explained, naming what changed, so the sender reviews it again.

The module builds its collaborators through the factories below, its one seam.
"""

from __future__ import annotations

import json
import sys
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NoReturn, Optional

import httpx
import typer
from market_core import MarketDomainContract
from market_identity import CredentialProviderError, ProfileStoreError
from pydantic import ValidationError
from registry_client import (
    AdmissionRequiredError,
    PathValueRefused,
    RefusalError,
    RegistryClient,
    compile_resource_query,
    request_identity,
    schema_identity,
    signed_client,
)
from registry_client.generated.models import (
    OwnRfqResponse,
    RfqClose,
    RfqDeadlineMove,
    RfqDeclaration,
    RfqDetail,
    RfqResponse,
    RfqResponseDisclosed,
    RfqResponseSubmission,
    RfqRetentionShown,
    RfqSelection,
    RfqSelectionDisclosed,
)

from core_buyer.account_certificates import RegistryAttachment, installed_registry_attachment
from core_buyer.buyer_config import resolve_fresh_buyer_identity
from core_buyer.profile_service import ProfileServiceError
from core_buyer.registry_config import (
    registry_account_certificates,
    resolve_discovery_timeout,
    resolve_indexer_urls,
    resolve_registry_api_keys,
    resolve_registry_authorities,
)

# -- Factories ----------------------------------------------------------------------


def registry_urls() -> list[str]:
    """The buyer's configured registry URLs."""

    return resolve_indexer_urls()


def registry_client(url: str, role: str = "buyer") -> RegistryClient:
    """A client of the configured registry at ``url``, signing as the selected
    profile under ``role``, pinned to the registry's authority, and carrying the
    account certificate where the registry's descriptor lists the profile's
    issuer."""

    signer = resolve_fresh_buyer_identity().signer
    # The pins are resolved for every configured registry, as they must match
    # the configured URLs exactly, and the selected one's taken.
    authority = resolve_registry_authorities(registry_urls())[url]
    api_key = resolve_registry_api_keys().get(url)
    timeout = resolve_discovery_timeout()
    return signed_client(
        url,
        signer=signer,
        role=role,
        trusted=authority.principals,
        timeout=timeout,
        api_key=api_key,
        certificates=registry_account_certificates(
            url, signer=signer, registry_authority=authority, timeout=timeout, api_key=api_key
        ),
    )


def registry_attachment() -> RegistryAttachment:
    """The command's account attachment, which words a write refused for want of
    a grant with what it knows of the account and the remedy."""

    return installed_registry_attachment()


def interactive() -> bool:
    """Whether a person is at a terminal to confirm a consent."""

    return sys.stdin.isatty() and sys.stdout.isatty()


# -- Rendering ----------------------------------------------------------------------


def _emit(value: Any) -> None:
    typer.echo(json.dumps(value, indent=2, sort_keys=True))


def _fail(message: str, code: int = 1) -> NoReturn:
    typer.secho(f"[market] {message}", err=True, fg=typer.colors.RED)
    raise typer.Exit(code)


def _refusal_body(error: RefusalError) -> dict[str, Any] | None:
    return error.body if isinstance(error.body, dict) and "code" in error.body else None


def _refusal(error: RefusalError) -> str:
    """A registry's refusal as the buyer reads it: its code, detail and any
    problems it names, or its status where its body is not an RFQ refusal."""

    body = _refusal_body(error)
    if body is None:
        return f"the request failed (HTTP {error.status}): {str(error if error.body is None else error.body)[:500]}"
    lines = [f"the registry refused the request: {body['code']}: {body.get('detail') or ''}".rstrip(": ")]
    lines.extend(f"  {problem}" for problem in body.get("problems") or ())
    return "\n".join(lines)


def _unsendable(error: ValidationError) -> str:
    """What the client would not send, by field and never by value, since a contact may
    be among it."""

    problems = (f"{'.'.join(map(str, each['loc']))}: {each['msg']}" for each in error.errors())
    return "\n".join(["the request cannot be sent as given:", *(f"  {problem}" for problem in problems)])


def _unreadable(url: str, error: ValidationError) -> str:
    """A registry's answer that is not what its operation answers, by field and never by
    value, which is the registry's text."""

    fields = ", ".join(sorted({".".join(map(str, each["loc"])) for each in error.errors()} - {""}))
    return f"the registry at {url} gave an answer this command cannot read" + (f": {fields}" if fields else "")


#: What a consent's disclosure holds, as a refusal names a part of it.
_DISCLOSED = {"retention": "the contact retention", "latest_respond_by": "the RFQ's latest deadline"}


def _consent_refusal(error: RefusalError, sent: dict[str, Any]) -> str:
    """A refused consent: the refusal, and where the consent is stale what
    changed -- the counterparty's reference, or each part of the disclosure
    that differs from the one ``sent`` -- so the sender reviews it again."""

    lines = [_refusal(error)]
    body = _refusal_body(error) or {}
    if body.get("code") == "rfq_counterparty_changed":
        lines.append(f"  the RFQ's buyer reference is {body.get('counterparty')}; review it and consent again")
    elif body.get("code") == "stale_disclosure":
        current = body.get("disclosed") or {}
        changed = {key: value for key, value in current.items() if sent.get(key) != value}
        named = " and ".join(_DISCLOSED.get(key, key) for key in changed)
        lines.append(f"  {named} changed since you consented; the registry now discloses:")
        lines.extend(_disclosure_lines(changed))
        lines.append("  review it and consent again; nothing was shared")
    return "\n".join(lines)


def _disclosure_lines(disclosed: dict[str, Any]) -> list[str]:
    lines = []
    retention = disclosed.get("retention")
    if isinstance(retention, dict):
        lines.append(
            f"  retention: {retention.get('window_seconds')} seconds, basis {retention.get('basis')}, "
            f"scope {retention.get('scope')}"
        )
    if disclosed.get("latest_respond_by") is not None:
        lines.append(f"  latest deadline: {disclosed['latest_respond_by']}")
    return lines


def _response(view: RfqResponse | OwnRfqResponse) -> dict[str, Any]:
    return {
        "response_id": view.response_id,
        "rfq_id": view.rfq_id,
        "respondent_reference": view.respondent_reference,
        "state": view.state,
        "node_count": view.node_count,
        "created_at": view.created_at,
        "introduction_id": view.introduction_id,
    }


def _detail(detail: RfqDetail) -> dict[str, Any]:
    """An RFQ's detail, its note among it."""

    return {
        **_outcome(detail),
        "registry": detail.registry,
        "note": detail.note,
        "request": detail.additional_properties,
        "responses": [_response(response) for response in detail.responses],
    }


def _outcome(detail: RfqDetail) -> dict[str, Any]:
    """What a write answers of the RFQ it wrote, without its note."""

    return {
        "rfq_id": detail.rfq_id,
        "state": detail.state,
        "version": detail.version,
        "created_at": detail.created_at,
        "respond_by": detail.respond_by,
        "latest_respond_by": detail.latest_respond_by,
        "buyer_reference": detail.buyer_reference,
        "replacement": detail.replacement,
    }


# -- Inputs -------------------------------------------------------------------------


def _file_body(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _fail(f"{path} is not a readable JSON file ({exc})", 2)
    if not isinstance(body, dict):
        _fail(f"{path} must hold a JSON object", 2)
    return body


def _requirement_value(name: str, raw: str, declaration: RfqDeclaration) -> Any:
    """``raw`` read as the type the declaration gives the requirement ``name``;
    a name it does not declare is sent as written, for the registry to refuse."""

    requirements = declaration.rfq_shape.get("properties", {}).get("requirements", {})
    declared = requirements.get("properties", {}).get(name, {}).get("type")
    try:
        if declared == "integer":
            return int(raw)
        if declared == "number":
            return float(raw)
    except ValueError:
        _fail(f"--requirement {name} takes a value of type {declared}, not {raw!r}", 2)
    if declared == "boolean":
        if raw not in {"true", "false"}:
            _fail(f"--requirement {name} takes true or false, not {raw!r}", 2)
        return raw == "true"
    return raw


def _requirements(raw: Sequence[str], declaration: RfqDeclaration) -> dict[str, Any]:
    requirements: dict[str, Any] = {}
    for index, item in enumerate(raw):
        name, separator, value = item.partition("=")
        if not separator or not name.strip() or not value.strip():
            _fail(f"--requirement {index} must be name=value", 2)
        requirements[name.strip()] = _requirement_value(name.strip(), value.strip(), declaration)
    return requirements


def _contact(path: Path) -> dict[str, str]:
    try:
        contact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _fail(f"{path} is not a readable JSON file ({exc})", 2)
    if not isinstance(contact, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in contact.items()
    ):
        _fail(f"{path} must hold a JSON object of strings, the contact to share", 2)
    return contact


def _require_consent(counterparty: str | None, contact_file: Path | None, consent: bool) -> None:
    """Without a terminal, refuse before anything is read or sent when the
    sender has not named the counterparty, the contact and its consent."""

    if interactive():
        return
    missing = [
        flag
        for flag, given in (("--counterparty", counterparty), ("--contact-file", contact_file), ("--consent", consent))
        if not given
    ]
    if missing:
        _fail(f"without a terminal, name what you consent to with {', '.join(missing)}; nothing was sent", 2)


def _consented(
    *, counterparty: str | None, shown: str, contact_file: Path | None, disclosed: dict[str, Any], sharing: str
) -> tuple[str, dict[str, str]]:
    """The counterparty and contact the sender consents to share, once it has
    seen them and the disclosure: confirmed at a terminal, or as named without one."""

    named = counterparty or shown
    if not interactive():
        assert contact_file is not None
        typer.secho(f"[market] consenting to share a contact with {named} under:", err=True)
        for line in _disclosure_lines(disclosed):
            typer.secho(f"[market] {line.strip()}", err=True)
        return named, _contact(contact_file)
    path = contact_file or Path(typer.prompt("The contact to share, a JSON file"))
    contact = _contact(path)
    typer.echo(f"You consent to share this contact with {named}, {sharing}:")
    for key, value in sorted(contact.items()):
        typer.echo(f"  {key}: {value}")
    typer.echo("The registry discloses:")
    for line in _disclosure_lines(disclosed):
        typer.echo(line)
    if not typer.confirm("Consent and send?", default=False):
        _fail("nothing was sent")
    return named, contact


def _answer(as_json: bool, value: dict[str, Any], summary: str) -> None:
    if as_json:
        _emit(value)
    else:
        typer.echo(summary)


def _given(**fields: Any) -> dict[str, Any]:
    return {name: value for name, value in fields.items() if value is not None}


def _object_field(body: dict[str, Any], name: str, given: dict[str, Any]) -> None:
    """Lay the options ``given`` over the object field ``name`` of the RFQ."""

    if not given:
        return
    stated = body.get(name, {})
    if not isinstance(stated, dict):
        _fail(f"the RFQ's {name} must be a JSON object", 2)
    body[name] = {**stated, **given}


#: What reading the buyer's profile and its credential raises, while a client is
#: built or a certificate sought; a command reports it rather than a traceback.
_PROFILE_FAILURES = (ProfileServiceError, ProfileStoreError, CredentialProviderError)


# -- The commands ---------------------------------------------------------------------


def build_rfq_app(domains: Sequence[MarketDomainContract]) -> typer.Typer:
    """The ``market rfq`` command group, accepting the listing schemas the
    installed buyer domains read."""

    understood = frozenset(
        schema_id for domain in domains if domain.buyer is not None for schema_id in domain.buyer.listing_schema_ids
    )
    app = typer.Typer(no_args_is_help=True, help="Post and manage requests for quotes at a registry.")

    @app.callback()
    def select_registry(
        ctx: typer.Context,
        registry: Optional[str] = typer.Option(
            None, "--registry", help="The configured registry URL; needed when more than one is configured."
        ),
    ) -> None:
        """Post and manage requests for quotes at a registry offering them."""
        ctx.obj = registry

    def selected_url(registry: str | None) -> str:
        try:
            urls = registry_urls()
        except RuntimeError as error:
            # The configuration's resolvers raise RuntimeError naming the setting.
            _fail(str(error), 2)
        if registry is not None:
            wanted = registry.rstrip("/")
            for url in urls:
                if url.rstrip("/") == wanted:
                    return url
            _fail(f"{registry} is not a configured registry", 2)
        if len(urls) != 1:
            _fail("select one configured registry with --registry", 2)
        return urls[0]

    @contextmanager
    def rfq_registry(
        ctx: typer.Context, role: str = "buyer"
    ) -> Iterator[tuple[str, RegistryClient, RfqDeclaration, dict[str, Any]]]:
        """The selected registry's URL, a client of it, its RFQ declaration, and
        the retention its descriptor discloses for RFQ contacts."""
        url = selected_url(ctx.obj)
        try:
            client = registry_client(url, role)
        except _PROFILE_FAILURES as error:
            _fail(str(error), 2)
        except RuntimeError as error:
            # The configuration's resolvers raise RuntimeError naming the setting.
            _fail(str(error), 2)
        try:
            with client:
                try:
                    rfqs = client.read_descriptor_sync().rfqs
                    declaration = client.get_rfq_filter_spec_sync() if rfqs.offered else None
                except ValidationError as error:
                    _fail(_unreadable(url, error))
                if declaration is None:
                    _fail(f"the registry at {url} does not offer RFQs", 2)
                # The descriptor's model refuses RFQs offered without a retention.
                assert rfqs.retention is not None
                schema_id, _ = schema_identity(declaration)
                if schema_id not in understood:
                    readable = ", ".join(sorted(understood)) or "none"
                    _fail(
                        f"the registry at {url} states its RFQs in the listing schema "
                        f"{schema_id!r}, which no installed buyer domain "
                        f"reads (they read: {readable})",
                        2,
                    )
                yield url, client, declaration, rfqs.retention.model_dump(mode="json")
        except AdmissionRequiredError as error:
            _fail(registry_attachment().explain(error))
        except RefusalError as error:
            _fail(_refusal(error))
        except PathValueRefused as error:
            _fail(str(error), 2)
        except ValidationError as error:
            _fail(_unsendable(error), 2)
        except httpx.HTTPError as error:
            _fail(f"the registry at {url} could not be reached ({error})")
        except _PROFILE_FAILURES as error:
            _fail(str(error), 2)

    @app.command("create")
    def create(
        ctx: typer.Context,
        file: Optional[Path] = typer.Option(
            None, "--file", help="A JSON file holding the RFQ; the options below replace its fields."
        ),
        node_count: Optional[int] = typer.Option(None, "--node-count", help="How many nodes."),
        region: Optional[list[str]] = typer.Option(
            None, "--region", help="A region code the nodes may be in; repeat for more."
        ),
        requirement: Optional[list[str]] = typer.Option(
            None, "--requirement", help="A per-node requirement as name=value; repeat for more."
        ),
        start_earliest: Optional[str] = typer.Option(None, "--start-earliest", help="Earliest start, a UTC instant."),
        start_latest: Optional[str] = typer.Option(None, "--start-latest", help="Latest start, a UTC instant."),
        term_seconds: Optional[int] = typer.Option(None, "--term-seconds", help="The term, in seconds."),
        target_rate: Optional[str] = typer.Option(None, "--target-rate", help="The rate sought, a decimal amount."),
        target_rate_asset: Optional[str] = typer.Option(None, "--target-rate-asset", help="The rate's asset."),
        target_rate_period: Optional[str] = typer.Option(None, "--target-rate-period", help="The rate's period."),
        respond_by: Optional[str] = typer.Option(None, "--respond-by", help="The deadline, a UTC instant."),
        note: Optional[str] = typer.Option(None, "--note", help="Plain text shown only in the RFQ's detail."),
    ) -> None:
        """Post an RFQ, from a JSON file, options, or both.

        The create's request ID is reported, and named when the create fails, so
        a create whose outcome is unknown is found by it in ``market rfq list``.
        """
        body = _file_body(file)
        request_id = uuid.uuid4().hex
        with rfq_registry(ctx) as (_, client, declaration, _):
            if requirement:
                _object_field(body, "requirements", _requirements(requirement, declaration))
            body.update(_given(node_count=node_count, regions=region or None, term_seconds=term_seconds))
            body.update(_given(respond_by=respond_by, note=note))
            _object_field(body, "start_window", _given(earliest=start_earliest, latest=start_latest))
            _object_field(
                body, "target_rate", _given(amount=target_rate, asset=target_rate_asset, period=target_rate_period)
            )
            typer.secho(f"[market] create request ID {request_id}", err=True)
            created = client.create_rfq_sync(body, _headers=request_identity(request_id=request_id))
            _emit({**_outcome(created), "request_id": request_id})

    @app.command("show")
    def show(ctx: typer.Context, rfq_id: str) -> None:
        """Show an RFQ's detail, its note among it."""
        with rfq_registry(ctx) as (_, client, _, _):
            _emit(_detail(client.get_rfq_sync(rfq_id)))

    @app.command("search")
    def search(
        ctx: typer.Context,
        query: str = typer.Option(
            "", "--query", help="Filters in the declaration's vocabulary, such as 'sla>=90 region=DE'."
        ),
        limit: int = typer.Option(50, "--limit", min=1, max=200),
        offset: int = typer.Option(0, "--offset", min=0),
    ) -> None:
        """Search the registry's open RFQs; no result carries a note."""
        with rfq_registry(ctx) as (url, client, declaration, _):
            filters: dict[str, str] = {}
            if query.strip():
                try:
                    compiled = compile_resource_query(query, filter_spec=declaration, registry_url=url)
                except ValueError as exc:
                    _fail(f"--query: {exc}", 2)
                filters = compiled.as_params()
            page = client.search_rfqs_sync(
                limit=limit, offset=offset, filter_spec_etag=declaration.etag, filters=filters
            )
            _emit(
                {
                    "count": page.count,
                    "items": [
                        {
                            "rfq_id": item.rfq_id,
                            "state": item.state,
                            "created_at": item.created_at,
                            "respond_by": item.respond_by,
                            "request": item.additional_properties,
                        }
                        for item in page.items
                    ],
                }
            )

    @app.command("list")
    def list_own(
        ctx: typer.Context,
        limit: int = typer.Option(50, "--limit", min=1, max=200),
        offset: int = typer.Option(0, "--offset", min=0),
    ) -> None:
        """List your own RFQs at the registry, in every state."""
        with rfq_registry(ctx) as (_, client, _, _):
            page = client.list_own_rfqs_sync(limit=limit, offset=offset)
            _emit(
                {
                    "count": page.count,
                    "items": [
                        {
                            "rfq_id": entry.rfq_id,
                            "state": entry.state,
                            "respond_by": entry.respond_by,
                            "version": entry.version,
                            "created_at": entry.created_at,
                            "request_id": entry.request_id,
                        }
                        for entry in page.items
                    ],
                }
            )

    @app.command("extend")
    def extend(
        ctx: typer.Context,
        rfq_id: str,
        respond_by: str = typer.Option(..., "--respond-by", help="The new deadline, a UTC instant."),
    ) -> None:
        """Move an open RFQ's deadline, naming the version just read."""
        with rfq_registry(ctx) as (_, client, _, _):
            read = client.get_rfq_sync(rfq_id)
            move = RfqDeadlineMove(version=read.version, respond_by=respond_by)
            _emit(_outcome(client.move_rfq_deadline_sync(rfq_id, move)))

    @app.command("close")
    def close(
        ctx: typer.Context,
        rfq_id: str,
        replacement: Optional[str] = typer.Option(
            None, "--replacement", help="Another of your RFQs at this registry that replaces it."
        ),
    ) -> None:
        """Close an open RFQ, naming its replacement if any."""
        with rfq_registry(ctx) as (_, client, _, _):
            closing = RfqClose() if replacement is None else RfqClose(replacement=replacement)
            _emit(_outcome(client.close_rfq_sync(rfq_id, closing)))

    @app.command("respond")
    def respond(
        ctx: typer.Context,
        rfq_id: str,
        node_count: Optional[int] = typer.Option(
            None, "--node-count", help="How many nodes you offer; at most the RFQ's, or none to state interest."
        ),
        counterparty: Optional[str] = typer.Option(
            None, "--counterparty", help="The RFQ's buyer reference you consent to share your contact with."
        ),
        contact_file: Optional[Path] = typer.Option(None, "--contact-file", help="The contact to share, a JSON file."),
        consent: bool = typer.Option(False, "--consent", help="Consent to share the contact, without a terminal."),
        as_json: bool = typer.Option(False, "--json", help="Answer in JSON."),
    ) -> None:
        """Respond to an RFQ, consenting to share your contact with its owner
        should it select you. Signed as a seller.

        The respond's request ID is reported, so a response whose outcome is
        unknown is found by it in ``market rfq responses``.
        """
        _require_consent(counterparty, contact_file, consent)
        request_id = uuid.uuid4().hex
        with rfq_registry(ctx, "seller") as (_, client, _, retention):
            rfq = client.get_rfq_sync(rfq_id)
            disclosed = {"retention": retention, "latest_respond_by": rfq.latest_respond_by}
            named, contact = _consented(
                counterparty=counterparty,
                shown=rfq.buyer_reference,
                contact_file=contact_file,
                disclosed=disclosed,
                sharing=f"the owner of RFQ {rfq_id}, should it select you",
            )
            typer.secho(f"[market] respond request ID {request_id}", err=True)
            try:
                answer = client.respond_to_rfq_sync(
                    rfq_id,
                    RfqResponseSubmission(
                        counterparty=named,
                        consent=True,
                        disclosed=RfqResponseDisclosed(
                            retention=RfqRetentionShown(**retention), latest_respond_by=rfq.latest_respond_by
                        ),
                        contact=contact,
                        **_given(node_count=node_count),
                    ),
                    _headers=request_identity(request_id=request_id),
                )
            except RefusalError as error:
                _fail(_consent_refusal(error, disclosed))
            _answer(
                as_json,
                {**_response(answer), "request_id": request_id},
                f"response {answer.respondent_reference} to RFQ {rfq_id} is {answer.state}",
            )

    @app.command("withdraw")
    def withdraw(ctx: typer.Context, rfq_id: str, reference: str) -> None:
        """Withdraw your pending response, by its reference; its contact is deleted."""
        with rfq_registry(ctx, "seller") as (_, client, _, _):
            _emit(_response(client.withdraw_rfq_response_sync(rfq_id, reference, {})))

    @app.command("responses")
    def responses(
        ctx: typer.Context,
        limit: int = typer.Option(50, "--limit", min=1, max=200),
        offset: int = typer.Option(0, "--offset", min=0),
    ) -> None:
        """List your own responses at the registry, in every state."""
        with rfq_registry(ctx, "seller") as (_, client, _, _):
            page = client.list_own_rfq_responses_sync(limit=limit, offset=offset)
            _emit(
                {
                    "count": page.count,
                    "items": [{**_response(entry), "request_id": entry.request_id} for entry in page.items],
                }
            )

    @app.command("dismiss")
    def dismiss(ctx: typer.Context, rfq_id: str, reference: str) -> None:
        """Dismiss a pending response to your RFQ, by its reference; its contact is deleted."""
        with rfq_registry(ctx) as (_, client, _, _):
            _emit(_response(client.dismiss_rfq_response_sync(rfq_id, reference, {})))

    @app.command("select")
    def select(
        ctx: typer.Context,
        rfq_id: str,
        counterparty: Optional[str] = typer.Option(
            None, "--counterparty", help="The respondent's reference, from show, you consent to share your contact with."
        ),
        contact_file: Optional[Path] = typer.Option(None, "--contact-file", help="The contact to share, a JSON file."),
        consent: bool = typer.Option(False, "--consent", help="Consent to share the contact, without a terminal."),
        as_json: bool = typer.Option(False, "--json", help="Answer in JSON."),
    ) -> None:
        """Select a pending response to your RFQ, sharing your contact with its
        respondent and receiving theirs: a private introduction."""
        _require_consent(counterparty, contact_file, consent)
        if counterparty is None:
            _fail("name the response to select with --counterparty", 2)
        with rfq_registry(ctx) as (_, client, _, retention):
            disclosed = {"retention": retention}
            named, contact = _consented(
                counterparty=counterparty,
                shown=counterparty,
                contact_file=contact_file,
                disclosed=disclosed,
                sharing=f"the respondent to RFQ {rfq_id}",
            )
            try:
                answer = client.select_rfq_response_sync(
                    rfq_id,
                    RfqSelection(
                        counterparty=named,
                        consent=True,
                        disclosed=RfqSelectionDisclosed(retention=RfqRetentionShown(**retention)),
                        contact=contact,
                    ),
                )
            except RefusalError as error:
                _fail(_consent_refusal(error, disclosed))
            _answer(
                as_json,
                _response(answer),
                f"response {answer.respondent_reference} is {answer.state}; "
                f"introduction {answer.introduction_id}",
            )

    introduction = typer.Typer(no_args_is_help=True, help="Read or end an introduction an RFQ selection made.")
    app.add_typer(introduction, name="introduction")
    role_option = typer.Option(
        "buyer", "--role", help="Your part: buyer for the RFQ's owner, seller for its respondent."
    )

    @introduction.command("show")
    def show_introduction(
        ctx: typer.Context,
        introduction_id: str,
        role: str = role_option,
        as_json: bool = typer.Option(False, "--json", help="Answer in JSON."),
    ) -> None:
        """Show the other party's contact and the retention it is kept under."""
        with rfq_registry(ctx, _part(role)) as (_, client, _, _):
            read = client.get_rfq_introduction_sync(introduction_id)
            value = {
                "introduction_id": read.introduction_id,
                "rfq_id": read.rfq_id,
                "respondent_reference": read.respondent_reference,
                "counterparty_contact": read.counterparty_contact,
                "revealed_at": read.revealed_at,
                "retention": read.retention.to_dict(),
            }
            lines = [f"introduction {read.introduction_id} for RFQ {read.rfq_id}, revealed {read.revealed_at}:"]
            lines.extend(f"  {key}: {item}" for key, item in sorted(read.counterparty_contact.items()))
            lines.extend(_disclosure_lines({"retention": read.retention.to_dict()}))
            _answer(as_json, value, "\n".join(lines))

    @introduction.command("end")
    def end_introduction(ctx: typer.Context, introduction_id: str, role: str = role_option) -> None:
        """End an introduction: both parties' contacts are deleted for both."""
        with rfq_registry(ctx, _part(role)) as (_, client, _, _):
            ended = client.end_rfq_introduction_sync(introduction_id, {})
            _emit(
                {
                    "code": ended.code,
                    "introduction_id": ended.introduction_id,
                    "payloads_deleted_at": ended.payloads_deleted_at,
                }
            )

    return app


def _part(role: str) -> str:
    if role not in {"buyer", "seller"}:
        _fail(f"--role is buyer or seller, not {role!r}", 2)
    return role
