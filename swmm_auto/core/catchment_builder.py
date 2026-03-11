"""Subcatchment auto-generation - DEM + Thiessen/Voronoi + Outfall merging"""
import numpy as np
import pandas as pd
import geopandas as gpd
import networkx as nx
import rasterio
from scipy.spatial import Voronoi
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from swmm_auto.config import (
    DEM_FILE, DEM_Y_OFFSET,
    PCT_IMPERV, N_IMPERV, N_PERV, S_IMPERV, S_PERV, PCT_ZERO, ROUTE_TO,
    HORTON_MAX_RATE, HORTON_MIN_RATE, HORTON_DECAY, HORTON_DRY_TIME, HORTON_MAX_INFIL,
)
from swmm_auto.utils.logger import setup_logger

logger = setup_logger("catchment_builder")


def _get_dem_boundary_and_slope() -> tuple[Polygon, np.ndarray, object]:
    """Load DEM, compute slope, return boundary in EPSG:5181."""
    logger.info("Loading DEM and computing slope...")
    ds = rasterio.open(DEM_FILE)
    data = ds.read(1)
    transform = ds.transform

    dy, dx = np.gradient(data, abs(transform[4]), abs(transform[0]))
    slope_percent = np.sqrt(dx**2 + dy**2) * 100

    bounds = ds.bounds
    boundary_5181 = box(
        bounds.left,
        bounds.bottom - DEM_Y_OFFSET,
        bounds.right,
        bounds.top - DEM_Y_OFFSET,
    )

    logger.info(f"  DEM shape: {data.shape}, slope range: {slope_percent.min():.1f}~{slope_percent.max():.1f}%")
    return boundary_5181, slope_percent, ds


def _build_voronoi_polygons(
    points: np.ndarray, boundary: Polygon
) -> list[Polygon]:
    """Build Voronoi polygons clipped to boundary."""
    bx0, by0, bx1, by1 = boundary.bounds
    margin = max(bx1 - bx0, by1 - by0) * 0.5
    mirror_points = np.array([
        [bx0 - margin, by0 - margin],
        [bx1 + margin, by0 - margin],
        [bx0 - margin, by1 + margin],
        [bx1 + margin, by1 + margin],
        [(bx0 + bx1) / 2, by0 - margin],
        [(bx0 + bx1) / 2, by1 + margin],
        [bx0 - margin, (by0 + by1) / 2],
        [bx1 + margin, (by0 + by1) / 2],
    ])
    all_points = np.vstack([points, mirror_points])

    vor = Voronoi(all_points)
    polygons = []

    for i in range(len(points)):
        region_idx = vor.point_region[i]
        region = vor.regions[region_idx]

        if -1 in region or len(region) == 0:
            polygons.append(None)
            continue

        vertices = vor.vertices[region]
        try:
            poly = Polygon(vertices)
            if not poly.is_valid:
                poly = poly.buffer(0)
            clipped = poly.intersection(boundary)
            polygons.append(clipped if not clipped.is_empty else None)
        except Exception:
            polygons.append(None)

    return polygons


def _trace_to_outfall(
    G: nx.DiGraph, node: str, outfall_ids: set, cache: dict
) -> str:
    """Trace from node to final outfall via graph (with caching)."""
    if node in cache:
        return cache[node]
    if node in outfall_ids:
        cache[node] = node
        return node

    visited = {node}
    current = node

    while True:
        successors = list(G.successors(current))
        if not successors:
            cache[node] = None
            return None
        next_node = successors[0]
        if next_node in cache:
            result = cache[next_node]
            cache[node] = result
            return result
        if next_node in outfall_ids:
            cache[node] = next_node
            return next_node
        if next_node in visited:
            cache[node] = None
            return None
        visited.add(next_node)
        current = next_node


def _compute_slope_for_polygon(
    polygon, dem_ds, slope_array: np.ndarray
) -> float:
    """Compute mean slope (%) within polygon bounds from DEM."""
    if polygon is None or polygon.is_empty:
        return 1.0

    bx0, by0, bx1, by1 = polygon.bounds
    by0_dem = by0 + DEM_Y_OFFSET
    by1_dem = by1 + DEM_Y_OFFSET

    try:
        row_start, col_start = dem_ds.index(bx0, by1_dem)
        row_end, col_end = dem_ds.index(bx1, by0_dem)
        row_start = max(0, min(row_start, dem_ds.height - 1))
        row_end = max(0, min(row_end, dem_ds.height - 1))
        col_start = max(0, min(col_start, dem_ds.width - 1))
        col_end = max(0, min(col_end, dem_ds.width - 1))
        if row_start > row_end:
            row_start, row_end = row_end, row_start
        if col_start > col_end:
            col_start, col_end = col_end, col_start
        sub = slope_array[row_start:row_end + 1, col_start:col_end + 1]
        if sub.size > 0:
            return max(float(np.nanmean(sub)), 0.01)
    except Exception:
        pass
    return 1.0


def build_subcatchments(
    junctions: pd.DataFrame,
    conduits: pd.DataFrame,
    outfalls: pd.DataFrame,
) -> tuple[gpd.GeoDataFrame, pd.DataFrame, pd.DataFrame]:
    """Build subcatchments: Voronoi -> trace to outfall -> merge by outfall.

    Returns: (subcatchments_gdf, subareas_df, infiltration_df)
    """
    logger.info("=== Building Subcatchments ===")

    boundary_5181, slope_array, dem_ds = _get_dem_boundary_and_slope()
    points = junctions[["X", "Y"]].values
    logger.info(f"Junction count: {len(points)}")

    # Clipping boundary: network convex hull + 50m buffer
    from shapely.geometry import MultiPoint as MP
    pipe_hull = MP([(x, y) for x, y in points]).convex_hull.buffer(50)
    clipping_boundary = pipe_hull.intersection(boundary_5181)
    logger.info(f"Clipping area: {clipping_boundary.area / 10000:.1f}ha")

    # Voronoi
    voronoi_polys = _build_voronoi_polygons(points, clipping_boundary)
    n_valid = sum(1 for p in voronoi_polys if p is not None)
    logger.info(f"Valid Voronoi polygons: {n_valid}/{len(points)}")

    # Build graph and trace to outfall
    G = nx.DiGraph()
    for _, row in conduits.iterrows():
        G.add_edge(row["FromNode"], row["ToNode"])

    outfall_ids = set(outfalls["Name"])
    cache = {}
    junction_outfall_map = {}
    for _, jrow in junctions.iterrows():
        node_id = jrow["Name"]
        junction_outfall_map[node_id] = _trace_to_outfall(G, node_id, outfall_ids, cache)

    # Merge by outfall
    outfall_groups = {}
    for i, (_, jrow) in enumerate(junctions.iterrows()):
        node_id = jrow["Name"]
        target = junction_outfall_map.get(node_id)
        if target is None or voronoi_polys[i] is None:
            continue
        outfall_groups.setdefault(target, []).append(voronoi_polys[i])

    # Find junction just upstream of each outfall (for Outlet)
    outfall_to_junction = {}
    for _, crow in conduits.iterrows():
        if crow["ToNode"] in outfall_ids and crow["ToNode"] not in outfall_to_junction:
            outfall_to_junction[crow["ToNode"]] = crow["FromNode"]

    # Build subcatchment records
    subcatchments = []
    for outfall_name, polys in outfall_groups.items():
        merged = unary_union(polys)
        if merged.is_empty:
            continue
        area_ha = merged.area / 10000
        if area_ha < 0.001:
            continue

        slope = _compute_slope_for_polygon(merged, dem_ds, slope_array)
        width = np.sqrt(merged.area)
        sc_name = f"SC_{outfall_name}".replace("?", "").replace(" ", "_")
        outlet = outfall_to_junction.get(outfall_name, outfall_name)

        subcatchments.append({
            "Name": sc_name, "RainGage": "Gage1", "Outlet": outlet,
            "Area": round(area_ha, 4), "PctImperv": PCT_IMPERV,
            "Width": round(width, 2), "PctSlope": round(slope, 4),
            "CurbLen": 0, "geometry": merged,
        })

    dem_ds.close()

    sc_gdf = gpd.GeoDataFrame(subcatchments, crs="EPSG:5181")
    logger.info(f"Subcatchments: {len(sc_gdf)}, total area: {sc_gdf['Area'].sum():.1f}ha")

    subareas = pd.DataFrame({
        "Subcatchment": sc_gdf["Name"].values,
        "N_Imperv": N_IMPERV, "N_Perv": N_PERV,
        "S_Imperv": S_IMPERV, "S_Perv": S_PERV,
        "PctZero": PCT_ZERO, "RouteTo": ROUTE_TO,
    })

    infiltration = pd.DataFrame({
        "Subcatchment": sc_gdf["Name"].values,
        "MaxRate": HORTON_MAX_RATE, "MinRate": HORTON_MIN_RATE,
        "Decay": HORTON_DECAY, "DryTime": HORTON_DRY_TIME,
        "MaxInfil": HORTON_MAX_INFIL,
    })

    return sc_gdf, subareas, infiltration
