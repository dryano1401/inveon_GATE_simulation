# ruff: noqa: N803 -- physical unit names (keV, Bq, MeV) keep their conventional case
"""CT projection images and the legacy ``toRaw`` adapter (CT-5, CT-8).

Two separately named images are produced from the singles, never mixed:

* **counts** (``ct_counts``, reference, legacy semantics): number of singles
  per legacy pixel. The legacy detector response is photon counting above
  10 keV of summed deposited energy per event, and the legacy
  post-processing ``toRaw`` counts events too.
* **summed energy** (``ct_energy_keV``, new, *not* a legacy quantity): sum of
  the single energies (keV) per pixel.

Images are ``(ny, nx)`` arrays, row ``iy``, column ``ix`` (``pixelID = ix +
nx*iy``), i.e. image x along world X and image y along world Y, seen from
the source (beam along +Z). :func:`rebin` sums ``f x f`` blocks for display.

``toRaw`` (``UTILITY/CT_EXTRACTER/toRaw.cpp``), read line by line:

* arguments ``filename binsize maxsize`` (``int``, ``atoi``), :29-30;
* image side ``xsize = ysize = maxsize*binsize*2 + 1``, ``half = xsize/2``
  (integer division), :33-36;
* input: whitespace-separated ``float`` pairs ``globalX globalY``
  (``fscanf("%f %f\\n")``), :57;
* bin ``(int)(globalX*binsize + half)`` -- single-precision arithmetic, C
  truncation toward zero, **no range check** (out-of-range positions write
  outside the array: undefined behaviour), :58-59, 65;
* ``array[iY][iX]++``;
* output ``output.raw``: ``QDataStream`` (default byte order **big-endian**,
  ``int`` → 32-bit), written as ``for i < ysize: for j < xsize: out <<
  array[j][i]`` (:69-72), i.e. **x-major** (the transposed image in C
  order);
* the ``new int[]`` rows are not initialised (undefined; assumed zero here).

The shipped ``AnalyzeCT`` converter that should write ``position.txt`` is a
stub (it opens the ROOT file and exits), so which coordinates were fed to
``toRaw`` is not recorded; the adapter takes the singles' world X/Y in mm
(:func:`write_position_txt`). Positions whose bin falls outside the image
are dropped and counted (legacy: undefined behaviour).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .detector import PixelGrid

__all__ = [
    "COUNTS_NAME",
    "ENERGY_NAME",
    "ToRawResult",
    "counts_image",
    "energy_image",
    "rebin",
    "toraw_histogram",
    "write_position_txt",
    "write_toraw",
]

COUNTS_NAME = "ct_counts"
ENERGY_NAME = "ct_energy_keV"


def counts_image(pixel_id: ArrayLike, grid: PixelGrid) -> NDArray[np.uint32]:
    """Per-pixel counts of singles, shape ``(ny, nx)``, uint32."""
    p = np.asarray(pixel_id, dtype=np.int64)
    if p.size and (p.min() < 0 or p.max() >= grid.n_pixels):
        raise ValueError("pixel ID outside the array")
    c = np.bincount(p, minlength=grid.n_pixels)
    return c.astype(np.uint32).reshape(grid.ny, grid.nx)


def energy_image(
    pixel_id: ArrayLike, energy_keV: ArrayLike, grid: PixelGrid
) -> NDArray[np.float64]:
    """Per-pixel summed single energy in keV, shape ``(ny, nx)``, float64."""
    p = np.asarray(pixel_id, dtype=np.int64)
    e = np.asarray(energy_keV, dtype=float)
    if p.size and (p.min() < 0 or p.max() >= grid.n_pixels):
        raise ValueError("pixel ID outside the array")
    img = np.bincount(p, weights=e, minlength=grid.n_pixels)  # int64 if p is empty
    return img.astype(np.float64).reshape(grid.ny, grid.nx)


def rebin(image: NDArray, factor: int) -> NDArray:
    """Sum ``factor x factor`` blocks; trailing rows/columns that do not fill
    a block are dropped (3072 x 2048 and 4096 x 4096 are divisible by any
    power of two up to 1024 / 4096)."""
    if factor < 1:
        raise ValueError("factor must be >= 1")
    if factor == 1:
        return image.copy()
    ny, nx = image.shape
    a = image[: ny - ny % factor, : nx - nx % factor]
    acc = np.float64 if np.issubdtype(image.dtype, np.floating) else np.uint64
    return a.reshape(ny // factor, factor, nx // factor, factor).sum(
        axis=(1, 3), dtype=acc
    )


@dataclass
class ToRawResult:
    """``toRaw`` emulation result."""

    array: NDArray[np.int32]  # [iY][iX] as in toRaw.cpp
    size: int
    half: int
    dropped: int


def toraw_histogram(
    x_mm: ArrayLike, y_mm: ArrayLike, binsize: int, maxsize: int
) -> ToRawResult:
    """Exact ``toRaw.cpp`` binning (float32 arithmetic, truncation toward 0)."""
    size = maxsize * binsize * 2 + 1
    half = size // 2
    x = np.asarray(x_mm, dtype=np.float32)
    y = np.asarray(y_mm, dtype=np.float32)
    fx = x * np.float32(binsize) + np.float32(half)
    fy = y * np.float32(binsize) + np.float32(half)
    ix = np.trunc(fx).astype(np.int64)
    iy = np.trunc(fy).astype(np.int64)
    ok = (ix >= 0) & (ix < size) & (iy >= 0) & (iy < size)
    arr = np.zeros((size, size), dtype=np.int64)
    np.add.at(arr, (iy[ok], ix[ok]), 1)
    return ToRawResult(arr.astype(np.int32), size, half, int((~ok).sum()))


def write_toraw(path: str | Path, result: ToRawResult) -> Path:
    """Write ``output.raw`` exactly as ``toRaw`` does (big-endian int32, x-major)."""
    p = Path(path)
    p.write_bytes(np.ascontiguousarray(result.array.T).astype(">i4").tobytes())
    return p


def write_position_txt(path: str | Path, x_mm: ArrayLike, y_mm: ArrayLike) -> Path:
    """``position.txt`` input of ``toRaw``: one ``"%f %f"`` pair per line."""
    p = Path(path)
    xy = np.stack(
        [np.asarray(x_mm, dtype=float), np.asarray(y_mm, dtype=float)], axis=1
    )
    np.savetxt(p, xy, fmt="%f %f")
    return p
