import pytest

from receptionist.ratelimit import LIMITER


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    LIMITER.reset()
    yield
    LIMITER.reset()
