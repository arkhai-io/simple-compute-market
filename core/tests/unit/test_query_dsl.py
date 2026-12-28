from __future__ import annotations

from decimal import Decimal

import pytest

from market_core.query_dsl import (
    ComparisonOperator,
    FieldDescriptor,
    MissingValueRule,
    QuerySyntaxError,
    QueryValidationError,
    QueryValueType,
    compile_query,
    field_reference_json,
    lex_query,
    parse_query,
    render_field_reference,
)


def _descriptors() -> tuple[FieldDescriptor, ...]:
    return (
        FieldDescriptor(
            name="gpu_model",
            value_type=QueryValueType.STRING,
            operators=frozenset(
                {
                    ComparisonOperator.EQUAL,
                    ComparisonOperator.NOT_EQUAL,
                    ComparisonOperator.IN,
                    ComparisonOperator.NOT_IN,
                }
            ),
            description="GPU model",
        ),
        FieldDescriptor(
            name="gpu_count_min",
            aliases=("gpu_count",),
            value_type=QueryValueType.INTEGER,
            operators=frozenset(
                {
                    ComparisonOperator.GREATER_THAN,
                    ComparisonOperator.GREATER_THAN_OR_EQUAL,
                }
            ),
        ),
        FieldDescriptor(
            name="price",
            value_type=QueryValueType.DECIMAL,
            operators=frozenset(
                {
                    ComparisonOperator.LESS_THAN,
                    ComparisonOperator.LESS_THAN_OR_EQUAL,
                    ComparisonOperator.EQUAL,
                }
            ),
        ),
        FieldDescriptor(
            name="static_ip",
            value_type=QueryValueType.BOOLEAN,
            operators=frozenset({ComparisonOperator.EQUAL}),
            on_missing=MissingValueRule.PASS,
        ),
        FieldDescriptor(
            name="tag",
            value_type=QueryValueType.STRING,
            operators=frozenset({ComparisonOperator.EQUAL}),
            repeated=True,
        ),
    )


def test_parser_preserves_comparison_order_and_source_spans() -> None:
    source = 'gpu_model=H200 gpu_count >= 4 price<2.50 static_ip=true'
    expression = parse_query(source)

    assert [item.field for item in expression.comparisons] == [
        "gpu_model",
        "gpu_count",
        "price",
        "static_ip",
    ]
    assert expression.comparisons[0].span.start == 0
    assert expression.comparisons[1].literal.value == 4
    assert expression.comparisons[2].literal.value == Decimal("2.50")
    assert expression.comparisons[3].literal.value is True
    assert source[expression.comparisons[1].span.start : expression.comparisons[1].span.end] == "gpu_count >= 4"


def test_lexer_decodes_json_strings_without_shell_interpretation() -> None:
    tokens = lex_query(r'gpu_model="RTX 6000 Ada"')
    assert tokens[-1].value == "RTX 6000 Ada"
    assert tokens[-1].text == '"RTX 6000 Ada"'


def test_compile_normalizes_aliases_types_and_canonical_rendering() -> None:
    query = compile_query(
        'gpu_count>=04 gpu_model in [H200,"RTX 6000 Ada"] price=2.00 static_ip=false',
        _descriptors(),
    )

    assert query.comparisons[0].field == "gpu_count_min"
    assert query.comparisons[2].value == Decimal("2.00")
    assert query.render() == (
        'gpu_count_min>=4 gpu_modelin[H200,"RTX 6000 Ada"] '
        "price=2 static_ip=false"
    )


def test_repeatable_field_is_preserved_in_source_order() -> None:
    query = compile_query("tag=fast tag=local", _descriptors())
    assert [comparison.value for comparison in query.comparisons] == ["fast", "local"]


@pytest.mark.parametrize(
    ("source", "code", "position"),
    [
        ("", "empty_query", 0),
        ("gpu_model=(H200)", "unsupported_syntax", 10),
        ('gpu_model="unterminated', "unterminated_string", 10),
        ("gpu_model in [H200 A100]", "expected_comma", 19),
        ("gpu_model in [H200,]", "expected_list_value", 19),
        ("gpu_model=H200 or gpu_model=A100", "expected_operator", 18),
        ("gpu_model", "expected_operator", 9),
        ("gpu_model=", "expected_value", 10),
    ],
)
def test_malformed_input_has_stable_source_position(
    source: str, code: str, position: int
) -> None:
    with pytest.raises(QuerySyntaxError) as caught:
        parse_query(source)
    assert caught.value.code == code
    assert caught.value.position == position


def test_unknown_field_reports_sorted_public_vocabulary_without_value() -> None:
    secret = "sk_test_do_not_render"
    with pytest.raises(QueryValidationError) as caught:
        compile_query(f"provider_secret={secret}", _descriptors())

    payload = caught.value.to_dict()
    assert payload["code"] == "unknown_field"
    assert payload["accepted_fields"] == sorted(
        [
            "gpu_count",
            "gpu_count_min",
            "gpu_model",
            "price",
            "static_ip",
            "tag",
        ]
    )
    assert secret not in str(caught.value)
    assert secret not in str(payload)


def test_unsupported_operator_and_types_fail_closed() -> None:
    with pytest.raises(QueryValidationError, match="does not support") as operator:
        compile_query("gpu_count=4", _descriptors())
    assert operator.value.code == "unsupported_operator"

    with pytest.raises(QueryValidationError, match="requires integer") as value_type:
        compile_query("gpu_count>=four", _descriptors())
    assert value_type.value.code == "invalid_value_type"

    with pytest.raises(QueryValidationError, match="requires a list") as shape:
        compile_query("gpu_model in H200", _descriptors())
    assert shape.value.code == "invalid_value_shape"

    with pytest.raises(QueryValidationError, match="non-empty list") as empty:
        compile_query("gpu_model in []", _descriptors())
    assert empty.value.code == "empty_list"


def test_conflicting_singleton_aliases_are_rejected() -> None:
    with pytest.raises(QueryValidationError, match="may appear only once") as caught:
        compile_query("gpu_count>=2 gpu_count_min>=4", _descriptors())
    assert caught.value.code == "duplicate_field"
    assert caught.value.field == "gpu_count_min"


def test_descriptor_collisions_are_rejected() -> None:
    duplicate = FieldDescriptor(
        name="other",
        aliases=("gpu_model",),
        value_type=QueryValueType.STRING,
        operators=frozenset({ComparisonOperator.EQUAL}),
    )
    with pytest.raises(ValueError, match="duplicate query field or alias"):
        field_reference_json((*_descriptors(), duplicate))


def test_field_reference_human_and_json_are_stable_and_equivalent() -> None:
    descriptors = tuple(reversed(_descriptors()))
    payload = field_reference_json(descriptors)
    assert [item["name"] for item in payload] == [
        "gpu_count_min",
        "gpu_model",
        "price",
        "static_ip",
        "tag",
    ]
    assert payload[0] == {
        "name": "gpu_count_min",
        "aliases": ["gpu_count"],
        "value_type": "integer",
        "operators": [">", ">="],
        "on_missing": "fail",
        "repeated": False,
    }
    assert payload[1]["description"] == "GPU model"

    human = render_field_reference(descriptors)
    assert human.splitlines()[0] == (
        "gpu_count_min: integer operators=>,>= missing=fail aliases=gpu_count"
    )
    assert "gpu_model: string" in human
    assert "— GPU model" in human
    assert human.splitlines()[-1].endswith("repeated")


def test_descriptor_rejects_invalid_names_empty_operators_and_alias_duplicates() -> None:
    with pytest.raises(ValueError, match="invalid query field name"):
        FieldDescriptor(
            name="provider secret",
            value_type=QueryValueType.STRING,
            operators=frozenset({ComparisonOperator.EQUAL}),
        )
    with pytest.raises(ValueError, match="must allow an operator"):
        FieldDescriptor(
            name="field",
            value_type=QueryValueType.STRING,
            operators=frozenset(),
        )
    with pytest.raises(ValueError, match="duplicate query field alias"):
        FieldDescriptor(
            name="field",
            aliases=("field",),
            value_type=QueryValueType.STRING,
            operators=frozenset({ComparisonOperator.EQUAL}),
        )


def _rate_descriptors() -> tuple[FieldDescriptor, ...]:
    equality = frozenset({ComparisonOperator.EQUAL, ComparisonOperator.IN})
    return (
        FieldDescriptor(
            name="asking_rate",
            value_type=QueryValueType.DECIMAL,
            operators=frozenset(
                {ComparisonOperator.LESS_THAN, ComparisonOperator.LESS_THAN_OR_EQUAL}
            ),
            requires=("asking_rate_asset", "asking_rate_period"),
        ),
        FieldDescriptor(
            name="asking_rate_asset", value_type=QueryValueType.STRING, operators=equality
        ),
        FieldDescriptor(
            name="asking_rate_period", value_type=QueryValueType.STRING, operators=equality
        ),
    )


def test_co_requirement_satisfied_compiles() -> None:
    query = compile_query(
        "asking_rate<=16.00 asking_rate_asset=usd asking_rate_period=hour",
        _rate_descriptors(),
    )
    assert [comparison.field for comparison in query.comparisons] == [
        "asking_rate",
        "asking_rate_asset",
        "asking_rate_period",
    ]


def test_missing_co_requirement_refused_at_the_bound() -> None:
    source = "asking_rate_asset=usd asking_rate<=16.00"
    with pytest.raises(QueryValidationError) as caught:
        compile_query(source, _rate_descriptors())
    assert caught.value.code == "missing_co_requirement"
    assert caught.value.field == "asking_rate"
    assert caught.value.position == source.index("asking_rate<=")
    assert "asking_rate_period" in str(caught.value)


def test_co_requirement_target_alone_compiles() -> None:
    query = compile_query("asking_rate_asset=usd", _rate_descriptors())
    assert len(query.comparisons) == 1


def test_descriptor_refuses_requiring_itself() -> None:
    with pytest.raises(ValueError, match="requires itself"):
        FieldDescriptor(
            name="asking_rate",
            value_type=QueryValueType.DECIMAL,
            operators=frozenset({ComparisonOperator.LESS_THAN}),
            requires=("asking_rate",),
        )


def test_descriptor_set_refuses_undeclared_co_requirement() -> None:
    lone = FieldDescriptor(
        name="asking_rate",
        value_type=QueryValueType.DECIMAL,
        operators=frozenset({ComparisonOperator.LESS_THAN}),
        requires=("asking_rate_asset",),
    )
    with pytest.raises(ValueError, match="undeclared"):
        compile_query("asking_rate<1", (lone,))


def test_field_reference_names_co_requirements_only_when_declared() -> None:
    reference = {item["name"]: item for item in field_reference_json(_rate_descriptors())}
    assert reference["asking_rate"]["requires"] == ["asking_rate_asset", "asking_rate_period"]
    assert "requires" not in reference["asking_rate_asset"]
    assert "requires=asking_rate_asset,asking_rate_period" in render_field_reference(
        _rate_descriptors()
    )


def _demand_descriptors() -> tuple[FieldDescriptor, ...]:
    return (
        FieldDescriptor(
            name="region",
            value_type=QueryValueType.REGION,
            operators=frozenset({ComparisonOperator.EQUAL, ComparisonOperator.IN}),
        ),
        FieldDescriptor(
            name="start_from",
            value_type=QueryValueType.UTC_INSTANT,
            operators=frozenset({ComparisonOperator.GREATER_THAN_OR_EQUAL}),
        ),
    )


@pytest.mark.parametrize(
    ("source", "value"),
    [
        ('region="Northern Virginia"', "Northern Virginia"),
        ("region=DE", "DE"),
        # Three digits are an area, kept as written rather than read as a number.
        ("region=001", "001"),
        ("region=eu-central-1", "eu-central-1"),
    ],
)
def test_a_region_is_kept_as_written(source, value) -> None:
    (comparison,) = compile_query(source, _demand_descriptors()).comparisons

    assert comparison.value == value


def test_a_region_list_keeps_each_value_as_written() -> None:
    (comparison,) = compile_query("region in [150,DE,\"us east\"]", _demand_descriptors()).comparisons

    assert comparison.value == ("150", "DE", "us east")


@pytest.mark.parametrize("source", ['region="eu\\tcentral"', 'region="' + "x" * 65 + '"', 'region=" DE"'])
def test_a_value_without_a_regions_form_is_refused(source) -> None:
    with pytest.raises(QueryValidationError) as caught:
        compile_query(source, _demand_descriptors())

    assert caught.value.code == "invalid_value_type" and "region" in str(caught.value)


def test_a_utc_instant_is_sent_in_its_canonical_form() -> None:
    query = compile_query("start_from>=2027-01-15T00:00:00+00:00", _demand_descriptors())

    assert query.comparisons[0].value == "2027-01-15T00:00:00Z"
    assert query.render() == 'start_from>="2027-01-15T00:00:00Z"'


@pytest.mark.parametrize("source", ['start_from>="next tuesday"', "start_from>=2027-01-15T00:00:00", "start_from>=2027"])
def test_a_bound_that_is_not_a_utc_instant_is_refused(source) -> None:
    with pytest.raises(QueryValidationError) as caught:
        compile_query(source, _demand_descriptors())

    assert caught.value.code == "invalid_value_type" and "UTC instant" in str(caught.value)
