"""GATE ASCII voxel images and MetaImage conversion (specification PET-5, T-VOX).

Legacy GATE ASCII image format (``*.raw.gate``, ``*_gate.raw``)::

    nx ny nz
    dx dy dz          # voxel size in mm
    v v v v ...       # nx*ny*nz integers, x fastest, then y, then z

The reader returns a numpy array of shape ``(nz, ny, nx)`` (C order, so that
``array[k, j, i]`` is voxel ``(i, j, k)``), which is also the axis order of
``itk.image_from_array``. Files of 412 x 412 x 468 voxels (159 MB of text)
are parsed by numpy's C text parser in a few seconds.

MetaImage output is written with ITK (``.mhd`` header + ``.raw`` data). The
origin is the centre of the first voxel, chosen so that the *image centre*
lies at a requested position (default: origin of the coordinate system):
``origin = centre - (n - 1) / 2 * spacing``. The legacy macros place these
images centred (``regularMatrix``/voxelised sources with corner
``-n*spacing/2``), see the specification PET-5.
"""

from __future__ import annotations

import logging
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

__all__ = [
    "AsciiVoxelImage",
    "ascii_to_metaimage",
    "image_origin_for_centre",
    "label_to_material_list",
    "read_gate_ascii_image",
    "read_label_material_table",
    "write_gate_ascii_image",
    "write_metaimage",
]

log = logging.getLogger(__name__)


@dataclass
class AsciiVoxelImage:
    """A GATE ASCII voxel image.

    ``data`` has shape ``(nz, ny, nx)``; ``spacing_mm`` is ``(dx, dy, dz)``.
    """

    data: NDArray[np.integer]
    spacing_mm: tuple[float, float, float]

    @property
    def shape_xyz(self) -> tuple[int, int, int]:
        """``(nx, ny, nz)``."""
        nz, ny, nx = self.data.shape
        return nx, ny, nz

    @property
    def extent_mm(self) -> tuple[float, float, float]:
        """Physical size ``n * spacing`` along x, y, z."""
        return tuple(
            n * d for n, d in zip(self.shape_xyz, self.spacing_mm, strict=True)
        )  # type: ignore[return-value]

    def value_histogram(self) -> dict[int, int]:
        """``{value: voxel count}`` for all values present."""
        values, counts = np.unique(self.data, return_counts=True)
        return {int(v): int(c) for v, c in zip(values, counts, strict=True)}


def _smallest_dtype(minimum: int, maximum: int) -> np.dtype:
    for dt in (np.uint8, np.uint16, np.int16, np.int32):
        info = np.iinfo(dt)
        if info.min <= minimum and maximum <= info.max:
            return np.dtype(dt)
    raise ValueError(f"voxel values [{minimum}, {maximum}] do not fit in int32")


def read_gate_ascii_image(path: str | Path) -> AsciiVoxelImage:
    """Read a GATE ASCII voxel image.

    Raises ``ValueError`` if the header is malformed, a value is not an
    integer, or the number of values differs from ``nx*ny*nz``. Values are
    returned in the smallest of uint8/uint16/int16/int32 that holds them.
    """
    p = Path(path)
    with p.open("rb") as fh:
        line1 = fh.readline().split()
        line2 = fh.readline().split()
        body = fh.read()
    try:
        nx, ny, nz = (int(v) for v in line1)
        spacing = tuple(float(v) for v in line2)
    except ValueError as exc:
        raise ValueError(f"{p}: malformed header") from exc
    if len(spacing) != 3 or min(nx, ny, nz) < 1 or min(spacing) <= 0:
        raise ValueError(f"{p}: malformed header {line1!r} {line2!r}")
    n = nx * ny * nz
    if b"." in body or b"e" in body or b"E" in body:
        raise ValueError(f"{p}: voxel values must be integers")
    with warnings.catch_warnings():
        # numpy signals unparsable trailing text with a DeprecationWarning
        warnings.simplefilter("error")
        try:
            flat = np.fromstring(body, dtype=np.int64, sep=" ")  # C parser, fast
        except (ValueError, DeprecationWarning) as exc:
            raise ValueError(f"{p}: cannot parse voxel values: {exc}") from exc
    if flat.size != n:
        raise ValueError(
            f"{p}: expected {n} values ({nx}x{ny}x{nz}), found {flat.size}"
        )
    dt = _smallest_dtype(int(flat.min()), int(flat.max()))
    data = flat.astype(dt).reshape(nz, ny, nx)
    log.info("read %s: %dx%dx%d voxels, spacing %s mm", p, nx, ny, nz, spacing)
    return AsciiVoxelImage(data=data, spacing_mm=spacing)  # type: ignore[arg-type]


def write_gate_ascii_image(
    path: str | Path, data: ArrayLike, spacing_mm: ArrayLike, values_per_line: int = 0
) -> Path:
    """Write ``data`` (shape ``(nz, ny, nx)``, integers) as a GATE ASCII image.

    ``values_per_line=0`` writes all values on one line (as the legacy files
    do); otherwise wraps lines. Intended for tests and small images.
    """
    a = np.asarray(data)
    if a.ndim != 3 or not np.issubdtype(a.dtype, np.integer):
        raise ValueError("data must be a 3-D integer array (nz, ny, nx)")
    nz, ny, nx = a.shape
    sp = [float(v) for v in np.asarray(spacing_mm, dtype=float).reshape(3)]
    flat = a.ravel(order="C")
    p = Path(path)
    with p.open("w", encoding="ascii", newline="\n") as fh:
        fh.write(f"{nx} {ny} {nz}\n")
        fh.write(" ".join(repr(v) for v in sp) + "\n")
        if values_per_line and values_per_line > 0:
            for i in range(0, flat.size, values_per_line):
                fh.write(
                    " ".join(map(str, flat[i : i + values_per_line].tolist())) + "\n"
                )
        else:
            fh.write(" ".join(map(str, flat.tolist())) + "\n")
    return p


def image_origin_for_centre(
    shape_xyz: ArrayLike, spacing_mm: ArrayLike, centre_mm: ArrayLike = (0.0, 0.0, 0.0)
) -> tuple[float, float, float]:
    """ITK origin (centre of voxel 0) placing the image centre at ``centre_mm``."""
    n = np.asarray(shape_xyz, dtype=float).reshape(3)
    s = np.asarray(spacing_mm, dtype=float).reshape(3)
    c = np.asarray(centre_mm, dtype=float).reshape(3)
    return tuple(float(v) for v in c - 0.5 * (n - 1.0) * s)  # type: ignore[return-value]


def write_metaimage(
    path: str | Path,
    data: ArrayLike,
    spacing_mm: ArrayLike,
    centre_mm: ArrayLike = (0.0, 0.0, 0.0),
    compression: bool = False,
) -> Path:
    """Write a ``(nz, ny, nx)`` array as MetaImage with ITK.

    ``path`` must end in ``.mhd`` (header + ``.raw``) or ``.mha``. Spacing
    and origin are set so the image centre is at ``centre_mm``; the direction
    matrix is the identity.
    """
    import itk

    p = Path(path)
    if p.suffix not in (".mhd", ".mha"):
        raise ValueError("MetaImage path must end in .mhd or .mha")
    a = np.ascontiguousarray(np.asarray(data))
    if a.ndim != 3:
        raise ValueError("data must be 3-D (nz, ny, nx)")
    img = itk.image_from_array(a)
    nz, ny, nx = a.shape
    spacing = [float(v) for v in np.asarray(spacing_mm, dtype=float).reshape(3)]
    img.SetSpacing(spacing)
    img.SetOrigin(image_origin_for_centre((nx, ny, nz), spacing, centre_mm))
    p.parent.mkdir(parents=True, exist_ok=True)
    itk.imwrite(img, str(p), compression=compression)
    log.info("wrote %s (%dx%dx%d, %s)", p, nx, ny, nz, a.dtype)
    return p


def ascii_to_metaimage(
    ascii_path: str | Path,
    mhd_path: str | Path,
    centre_mm: ArrayLike = (0.0, 0.0, 0.0),
) -> dict[str, Any]:
    """Convert a GATE ASCII image to MetaImage losslessly.

    Returns a summary (shape, spacing, origin, value histogram, sum of
    values) that callers can store and that tests compare with the input.
    """
    img = read_gate_ascii_image(ascii_path)
    out = write_metaimage(mhd_path, img.data, img.spacing_mm, centre_mm)
    return {
        "input": str(Path(ascii_path)),
        "output": str(out),
        "shape_xyz": list(img.shape_xyz),
        "spacing_mm": list(img.spacing_mm),
        "origin_mm": list(
            image_origin_for_centre(img.shape_xyz, img.spacing_mm, centre_mm)
        ),
        "centre_mm": [float(v) for v in np.asarray(centre_mm, dtype=float).reshape(3)],
        "dtype": str(img.data.dtype),
        "histogram": img.value_histogram(),
        "sum": int(img.data.sum(dtype=np.int64)),
    }


def read_label_material_table(path: str | Path) -> dict[int, str]:
    """Read a GATE ``.map`` label table (e.g. ``eppen.map``).

    Format: first line = number of entries, then ``label material ...`` per
    line (extra columns such as visibility and colour are ignored).
    Returns ``{label: material}``.
    """
    p = Path(path)
    lines = [
        ln.split() for ln in p.read_text(encoding="latin-1").splitlines() if ln.strip()
    ]
    if not lines:
        raise ValueError(f"{p}: empty label table")
    try:
        n = int(lines[0][0])
    except ValueError as exc:
        raise ValueError(f"{p}: first line must be the number of entries") from exc
    entries = lines[1:]
    if len(entries) != n:
        raise ValueError(f"{p}: header says {n} entries, found {len(entries)}")
    table: dict[int, str] = {}
    for parts in entries:
        if len(parts) < 2:
            raise ValueError(f"{p}: bad entry {' '.join(parts)!r}")
        label = int(parts[0])
        if label in table:
            raise ValueError(f"{p}: duplicate label {label}")
        table[label] = parts[1]
    return table


def label_to_material_list(table: Mapping[int, str]) -> list[list[Any]]:
    """Convert ``{label: material}`` to opengate ``ImageVolume.voxel_materials``.

    opengate expects ``[[min, max, material], ...]`` with ``min <= value < max``;
    each integer label ``l`` becomes ``[l, l + 1, material]``.
    """
    return [[int(k), int(k) + 1, str(v)] for k, v in sorted(table.items())]
