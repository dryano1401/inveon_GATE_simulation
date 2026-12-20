"""Cheap, failure-tolerant result previews for the GUI.

* a dependency-free PNG encoder (numpy + zlib) for 8-bit grey images;
* SPECT: ID-binned projections ``projection_run<k>.bin`` (2 x 72 x 72
  ``<u2``) and ``projection_merged.bin`` (per head and view 68 x 68 ``<u4``);
* CT: ``ct_counts*.mha`` / ``ct_energy_keV*.mha`` (MetaImage, read by a
  small local reader) and the ``toRaw`` ``output.raw``;
* PET: entries of ``Singles`` / ``Coincidences`` / ``delay`` in ``pet.root``
  and a singles energy histogram (inline SVG), read with uproot.

Every preview function returns a list of plain dicts and never raises for a
missing or unreadable file: it returns a ``message`` item instead.
Images use a linear grey scale between the data minimum and maximum, which
are reported with the image.
"""

from __future__ import annotations

import base64
import json
import logging
import struct
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from .security import is_within

__all__ = [
    "decode_png_gray",
    "encode_png_gray",
    "histogram_svg",
    "list_files",
    "previews_for",
    "read_metaimage",
    "to_uint8",
]

log = logging.getLogger(__name__)

#: Longest side of a preview image (larger images are block-averaged).
MAX_PREVIEW_SIDE = 768
#: Files larger than this are not read for previews.
MAX_PREVIEW_BYTES = 512 * 1024 * 1024


# --------------------------------------------------------------------------
# PNG
# --------------------------------------------------------------------------


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def encode_png_gray(img: np.ndarray) -> bytes:
    """Encode a 2-D ``uint8`` array as an 8-bit greyscale PNG (filter 0)."""
    a = np.ascontiguousarray(img)
    if a.ndim != 2 or a.dtype != np.uint8:
        raise ValueError("expected a 2-D uint8 array")
    h, w = a.shape
    if h == 0 or w == 0:
        raise ValueError("empty image")
    raw = np.empty((h, w + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = a
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw.tobytes(), 6))
        + _chunk(b"IEND", b"")
    )


def decode_png_gray(data: bytes) -> np.ndarray:
    """Decode a PNG written by :func:`encode_png_gray` (tests; filter 0 only)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(data):
        (n,) = struct.unpack(">I", data[pos : pos + 4])
        tag = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + n]
        (crc,) = struct.unpack(">I", data[pos + 8 + n : pos + 12 + n])
        if zlib.crc32(tag + body) & 0xFFFFFFFF != crc:
            raise ValueError(f"bad CRC in {tag!r}")
        if tag == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", body[:10])
            if depth != 8 or ctype != 0:
                raise ValueError("only 8-bit greyscale")
        elif tag == b"IDAT":
            idat += body
        pos += 12 + n
    raw = np.frombuffer(zlib.decompress(idat), dtype=np.uint8).reshape(h, w + 1)
    if np.any(raw[:, 0] != 0):
        raise ValueError("only filter type 0")
    return raw[:, 1:].copy()


def to_uint8(arr: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Linear grey scale: min -> 0, max -> 255; returns (image, min, max)."""
    a = np.asarray(arr, dtype=np.float64)
    finite = np.isfinite(a)
    if not finite.any():
        return np.zeros(a.shape, dtype=np.uint8), float("nan"), float("nan")
    lo = float(a[finite].min())
    hi = float(a[finite].max())
    a = np.where(finite, a, lo)
    if hi > lo:
        img = np.clip(np.rint((a - lo) * (255.0 / (hi - lo))), 0, 255)
    else:
        img = np.zeros(a.shape)
    return img.astype(np.uint8), lo, hi


def downsample(
    arr: np.ndarray, max_side: int = MAX_PREVIEW_SIDE
) -> tuple[np.ndarray, int]:
    """Block-sum a 2-D array until both sides are <= ``max_side``.

    Sums (not means) keep sparse counts visible; NaN pixels count as 0.
    """
    a = np.asarray(arr, dtype=np.float64)
    f = 1
    while max(a.shape[0], a.shape[1]) // f > max_side:
        f += 1
    if f == 1:
        return a, 1
    h, w = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    a = np.nan_to_num(a[:h, :w]).reshape(h // f, f, w // f, f).sum(axis=(1, 3))
    return a, f


def _image_item(
    title: str, arr: np.ndarray, file: str, note: str = "", *, data_minmax: bool = True
) -> dict[str, Any]:
    full = np.asarray(arr)
    small, factor = downsample(full)
    img, lo, hi = to_uint8(small)
    dmin = float(np.nanmin(full)) if data_minmax and full.size else lo
    dmax = float(np.nanmax(full)) if data_minmax and full.size else hi
    png = encode_png_gray(img)
    notes = [note] if note else []
    if factor > 1:
        notes.append(
            f"displayed as sums of {factor} x {factor} blocks ({full.shape[1]} x "
            f"{full.shape[0]} pixels)"
        )
    return {
        "kind": "image",
        "title": title,
        "file": file,
        "png": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
        "width": int(img.shape[1]),
        "height": int(img.shape[0]),
        "shape": [int(x) for x in full.shape],
        "min": dmin,
        "max": dmax,
        "sum": float(np.nansum(full)),
        "display_min": lo,
        "display_max": hi,
        "block": factor,
        "note": "; ".join(notes),
    }


def _message(title: str, text: str, file: str | None = None) -> dict[str, Any]:
    return {"kind": "message", "title": title, "text": text, "file": file}


# --------------------------------------------------------------------------
# MetaImage
# --------------------------------------------------------------------------

_MET_TYPES = {
    "MET_CHAR": "i1",
    "MET_UCHAR": "u1",
    "MET_SHORT": "i2",
    "MET_USHORT": "u2",
    "MET_INT": "i4",
    "MET_UINT": "u4",
    "MET_LONG": "i4",
    "MET_ULONG": "u4",
    "MET_LONG_LONG": "i8",
    "MET_ULONG_LONG": "u8",
    "MET_FLOAT": "f4",
    "MET_DOUBLE": "f8",
}


def read_metaimage(path: str | Path) -> np.ndarray:
    """Read a single-channel ``.mha`` (LOCAL data) or ``.mhd`` + data file.

    Supports zlib ``CompressedData`` and both byte orders. Returns an array
    of shape ``DimSize`` reversed (``[z][y][x]``). An external data file
    must be in the same directory as the header.
    """
    p = Path(path)
    blob = p.read_bytes()
    header: dict[str, str] = {}
    pos = 0
    while True:
        nl = blob.find(b"\n", pos)
        if nl < 0:
            raise ValueError("MetaImage header without ElementDataFile")
        line = blob[pos:nl].decode("latin-1").strip()
        pos = nl + 1
        if "=" in line:
            k, v = (s.strip() for s in line.split("=", 1))
            header[k] = v
            if k == "ElementDataFile":
                break
    dims = [int(x) for x in header["DimSize"].split()]
    et = header.get("ElementType", "")
    if et not in _MET_TYPES:
        raise ValueError(f"unsupported ElementType {et!r}")
    if int(header.get("ElementNumberOfChannels", "1")) != 1:
        raise ValueError("multi-channel images are not supported")
    msb = header.get(
        "BinaryDataByteOrderMSB", header.get("ElementByteOrderMSB", "False")
    ).lower() in ("true", "1")
    dt = np.dtype(("<", ">")[msb] + _MET_TYPES[et])
    if header["ElementDataFile"] == "LOCAL":
        data = blob[pos:]
    else:
        ext = (p.parent / header["ElementDataFile"]).resolve()
        if not is_within(ext, p.parent.resolve()):
            raise ValueError("data file outside the image directory")
        data = ext.read_bytes()
    if header.get("CompressedData", "False").lower() in ("true", "1"):
        data = zlib.decompress(data)
    n = int(np.prod(dims))
    arr = np.frombuffer(data, dtype=dt, count=n)
    return arr.reshape(list(reversed(dims)))


# --------------------------------------------------------------------------
# SVG histogram
# --------------------------------------------------------------------------


def _fmt(x: float) -> str:
    if x == 0:
        return "0"
    if abs(x) >= 1e5 or abs(x) < 1e-2:
        return f"{x:.2e}"
    return f"{x:.4g}"


def histogram_svg(
    counts: np.ndarray,
    edges: np.ndarray,
    *,
    xlabel: str,
    ylabel: str = "entries",
    markers: tuple[float, ...] = (),
    width: int = 720,
    height: int = 280,
) -> str:
    """Inline SVG bar histogram (numbers only, no user text except labels)."""
    from html import escape

    c = np.asarray(counts, dtype=float)
    e = np.asarray(edges, dtype=float)
    ml, mr, mt, mb = 64, 14, 10, 44
    pw, ph = width - ml - mr, height - mt - mb
    x0, x1 = float(e[0]), float(e[-1])
    ymax = float(c.max()) if c.size and c.max() > 0 else 1.0

    def sx(x: float) -> float:
        return ml + (x - x0) / (x1 - x0) * pw

    def sy(y: float) -> float:
        return mt + ph - y / ymax * ph

    d = [f"M{sx(x0):.1f},{sy(0):.1f}"]
    for i, v in enumerate(c):
        d.append(f"L{sx(e[i]):.1f},{sy(v):.1f}L{sx(e[i + 1]):.1f},{sy(v):.1f}")
    d.append(f"L{sx(x1):.1f},{sy(0):.1f}Z")
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'class="hist" role="img" aria-label="{escape(xlabel)} histogram">',
        f'<path class="hist-bar" d="{"".join(d)}"/>',
        f'<line class="hist-axis" x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}"/>',
        f'<line class="hist-axis" x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}"/>',
    ]
    for k in range(6):
        xv = x0 + (x1 - x0) * k / 5
        parts.append(
            f'<text class="hist-text" x="{sx(xv):.1f}" y="{mt + ph + 18}" '
            f'text-anchor="middle">{_fmt(xv)}</text>'
        )
    for k in range(5):
        yv = ymax * k / 4
        parts.append(
            f'<text class="hist-text" x="{ml - 6}" y="{sy(yv) + 4:.1f}" '
            f'text-anchor="end">{_fmt(yv)}</text>'
        )
    for m in markers:
        if x0 <= m <= x1:
            parts.append(
                f'<line class="hist-marker" x1="{sx(m):.1f}" y1="{mt}" '
                f'x2="{sx(m):.1f}" y2="{mt + ph}"/>'
            )
    parts.append(
        f'<text class="hist-text" x="{ml + pw / 2:.1f}" y="{height - 6}" '
        f'text-anchor="middle">{escape(xlabel)}</text>'
    )
    parts.append(
        f'<text class="hist-text" x="14" y="{mt + ph / 2:.1f}" text-anchor="middle" '
        f'transform="rotate(-90 14 {mt + ph / 2:.1f})">{escape(ylabel)}</text>'
    )
    parts.append("</svg>")
    return "".join(parts)


# --------------------------------------------------------------------------
# per-modality previews
# --------------------------------------------------------------------------


def _manifest(out: Path) -> dict[str, Any]:
    try:
        return json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _guard(
    title: str, file: str, fn: Callable[[], list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    try:
        return fn()
    except Exception as exc:  # previews must never break the page
        log.info("preview %s failed: %s", file, exc)
        return [_message(title, f"cannot read {file}: {exc}", file)]


def _too_big(p: Path) -> bool:
    return p.stat().st_size > MAX_PREVIEW_BYTES


def spect_previews(out: Path) -> list[dict[str, Any]]:
    """Projection images of a SPECT output directory."""
    items: list[dict[str, Any]] = []
    from inveon.spect.constants import GATEMONITOR

    side = 72
    n_heads = int(GATEMONITOR["NUMBER_OF_HEAD"])
    crop = int(GATEMONITOR["MERGE_OUTPUT_DIM"])
    runs = sorted(
        out.glob("projection_run*.bin"),
        key=lambda p: int("".join(c for c in p.stem if c.isdigit()) or 0),
    )
    if not runs:
        items.append(
            _message(
                "ID-binned projections",
                "no projection_run*.bin in the output (no detector output, a dry "
                "run, or outputs.id_projection is off)",
            )
        )
    for p in runs[:4]:

        def one(p: Path = p) -> list[dict[str, Any]]:
            expected = n_heads * side * side * 2
            if p.stat().st_size != expected:
                raise ValueError(
                    f"size {p.stat().st_size} B, expected {expected} B (2 x 72 x 72 uint16)"
                )
            a = np.fromfile(p, dtype="<u2").reshape(n_heads, side, side)
            gap = np.full((side, 2), np.nan)
            row = np.concatenate([a[0].astype(float), gap, a[1].astype(float)], axis=1)
            return [
                _image_item(
                    f"{p.name}: head 1 | head 2",
                    row,
                    p.name,
                    "2 x 72 x 72 uint16, heads side by side",
                )
            ]

        items += _guard(p.name, p.name, one)
    if len(runs) > 4:
        items.append(
            _message("More projections", f"{len(runs) - 4} further run files not shown")
        )
    merged = out / "projection_merged.bin"
    if merged.is_file():

        def mer() -> list[dict[str, Any]]:
            per = crop * crop * 4
            size = merged.stat().st_size
            if size % (per * n_heads):
                raise ValueError(f"size {size} B is not a multiple of {per * n_heads}")
            views = size // (per * n_heads)
            a = np.fromfile(merged, dtype="<u4").reshape(n_heads, views, crop, crop)
            s = a.sum(axis=1).astype(float)
            gap = np.full((crop, 2), np.nan)
            return [
                _image_item(
                    "projection_merged.bin: head 1 | head 2 (sum of views)",
                    np.concatenate([s[0], gap, s[1]], axis=1),
                    merged.name,
                    f"{views} view(s) per head, {crop} x {crop} uint32 each",
                )
            ]

        items += _guard(merged.name, merged.name, mer)
    return items


def ct_previews(out: Path) -> list[dict[str, Any]]:
    """Projection images of a CT output directory."""
    items: list[dict[str, Any]] = []
    for base in ("ct_counts", "ct_energy_keV"):
        rebinned = sorted(out.glob(f"{base}_rebin*.mha"))
        cand = rebinned[0] if rebinned else out / f"{base}.mha"
        if not cand.is_file():
            items.append(
                _message(base, f"{base}.mha not found (dry run or failed run?)")
            )
            continue

        def one(p: Path = cand, base: str = base) -> list[dict[str, Any]]:
            if _too_big(p):
                raise ValueError("file too large for a preview")
            img = read_metaimage(p)
            two = img[0] if img.ndim == 3 else img
            label = (
                "counts per pixel (legacy semantics)"
                if base == "ct_counts"
                else "summed energy per pixel, keV (new quantity)"
            )
            return [_image_item(f"{p.name}: {label}", two, p.name)]

        items += _guard(cand.name, cand.name, one)
    raw = out / "output.raw"
    if raw.is_file():

        def toraw() -> list[dict[str, Any]]:
            m = _manifest(out)
            size = ((m.get("outputs") or {}).get("toraw") or {}).get("size")
            n = raw.stat().st_size // 4
            if not size:
                size = round(n**0.5)
            if int(size) ** 2 != n:
                raise ValueError(f"{n} int32 values is not {size} x {size}")
            a = np.fromfile(raw, dtype=">i4").reshape(int(size), int(size)).T
            return [
                _image_item(
                    "output.raw (toRaw adapter)",
                    a.astype(float),
                    raw.name,
                    "big-endian int32, x-major; shown y down",
                )
            ]

        items += _guard(raw.name, raw.name, toraw)
    return items


def pet_previews(out: Path) -> list[dict[str, Any]]:
    """Tree entry counts and a singles energy histogram of ``pet.root``."""
    f = out / "pet.root"
    if not f.is_file():
        return [_message("pet.root", "pet.root not found (dry run or failed run?)")]

    def go() -> list[dict[str, Any]]:
        import uproot

        items: list[dict[str, Any]] = []
        with uproot.open(f) as rf:
            keys = {k.split(";")[0] for k in rf}
            counts = {
                t: int(rf[t].num_entries)
                for t in ("Singles", "Coincidences", "delay", "finalCoinc")
                if t in keys
            }
            items.append(
                {
                    "kind": "counts",
                    "title": "pet.root entries",
                    "counts": counts,
                    "file": f.name,
                }
            )
            if "Singles" in keys and counts.get("Singles", 0) > 0:
                e_kev = (
                    np.asarray(rf["Singles"]["energy"].array(library="np"), dtype=float)
                    * 1000.0
                )
                win = (
                    ((_manifest(out).get("config") or {}).get("pet") or {})
                    .get("digitizer", {})
                    .get("energy_window_keV")
                )
                hi = max(800.0, float(np.max(e_kev)) * 1.02)
                c, edges = np.histogram(e_kev, bins=100, range=(0.0, hi))
                items.append(
                    {
                        "kind": "svg",
                        "wide": True,
                        "title": "Singles energy",
                        "file": f.name,
                        "svg": histogram_svg(
                            c,
                            edges,
                            xlabel="energy (keV)",
                            markers=tuple(float(x) for x in win) if win else (),
                        ),
                        "note": f"{e_kev.size} singles, 100 bins"
                        + ("; dashed lines: energy window" if win else ""),
                    }
                )
        return items

    return _guard("pet.root", f.name, go)


def previews_for(modality: str, out_dir: str | Path) -> list[dict[str, Any]]:
    """Preview items of one run output directory."""
    out = Path(out_dir)
    if not out.is_dir():
        return [_message("Outputs", "the output directory does not exist (yet)")]
    fn = {"pet": pet_previews, "spect": spect_previews, "ct": ct_previews}.get(modality)
    if fn is None:
        return [_message("Previews", f"no previews for modality {modality!r}")]
    return _guard("Previews", str(out), lambda: fn(out))


def list_files(root: str | Path, limit: int = 2000) -> list[dict[str, Any]]:
    """Regular files under ``root`` (relative POSIX path, size), no symlinks out."""
    base = Path(root).resolve()
    out: list[dict[str, Any]] = []
    if not base.is_dir():
        return out
    for p in sorted(base.rglob("*")):
        if len(out) >= limit:
            break
        try:
            if not p.is_file() or not is_within(p.resolve(), base):
                continue
            out.append(
                {"path": p.relative_to(base).as_posix(), "size": p.stat().st_size}
            )
        except OSError:
            continue
    return out
