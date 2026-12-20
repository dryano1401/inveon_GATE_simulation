"""inveon.core.compat: helpers that hide opengate 10.0.x / 10.1.x differences."""

from __future__ import annotations

import logging
from importlib import metadata
from types import SimpleNamespace

import pytest

from inveon.core import compat


def test_opengate_version_from_metadata() -> None:
    assert compat.opengate_version() == metadata.version("opengate")


def test_installed_release_is_tested_and_geant4_known() -> None:
    v = compat.opengate_version()
    assert v in compat.TESTED_OPENGATE_VERSIONS
    assert set(compat.BUNDLED_GEANT4) == set(compat.TESTED_OPENGATE_VERSIONS)
    from inveon.core.manifest import geant4_version

    assert geant4_version().startswith(compat.BUNDLED_GEANT4[v])


def test_untested_version_warns_once(monkeypatch, caplog) -> None:
    monkeypatch.setattr(compat, "opengate_version", lambda: "99.0.0")
    monkeypatch.setattr(compat, "_warned", False)
    with caplog.at_level(logging.WARNING, logger="inveon.core.compat"):
        assert compat.check_opengate_version() is False
        assert compat.check_opengate_version() is False
    assert caplog.text.count("not among the tested releases") == 1


@pytest.mark.parametrize("log_type", [list, dict])
def test_hook_log_roundtrip(log_type) -> None:
    engine = SimpleNamespace(user_hook_log=log_type())
    compat.hook_log_set(engine, "a", {"x": 1})
    compat.hook_log_set(engine, "b", 2)
    compat.hook_log_set(engine, "a", {"x": 3})
    assert compat.hook_log_get(engine, "a") == {"x": 3}
    assert compat.hook_log_get(engine, "b") == 2
    with pytest.raises(KeyError):
        compat.hook_log_get(engine, "missing")
    if log_type is list:  # one tagged dictionary element, other entries untouched
        engine.user_hook_log.insert(0, True)
        assert compat.hook_log_get(engine, "b") == 2
        assert sum(isinstance(e, dict) for e in engine.user_hook_log) == 1


def test_hook_log_none() -> None:
    with pytest.raises(KeyError):
        compat.hook_log_get(SimpleNamespace(user_hook_log=None), "a")


def test_real_engine_log_type_is_supported() -> None:
    """The installed opengate's engine log is a list (10.0.x) or a dict-like."""
    import opengate

    sim = opengate.Simulation()
    from opengate.engines import SimulationEngine

    se = SimulationEngine(sim)
    try:
        compat.hook_log_set(se, "k", 1)
        assert compat.hook_log_get(se, "k") == 1
    finally:
        se.close()


def test_find_region_and_number_of_primaries() -> None:
    import opengate

    sim = opengate.Simulation()
    sim.add_volume("Box", "b")
    sim.physics_manager.set_production_cut("b", "gamma", 1.0)
    assert compat.find_region(sim.physics_manager, "b") is not None
    assert compat.find_region(sim.physics_manager, "nope") is None
    src = sim.add_source("GenericSource", "s")
    compat.set_number_of_primaries(src, 17)
    n = getattr(type(src), "number_of_primaries", None)
    assert (src.number_of_primaries if n is not None else src.n) == 17


def test_normalise_intensity_single_thread_is_noop() -> None:
    import opengate

    sim = opengate.Simulation()
    src = sim.add_source("GenericSource", "s")
    src.activity = 100.0
    assert compat.normalise_source_intensity_per_thread(sim) == 1.0
    assert src.activity == 100.0


def test_normalise_intensity_multi_thread() -> None:
    import opengate

    sim = opengate.Simulation()
    sim.number_of_threads = 4
    src = sim.add_source("GenericSource", "s")
    src.activity = 100.0
    factor = compat.normalise_source_intensity_per_thread(sim)
    if compat.sources_split_intensity_among_threads():  # 10.1.x splits itself
        assert factor == 1.0 and src.activity == 100.0
    else:  # 10.0.x: every thread gets the full activity -> divide here
        assert factor == 0.25 and src.activity == pytest.approx(25.0)


def test_single_shared_tested_versions_constant() -> None:
    from inveon import _versions, gui

    assert gui.TESTED_OPENGATE_VERSIONS is compat.TESTED_OPENGATE_VERSIONS
    assert compat.TESTED_OPENGATE_VERSIONS is _versions.TESTED_OPENGATE_VERSIONS
