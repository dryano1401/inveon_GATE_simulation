"""GUI previews on synthetic files: PNG encoder, MetaImage, SPECT/CT/PET."""

from __future__ import annotations

import base64
import os
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest

from inveon.gui import previews as pv


def _manual_png_decode(data: bytes) -> tuple[int, int, bytes]:
    """Independent minimal decoder: returns (w, h, raw scanlines)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h = 8, b"", 0, 0
    tags = []
    while pos < len(data):
        n = struct.unpack(">I", data[pos : pos + 4])[0]
        tag = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + n]
        crc = struct.unpack(">I", data[pos + 8 + n : pos + 12 + n])[0]
        assert zlib.crc32(tag + body) & 0xFFFFFFFF == crc
        tags.append(tag)
        if tag == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
            assert body[8:13] == bytes([8, 0, 0, 0, 0])
        if tag == b"IDAT":
            idat += body
        pos += 12 + n
    assert tags[0] == b"IHDR" and tags[-1] == b"IEND"
    return w, h, zlib.decompress(idat)


def test_png_encoder_matches_manual_decode() -> None:
    rng = np.random.default_rng(1)
    img = rng.integers(0, 256, size=(7, 13), dtype=np.uint8)
    data = pv.encode_png_gray(img)
    w, h, raw = _manual_png_decode(data)
    assert (w, h) == (13, 7)
    rows = np.frombuffer(raw, dtype=np.uint8).reshape(7, 14)
    assert np.all(rows[:, 0] == 0)
    assert np.array_equal(rows[:, 1:], img)
    assert np.array_equal(pv.decode_png_gray(data), img)


def test_png_encoder_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        pv.encode_png_gray(np.zeros((3, 3), dtype=np.float32))
    with pytest.raises(ValueError):
        pv.encode_png_gray(np.zeros((0, 3), dtype=np.uint8))


def test_to_uint8_linear() -> None:
    img, lo, hi = pv.to_uint8(np.array([[2.0, 4.0], [6.0, np.nan]]))
    assert (lo, hi) == (2.0, 6.0)
    assert img.tolist() == [[0, 128], [255, 0]]
    flat, lo, hi = pv.to_uint8(np.full((2, 2), 5.0))
    assert flat.max() == 0 and lo == hi == 5.0


def test_downsample_keeps_totals() -> None:
    a = np.ones((1000, 1500))
    small, f = pv.downsample(a, 768)
    assert f == 2 and small.shape == (500, 750) and small.sum() == a.sum()


def _write_mha(
    path: Path, arr: np.ndarray, compressed: bool, etype: str = "MET_UINT"
) -> None:
    data = arr.astype("<u4" if etype == "MET_UINT" else "<f4").tobytes()
    if compressed:
        data = zlib.compress(data)
    dims = " ".join(str(x) for x in reversed(arr.shape))
    hdr = (
        "ObjectType = Image\nNDims = 3\nBinaryData = True\nBinaryDataByteOrderMSB = False\n"
        f"CompressedData = {compressed}\n"
        f"DimSize = {dims}\nElementType = {etype}\nElementDataFile = LOCAL\n"
    )
    path.write_bytes(hdr.encode() + data)


@pytest.mark.parametrize("compressed", [True, False])
def test_read_metaimage_local(tmp_path: Path, compressed: bool) -> None:
    arr = np.arange(24, dtype=np.uint32).reshape(1, 4, 6)
    _write_mha(tmp_path / "a.mha", arr, compressed)
    assert np.array_equal(pv.read_metaimage(tmp_path / "a.mha"), arr)


def test_read_metaimage_external_and_escape(tmp_path: Path) -> None:
    arr = np.arange(6, dtype="<f4").reshape(1, 2, 3)
    (tmp_path / "a.raw").write_bytes(arr.tobytes())
    hdr = (
        "NDims = 3\nDimSize = 3 2 1\nElementType = MET_FLOAT\nElementDataFile = a.raw\n"
    )
    (tmp_path / "a.mhd").write_text(hdr, encoding="utf-8")
    assert np.array_equal(pv.read_metaimage(tmp_path / "a.mhd"), arr)
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "b.mhd").write_text(hdr.replace("a.raw", "../a.raw"), encoding="utf-8")
    with pytest.raises(ValueError):
        pv.read_metaimage(sub / "b.mhd")


def test_spect_previews(tmp_path: Path) -> None:
    img = np.zeros((2, 72, 72), dtype="<u2")
    img[0, 10, 20] = 7
    img[1, 30, 40] = 3
    img.tofile(tmp_path / "projection_run0.bin")
    merged = np.zeros((2, 3, 68, 68), dtype="<u4")
    merged[0, :, 5, 5] = 2
    merged.tofile(tmp_path / "projection_merged.bin")
    items = pv.previews_for("spect", tmp_path)
    kinds = [(i["kind"], i["file"]) for i in items]
    assert ("image", "projection_run0.bin") in kinds
    assert ("image", "projection_merged.bin") in kinds
    run0 = next(i for i in items if i["file"] == "projection_run0.bin")
    assert run0["max"] == 7 and run0["min"] == 0 and run0["sum"] == 10
    png = base64.b64decode(run0["png"].split(",", 1)[1])
    dec = pv.decode_png_gray(png)
    assert dec.shape == (72, 146) and dec[10, 20] == 255
    mer = next(i for i in items if i["file"] == "projection_merged.bin")
    assert mer["max"] == 6 and "3 view(s)" in mer["note"]


def test_spect_previews_bad_and_missing(tmp_path: Path) -> None:
    items = pv.previews_for("spect", tmp_path)
    assert items[0]["kind"] == "message"
    (tmp_path / "projection_run0.bin").write_bytes(b"short")
    items = pv.previews_for("spect", tmp_path)
    assert items[0]["kind"] == "message" and "expected" in items[0]["text"]


def test_ct_previews(tmp_path: Path) -> None:
    counts = np.zeros((1, 20, 30), dtype=np.uint32)
    counts[0, 5, 7] = 9
    _write_mha(tmp_path / "ct_counts.mha", counts, True)
    _write_mha(
        tmp_path / "ct_energy_keV.mha",
        counts.astype(np.float32) * 2.5,
        True,
        "MET_FLOAT",
    )
    raw = np.zeros((10, 10), dtype=np.int32)
    raw[2, 3] = 4
    (tmp_path / "output.raw").write_bytes(
        np.ascontiguousarray(raw.T).astype(">i4").tobytes()
    )
    items = pv.previews_for("ct", tmp_path)
    by_file = {i["file"]: i for i in items}
    assert by_file["ct_counts.mha"]["max"] == 9
    assert by_file["ct_energy_keV.mha"]["max"] == pytest.approx(22.5)
    assert by_file["output.raw"]["max"] == 4


def test_ct_previews_garbage(tmp_path: Path) -> None:
    (tmp_path / "ct_counts.mha").write_bytes(b"not a metaimage")
    items = pv.previews_for("ct", tmp_path)
    assert all(i["kind"] == "message" for i in items)


def test_pet_previews(tmp_path: Path) -> None:
    uproot = pytest.importorskip("uproot")
    rng = np.random.default_rng(0)
    e = rng.normal(0.511, 0.03, 500)
    with uproot.recreate(tmp_path / "pet.root") as f:
        f["Singles"] = {"energy": e, "eventID": np.arange(500, dtype=np.int32)}
        f["Coincidences"] = {"energy1": e[:100]}
        f["delay"] = {"energy1": e[:3]}
    items = pv.previews_for("pet", tmp_path)
    counts = next(i for i in items if i["kind"] == "counts")["counts"]
    assert counts == {"Singles": 500, "Coincidences": 100, "delay": 3}
    svg = next(i for i in items if i["kind"] == "svg")["svg"]
    assert svg.startswith("<svg") and "energy (keV)" in svg and "<script" not in svg


def test_pet_previews_missing_and_broken(tmp_path: Path) -> None:
    assert pv.previews_for("pet", tmp_path)[0]["kind"] == "message"
    (tmp_path / "pet.root").write_bytes(b"garbage")
    assert pv.previews_for("pet", tmp_path)[0]["kind"] == "message"
    assert pv.previews_for("pet", tmp_path / "nope")[0]["kind"] == "message"


def test_histogram_svg_markers() -> None:
    svg = pv.histogram_svg(
        np.array([1, 3, 2]), np.array([0.0, 1, 2, 3]), xlabel="x <b>", markers=(1.5, 9)
    )
    assert svg.count("hist-marker") == 1
    assert "x &lt;b&gt;" in svg


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_list_files_skips_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "run"
    (root / "out").mkdir(parents=True)
    (root / "out" / "a.txt").write_text("abc", encoding="utf-8")
    (tmp_path / "secret").write_text("s", encoding="utf-8")
    (root / "link").symlink_to(tmp_path / "secret")
    files = pv.list_files(root)
    assert files == [{"path": "out/a.txt", "size": 3}]
