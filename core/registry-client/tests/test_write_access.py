"""The write-access check's answer is read strictly: its two booleans are never
judged by truthiness."""

import pytest
from registry_client import WriteAccessCheckResponse

_GRANT = {"granted": True, "scope": "write", "key_id": 7, "write_key_required": True}


@pytest.mark.parametrize("required", [True, False])
def test_each_boolean_value_is_read_as_stated(required):
    answer = WriteAccessCheckResponse.from_dict({**_GRANT, "write_key_required": required})

    assert answer.write_key_required is required
    assert answer.granted is True


@pytest.mark.parametrize("name", ["granted", "write_key_required"])
@pytest.mark.parametrize("value", ["false", "true", "", 0, 1, None])
def test_a_value_that_is_not_a_boolean_is_refused(name, value):
    with pytest.raises(ValueError, match=f"{name} must be a boolean"):
        WriteAccessCheckResponse.from_dict({**_GRANT, name: value})
