"""GIS data loading and preprocessing - manhole/network shapefiles"""
import geopandas as gpd
import pandas as pd
import numpy as np
from swmm_auto.config import (
    MANHOLE_SHP, NETWORK_SHP, DATA_PROCESSED, DBF_ENCODING,
    MANNING_N, DEFAULT_MANNING_N, BOX_PIPE_TYPES,
    MIN_DIAMETER, DEFAULT_DIAMETER,
)
from swmm_auto.utils.logger import setup_logger
from swmm_auto.utils.dem_sampler import DEMSampler

logger = setup_logger("gis_loader")


def load_manholes(dem_sampler: DEMSampler = None) -> gpd.GeoDataFrame:
    """Load and preprocess manhole shapefile.

    Required fields: mhe_idn (ID), hsl (ground elevation), geometry (POINT).
    Zero-elevation manholes are DEM-sampled if dem_sampler is provided.

    Returns:
        GeoDataFrame with manhole data.
    """
    logger.info("=== Loading manhole shapefile ===")
    gdf = gpd.read_file(MANHOLE_SHP, encoding=DBF_ENCODING)
    logger.info(f"Raw manholes: {len(gdf)}")

    gdf.columns = gdf.columns.str.lower()

    required = ["mhe_idn", "hsl", "geometry"]
    for col in required:
        if col not in gdf.columns:
            raise ValueError(f"Manhole shapefile missing field: '{col}'")

    # Duplicate IDs: warn only (resolved in network_builder)
    dup_count = gdf["mhe_idn"].duplicated().sum()
    if dup_count > 0:
        dup_ids = gdf[gdf["mhe_idn"].duplicated(keep=False)]["mhe_idn"].unique()
        logger.warning(
            f"Duplicate manhole IDs: {dup_count} rows ({len(dup_ids)} IDs) "
            f"-> resolved in network_builder"
        )

    # DEM sampling for zero-elevation manholes
    zero_hsl = gdf["hsl"] == 0
    n_zero = zero_hsl.sum()
    if n_zero > 0 and dem_sampler is not None:
        logger.warning(f"Ground elev=0: {n_zero} manholes -> DEM sampling")
        xs = gdf.loc[zero_hsl, "geometry"].x.values
        ys = gdf.loc[zero_hsl, "geometry"].y.values
        elevs = dem_sampler.sample_points(xs, ys)
        gdf.loc[zero_hsl, "hsl"] = elevs

    logger.info(f"Processed manholes: {len(gdf)}")
    logger.info(f"  Elevation range: {gdf['hsl'].min():.1f} ~ {gdf['hsl'].max():.1f}m")

    return gdf


def load_network() -> gpd.GeoDataFrame:
    """Load and preprocess network (sewer pipe) shapefile.

    Filters: lenx>0, valid sat_mhe/end_mhe, no self-loops.
    Computes: manning_n, swmm_shape, geom1/geom2.

    Returns:
        GeoDataFrame with valid conduit data.
    """
    logger.info("=== Loading network shapefile ===")
    gdf = gpd.read_file(NETWORK_SHP, encoding=DBF_ENCODING)
    logger.info(f"Raw conduits: {len(gdf)}")

    gdf.columns = gdf.columns.str.lower()

    # Filter 1: lenx <= 0
    n_before = len(gdf)
    gdf = gdf[gdf["lenx"] > 0].copy()
    logger.info(f"Removed lenx<=0: {n_before - len(gdf)}")

    # Filter 2: NaN endpoints
    n_before = len(gdf)
    gdf = gdf.dropna(subset=["sat_mhe", "end_mhe"]).copy()
    if n_before - len(gdf) > 0:
        logger.warning(f"Removed NaN endpoints: {n_before - len(gdf)}")

    # Filter 3: self-loops
    n_before = len(gdf)
    gdf = gdf[gdf["sat_mhe"] != gdf["end_mhe"]].copy()
    if n_before - len(gdf) > 0:
        logger.warning(f"Removed self-loops: {n_before - len(gdf)}")

    # String cleanup
    for col in ["sat_mhe", "end_mhe", "ty_jl_cde", "mop_cde"]:
        if col in gdf.columns:
            gdf[col] = gdf[col].astype(str).str.strip()

    # Manning's n mapping
    gdf["manning_n"] = gdf["mop_cde"].map(MANNING_N).fillna(DEFAULT_MANNING_N)

    # Cross-section type
    gdf["swmm_shape"] = np.where(
        gdf["ty_jl_cde"].isin(BOX_PIPE_TYPES), "RECT_OPEN", "CIRCULAR"
    )

    # Dimensions
    _process_dimensions(gdf)

    # Numeric conversion for elevation fields
    for col in ["st_pip_hit", "et_pip_hit", "spt_hsl", "ept_hsl"]:
        if col in gdf.columns:
            gdf[col] = pd.to_numeric(gdf[col], errors="coerce").fillna(0)

    logger.info(f"Valid conduits: {len(gdf)}")
    logger.info(f"  Length range: {gdf['lenx'].min():.1f} ~ {gdf['lenx'].max():.1f}m")
    logger.info(f"  Diameter range: {gdf['geom1'].min():.3f} ~ {gdf['geom1'].max():.3f}m")

    return gdf


def _process_dimensions(gdf: gpd.GeoDataFrame) -> None:
    """Compute SWMM cross-section dimensions (geom1, geom2)."""
    gdf["geom1"] = 0.0
    gdf["geom2"] = 0.0

    # Circular pipes
    circular = gdf["swmm_shape"] == "CIRCULAR"
    gdf.loc[circular, "geom1"] = (
        pd.to_numeric(gdf.loc[circular, "om_pe_dtr"], errors="coerce") / 1000
    )

    # Box conduits (RECT_OPEN)
    box = gdf["swmm_shape"] == "RECT_OPEN"
    if box.any():
        if "vel_std" in gdf.columns and "hol_std" in gdf.columns:
            vel = pd.to_numeric(gdf.loc[box, "vel_std"], errors="coerce").fillna(0)
            hol = pd.to_numeric(gdf.loc[box, "hol_std"], errors="coerce").fillna(0)
            om = pd.to_numeric(gdf.loc[box, "om_pe_dtr"], errors="coerce").fillna(0) / 1000
            gdf.loc[box, "geom1"] = np.where(vel > 0, vel, om)
            gdf.loc[box, "geom2"] = np.where(hol > 0, hol, gdf.loc[box, "geom1"])
        else:
            gdf.loc[box, "geom1"] = (
                pd.to_numeric(gdf.loc[box, "om_pe_dtr"], errors="coerce") / 1000
            )
            gdf.loc[box, "geom2"] = gdf.loc[box, "geom1"]

    # Minimum correction
    fix_mask = (gdf["geom1"] < MIN_DIAMETER) | gdf["geom1"].isna() | (gdf["geom1"] == 0)
    n_fixed = fix_mask.sum()
    if n_fixed > 0:
        logger.warning(f"Diameter correction: {n_fixed} pipes -> default {DEFAULT_DIAMETER}m")
        gdf.loc[fix_mask, "geom1"] = DEFAULT_DIAMETER
        gdf.loc[fix_mask & box, "geom2"] = DEFAULT_DIAMETER
