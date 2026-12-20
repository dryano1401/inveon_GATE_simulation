"""Unit constants agree with opengate.g4_units; curie conversions."""

from __future__ import annotations

import math

import pytest

from inveon.core import units


@pytest.mark.parametrize(
    "name",
    ["mm", "cm", "m", "um", "eV", "keV", "MeV", "s", "ns", "ps", "rad", "deg", "Bq"],
)
def test_constants_equal_opengate(name: str) -> None:
    from opengate import g4_units

    assert getattr(units, name) == pytest.approx(g4_units[name], rel=1e-12)


def test_density_units_equal_opengate() -> None:
    from opengate import g4_units

    assert units.g_cm3 == pytest.approx(g4_units.g / g4_units.cm3, rel=1e-12)
    assert units.mg_cm3 == pytest.approx(g4_units.mg / g4_units.cm3, rel=1e-12)


def test_curie_conversions_match_specification() -> None:
    # PET-5: 25 uCi = 925 kBq; 500 uCi = 18.5 MBq; SP-6: 20 uCi = 740 kBq,
    # 2 mCi = 74 MBq, 200 uCi = 7.4 MBq
    assert units.becquerel_from_microcurie(25) == pytest.approx(925e3, rel=1e-15)
    assert units.becquerel_from_microcurie(500) == pytest.approx(18.5e6, rel=1e-15)
    assert units.becquerel_from_microcurie(20) == pytest.approx(740e3, rel=1e-15)
    assert units.becquerel_from_millicurie(2) == pytest.approx(74e6, rel=1e-15)
    assert units.becquerel_from_microcurie(200) == pytest.approx(7.4e6, rel=1e-15)


def test_to_internal() -> None:
    assert units.to_internal(511, "keV") == pytest.approx(0.511)
    assert units.to_internal(1, "s") == pytest.approx(1e9)
    assert units.to_internal(90, "deg") == pytest.approx(math.pi / 2)
    with pytest.raises(KeyError):
        units.to_internal(1, "furlong")
