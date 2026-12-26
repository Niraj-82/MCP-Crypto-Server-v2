from fractions import Fraction

import pytest

from mcp_crypto.domain.numbers import display, midpoint, price, quantity, range_bps


@pytest.mark.parametrize(
    "raw", ["1e2", "+1", "-1", "0", "NaN", "Infinity", "1.0 ", "1" * 39, "0." + "1" * 19, 1.1, True]
)
def test_invalid(raw: object) -> None:
    with pytest.raises(ValueError):
        price(raw)


def test_exact() -> None:
    assert price("0" * 56 + "1") == 1
    with pytest.raises(ValueError):
        price("0" * 57 + "1")
    assert quantity("0.000") == 0
    assert price("9" * 38) == 10**38 - 1
    assert price("0.000000000000000001") == Fraction(1, 10**18)
    assert display(Fraction(1005, 1000)) == "1.00"
    assert display(Fraction(1015, 1000)) == "1.02"
    for a in range(1, 100):
        for b in range(a, 101):
            low, high = Fraction(a, 7), Fraction(b, 7)
            assert range_bps(low, high) == Fraction(20000 * (b - a), a + b)
            assert midpoint(low, high) == Fraction(a + b, 14)
    with pytest.raises(ValueError):
        midpoint(Fraction(2), Fraction(1))
