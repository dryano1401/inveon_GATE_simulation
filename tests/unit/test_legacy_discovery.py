"""inveon.core.legacy.find_legacy_dir: explicit > $INVEON_LEGACY_DIR > repo."""

from __future__ import annotations

from pathlib import Path

from inveon.core import legacy

REPO = Path(__file__).resolve().parents[2]


def test_explicit_wins(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("INVEON_LEGACY_DIR", str(tmp_path / "env"))
    assert legacy.find_legacy_dir(tmp_path / "x") == (tmp_path / "x", "explicit")


def test_environment_second(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("INVEON_LEGACY_DIR", str(tmp_path / "env"))
    assert legacy.find_legacy_dir() == (tmp_path / "env", "environment")


def test_repository_fallback(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("INVEON_LEGACY_DIR", raising=False)
    fake = tmp_path / "legacy" / "inveon"
    monkeypatch.setattr(legacy, "repository_legacy_dir", lambda: fake)
    assert legacy.find_legacy_dir() == (fake, "repository")
    monkeypatch.setattr(legacy, "repository_legacy_dir", lambda: None)
    assert legacy.find_legacy_dir() == (None, None)


def test_repository_dir_is_this_checkout() -> None:
    d = legacy.repository_legacy_dir()
    expected = REPO / "legacy" / "inveon"
    if (expected / "PET" / "data" / "GateMaterials.db").is_file():
        assert d == expected.resolve()
    else:
        assert d is None


def test_gui_reports_repository_source(monkeypatch, tmp_path) -> None:
    from inveon.gui import configs as gcfg

    monkeypatch.delenv("INVEON_LEGACY_DIR", raising=False)
    fake = tmp_path / "inveon"
    (fake / "PET" / "data").mkdir(parents=True)
    (fake / "PET" / "data" / "GateMaterials.db").write_text("")
    monkeypatch.setattr(legacy, "repository_legacy_dir", lambda: fake)
    from inveon.gui.server import GuiApp

    app = GuiApp.__new__(GuiApp)  # only legacy_dir() is exercised
    app._legacy_session = None
    path, source = app.legacy_dir()
    assert (path, source) == (str(fake), "repository")
    st = gcfg.legacy_status(path, source)
    assert st["valid"] and st["source"] == "repository"
