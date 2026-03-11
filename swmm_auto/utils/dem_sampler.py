"""DEM elevation sampling utility"""
import numpy as np
import rasterio
from swmm_auto.config import DEM_FILE, DEM_Y_OFFSET
from swmm_auto.utils.crs_transform import epsg5181_to_5186


class DEMSampler:
    """Sample elevation from DEM raster.

    Input coordinates: EPSG:5181.
    Internally converts to EPSG:5186 (Y + offset) for raster lookup.
    """

    def __init__(self, dem_path=None):
        self.dem_path = dem_path or DEM_FILE
        self._dataset = None
        self._transform = None

    def _open(self):
        if self._dataset is None:
            self._dataset = rasterio.open(self.dem_path)
            self._transform = self._dataset.transform

    def close(self):
        if self._dataset is not None:
            self._dataset.close()
            self._dataset = None

    def sample_point(self, x_5181: float, y_5181: float) -> float:
        """Sample elevation at a single point (EPSG:5181 input).

        Returns:
            Elevation (m). NaN if out of bounds.
        """
        self._open()
        x_dem, y_dem = epsg5181_to_5186(x_5181, y_5181)
        try:
            row, col = self._dataset.index(x_dem, y_dem)
            if 0 <= row < self._dataset.height and 0 <= col < self._dataset.width:
                value = self._dataset.read(1)[row, col]
                if value == self._dataset.nodata:
                    return float("nan")
                return float(value)
        except Exception:
            pass
        return float("nan")

    def sample_points(
        self, xs_5181: np.ndarray, ys_5181: np.ndarray
    ) -> np.ndarray:
        """Batch elevation sampling.

        Args:
            xs_5181: X coordinates (EPSG:5181)
            ys_5181: Y coordinates (EPSG:5181)

        Returns:
            Elevation array (m). NaN for out-of-bounds.
        """
        self._open()
        xs_dem = xs_5181
        ys_dem = ys_5181 + DEM_Y_OFFSET
        data = self._dataset.read(1)
        nodata = self._dataset.nodata

        elevations = np.full(len(xs_dem), np.nan)
        for i, (x, y) in enumerate(zip(xs_dem, ys_dem)):
            try:
                row, col = self._dataset.index(x, y)
                if 0 <= row < self._dataset.height and 0 <= col < self._dataset.width:
                    val = data[row, col]
                    if val != nodata:
                        elevations[i] = float(val)
            except Exception:
                continue
        return elevations

    def __enter__(self):
        self._open()
        return self

    def __exit__(self, *args):
        self.close()
