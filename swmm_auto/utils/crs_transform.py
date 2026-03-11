"""CRS coordinate transform utility - EPSG:5181 <-> EPSG:5186"""
import numpy as np
from swmm_auto.config import DEM_Y_OFFSET


def epsg5181_to_5186(x: float, y: float) -> tuple[float, float]:
    """Convert EPSG:5181 to EPSG:5186 (Y + 100000 offset)."""
    return x, y + DEM_Y_OFFSET


def epsg5186_to_5181(x: float, y: float) -> tuple[float, float]:
    """Convert EPSG:5186 to EPSG:5181 (Y - 100000 offset)."""
    return x, y - DEM_Y_OFFSET


def coords_5181_to_5186_array(
    xs: np.ndarray, ys: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Batch coordinate transform (5181 -> 5186)."""
    return xs, ys + DEM_Y_OFFSET
