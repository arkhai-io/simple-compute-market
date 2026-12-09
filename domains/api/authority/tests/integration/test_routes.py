"""Route registration, the route-definitions document, and the read.

Library integration: the registry over a file-backed SQLite database its chain
migrated, with the real site ledger and key service; no application.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from arkhai_api_contracts import refusals

from market_site.ledger import CapacityConflictError

from arkhai_api_authority import RouteDefinitionsRejected, RouteRegistrationError
from arkhai_api_authority.routes import parse_route_definitions

from tests.integration.profiles import PROFILE
from tests.integration.route_authority import OTHER_POOL, Authority, compose, document, entry, route


@pytest.fixture
def authority(tmp_path: Path) -> Authority:
    return compose(tmp_path)


def refused(call) -> RouteRegistrationError:
    with pytest.raises(RouteRegistrationError) as error:
        call()
    return error.value


class TestRegistration:
    def test_a_route_is_a_declaration_and_an_endpoint_record(self, authority: Authority):
        assert authority.routes.register(route())[0] == "created"

        declared = authority.declaration("weather")
        assert (declared["pool_id"], declared["resource_type"], declared["capacity"], declared["enabled"]) == (
            "default", PROFILE.offering_mode, {"units": 100}, True,
        )
        assert declared["attributes"] == {"api_resource": {"kind": "example.v1", "service": "weather"}}
        assert authority.addresses() == {"weather": "https://api.provider.example"}
        assert authority.routes.list_routes() == [route()]

    def test_a_registration_the_ledger_refuses_writes_neither_record(self, authority: Authority):
        error = refused(lambda: authority.routes.register(route(pool_id="no-such-pool")))

        assert error.reason == refusals.ROUTE_POOL_UNKNOWN
        assert authority.declaration("weather") is None
        assert authority.addresses() == {}

    def test_a_block_of_another_kind_is_refused_and_nothing_is_written(self, authority: Authority):
        error = refused(lambda: authority.routes.register(route(kind="other.v1")))

        assert error.reason == refusals.ROUTE_RESOURCE_INVALID
        assert "resource.kind" in error.message
        assert authority.declaration("weather") is None
        assert authority.addresses() == {}

    def test_registering_the_stored_route_again_changes_nothing(self, authority: Authority):
        authority.routes.register(route())
        events = authority.rows("SELECT COUNT(*) FROM capacity_events")

        assert authority.routes.register(route())[0] == "unchanged"
        assert authority.rows("SELECT COUNT(*) FROM capacity_events") == events

    def test_an_address_changed_in_place_keeps_the_declaration(self, authority: Authority):
        authority.routes.register(route())
        events = authority.rows("SELECT COUNT(*) FROM capacity_events")

        assert authority.routes.register(route(base_url="https://new.provider.example"))[0] == "updated"
        assert authority.addresses() == {"weather": "https://new.provider.example"}
        assert authority.rows("SELECT COUNT(*) FROM capacity_events") == events

    def test_a_second_enabled_route_with_the_service_identity_is_refused_naming_its_holder(
        self, authority: Authority
    ):
        authority.routes.register(route())

        error = refused(lambda: authority.routes.register(route("weather-2")))

        assert error.reason == refusals.ROUTE_SERVICE_TAKEN
        assert "'weather'" in error.message
        assert authority.declaration("weather-2") is None
        assert authority.addresses() == {"weather": "https://api.provider.example"}

    def test_the_identity_is_free_in_another_pool_and_beside_a_route_not_enabled(self, authority: Authority):
        authority.routes.register(route())

        assert authority.routes.register(route("weather-other-pool", pool_id=OTHER_POOL))[0] == "created"
        assert authority.routes.register(route("weather-withdrawn", enabled=False))[0] == "created"
        authority.routes.register(route(enabled=False))
        assert authority.routes.register(route("weather-2"))[0] == "created"

    def test_a_declaration_no_route_registered_does_not_hold_an_identity(self, authority: Authority):
        authority.ledger.register_resource(
            resource_id="declared-only", pool_id="default", total_units=10,
            resource_type=PROFILE.offering_mode,
            attributes={"api_resource": {"kind": "example.v1", "service": "weather"}},
        )

        assert authority.routes.register(route())[0] == "created"

    def test_a_routes_service_identity_does_not_change(self, authority: Authority):
        authority.routes.register(route())

        error = refused(lambda: authority.routes.register(route(service="forecast")))

        assert error.reason == refusals.ROUTE_SERVICE_CHANGED
        assert authority.routes.list_routes() == [route()]

    def test_a_block_is_stored_and_answered_as_its_domain_states_it(self, authority: Authority):
        stated = route().model_copy(update={"resource": {"kind": "example.v1", "service": "weather", "note": None}})

        _, registered = authority.routes.register(stated)

        assert registered.resource == {"kind": "example.v1", "service": "weather"}
        assert authority.routes.list_routes() == [registered]

    def test_a_route_is_registered_under_an_identity_the_site_already_holds(self, authority: Authority):
        identity = "weather quota #1 (eu)?"
        authority.ledger.register_resource(
            resource_id=identity, pool_id="default", total_units=10, resource_type="example.units",
        )

        assert authority.routes.register(route(identity))[0] == "created"
        assert [registered.route_id for registered in authority.routes.list_routes()] == [identity]

    @pytest.mark.parametrize("service", [" weather", "weather ", "wea\tther\n", "wea\x00ther", "weather\u00a0"])
    def test_a_new_service_identity_has_no_surrounding_whitespace_and_no_control_character(
        self, authority: Authority, service: str
    ):
        error = refused(lambda: authority.routes.register(route(service=service)))

        assert error.reason == refusals.ROUTE_RESOURCE_INVALID
        assert authority.declaration("weather") is None and authority.addresses() == {}

    def test_a_route_is_withdrawn_with_its_records_kept(self, authority: Authority):
        authority.routes.register(route())
        issued = authority.issue("neg-1", service="weather", resource_id="weather")

        assert authority.routes.register(route(enabled=False))[0] == "updated"

        assert authority.declaration("weather")["enabled"] is False
        assert authority.addresses() == {"weather": "https://api.provider.example"}
        assert authority.keys.list_grants(issued["key_id"])[0]["resource_id"] == "weather"


class TestADeclarationThatStatesNoService:
    """A quota declaration states no service identity; the grants issued on it do."""

    def _declared(self, authority: Authority, resource_id: str = "weather-quota") -> None:
        authority.ledger.register_resource(
            resource_id=resource_id, pool_id="default", total_units=100, resource_type="example.units",
            attributes={"service": "weather-api"},
        )

    def test_a_resource_never_sold_is_adopted_unchecked(self, authority: Authority):
        self._declared(authority)

        assert authority.routes.register(route("weather-quota", service="anything"))[0] == "created"
        assert authority.declaration("weather-quota")["attributes"] == {
            "api_resource": {"kind": "example.v1", "service": "anything"}
        }

    def test_a_service_no_grant_names_is_refused_naming_those_recorded(self, authority: Authority):
        self._declared(authority)
        authority.issue("neg-1", service="weather-api", resource_id="weather-quota")
        before = authority.declaration("weather-quota")

        error = refused(lambda: authority.routes.register(route("weather-quota", service="wether-api")))

        assert error.reason == refusals.ROUTE_SERVICE_UNRECORDED
        assert "'weather-api'" in error.message
        assert authority.declaration("weather-quota") == before
        assert authority.addresses() == {}

    def test_a_recorded_service_is_adopted_as_it_was_sold_surrounding_whitespace_included(
        self, authority: Authority
    ):
        self._declared(authority)
        issued = authority.issue("neg-1", service=" Weather API ", resource_id="weather-quota")

        assert authority.routes.register(route("weather-quota", service=" Weather API "))[0] == "created"
        assert authority.keys.get_key(issued["key_id"])["balance"] == 5

    def test_one_of_several_recorded_services_is_admitted_and_the_other_keys_keep_their_balance(
        self, authority: Authority
    ):
        self._declared(authority)
        kept = authority.issue("neg-1", service="weather-api", resource_id="weather-quota")
        other = authority.issue("neg-2", service="forecast-api", resource_id="weather-quota", quantity=7)

        assert authority.routes.register(route("weather-quota", service="weather-api"))[0] == "created"

        assert authority.keys.get_key(kept["key_id"])["balance"] == 5
        assert authority.keys.get_key(other["key_id"])["balance"] == 7
        assert authority.declaration("weather-quota")["available_units"] == 88


class TestADocument:
    def test_an_import_creates_updates_and_leaves_unchanged_and_keeps_what_it_does_not_name(
        self, authority: Authority
    ):
        authority.routes.register(route("kept", service="kept"))
        authority.routes.register(route("same", service="same"))
        authority.routes.register(route("moved", service="moved"))

        outcome = authority.routes.import_definitions(
            document(
                entry("same", service="same"),
                entry("moved", service="moved", base_url="https://moved.provider.example"),
                entry("new", service="new"),
            ),
            validate_only=False,
        )

        assert outcome.applied and outcome.valid
        assert (outcome.diff.created, outcome.diff.updated, outcome.diff.unchanged) == (["new"], ["moved"], ["same"])
        assert authority.addresses() == {
            "kept": "https://api.provider.example",
            "same": "https://api.provider.example",
            "moved": "https://moved.provider.example",
            "new": "https://api.provider.example",
        }

    def test_a_validating_import_names_the_changes_and_applies_none(self, authority: Authority):
        authority.routes.register(route("moved", service="moved"))
        before = authority.path.read_bytes()

        outcome = authority.routes.import_definitions(
            document(entry("moved", service="moved", units=5), entry("new", service="new")),
            validate_only=True,
        )

        assert not outcome.applied and outcome.valid
        assert (outcome.diff.created, outcome.diff.updated) == (["new"], ["moved"])
        assert authority.path.read_bytes() == before

    def test_a_document_registers_an_identity_no_signed_request_can_carry(self, authority: Authority):
        outcome = authority.routes.import_definitions(
            document(entry("天気", service="weather"), entry('" padded "', service="padded")), validate_only=False
        )

        assert outcome.applied, outcome.problems
        assert sorted(r.route_id for r in authority.routes.list_routes()) == [" padded ", "天気"]

    def test_a_document_registers_an_identity_holding_a_control_character_beyond_ascii(self, authority: Authority):
        outcome = authority.routes.import_definitions(document(entry('"a\\x85b"', service="nel")), validate_only=False)

        assert outcome.applied, outcome.problems
        assert [r.route_id for r in authority.routes.list_routes()] == ["a\u0085b"]

    @pytest.mark.parametrize("route_id", ['"."', '".."', '"a\\tb"', '"a\\x7fb"'])
    def test_a_document_naming_an_identity_no_release_could_declare_is_refused(self, authority: Authority, route_id):
        outcome = authority.routes.import_definitions(document(entry("ok").replace("route_id: ok", f"route_id: {route_id}")), validate_only=False)

        assert [(p.path, p.code) for p in outcome.problems] == [("routes[0].route_id", "invalid_value")]
        assert authority.routes.list_routes() == []

    def test_one_refused_entry_leaves_every_entry_unapplied(self, authority: Authority):
        outcome = authority.routes.import_definitions(
            document(entry("first", service="first"), entry("second", kind="other.v1")),
            validate_only=False,
        )

        assert not outcome.applied
        assert [(p.path, p.code) for p in outcome.problems] == [("routes[1]", refusals.ROUTE_RESOURCE_INVALID)]
        assert authority.routes.list_routes() == []
        assert authority.declaration("first") is None

    @pytest.mark.parametrize("order", [("a", "b"), ("b", "a")])
    def test_an_identity_moves_between_routes_in_either_order(self, authority: Authority, order):
        authority.routes.register(route("a", service="weather"))
        entries = {
            "a": entry("a", service="weather", enabled=False),
            "b": entry("b", service="weather"),
        }

        outcome = authority.routes.import_definitions(
            document(*(entries[name] for name in order)), validate_only=False
        )

        assert outcome.applied, outcome.problems
        assert {r.route_id: r.enabled for r in authority.routes.list_routes()} == {"a": False, "b": True}

    @pytest.mark.parametrize("order", [("a", "b"), ("b", "a")])
    def test_two_routes_exchange_pools_in_one_document(self, authority: Authority, order):
        authority.routes.register(route("a", service="weather"))
        authority.routes.register(route("b", service="weather", pool_id=OTHER_POOL))
        entries = {
            "a": entry("a", service="weather", pool_id=OTHER_POOL),
            "b": entry("b", service="weather"),
        }

        outcome = authority.routes.import_definitions(
            document(*(entries[name] for name in order)), validate_only=False
        )

        assert outcome.applied, outcome.problems
        assert {r.route_id: r.pool_id for r in authority.routes.list_routes()} == {"a": OTHER_POOL, "b": "default"}

    @pytest.mark.parametrize("validate_only", [False, True])
    @pytest.mark.parametrize("order", [("a", "b"), ("b", "a")])
    def test_a_document_leaving_two_enabled_routes_one_identity_is_refused_naming_both(
        self, authority: Authority, order, validate_only
    ):
        before = authority.path.read_bytes()

        outcome = authority.routes.import_definitions(
            document(*(entry(name, service="shared") for name in order)), validate_only=validate_only
        )

        assert not outcome.applied
        assert sorted((p.path, p.code) for p in outcome.problems) == [
            ("routes[0]", refusals.ROUTE_SERVICE_TAKEN),
            ("routes[1]", refusals.ROUTE_SERVICE_TAKEN),
        ]
        assert authority.path.read_bytes() == before

    def test_an_entry_colliding_with_a_stored_route_is_refused_and_the_stored_one_is_not_named(
        self, authority: Authority
    ):
        authority.routes.register(route("stored", service="weather"))

        outcome = authority.routes.import_definitions(
            document(entry("other", service="other"), entry("new", service="weather")), validate_only=False
        )

        assert [(p.path, p.code) for p in outcome.problems] == [("routes[1]", refusals.ROUTE_SERVICE_TAKEN)]
        assert "'stored'" in outcome.problems[0].message
        assert [r.route_id for r in authority.routes.list_routes()] == ["stored"]

    @pytest.mark.parametrize(
        ("text", "path", "code"),
        [
            ("routes: [", "$", "invalid_yaml"),
            ("- route_id: a", "$", "invalid_type"),
            ("routes: []\nresources: []", "resources", "unknown_field"),
            ("routes: {}", "routes", "invalid_type"),
            (document(entry("a")).replace("units: 100", 'units: "100"'), "routes[0].capacity.units", "invalid_type"),
            (document(entry("a")).replace("    pool_id: default\n", ""), "routes[0].pool_id", "required_field"),
            (document(entry("a")) + "    address: x\n", "routes[0].address", "unknown_field"),
            (
                document(entry("a")).replace("https://api.provider.example", "ftp://provider.example"),
                "routes[0].endpoint.base_url",
                "invalid_value",
            ),
            (document(entry("a"), entry("a", service="b")), "routes[1].route_id", "duplicate_route_id"),
        ],
    )
    def test_a_structural_problem_is_reported_at_its_location(self, authority: Authority, text, path, code):
        outcome = authority.routes.import_definitions(text, validate_only=False)

        assert (path, code) in [(p.path, p.code) for p in outcome.problems]
        assert not outcome.applied
        assert authority.routes.list_routes() == []


class TestTheExport:
    #: The escaping itself is the unit tests'; one identity a document must escape.
    IDENTITIES = ("weather", "a\u0085b")

    def _registered(self, authority: Authority) -> list:
        for index, identity in enumerate(self.IDENTITIES):
            authority.routes.register(route(identity, service=f"service-{index}", units=index))
        authority.routes.register(route("withdrawn", service="withdrawn", pool_id=OTHER_POOL, enabled=False))
        return authority.routes.list_routes()

    def test_an_export_applied_leaves_every_route_unchanged(self, authority: Authority):
        registered = self._registered(authority)
        declarations = sorted(authority.ledger.list_resources(), key=lambda r: r["resource_id"])

        exported = authority.routes.export_definitions()
        outcome = authority.routes.import_definitions(exported, validate_only=False)

        assert outcome.applied, outcome.problems
        assert (outcome.diff.created, outcome.diff.updated) == ([], [])
        assert sorted(outcome.diff.unchanged) == sorted(r.route_id for r in registered)
        assert authority.routes.list_routes() == registered
        assert sorted(authority.ledger.list_resources(), key=lambda r: r["resource_id"]) == declarations

    def test_an_export_names_every_route_as_registered_and_parses_back_to_them(self, authority: Authority):
        registered = self._registered(authority)

        exported = authority.routes.export_definitions()

        assert exported.isascii()
        assert parse_route_definitions(exported) == (tuple(registered), ())

    def test_a_declaration_with_no_endpoint_record_is_not_exported(self, authority: Authority):
        authority.ledger.register_resource(
            resource_id="weather-quota", pool_id="default", total_units=100, resource_type="example.units",
            attributes={"service": "weather-api"},
        )
        authority.routes.register(route())

        assert parse_route_definitions(authority.routes.export_definitions()) == ((route(),), ())

    def test_with_no_route_the_export_names_none(self, authority: Authority):
        exported = authority.routes.export_definitions()

        assert parse_route_definitions(exported) == ((), ())
        assert authority.routes.import_definitions(exported, validate_only=True).valid


class TestTheStartupDocument:
    def _mounted(self, tmp_path: Path, text: str) -> Path:
        path = tmp_path / "routes.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_no_configured_path_applies_nothing(self, authority: Authority):
        assert authority.routes.apply_definitions_document(None) == "not configured"

    def test_a_configured_path_with_no_file_stops_the_start(self, authority: Authority, tmp_path: Path):
        with pytest.raises(FileNotFoundError):
            authority.routes.apply_definitions_document(tmp_path / "absent.yaml")

    def test_an_unchanged_document_leaves_a_route_changed_by_request(self, authority: Authority, tmp_path: Path):
        path = self._mounted(tmp_path, document(entry()))
        authority.routes.apply_definitions_document(path)
        authority.routes.register(route(units=7))

        assert authority.routes.apply_definitions_document(path) == "unchanged"
        assert authority.routes.list_routes() == [route(units=7)]

    def test_a_changed_document_replaces_a_route_changed_by_request(self, authority: Authority, tmp_path: Path):
        path = self._mounted(tmp_path, document(entry()))
        authority.routes.apply_definitions_document(path)
        authority.routes.register(route(units=7))

        self._mounted(tmp_path, document(entry(), entry("other", service="other")))
        authority.routes.apply_definitions_document(path)

        assert authority.routes.list_routes() == [route("other", service="other"), route()]

    def test_a_later_document_that_omits_a_route_keeps_it(self, authority: Authority, tmp_path: Path):
        path = self._mounted(tmp_path, document(entry(), entry("other", service="other")))
        authority.routes.apply_definitions_document(path)

        self._mounted(tmp_path, document(entry("other", service="other", units=3)))
        authority.routes.apply_definitions_document(path)

        assert authority.routes.list_routes() == [route("other", service="other", units=3), route()]

    def test_a_refused_entry_applies_nothing_records_no_digest_and_is_retried(
        self, authority: Authority, tmp_path: Path
    ):
        path = self._mounted(tmp_path, document(entry(), entry("bad", kind="other.v1")))

        for _ in range(2):
            with pytest.raises(RouteDefinitionsRejected) as rejected:
                authority.routes.apply_definitions_document(path)
            assert [(p.path, p.code) for p in rejected.value.problems] == [
                ("routes[1]", refusals.ROUTE_RESOURCE_INVALID)
            ]
        assert authority.routes.list_routes() == []
        assert authority.rows("SELECT * FROM definition_document_imports") == []


class TestTheSitesCapacityDeclaration:
    """The declaration the site's own route writes through the ledger a root composes."""

    def test_a_routes_resource_is_refused_and_the_route_is_unchanged(self, authority: Authority):
        authority.routes.register(route())
        before = authority.path.read_bytes()

        with pytest.raises(CapacityConflictError, match="is a route"):
            authority.ledger.register_resource(
                resource_id="weather", pool_id=OTHER_POOL, total_units=1, resource_type="example.units",
                attributes={"service": "other"}, enabled=False,
            )

        assert authority.path.read_bytes() == before
        assert authority.routes.list_routes() == [route()]

    def test_a_resource_that_is_no_route_is_declared_and_replaced_as_the_site_declares_any(
        self, authority: Authority
    ):
        authority.routes.register(route())
        for units in (10, 20):
            authority.ledger.register_resource(
                resource_id="plain-quota", pool_id="default", total_units=units, resource_type="example.units",
            )

        assert authority.declaration("plain-quota")["capacity"] == {"units": 20}
