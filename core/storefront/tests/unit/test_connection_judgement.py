"""The judgement of manual values over the configuration the storefront would read,
on real files resolved through ``market_config``'s explicit layers: the ownership
mark, a credential stated in another layer or form, a failed validation, and a
list the overlay would drop."""

from __future__ import annotations

import hashlib
import tomllib
from pathlib import Path

import pytest

from connection_layers import (
    PREFIX,
    install,
    replacing_resolver,
    storefront_resolver,
    write_defaults,
)
from core_storefront.connection.judgement import (
    LAYER_LOWER,
    LAYER_OVERLAY,
    LAYER_PUBLIC,
    LAYER_RESOLVED,
    ConfigurationRefused,
    ManualValueRefusal,
    judge_candidate,
)
from core_storefront.connection.settings import ConnectionValues, DisputeBinding

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
REGISTRY = "https://registry.example.test"
REGISTRY_SETTING = f'registry.auth."{REGISTRY}"'
SENTINEL = "sk_sentinel_never_printed"
DISPUTE = DisputeBinding(
    interface="arkhai.mediation.v1",
    origin="https://mediation.example.test",
    account="acct_example",
    record_key="record_example",
)
DISPUTE_SETTING = (
    "DisputeCredential[arkhai.mediation.v1, https://mediation.example.test, "
    "acct_example, record_example].api_key"
)
DISPUTE_TABLE = (
    "[[DisputeCredential]]\n"
    'interface = "arkhai.mediation.v1"\n'
    'origin = "https://mediation.example.test"\n'
    'account = "acct_example"\n'
    'record_key = "record_example"\n'
)


def _paid(**overrides) -> ConnectionValues:
    arguments = {
        "connection": CONNECTION,
        "case": "paid",
        "registry_keys": {REGISTRY: f"rk_new_{SENTINEL}"},
        "payments_key": f"pk_new_{SENTINEL}",
        "dispute": DISPUTE,
        "dispute_key": f"mk_new_{SENTINEL}",
    }
    arguments.update(overrides)
    return ConnectionValues(**arguments)


def _introductions() -> ConnectionValues:
    return ConnectionValues(
        connection=CONNECTION, case="introductions", registry_keys={REGISTRY: f"rk_new_{SENTINEL}"}
    )


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture
def layout(tmp_path: Path) -> dict[str, Path]:
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    public = tmp_path / "storefront.toml"
    public.write_text('agent_id = "operator"\n', encoding="utf-8")
    return {
        "overlay": secrets / "storefront.secrets.toml",
        "public": public,
        "defaults": write_defaults(tmp_path),
    }


def _judge(layout, values, *, current: bytes | None = None, resolver=None, **options) -> bytes:
    resolve = resolver or storefront_resolver(defaults=layout["defaults"], public=layout["public"])
    return judge_candidate(
        current,
        values,
        overlay_path=layout["overlay"],
        public=tomllib.loads(layout["public"].read_text()),
        resolve=resolve,
        **options,
    )


def _problems(refused: pytest.ExceptionInfo[ManualValueRefusal]) -> set[tuple]:
    return {(p.setting, p.layer, p.form) for p in refused.value.problems}


def _owned_overlay(value: str, owned_digest: str | None) -> bytes:
    marker = ""
    if owned_digest is not None:
        marker = (
            "\n[StorefrontConnection.installed]\n"
            'connection = "sc_previous"\ncase = "introductions"\n'
            f"owns = [{{ setting = '{REGISTRY_SETTING}', sha256 = \"{owned_digest}\" }}]\n"
        )
    return f'[registry.auth]\n"{REGISTRY}" = "{value}"\n{marker}'.encode()


def test_a_listed_value_whose_digest_matches_is_the_connections_to_replace(layout) -> None:
    previous = f"rk_previous_{SENTINEL}"

    candidate = _judge(layout, _introductions(), current=_owned_overlay(previous, _digest(previous)))

    assert tomllib.loads(candidate.decode())["registry"]["auth"][REGISTRY] == f"rk_new_{SENTINEL}"


@pytest.mark.parametrize(
    "owned_digest", [_digest("rk_as_installed"), None], ids=["changed by the seller", "not listed"]
)
def test_a_value_the_mark_does_not_match_is_refused_without_replace_manual(
    layout, owned_digest
) -> None:
    current = _owned_overlay(f"rk_manual_{SENTINEL}", owned_digest)

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(layout, _introductions(), current=current)

    assert _problems(refused) == {(REGISTRY_SETTING, LAYER_OVERLAY, "key")}
    assert SENTINEL not in str(refused.value)


def test_replace_manual_overwrites_the_overlays_value_and_its_backup_keeps_the_old(layout) -> None:
    overlay = layout["overlay"]
    current = _owned_overlay(f"rk_manual_{SENTINEL}", None)
    overlay.write_bytes(current)

    written = install(
        overlay,
        _introductions(),
        public=tomllib.loads(layout["public"].read_text()),
        resolve=storefront_resolver(defaults=layout["defaults"], public=layout["public"]),
        replace_manual=True,
    )

    assert tomllib.loads(overlay.read_text())["registry"]["auth"][REGISTRY] == f"rk_new_{SENTINEL}"
    assert written.backup is not None and written.backup.read_bytes() == current


def test_a_payments_key_env_in_the_public_file_is_refused_naming_setting_layer_and_form(
    layout,
) -> None:
    layout["public"].write_text(
        '[Settlement.arkhai_payments]\napi_key_env = "ARKHAI_PAYMENTS_API_KEY"\n', encoding="utf-8"
    )

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(layout, _paid())

    problems = _problems(refused)
    assert ("Settlement.arkhai_payments.api_key", LAYER_PUBLIC, "api_key_env") in problems
    # The storefront's own validation refuses the two forms together as well.
    assert (None, LAYER_RESOLVED, None) in problems
    assert "Settlement.arkhai_payments: api_key and api_key_env are mutually exclusive" in str(
        refused.value
    )


def test_a_payments_key_env_the_environment_states_is_refused_as_a_lower_layers(
    layout, monkeypatch
) -> None:
    monkeypatch.setenv(f"{PREFIX}_SETTLEMENT__arkhai_payments__api_key_env", "ARKHAI_PAYMENTS_API_KEY")

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(layout, _paid())

    assert ("Settlement.arkhai_payments.api_key", LAYER_LOWER, "api_key_env") in _problems(
        refused
    )


@pytest.mark.parametrize("form", ["api_key", "api_key_env"])
def test_a_public_dispute_credential_for_the_same_authority_is_refused_and_nothing_lost(
    layout, form
) -> None:
    value = f'"mk_public_{SENTINEL}"' if form == "api_key" else '"MEDIATION_API_KEY"'
    public_text = DISPUTE_TABLE + f"{form} = {value}\n"
    layout["public"].write_text(public_text, encoding="utf-8")
    overlay = layout["overlay"]
    overlay.write_bytes(b"# the seller's overlay\n")

    with pytest.raises(ManualValueRefusal) as refused:
        install(
            overlay,
            _paid(),
            public=tomllib.loads(public_text),
            resolve=storefront_resolver(
                defaults=layout["defaults"], public=layout["public"], validator=None
            ),
        )

    assert _problems(refused) == {(DISPUTE_SETTING, LAYER_PUBLIC, form)}
    assert SENTINEL not in str(refused.value)
    assert layout["public"].read_text() == public_text
    assert overlay.read_bytes() == b"# the seller's overlay\n"
    assert sorted(path.name for path in overlay.parent.iterdir()) == [overlay.name]


@pytest.mark.parametrize("replace_manual", [False, True])
def test_the_overlays_own_other_forms_are_refused_whatever_replace_manual_says(
    layout, replace_manual
) -> None:
    current = (
        '[Settlement.arkhai_payments]\napi_key_env = "ARKHAI_PAYMENTS_API_KEY"\n\n'
        + DISPUTE_TABLE
        + 'api_key_env = "MEDIATION_API_KEY"\n'
    ).encode()

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(layout, _paid(), current=current, replace_manual=replace_manual)

    problems = _problems(refused)
    assert ("Settlement.arkhai_payments.api_key", LAYER_OVERLAY, "api_key_env") in problems
    assert (DISPUTE_SETTING, LAYER_OVERLAY, "api_key_env") in problems


def test_a_dispute_credential_for_another_authority_is_no_conflict(layout) -> None:
    layout["public"].write_text(
        DISPUTE_TABLE.replace("acct_example", "acct_other") + 'api_key_env = "OTHER_KEY"\n',
        encoding="utf-8",
    )

    _judge(layout, _paid())


def test_a_registry_key_the_public_file_states_is_refused(layout) -> None:
    layout["public"].write_text(f'[registry.auth]\n"{REGISTRY}" = "rk_public"\n', encoding="utf-8")

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(layout, _introductions())

    assert _problems(refused) == {(REGISTRY_SETTING, LAYER_PUBLIC, "key")}


def test_a_failed_validation_is_refused_naming_what_the_storefront_names(layout) -> None:
    def refuse_registry(settings) -> None:
        auth = settings.get("REGISTRY", {}).get("auth", {})
        if REGISTRY in auth:
            raise ConfigurationRefused(f"{REGISTRY_SETTING}: not a registry this storefront publishes to")

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(
            layout,
            _introductions(),
            resolver=storefront_resolver(
                defaults=layout["defaults"], public=layout["public"], validator=refuse_registry
            ),
        )

    assert _problems(refused) == {(None, LAYER_RESOLVED, None)}
    assert f"{REGISTRY_SETTING}: not a registry this storefront publishes to" in str(refused.value)
    assert SENTINEL not in str(refused.value)


def test_lower_layers_that_fail_validation_alone_are_judged_without_it(layout) -> None:
    """A wallet key stated only in the overlay leaves the layers below it invalid
    on their own; only the candidate is validated."""

    def wallet_required(settings) -> None:
        if not any(str(key).lower() == "wallet" for key in settings):
            raise ConfigurationRefused("Wallet.private_key: required")

    current = b'[Wallet]\nprivate_key = "0x01"\n'

    candidate = _judge(
        layout,
        _introductions(),
        current=current,
        resolver=storefront_resolver(
            defaults=layout["defaults"], public=layout["public"], validator=wallet_required
        ),
    )

    assert tomllib.loads(candidate.decode())["Wallet"] == {"private_key": "0x01"}


def test_a_list_the_overlay_would_drop_entries_of_is_refused_naming_it(layout) -> None:
    other_authority = DISPUTE_TABLE.replace("acct_example", "acct_other") + 'api_key_env = "OTHER_KEY"\n'
    layout["public"].write_text(other_authority, encoding="utf-8")

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(
            layout,
            _paid(),
            resolver=replacing_resolver(defaults=layout["defaults"], public=layout["public"]),
        )

    assert _problems(refused) == {("DisputeCredential", LAYER_PUBLIC, None)}


def test_under_the_storefronts_concatenating_lists_nothing_is_dropped(layout) -> None:
    other_authority = DISPUTE_TABLE.replace("acct_example", "acct_other") + 'api_key_env = "OTHER_KEY"\n'
    layout["public"].write_text(other_authority, encoding="utf-8")

    candidate = _judge(layout, _paid())

    assert len(tomllib.loads(candidate.decode())["DisputeCredential"]) == 1


def test_every_problem_is_named_at_once(layout) -> None:
    layout["public"].write_text(
        '[Settlement.arkhai_payments]\napi_key_env = "ARKHAI_PAYMENTS_API_KEY"\n', encoding="utf-8"
    )

    with pytest.raises(ManualValueRefusal) as refused:
        _judge(layout, _paid(), current=_owned_overlay(f"rk_manual_{SENTINEL}", None))

    problems = _problems(refused)
    assert (REGISTRY_SETTING, LAYER_OVERLAY, "key") in problems
    assert ("Settlement.arkhai_payments.api_key", LAYER_PUBLIC, "api_key_env") in problems
    assert SENTINEL not in str(refused.value)


#: Spellings a storefront reads as ``REGISTRY``'s: its scheme and host in another
#: case, and a trailing slash.
RESPELLED = ["HTTPS://Registry.Example.Test", f"{REGISTRY}/"]


def _auth(url: str, key: str) -> str:
    return f'[registry.auth]\n"{url}" = "{key}"  # the seller\'s\n'


def _refusal(layout, values, **options) -> str:
    with pytest.raises(ManualValueRefusal) as refused:
        install(
            layout["overlay"],
            values,
            public=tomllib.loads(layout["public"].read_text()),
            resolve=storefront_resolver(defaults=layout["defaults"], public=layout["public"]),
            **options,
        )
    assert SENTINEL not in str(refused.value)
    return str(refused.value)


@pytest.mark.parametrize("spelling", RESPELLED)
def test_a_manual_key_under_another_spelling_is_refused_naming_it(layout, spelling) -> None:
    layout["overlay"].write_text(_auth(spelling, f"rk_manual_{SENTINEL}"), encoding="utf-8")

    message = _refusal(layout, _introductions())

    assert REGISTRY_SETTING in message
    assert f'written as "{spelling}"' in message


@pytest.mark.parametrize("spelling", RESPELLED)
def test_replacing_manual_values_replaces_in_place_under_the_sellers_spelling(
    layout, spelling
) -> None:
    overlay = layout["overlay"]
    overlay.write_text(_auth(spelling, "rk_manual"), encoding="utf-8")
    original = overlay.read_bytes()

    written = install(
        overlay,
        _introductions(),
        public=tomllib.loads(layout["public"].read_text()),
        resolve=storefront_resolver(defaults=layout["defaults"], public=layout["public"]),
        replace_manual=True,
    )

    text = overlay.read_text(encoding="utf-8")
    assert tomllib.loads(text)["registry"]["auth"] == {spelling: f"rk_new_{SENTINEL}"}
    assert "# the seller's" in text
    assert written.backup is not None and written.backup.read_bytes() == original


@pytest.mark.parametrize("replace_manual", [False, True])
def test_two_spellings_of_one_registry_in_the_overlay_are_refused_naming_both(
    layout, replace_manual
) -> None:
    layout["overlay"].write_text(
        _auth(REGISTRY, "rk_one") + f'"{REGISTRY}/" = "rk_two"\n', encoding="utf-8"
    )

    message = _refusal(layout, _introductions(), replace_manual=replace_manual)

    assert f'"{REGISTRY}" and "{REGISTRY}/"' in message


@pytest.mark.parametrize("spelling", RESPELLED)
def test_a_key_stated_below_under_another_spelling_is_refused_naming_it(layout, spelling) -> None:
    layout["public"].write_text(_auth(spelling, "rk_public"), encoding="utf-8")

    message = _refusal(layout, _introductions())

    assert LAYER_PUBLIC in message
    assert f'written as "{spelling}"' in message


def test_an_owned_key_the_seller_respelled_is_still_the_connections(layout) -> None:
    overlay = layout["overlay"]
    public = tomllib.loads(layout["public"].read_text())
    resolve = storefront_resolver(defaults=layout["defaults"], public=layout["public"])
    install(overlay, _introductions(), public=public, resolve=resolve)
    for backup in overlay.parent.glob("*.bak"):
        backup.unlink()
    overlay.write_text(
        overlay.read_text(encoding="utf-8").replace(
            f'"{REGISTRY}" = ', f'"{REGISTRY}/" = ', 1
        ),
        encoding="utf-8",
    )

    install(overlay, _introductions(), public=public, resolve=resolve)

    assert tomllib.loads(overlay.read_text())["registry"]["auth"] == {
        f"{REGISTRY}/": f"rk_new_{SENTINEL}"
    }
