"""SPECT projections (SP-7a, SP-7 merge, SP-7b).

SP-7a — ID-binned reference projection (GateMonitor ``convert``,
``UTILITY/GATEMONITOR/mainwindow.cpp:439-534``): per run, counts of singles
in ``data[head][crystalID][pixelID // 24][pixelID % 24]`` (``quint16``,
incremented, so it wraps modulo 65536 — reproduced and flagged), written per
head as crystals 0-2, 3-5, 6-8, i.e. ``row = 24*(crystalID//3) +
pixelID//24`` and ``col = 24*(crystalID%3) + pixelID%24``; head 0 then head
1; little-endian (``setByteOrder(LittleEndian)``, :455). File = 2 × 72 × 72
``<u2``.

SP-7 merge (``mergeProjectionToInveon``, mainwindow.cpp:708-848): each view
file is read as 72 × 72 ``<u2`` (head 0) and rows/cols ``< 2`` or ``>= 70``
are dropped (68 × 68), written as ``<u4``; all views of head 0, then (second
pass, skipping the first 72 × 72 of each file) all views of head 1. The
statistics file ``<output>.stat`` contains, with no separator between label
and number (QTextStream ``<<``): ``Total events seen by Detector 1<total>``,
``<n> projections from Detector 1``, one sum per view, and the same for
Detector 2.

SP-7b — position-binned projection (``/gate/output/projection``): binning
per ``GateProjectionSet::Fill`` [v7.0 proxy, GateProjectionSet.cc:235-260]:
``bin = floor((u - low_edge) / size)``, ``low_edge = -N*size/2``, image
index ``binX + binY*Nx``, ``uint16`` saturating at 65535; plane YZ uses
coordinates (y, z). Legacy GATE v7.0 bins ``GetLocalPos()`` — the position in
the *pixel* frame (``GateToProjectionSet.cc:349-356``) — which for the
pixelated Inveon detector puts all counts in the central bins (``frame:
pixel_local``, reproduced for reference). The default ``frame: head`` bins
the head-frame position, as opengate's ``DigitizerProjectionActor`` does and
as SP-7b intends; this is a *semantic change* documented in the handoff. The
README states the v6.1 spatial blurring was buggy, which is why the
reference projection is SP-7a (D-012).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from .constants import GATEMONITOR
from .ids import IMAGE_SIDE, row_col

__all__ = [
    "decode_projection_file",
    "id_projection",
    "interfile_projection",
    "merge_projections",
    "read_id_projection",
    "write_id_projection",
    "write_interfile",
]

_N_HEAD = GATEMONITOR["NUMBER_OF_HEAD"]
_IN = GATEMONITOR["MERGE_INPUT_DIM"]
_OUT = GATEMONITOR["MERGE_OUTPUT_DIM"]


def id_projection(
    head: NDArray[Any],
    crystal: NDArray[Any],
    pixel: NDArray[Any],
    n_heads: int = _N_HEAD,
) -> tuple[NDArray[np.uint16], bool]:
    """GateMonitor ``convert`` image ``(n_heads, 72, 72)`` uint16 + wrap flag.

    Returns ``(image, wrapped)``; ``wrapped`` is true if any bin exceeded
    65535 and wrapped as the legacy ``quint16`` counter does.
    """
    h = np.asarray(head, dtype=np.int64)
    if len(h) and (h.min() < 0 or h.max() >= n_heads):
        raise ValueError("headID out of range")
    row, col = row_col(crystal, pixel)
    counts = np.zeros((n_heads, IMAGE_SIDE, IMAGE_SIDE), dtype=np.int64)
    np.add.at(counts, (h, row, col), 1)
    wrapped = bool(np.any(counts > np.iinfo(np.uint16).max))
    return (counts % 65536).astype(np.uint16), wrapped


def write_id_projection(path: str | Path, image: NDArray[np.uint16]) -> Path:
    """Write a ``convert`` file: heads in order, row-major, ``<u2``."""
    p = Path(path)
    np.asarray(image, dtype="<u2").tofile(p)
    return p


def read_id_projection(path: str | Path, n_heads: int = _N_HEAD) -> NDArray[np.uint16]:
    """Read a ``convert`` file written by :func:`write_id_projection`."""
    return decode_projection_file(path, "<u2", n_heads)


def decode_projection_file(
    path: str | Path, dtype: str, n_heads: int = _N_HEAD, side: int = IMAGE_SIDE
) -> NDArray[Any]:
    """Decode a raw GateMonitor-style projection as ``(n_heads, side, side)``.

    ``dtype`` is a numpy dtype string, e.g. ``"<u2"`` (the shipped
    ``convert``) or ``">u4"`` (the archive's stray ``%1.projection``,
    INVENTORY §7).
    """
    a = np.fromfile(Path(path), dtype=np.dtype(dtype))
    if a.size != n_heads * side * side:
        raise ValueError(
            f"{path}: {a.size} values of {dtype} do not form {n_heads}x{side}x{side}"
        )
    return a.reshape(n_heads, side, side)


def merge_projections(
    views: Sequence[NDArray[Any] | str | Path],
    output: str | Path,
) -> tuple[Path, Path]:
    """GateMonitor ``mergeProjectionToInveon``; returns (data file, stat file).

    ``views`` are per-view 2 × 72 × 72 images (or ``convert`` files).
    """
    imgs = [
        read_id_projection(v) if isinstance(v, (str, Path)) else np.asarray(v)
        for v in views
    ]
    d = (_IN - _OUT) // 2
    out = Path(output)
    sums: list[list[int]] = [[], []]
    with out.open("wb") as f:
        for head in (0, 1):
            for img in imgs:
                crop = img[head, d : _IN - d, d : _IN - d].astype("<u4")
                f.write(crop.tobytes(order="C"))
                sums[head].append(int(crop.sum(dtype=np.uint64)))
    stat = Path(f"{out}.stat")
    lines = []
    for head in (0, 1):
        det = head + 1
        lines.append(f"Total events seen by Detector {det}{int(sum(sums[head]))}")
        lines.append(f"{len(sums[head])} projections from Detector {det}")
        lines.extend(str(s) for s in sums[head])
    stat.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out, stat


def interfile_projection(
    head: NDArray[Any],
    u: NDArray[np.float64],
    v: NDArray[np.float64],
    pixel_number: tuple[int, int],
    pixel_size_mm: tuple[float, float],
    n_heads: int,
) -> NDArray[np.uint16]:
    """``GateProjectionSet::Fill`` binning of (u, v) per head, uint16 saturating.

    ``u, v`` are the plane coordinates (y, z for plane YZ) in the chosen
    frame. Returns ``(n_heads, Ny, Nx)``.
    """
    nx, ny = pixel_number
    sx, sy = pixel_size_mm
    bx = np.floor((np.asarray(u) + 0.5 * nx * sx) / sx).astype(np.int64)
    by = np.floor((np.asarray(v) + 0.5 * ny * sy) / sy).astype(np.int64)
    h = np.asarray(head, dtype=np.int64)
    ok = (bx >= 0) & (bx < nx) & (by >= 0) & (by < ny)
    counts = np.zeros((n_heads, ny, nx), dtype=np.int64)
    np.add.at(counts, (h[ok], by[ok], bx[ok]), 1)
    return np.minimum(counts, np.iinfo(np.uint16).max).astype(np.uint16)


def write_interfile(
    path_hdr: str | Path,
    images: NDArray[np.uint16],
    *,
    pixel_size_mm: tuple[float, float],
    n_heads: int,
    n_projections: int,
    time_per_projection_s: float,
    extent_of_rotation_deg: float,
    window_kev: tuple[float, float] | None,
    rotation_direction: str,
) -> tuple[Path, Path]:
    """Minimal Interfile 3.3 header + raw ``.sin`` (``<u2``, LITTLEENDIAN).

    ``images`` has shape ``(n_projections * n_heads, Ny, Nx)`` ordered as GATE
    writes them (per run, head 0 then head 1). The key set follows the GATE
    v6 header layout seen in the archive (``SPECT/mac/YourProjection.hdr``).
    """
    hdr = Path(path_hdr)
    sin = hdr.with_suffix(".sin")
    np.asarray(images, dtype="<u2").tofile(sin)
    ny, nx = images.shape[-2:]
    lo, hi = window_kev if window_kev else (0.0, 0.0)
    keys = [
        "!INTERFILE :=",
        "!imaging modality := nucmed",
        "!version of keys := 3.3",
        ";",
        "!GENERAL DATA :=",
        "data description := inveon SPECT port (position-binned projection)",
        "!data starting block := 0",
        f"!name of data file := {sin.name}",
        ";",
        "!GENERAL IMAGE DATA :=",
        "!type of data := TOMOGRAPHIC",
        f"!total number of images := {images.shape[0]}",
        "imagedata byte order := LITTLEENDIAN",
        "number of energy windows := 1",
        ";",
        "energy window [1] := Singles",
        f"energy window lower level [1] := {lo:g}",
        f"energy window upper level [1] := {hi:g}",
        ";",
        "!SPECT STUDY (general) :=",
        f"number of detector heads := {n_heads}",
        ";",
        f"!number of images/energy window := {images.shape[0]}",
        "!process status := Acquired",
        f"!matrix size [1] := {nx}",
        f"!matrix size [2] := {ny}",
        "!number format := unsigned integer",
        "!number of bytes per pixel := 2",
        f"scaling factor (mm/pixel) [1] := {pixel_size_mm[0]:g}",
        f"scaling factor (mm/pixel) [2] := {pixel_size_mm[1]:g}",
        f"!number of projections := {n_projections}",
        f"!extent of rotation := {extent_of_rotation_deg:g}",
        f"!time per projection (sec) := {time_per_projection_s:g}",
        f"study duration (sec) := {time_per_projection_s * n_projections:g}",
        f"!maximum pixel count := {int(images.max()) if images.size else 0}",
        ";",
        "!SPECT STUDY (acquired data) :=",
        f"!direction of rotation := {rotation_direction}",
        "start angle := 0",
        "first projection angle in data set := 0",
        "acquisition mode := stepped",
        "orbit := Circular",
        "!END OF INTERFILE :=",
    ]
    hdr.write_text("\n".join(keys) + "\n", encoding="utf-8")
    return hdr, sin
