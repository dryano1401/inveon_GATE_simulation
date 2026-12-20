"""tools/fetch_legacy.py: checksum verification and safe extraction (synthetic zips)."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import stat
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "fetch_legacy", ROOT / "tools" / "fetch_legacy.py"
)
fl = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(fl)


def _zip_bytes(entries: dict[str, bytes], symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, "/etc/passwd")
    return buf.getvalue()


def _outer(tmp_path: Path, inner: bytes) -> Path:
    p = tmp_path / "outer.zip"
    p.write_bytes(
        _zip_bytes(
            {"gate.zip": inner, "README.docx": b"x", "__MACOSX/._gate.zip": b"junk"}
        )
    )
    return p


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def test_extracts_and_returns_legacy_dir(tmp_path: Path) -> None:
    inner = _zip_bytes({"inveon/PET/mac/a.mac": b"/gate/world\n", "inveon/CT/": b""})
    outer = _outer(tmp_path, inner)
    dest = tmp_path / "legacy"
    d = fl.fetch_legacy(
        outer, dest, outer_sha256=_sha(outer.read_bytes()), inner_sha256=_sha(inner)
    )
    assert d == (dest / "inveon").resolve()
    f = d / "PET" / "mac" / "a.mac"
    assert f.read_bytes() == b"/gate/world\n"
    assert not (f.stat().st_mode & stat.S_IWUSR)  # read-only


def test_rejects_wrong_outer_checksum(tmp_path: Path) -> None:
    outer = _outer(tmp_path, _zip_bytes({"inveon/a": b""}))
    with pytest.raises(fl.ArchiveError, match="SHA-256 mismatch"):
        fl.fetch_legacy(outer, tmp_path / "l")  # real expected hash != synthetic


def test_rejects_wrong_inner_checksum(tmp_path: Path) -> None:
    outer = _outer(tmp_path, _zip_bytes({"inveon/a": b""}))
    with pytest.raises(fl.ArchiveError, match=r"nested gate\.zip"):
        fl.fetch_legacy(
            outer,
            tmp_path / "l",
            outer_sha256=_sha(outer.read_bytes()),
            inner_sha256="0" * 64,
        )


@pytest.mark.parametrize(
    "name",
    [
        "inveon/../../evil.txt",
        "/abs/inveon/x",
        "C:/inveon/x",
        "inveon\\..\\x",
        "other/x",
    ],
)
def test_rejects_unsafe_member_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(fl.ArchiveError):
        fl.extract_safely(_zip_bytes({name: b"x"}), tmp_path / "d")
    assert not (tmp_path / "evil.txt").exists()


def test_rejects_symlinks(tmp_path: Path) -> None:
    with pytest.raises(fl.ArchiveError, match="symbolic link"):
        fl.extract_safely(_zip_bytes({}, symlink="inveon/link"), tmp_path / "d")


def test_main_reports_error(tmp_path: Path, capsys) -> None:
    assert fl.main([str(tmp_path / "missing.zip"), "--dest", str(tmp_path / "l")]) == 1
    assert "not found" in capsys.readouterr().err


def test_default_archive_is_the_committed_original() -> None:
    """legacy/siemens_inveon_gate_model_v1.1.zip is byte-identical to the original."""
    assert fl.DEFAULT_ARCHIVE == ROOT / "legacy" / "siemens_inveon_gate_model_v1.1.zip"
    assert fl.DEFAULT_ARCHIVE.is_file()
    assert fl.sha256_of_file(fl.DEFAULT_ARCHIVE) == fl.OUTER_SHA256
    inner = fl.read_inner_zip(fl.DEFAULT_ARCHIVE)
    assert _sha(inner) == fl.INNER_SHA256
    with zipfile.ZipFile(io.BytesIO(inner)) as z:  # every member is safe to extract
        names = [i.filename for i in z.infolist()]
    assert names and all(n.startswith("inveon/") for n in names)
    for n in names:
        fl.safe_member_path(n)


def test_macosx_entries_skipped_and_native_paths(tmp_path: Path) -> None:
    inner = _zip_bytes(
        {
            "inveon/SPECT/mac/a.mac": b"x\r\n",
            "__MACOSX/inveon/SPECT/mac/._a.mac": b"fork",
            "inveon/__MACOSX/._b": b"fork",
        }
    )
    written = fl.extract_safely(inner, tmp_path / "d")
    assert written == [
        (tmp_path / "d" / "inveon" / "SPECT" / "mac" / "a.mac").resolve()
    ]
    assert written[0].read_bytes() == b"x\r\n"  # bytes unchanged (binary write)
    assert not (tmp_path / "d" / "__MACOSX").exists()


def test_reextraction_replaces_read_only_files(tmp_path: Path) -> None:
    """Second run over read-only files (as left by the first run) works,
    including on Windows where read-only files cannot be opened for writing."""
    d = tmp_path / "d"
    fl.extract_safely(_zip_bytes({"inveon/a.txt": b"1"}), d)
    fl.extract_safely(_zip_bytes({"inveon/a.txt": b"2"}), d)
    assert (d / "inveon" / "a.txt").read_bytes() == b"2"


def test_main_defaults_to_committed_archive(monkeypatch, tmp_path: Path) -> None:
    seen = {}

    def fake(archive, dest):
        seen["archive"] = archive
        (dest / "inveon").mkdir(parents=True)
        return (dest / "inveon").resolve()

    monkeypatch.setattr(fl, "fetch_legacy", fake)
    assert fl.main(["--dest", str(tmp_path)]) == 0
    assert seen["archive"] == fl.DEFAULT_ARCHIVE
