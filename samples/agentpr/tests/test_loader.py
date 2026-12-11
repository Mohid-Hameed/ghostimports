import pytest
from agentpr.util import clamp


@pytest.mark.parametrize("value, expected", [(-5, 0), (7, 7), (99, 10)])
def test_clamp_limits_value(value, expected):
    assert clamp(value, 0, 10) == expected
