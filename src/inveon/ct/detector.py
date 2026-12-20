"""CT pixel grid: position -> legacy pixel index (CT-1, D-007, T-CT-BIN).

Legacy (``125MMCTScanner.mac:46-60``, ``165MMCTScanner.mac:46-60``): a
0.033 x 0.033 x 1 mm Silicon ``pixel`` repeated by ``cubicArray`` 3072 x 2048
(4096 x 4096) with repeat vector (0.033, 0.033, 0) mm, ``autoCenter true``,
inside ``cluster``. GATE cubicArray [v7.0 proxy, SH-3]: copy number
``n = ix + nx*(iy + ny*iz)`` (here ``iz = 0``) at
``((ix - (nx-1)/2) * px, (iy - (ny-1)/2) * py, 0)`` in the cluster frame.
The CTscanner system output ``pixelID`` is that copy number
(``GateCTScannerSystem.cc``: components module, cluster_0, pixel_0;
``SetOutputIDName("pixelID", 3)``).

The port does not place 6.3 M (16.8 M) volumes. One Silicon volume stands
for the array and hits are binned here by their position in the
**cluster frame** (= detector frame: the module, cluster and pixel array are
all centred, unrotated, in ``CTscanner``; the cluster frame is the world
frame shifted by the ``CTscanner`` translation).

Binning rule: ``ix = floor((x - x0) / px + nx / 2)``. Because the pixel box
equals the pitch (no gaps), every point of the array belongs to exactly one
pixel; a point exactly on a shared pixel face is assigned to the pixel with
the larger index (a measure-zero set; Geant4 itself assigns surface points by
navigation history).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .config import DetectorConfig

__all__ = ["PixelGrid", "pixel_grid_from_config", "sensitive_fraction"]


@dataclass(frozen=True)
class PixelGrid:
    """Legacy pixel array geometry in the detector (cluster) frame, mm."""

    nx: int
    ny: int
    pitch_x_mm: float
    pitch_y_mm: float
    centre_mm: tuple[float, float] = (0.0, 0.0)

    @property
    def n_pixels(self) -> int:
        return self.nx * self.ny

    @property
    def half_extent_mm(self) -> tuple[float, float]:
        """Half side lengths of the full array (``n * pitch / 2``)."""
        return (0.5 * self.nx * self.pitch_x_mm, 0.5 * self.ny * self.pitch_y_mm)

    # ---------------------------------------------------------- ids
    def pixel_id(self, ix: ArrayLike, iy: ArrayLike) -> NDArray[np.int64]:
        """Legacy pixelID = cubicArray copy number ``ix + nx * iy``."""
        return np.asarray(ix, dtype=np.int64) + self.nx * np.asarray(iy, dtype=np.int64)

    def ix_iy(self, pixel_id: ArrayLike) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
        p = np.asarray(pixel_id, dtype=np.int64)
        return p % self.nx, p // self.nx

    # ---------------------------------------------------------- centres
    def centres_x(self) -> NDArray[np.float64]:
        """x of pixel centres, index ix (cubicArray auto-centre)."""
        return (
            np.arange(self.nx) - 0.5 * (self.nx - 1)
        ) * self.pitch_x_mm + self.centre_mm[0]

    def centres_y(self) -> NDArray[np.float64]:
        return (
            np.arange(self.ny) - 0.5 * (self.ny - 1)
        ) * self.pitch_y_mm + self.centre_mm[1]

    def centre_of(self, pixel_id: ArrayLike) -> NDArray[np.float64]:
        """``(N, 2)`` centres of the given pixel IDs."""
        ix, iy = self.ix_iy(pixel_id)
        return np.stack([self.centres_x()[ix], self.centres_y()[iy]], axis=-1)

    # ---------------------------------------------------------- binning
    def locate(
        self, x_mm: ArrayLike, y_mm: ArrayLike
    ) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.bool_]]:
        """``(ix, iy, inside)`` for detector-frame positions."""
        x = np.asarray(x_mm, dtype=float)
        y = np.asarray(y_mm, dtype=float)
        fx = (x - self.centre_mm[0]) / self.pitch_x_mm + 0.5 * self.nx
        fy = (y - self.centre_mm[1]) / self.pitch_y_mm + 0.5 * self.ny
        ix = np.floor(fx).astype(np.int64)
        iy = np.floor(fy).astype(np.int64)
        inside = (ix >= 0) & (ix < self.nx) & (iy >= 0) & (iy < self.ny)
        return ix, iy, inside

    def bin_positions(self, x_mm: ArrayLike, y_mm: ArrayLike) -> NDArray[np.int64]:
        """Legacy pixelID for each position; -1 outside the array."""
        ix, iy, inside = self.locate(x_mm, y_mm)
        return np.where(inside, self.pixel_id(ix, iy), -1)

    def edges_x(self) -> NDArray[np.float64]:
        return (
            np.arange(self.nx + 1) - 0.5 * self.nx
        ) * self.pitch_x_mm + self.centre_mm[0]

    def edges_y(self) -> NDArray[np.float64]:
        return (
            np.arange(self.ny + 1) - 0.5 * self.ny
        ) * self.pitch_y_mm + self.centre_mm[1]


def pixel_grid_from_config(det: DetectorConfig) -> PixelGrid:
    """Pixel grid of the configured detector (125 mm or 165 mm)."""
    nx, ny, _ = det.pixel_repeat
    if (
        det.pixel_size_mm[0] != det.pixel_pitch_mm[0]
        or det.pixel_size_mm[1] != det.pixel_pitch_mm[1]
    ):
        raise ValueError(
            "pixel box size differs from the repeat pitch; binning would need gaps"
        )
    return PixelGrid(nx, ny, det.pixel_pitch_mm[0], det.pixel_pitch_mm[1])


def sensitive_fraction(
    grid: PixelGrid, sensitive_half_mm: tuple[float, float]
) -> NDArray:
    """Fraction of each pixel's face inside a centred sensitive rectangle.

    Shape ``(ny, nx)``. For ``extent: as_written`` the sensitive rectangle is
    the ``cluster`` footprint (F-CT1): for the 125 mm detector the 306 x 204
    central pixels are fully sensitive, the next ring is cut (0.6 of the
    pitch in x, 0.4 in y) and everything else is 0.
    """
    hx, hy = sensitive_half_mm
    ex, ey = grid.edges_x(), grid.edges_y()
    fx = (
        np.clip(np.minimum(ex[1:], hx) - np.maximum(ex[:-1], -hx), 0, None)
        / grid.pitch_x_mm
    )
    fy = (
        np.clip(np.minimum(ey[1:], hy) - np.maximum(ey[:-1], -hy), 0, None)
        / grid.pitch_y_mm
    )
    return np.outer(fy, fx)
