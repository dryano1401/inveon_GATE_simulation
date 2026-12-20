"""T-MAT: packaged material database vs specification SH-4 and the legacy DB."""

from __future__ import annotations

from pathlib import Path

import pytest

from inveon.core.materials import (
    INVEON_MATERIALS,
    materials_db_path,
    read_material_db,
    register_materials,
)


@pytest.fixture(scope="module")
def db():
    return read_material_db(materials_db_path())


def test_packaged_db_exists_and_lists_exactly_sh4(db) -> None:
    assert materials_db_path().name == "InveonMaterials.db"
    assert set(db.materials) == set(INVEON_MATERIALS)


# Specification SH-4 table (density g/cm3, composition as written in the DB)
SH4 = {
    "Air": (
        1.29e-3,
        {
            "Nitrogen": 0.755268,
            "Oxygen": 0.231781,
            "Argon": 0.012827,
            "Carbon": 0.000124,
        },
    ),
    "Vacuum": (1e-9, None),
    "worldDefaultAir": (1.290e-3, {"worldDefaultN": 0.7, "worldDefaultO": 0.3}),
    "LSO": (7.4, {"Lutetium": 2, "Silicon": 1, "Oxygen": 5}),
    "Lead": (11.4, {"Lead": 1}),
    "Tungsten": (19.3, {"Tungsten": 1}),
    "Plastic": (1.18, {"Carbon": 5, "Hydrogen": 8, "Oxygen": 2}),
    "NaI": (3.67, {"Sodium": 1, "Iodine": 1}),
    "Glass": (
        2.5,
        {"Sodium": 0.102, "Calcium": 0.051, "Silicon": 0.248, "Oxygen": 0.599},
    ),
    "Polyethylene": (0.96, {"Hydrogen": 2, "Carbon": 1}),
    "Water": (1.00, {"Hydrogen": 2, "Oxygen": 1}),
    "Silicon": (2.33, {"Silicon": 1}),
    "PMMA": (1.195, {"Hydrogen": 0.080541, "Carbon": 0.599846, "Sulfur": 0.319613}),
}


@pytest.mark.parametrize("name", sorted(SH4))
def test_density_and_composition_match_specification(db, name: str) -> None:
    density, comp = SH4[name]
    m = db.materials[name]
    assert m.density_g_cm3 == pytest.approx(density, rel=1e-9)
    if comp is None:
        assert [(c.name, c.n) for c in m.components] == [("Hydrogen", 1)]
        return
    got = {c.name: (c.n if c.n is not None else c.f) for c in m.components}
    assert got == pytest.approx(comp, rel=1e-9)


def test_world_default_air_elements(db) -> None:
    """GateDetectorConstruction.cc:71-72 [v7.0 proxy]: N Z=7 A=14.01, O Z=8 A=16.00."""
    n, o = db.elements["worldDefaultN"], db.elements["worldDefaultO"]
    assert (n.symbol, n.Z, n.A_g_mole) == ("N", 7.0, 14.01)
    assert (o.symbol, o.Z, o.A_g_mole) == ("O", 8.0, 16.00)
    fr = db.mass_fractions("worldDefaultAir")
    assert fr == pytest.approx({"worldDefaultN": 0.7, "worldDefaultO": 0.3})


def test_pmma_keeps_sulfur_finding_f_mat1(db) -> None:
    names = [c.name for c in db.materials["PMMA"].components]
    assert "Sulfur" in names and "Oxygen" not in names


def test_mass_fractions_from_atom_counts(db) -> None:
    fr = db.mass_fractions("Water")
    assert sum(fr.values()) == pytest.approx(1.0)
    assert fr["Hydrogen"] == pytest.approx(2 * 1.01 / (2 * 1.01 + 16.00), rel=1e-12)


def test_parser_rejects_bad_files(tmp_path: Path) -> None:
    bad = tmp_path / "bad.db"
    bad.write_text(
        "[Materials]\nFoo: d=1 g/cm3 ; n=2\n +el: name=Hydrogen ; n=1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="declares n=2"):
        read_material_db(bad)
    bad.write_text("Foo: d=1 g/cm3 ; n=1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="outside a section"):
        read_material_db(bad)
    bad.write_text(
        "[Materials]\nFoo: d=1 furlong ; n=1\n +el: name=H ; n=1\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="density"):
        read_material_db(bad)


def test_register_materials_in_opengate_simulation() -> None:
    import opengate

    sim = opengate.Simulation()
    p1 = register_materials(sim)
    p2 = register_materials(sim)  # idempotent
    assert p1 == p2 == materials_db_path().resolve()
    names = sim.volume_manager.material_database.get_database_material_names(str(p1))
    assert set(names) == set(INVEON_MATERIALS)


@pytest.mark.legacy
def test_every_material_equals_legacy_db_entry(db, legacy_dir: Path) -> None:
    """T-MAT: value-for-value equality with legacy GateMaterials.db (all copies)."""
    for modality in ("PET", "SPECT", "CT"):
        legacy = read_material_db(legacy_dir / modality / "data" / "GateMaterials.db")
        for name, m in db.materials.items():
            if name == "worldDefaultAir":
                assert name not in legacy.materials
                continue
            lm = legacy.materials[name]
            assert m.density_g_cm3 == lm.density_g_cm3, name
            assert m.state == lm.state, name
            assert m.components == lm.components, name
        for name, el in db.elements.items():
            if name.startswith("worldDefault"):
                continue
            le = legacy.elements[name]
            assert (el.symbol, el.Z, el.A_g_mole) == (le.symbol, le.Z, le.A_g_mole), (
                name
            )


@pytest.mark.legacy
def test_packaged_db_citations_point_at_the_legacy_lines(db, legacy_dir: Path) -> None:
    """Each '# PET/data/GateMaterials.db:<line>' comment cites the header line of
    the next entry."""
    text = materials_db_path().read_text(encoding="utf-8").splitlines()
    legacy = read_material_db(legacy_dir / "PET" / "data" / "GateMaterials.db")
    by_line = {m.line: n for n, m in legacy.materials.items()}
    by_line |= {e.line: n for n, e in legacy.elements.items()}
    checked = 0
    for i, line in enumerate(text):
        if line.startswith("# PET/data/GateMaterials.db:"):
            first = int(line.split(":")[1].split("-")[0].split()[0])
            nxt = next(ln for ln in text[i + 1 :] if not ln.startswith("#"))
            entry = nxt.split(":")[0].strip()
            assert by_line.get(first) == entry, (line, entry)
            checked += 1
    assert checked == len(db.materials) - 1 + len(db.elements) - 2
