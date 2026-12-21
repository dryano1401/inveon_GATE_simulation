"""Acquisition console: study registration, geometry images, scanner numbers."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_gui_server import REPO, Client, _pid, _wait, fake_builder

from inveon.gui import console as con
from inveon.gui import security as sec
from inveon.gui import server as sv

# --------------------------------------------------------------------------
# text cleaning and file-name components
# --------------------------------------------------------------------------


def test_clean_text() -> None:
    assert sec.clean_text(None, 10) == ""
    assert sec.clean_text("  a \t b\x00c\u200b ", 80) == "a b c"
    assert sec.clean_text("one\r\ntwo", 80) == "one two"
    assert sec.clean_text("one\r\n  two  ", 80, multiline=True) == "one\ntwo"
    assert sec.clean_text("e\u0301", 80) == "\u00e9"  # NFC
    assert sec.clean_text("x" * 100, 5) == "xxxxx"
    with pytest.raises(ValueError):
        sec.clean_text(5, 10)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Mouse 12", "Mouse_12"),
        ("../../etc/passwd", "etc_passwd"),
        ("..\\..\\Windows\\win.ini", "Windows_win.ini"),
        ("C:\\temp", "C_temp"),
        ("Müller", "Muller"),
        ("CON", "CON_"),
        ("nul.txt", "nul.txt_"),
        ("com1", "com1_"),
        ("name. ", "name"),
        ("...", ""),
        ("日本", ""),
        ('a:b*c?d<e>f|g"h', "a_b_c_d_e_f_g_h"),
    ],
)
def test_safe_path_component(raw: str, expected: str) -> None:
    out = sec.safe_path_component(raw)
    assert out == expected
    assert "/" not in out and "\\" not in out and ".." not in out


def test_safe_path_component_length() -> None:
    assert len(sec.safe_path_component("a" * 100)) == 40
    assert sec.safe_path_component("a" * 9 + "_b", max_len=10) == "aaaaaaaaa"


def test_study_from_body() -> None:
    assert con.study_from_body(None) is None
    assert con.study_from_body({}) is None
    assert con.study_from_body({"name": "  ", "notes": "\n"}) is None
    s = con.study_from_body(
        {"name": " Study\t1 ", "subject": "M-3", "notes": "line 1\r\nline 2"}
    )
    assert s == {
        "name": "Study 1",
        "subject": "M-3",
        "operator": "",
        "notes": "line 1\nline 2",
    }
    assert len(con.study_from_body({"notes": "x" * 5000})["notes"]) == 2000
    assert len(con.study_from_body({"name": "x" * 500})["name"]) == 80
    for bad in ([1], "name", {"name": 3}, {"seed": "1"}, {"name": "a", "x": "b"}):
        with pytest.raises(con.StudyError):
            con.study_from_body(bad)
    assert con.study_slug(None) == ""
    assert con.study_slug({"name": "", "subject": "Rat 7"}) == "Rat_7"
    assert con.study_slug({"name": "a/../CON", "subject": "x"}) == "a_._CON"


# --------------------------------------------------------------------------
# as-built geometry images
# --------------------------------------------------------------------------


def test_geometry_images_exact_reference_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = tmp_path / "geom"
    d.mkdir()
    (d / "ct_3d.png").write_bytes(b"\x89PNG")
    monkeypatch.setattr(con, "geometry_dir", lambda: d)
    g = con.geometry_images(REPO / "configs/ct/default.yaml", "ct")
    assert g["available"] and g["exact_config"] == "configs/ct/default.yaml"
    assert [i["name"] for i in g["exact"]] == ["ct_3d.png"]  # missing files skipped
    g = con.geometry_images(REPO / "configs/ct/smoke.yaml", "ct")
    assert g["exact"] == [] and [i["name"] for i in g["reference"]] == ["ct_3d.png"]
    # a copy of a rendered file elsewhere is not "exact"
    other = tmp_path / "ct" / "default.yaml"
    other.parent.mkdir()
    other.write_text("modality: ct\n")
    assert con.geometry_images(other, "ct")["exact"] == []
    # other modalities do not borrow CT images
    assert (
        con.geometry_images(REPO / "configs/pet/smoke.yaml", "pet")["reference"] == []
    )
    monkeypatch.setattr(con, "geometry_dir", lambda: tmp_path / "missing")
    g = con.geometry_images(REPO / "configs/ct/default.yaml", "ct")
    assert g == {"available": False, "exact": [], "exact_config": None, "reference": []}


def test_geometry_image_path_whitelist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = tmp_path / "geom"
    d.mkdir()
    (d / "ct_3d.png").write_bytes(b"\x89PNG")
    (d / "secret.png").write_bytes(b"x")
    monkeypatch.setattr(con, "geometry_dir", lambda: d)
    assert con.geometry_image_path("ct_3d.png") == (d / "ct_3d.png").resolve()
    for bad in (
        "secret.png",
        "../geom/ct_3d.png",
        "./ct_3d.png",
        str(d / "ct_3d.png"),
        "ct_sections.png",  # whitelisted but absent
        "",
    ):
        with pytest.raises(KeyError):
            con.geometry_image_path(bad)


def test_geometry_whitelist_matches_checkout() -> None:
    d = REPO / "docs" / "images" / "geometry"
    assert con.geometry_dir().resolve() == d.resolve()
    for items in con.GEOMETRY_RENDERS.values():
        for name, _ in items:
            assert (d / name).is_file(), name
    for k in con.GEOMETRY_RENDERS:
        assert (REPO / "configs" / k).is_file(), k


# --------------------------------------------------------------------------
# scanner numbers and manifest summary
# --------------------------------------------------------------------------


def test_scanner_constants_come_from_package() -> None:
    from inveon.pet import constants as pc

    s = con.scanner_constants("pet", {"pet": {"geometry_variant": "v1_1"}})
    assert s["heads"] == pc.HEAD_RING_N
    assert s["ring_rmax_mm"] == pc.CYL_RMAX_MM and s["bed"]
    a = con.scanner_constants("pet", {"pet": {"geometry_variant": "archive_2012_07"}})
    assert a["heads"] == pc.A12_HEAD_RING_N and not a["bed"]
    c = con.scanner_constants(
        "ct", {"ct": {"source": {"theta_deg": 7}, "detector": {}}}
    )
    assert c["theta_deg"] == 7 and c["detector_size_mm"] is None


def test_spect_macro_info_smoke() -> None:
    from inveon.core.configuration import load_config

    cfg = load_config(REPO / "configs/spect/smoke.yaml").to_dict()
    info = con.spect_macro_info(cfg["spect"])
    assert info["error"] is None, info
    assert info["heads"] >= 1
    assert isinstance(info["head_translation_mm"], float)
    assert "ror_mm" not in info  # never inferred
    bad = con.spect_macro_info({"macros": ["does/not/exist.mac"]})
    assert bad["error"]


def test_manifest_console() -> None:
    m = {
        "modality": "pet",
        "pet": {
            "events_simulated": 10,
            "counts": {
                "hits": 5,
                "singles": 4,
                "prompt_written": 1,
                "delay_written": 0,
            },
        },
        "pet_source_plans": [{"name": "s", "activity_Bq": 1e3, "extra": 1}],
    }
    out = con.manifest_console(m)
    assert out["counters"][0] == ["Events simulated", 10.0]
    assert ["Delayed coincidences written", 0.0] in out["counters"]
    assert out["pet_sources"][0]["activity_Bq"] == 1e3
    assert "extra" not in out["pet_sources"][0]
    sp = con.manifest_console(
        {
            "modality": "spect",
            "spect": {
                "digitizer": {"threshold_kev": 100, "uphold_kev": 160},
                "sources": [
                    {
                        "name": "a",
                        "activity_bq": 5.0,
                        "sub_sources": [{"energy_kev": [[140.5, 1.0]]}],
                    }
                ],
                "outputs": {"counts": {"hits": "n/a"}},
            },
        }
    )
    assert sp["counters"] == []  # non-numbers are not shown
    assert sp["spect"]["energy_window_keV"] == [100.0, 160.0]
    assert sp["spect"]["sources"][0]["energies_keV"] == [140.5]
    assert sp["spect"]["total_activity_bq"] == 5.0
    assert con.manifest_console({}) == {"counters": []}


# --------------------------------------------------------------------------
# server routes
# --------------------------------------------------------------------------


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[sv.GuiServer, Client]]:
    app = sv.GuiApp(
        work_dir=tmp_path / "runs",
        config_roots=[REPO / "configs"],
        command_builder=fake_builder,
        grace_s=1.0,
    )
    srv = sv.make_server(app, "127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv, Client(srv)
    srv.shutdown()
    app.jobs.shutdown(grace_s=1)
    srv.server_close()


def test_study_is_recorded_but_not_simulated(
    served: tuple[sv.GuiServer, Client],
) -> None:
    _, c = served
    pid = _pid(c, "ct", "ct/smoke.yaml")
    base = {"protocol_id": pid, "kind": "dry_run", "overrides": {}}
    st, r = c.json("POST", "/api/jobs", base)
    assert st == 201
    plain = _wait(c, r["job"]["id"])
    study = {"name": "Study ../CON", "subject": "M\x001", "operator": "op", "notes": ""}
    st, r = c.json("POST", "/api/jobs", {**base, "study": study})
    assert st == 201, r
    d = _wait(c, r["job"]["id"])
    assert d["study"] == {
        "name": "Study ../CON",
        "subject": "M 1",
        "operator": "op",
        "notes": "",
    }
    run_dir = Path(d["run_dir"])
    assert "-ct-Study_._CON-ct_smoke-" in run_dir.name
    rec = json.loads((run_dir / sv.STUDY_FILE).read_text(encoding="utf-8"))
    assert rec == {"study": d["study"], "job": d["id"]}

    def body(p: Path) -> list[str]:  # config.yaml without header and output dir
        lines = p.read_text(encoding="utf-8").splitlines()
        return [x for x in lines if not x.startswith(("#", "output_dir:"))]

    assert body(run_dir / "config.yaml") == body(Path(plain["run_dir"]) / "config.yaml")
    assert not (Path(plain["run_dir"]) / sv.STUDY_FILE).exists()
    for bad in ({"seed": "1"}, {"name": 5}, "x"):
        st, r = c.json("POST", "/api/jobs", {**base, "study": bad})
        assert st == 400 and r.get("field") == "study", r


def test_geometry_image_route(
    served: tuple[sv.GuiServer, Client],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, c = served
    d = tmp_path / "geom"
    d.mkdir()
    (d / "ct_3d.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    (d / "secret.png").write_bytes(b"secret")
    (tmp_path / "outside.png").write_bytes(b"outside")
    monkeypatch.setattr(con, "geometry_dir", lambda: d)
    url = "/api/geometry/image?name="
    st, h, data = c.request("GET", url + "ct_3d.png")
    assert st == 200 and data.startswith(b"\x89PNG")
    assert h["content-type"] == "image/png"
    assert "attachment" not in h.get("content-disposition", "")
    assert c.request("GET", url + "ct_3d.png", token=None)[0] == 401
    st, _, _ = c.request("GET", f"{url}ct_3d.png&token={c.token}", token=None)
    assert st == 200  # <img src> uses the query token
    for bad in (
        "secret.png",
        "../outside.png",
        "..%2Foutside.png",
        "%2Fetc%2Fpasswd",
        "/etc/passwd",
        "ct_3d.png%00",
        "ct_sections.png",
        "",
    ):
        assert c.request("GET", url + bad)[0] == 404, bad
    assert c.request("GET", "/api/geometry/image")[0] == 404


def test_protocol_and_validate_carry_scanner(
    served: tuple[sv.GuiServer, Client],
) -> None:
    _, c = served
    for m in ("pet", "spect", "ct"):
        pid = _pid(c, m, f"{m}/smoke.yaml")
        st, d = c.json("GET", f"/api/protocol?id={pid}")
        assert st == 200 and d["scanner"]
        assert set(d["geometry_images"]) >= {"available", "exact", "reference"}
        ids = {f["id"] for f in d["fields"]}
        assert {"geometry.mode", "geometry.clean_precedence"} <= ids
        st, r = c.json("POST", "/api/validate", {"protocol_id": pid, "overrides": {}})
        assert r["ok"] and r["scanner"] == d["scanner"]
    pid = _pid(c, "ct", "ct/smoke.yaml")
    st, r = c.json(
        "POST",
        "/api/validate",
        {"protocol_id": pid, "overrides": {"geometry.mode": "clean"}},
    )
    assert st == 200 and not r["ok"]
    assert "clean" in " ".join(r["errors"])


def test_status_and_static_modules(served: tuple[sv.GuiServer, Client]) -> None:
    _, c = served
    st, s = c.json("GET", "/api/status")
    assert st == 200 and "geant4" in s and s["geant4_state"] == "not probed"
    for name in ("util.js", "schematic.js", "service.js", "review.js"):
        st, h, data = c.request("GET", f"/static/{name}", token=None)
        assert st == 200 and "javascript" in h["content-type"]
        data = data.replace(b'"http://www.w3.org/2000/svg"', b"")  # XML namespace
        assert b"http://" not in data and b"https://" not in data
    assert c.request("GET", "/static/console.py", token=None)[0] == 404
