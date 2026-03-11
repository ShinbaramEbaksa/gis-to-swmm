"""Network topology construction - Junction/Conduit/Outfall auto-generation

Methodology: Attribute-Based Direct Mapping
  - sat_mhe/end_mhe fields directly define FromNode/ToNode
  - No spatial proximity matching for pipe-node connections
  - 6-Stage pipeline: Load -> Map -> DupResolve -> KoreanSink -> Outfall -> Junction
"""
import numpy as np
import pandas as pd
import geopandas as gpd
import networkx as nx

from swmm_auto.config import (
    DATA_PROCESSED, DEFAULT_DEPTH, DEFAULT_MAX_DEPTH,
    OUTFALL_ELEV_THRESHOLD, MIN_COMPONENT_SIZE,
)
from swmm_auto.utils.logger import setup_logger
from swmm_auto.utils.dem_sampler import DEMSampler

logger = setup_logger("network_builder")


def _is_korean(text: str) -> bool:
    """Check if string contains Korean characters."""
    return any("\uac00" <= c <= "\ud7a3" or "\u1100" <= c <= "\u11ff" for c in str(text))


def _resolve_duplicate_manholes(
    manholes: gpd.GeoDataFrame,
    network: gpd.GeoDataFrame,
) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Stage 3: Resolve duplicate manhole IDs by spatial proximity.

    Same mhe_idn at 2+ locations -> assign _A, _B suffixes.
    Remap pipe endpoints to nearest physical location.
    """
    dup_mask = manholes["mhe_idn"].duplicated(keep=False)
    if not dup_mask.any():
        logger.info("No duplicate manhole IDs")
        return manholes, network

    dup_ids = manholes.loc[dup_mask, "mhe_idn"].unique()
    logger.info(f"=== Resolving {len(dup_ids)} duplicate manhole IDs ===")

    manholes = manholes.copy()
    network = network.copy()

    for dup_id in dup_ids:
        mh_rows = manholes[manholes["mhe_idn"] == dup_id]
        locations = [(row.geometry.x, row.geometry.y) for _, row in mh_rows.iterrows()]
        mh_indices = mh_rows.index.tolist()

        # Assign suffixes to manholes
        for k, idx in enumerate(mh_indices):
            suffix = chr(ord("A") + k)
            manholes.at[idx, "mhe_idn"] = f"{dup_id}_{suffix}"

        # Remap pipes to nearest manhole location
        for ref_col, coord_fn in [
            ("sat_mhe", lambda g: (list(g.coords)[0][0], list(g.coords)[0][1])),
            ("end_mhe", lambda g: (list(g.coords)[-1][0], list(g.coords)[-1][1])),
        ]:
            pipe_mask = network[ref_col] == dup_id
            for pipe_idx in network[pipe_mask].index:
                px, py = coord_fn(network.at[pipe_idx, "geometry"])
                min_dist = float("inf")
                best_k = 0
                for k, (mx, my) in enumerate(locations):
                    dist = ((px - mx) ** 2 + (py - my) ** 2) ** 0.5
                    if dist < min_dist:
                        min_dist = dist
                        best_k = k
                network.at[pipe_idx, ref_col] = f"{dup_id}_{chr(ord('A') + best_k)}"

    return manholes, network


def _resolve_korean_virtual_sinks(
    network: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    """Stage 4: Individualize Korean virtual sink nodes.

    e.g., single "downstream_inflow" node with 58 pipes ->
    "downstream_inflow_001", "downstream_inflow_002", ... (58 individual outfalls)
    """
    all_nodes = set(network["sat_mhe"]) | set(network["end_mhe"])
    korean_nodes = sorted([n for n in all_nodes if _is_korean(n)])

    if not korean_nodes:
        return network

    logger.info(f"=== Individualizing {len(korean_nodes)} Korean sink IDs ===")
    network = network.copy()

    for kr_id in korean_nodes:
        for ref_col in ["end_mhe", "sat_mhe"]:
            pipe_mask = network[ref_col] == kr_id
            pipe_indices = network[pipe_mask].index.tolist()
            if not pipe_indices:
                continue
            for seq, pipe_idx in enumerate(pipe_indices, 1):
                network.at[pipe_idx, ref_col] = f"{kr_id}_{seq:03d}"
            logger.info(f"  {kr_id} ({ref_col}): {len(pipe_indices)} -> individual IDs")

    return network


def _extract_node_coords_from_pipes(
    node_id: str, network: gpd.GeoDataFrame
) -> tuple[float, float, float, float]:
    """Extract node coordinates and elevation from pipe geometry.

    Returns: (x, y, ground_elev, invert_elev)
    """
    # Check as start node (sat_mhe)
    as_from = network[network["sat_mhe"] == node_id]
    if len(as_from) > 0:
        row = as_from.iloc[0]
        coords = list(row.geometry.coords)
        x, y = coords[0][0], coords[0][1]
        ground = float(row["spt_hsl"]) if row["spt_hsl"] != 0 else 0
        invert = float(row["st_pip_hit"]) if row["st_pip_hit"] != 0 else 0
        return x, y, ground, invert

    # Check as end node (end_mhe)
    as_to = network[network["end_mhe"] == node_id]
    if len(as_to) > 0:
        row = as_to.iloc[0]
        coords = list(row.geometry.coords)
        x, y = coords[-1][0], coords[-1][1]
        ground = float(row["ept_hsl"]) if row["ept_hsl"] != 0 else 0
        invert = float(row["et_pip_hit"]) if row["et_pip_hit"] != 0 else 0
        return x, y, ground, invert

    return np.nan, np.nan, 0, 0


def _compute_invert_elevation(
    node_id: str, network: gpd.GeoDataFrame
) -> float:
    """Compute junction invert elevation as min of all connected pipe inverts."""
    inverts = []

    as_from = network[network["sat_mhe"] == node_id]["st_pip_hit"]
    inverts.extend(as_from[as_from > 0].tolist())

    as_to = network[network["end_mhe"] == node_id]["et_pip_hit"]
    inverts.extend(as_to[as_to > 0].tolist())

    if inverts:
        return min(inverts)
    return 0.0


def build_junctions(
    manholes: gpd.GeoDataFrame,
    network: gpd.GeoDataFrame,
    outfall_ids: set,
    dem_sampler: DEMSampler = None,
) -> pd.DataFrame:
    """Build Junction table.

    Sources:
    1. Manhole shapefile (real manholes)
    2. Pipe geometry endpoints (virtual manholes: -01, -00 suffix)
    Nodes designated as Outfalls are excluded.
    """
    logger.info("=== Building Junction table ===")

    all_node_ids = set(network["sat_mhe"]) | set(network["end_mhe"])
    all_node_ids -= outfall_ids
    logger.info(f"Unique nodes (excl. Outfalls): {len(all_node_ids)}")

    manhole_ids = set(manholes["mhe_idn"])
    manhole_lookup = manholes.drop_duplicates(subset="mhe_idn").set_index("mhe_idn")

    junctions = []
    n_from_manhole = 0
    n_from_pipe = 0

    for node_id in all_node_ids:
        if node_id in manhole_ids:
            mh = manhole_lookup.loc[node_id]
            x = float(mh.geometry.x)
            y = float(mh.geometry.y)
            ground_elev = float(mh["hsl"])
            n_from_manhole += 1
        else:
            x, y, ground_elev, _ = _extract_node_coords_from_pipes(node_id, network)
            if np.isnan(x):
                logger.warning(f"Coordinate extraction failed: {node_id} -> skip")
                continue
            n_from_pipe += 1

        # DEM fallback for zero-elevation
        if ground_elev == 0 and dem_sampler is not None:
            ground_elev = dem_sampler.sample_point(x, y)
            if np.isnan(ground_elev):
                ground_elev = 20.0
                logger.warning(f"DEM sampling failed: {node_id}, fallback 20.0m")

        # Invert elevation: min of connected pipe inverts
        invert_elev = _compute_invert_elevation(node_id, network)
        if invert_elev == 0:
            invert_elev = ground_elev - DEFAULT_DEPTH

        # MaxDepth
        max_depth = ground_elev - invert_elev
        if max_depth <= 0:
            max_depth = DEFAULT_MAX_DEPTH

        junctions.append({
            "Name": node_id,
            "Elevation": round(invert_elev, 3),
            "MaxDepth": round(max_depth, 3),
            "InitDepth": 0,
            "SurDepth": 0,
            "Aponded": 0,
            "GroundElev": round(ground_elev, 3),
            "X": round(x, 3),
            "Y": round(y, 3),
        })

    df = pd.DataFrame(junctions)
    logger.info(f"Junctions created: {len(df)}")
    logger.info(f"  From manhole SHP: {n_from_manhole}")
    logger.info(f"  From pipe geometry: {n_from_pipe}")
    return df


def build_conduits(network: gpd.GeoDataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build Conduit and XSECTIONS tables."""
    logger.info("=== Building Conduit table ===")

    conduits = pd.DataFrame({
        "Name": network["idn"].values,
        "FromNode": network["sat_mhe"].values,
        "ToNode": network["end_mhe"].values,
        "Length": network["lenx"].values.round(3),
        "Roughness": network["manning_n"].values,
        "InOffset": 0,
        "OutOffset": 0,
        "InitFlow": 0,
        "MaxFlow": 0,
    })

    xsections = pd.DataFrame({
        "Link": network["idn"].values,
        "Shape": network["swmm_shape"].values,
        "Geom1": network["geom1"].values.round(3),
        "Geom2": network["geom2"].values.round(3),
        "Geom3": 0,
        "Geom4": 0,
        "Barrels": 1,
    })

    if "pe_rw_num" in network.columns:
        barrels = pd.to_numeric(network["pe_rw_num"], errors="coerce").fillna(1).astype(int)
        xsections["Barrels"] = barrels.clip(lower=1).values

    logger.info(f"Conduits: {len(conduits)}, XSECTIONS: {len(xsections)}")
    return conduits, xsections


def identify_outfalls(
    network: gpd.GeoDataFrame,
    manholes: gpd.GeoDataFrame,
    dem_sampler: DEMSampler = None,
) -> tuple[pd.DataFrame, set]:
    """Automatic outfall identification.

    Rules:
    A. Korean-named sink -> Outfall
    B. Numeric sink + elevation < threshold -> Outfall
    C. Small component (< 5 nodes) -> remove entirely
    """
    logger.info("=== Identifying Outfalls ===")

    G = nx.DiGraph()
    for _, row in network.iterrows():
        G.add_edge(row["sat_mhe"], row["end_mhe"])

    logger.info(f"DiGraph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

    sinks = [n for n in G.nodes() if G.out_degree(n) == 0]
    logger.info(f"Sink nodes: {len(sinks)}")

    # Collect elevation/coords for sinks
    manhole_lookup = manholes.drop_duplicates(subset="mhe_idn").set_index("mhe_idn")
    node_elevs = {}
    node_coords = {}

    for sink in sinks:
        if sink in manhole_lookup.index:
            mh = manhole_lookup.loc[sink]
            node_elevs[sink] = float(mh["hsl"])
            node_coords[sink] = (float(mh.geometry.x), float(mh.geometry.y))
        else:
            x, y, ground, _ = _extract_node_coords_from_pipes(sink, network)
            if not np.isnan(x):
                elev = ground if ground > 0 else (
                    dem_sampler.sample_point(x, y) if dem_sampler else 20.0
                )
                node_elevs[sink] = elev
                node_coords[sink] = (x, y)
            else:
                node_elevs[sink] = 20.0
                node_coords[sink] = (0, 0)

    # Classify outfalls
    outfalls = []
    removed_nodes = set()

    components = list(nx.weakly_connected_components(G))
    main_component = max(components, key=len)
    logger.info(f"Components: {len(components)}, main: {len(main_component)} nodes")

    # Remove small components
    for comp in components:
        if len(comp) < MIN_COMPONENT_SIZE:
            removed_nodes |= comp

    for sink in sinks:
        if sink in removed_nodes:
            continue

        invert = _compute_invert_elevation(sink, network)
        if invert == 0:
            invert = node_elevs.get(sink, 20.0) - DEFAULT_DEPTH
        x, y = node_coords.get(sink, (0, 0))

        if _is_korean(sink):
            # Rule A: Korean name -> Outfall
            outfalls.append({
                "Name": sink, "Elevation": round(invert, 3),
                "Type": "FREE", "Gated": "NO",
                "X": round(x, 3), "Y": round(y, 3),
            })
            logger.info(f"  Outfall(Korean): {sink}")

        elif node_elevs.get(sink, 99) < OUTFALL_ELEV_THRESHOLD:
            # Rule B: Low-elevation sink -> Outfall
            outfalls.append({
                "Name": sink, "Elevation": round(invert, 3),
                "Type": "FREE", "Gated": "NO",
                "X": round(x, 3), "Y": round(y, 3),
            })
            logger.info(f"  Outfall(low-elev): {sink}, elev={node_elevs[sink]:.1f}")

        else:
            # Rule C: Check ancestor count
            ancestors = nx.ancestors(G, sink) | {sink}
            if len(ancestors) < MIN_COMPONENT_SIZE:
                removed_nodes |= ancestors
            else:
                outfalls.append({
                    "Name": sink, "Elevation": round(invert, 3),
                    "Type": "FREE", "Gated": "NO",
                    "X": round(x, 3), "Y": round(y, 3),
                })
                logger.warning(f"  Outfall(high-elev sink): {sink}, ancestors={len(ancestors)}")

    df = pd.DataFrame(outfalls)
    logger.info(f"Outfalls: {len(df)}, removed nodes: {len(removed_nodes)}")
    return df, removed_nodes


def validate_topology(
    junctions: pd.DataFrame,
    conduits: pd.DataFrame,
    outfalls: pd.DataFrame,
) -> bool:
    """Validate network topology integrity."""
    logger.info("=== Topology validation ===")
    valid = True

    all_nodes = set(junctions["Name"]) | set(outfalls["Name"])

    # Check 1: All conduit endpoints registered
    from_missing = set(conduits["FromNode"]) - all_nodes
    to_missing = set(conduits["ToNode"]) - all_nodes
    if from_missing or to_missing:
        logger.error(f"Unregistered FromNode: {len(from_missing)}, ToNode: {len(to_missing)}")
        valid = False
    else:
        logger.info("  Check 1 PASS: All endpoints registered")

    # Check 2: Orphan junctions
    connected = set(conduits["FromNode"]) | set(conduits["ToNode"])
    orphans = set(junctions["Name"]) - connected
    if orphans:
        logger.warning(f"  Orphan junctions: {len(orphans)}")
    else:
        logger.info("  Check 2 PASS: No orphans")

    # Check 3: Adverse slopes
    elev_lookup = pd.concat([
        junctions.set_index("Name")["Elevation"],
        outfalls.set_index("Name")["Elevation"],
    ])
    n_adverse = sum(
        1 for _, row in conduits.iterrows()
        if (fe := elev_lookup.get(row["FromNode"])) is not None
        and (te := elev_lookup.get(row["ToNode"])) is not None
        and fe < te
    )
    if n_adverse:
        logger.warning(f"  Adverse slopes: {n_adverse} conduits")
    else:
        logger.info("  Check 3 PASS: No adverse slopes")

    # Check 4: Duplicate conduit names
    dup_names = conduits["Name"].duplicated().sum()
    if dup_names:
        logger.warning(f"  Duplicate conduit names: {dup_names}")
    else:
        logger.info("  Check 4 PASS: No duplicate names")

    return valid


def run_network_builder(
    manholes: gpd.GeoDataFrame,
    network: gpd.GeoDataFrame,
) -> dict:
    """Run full network topology build pipeline.

    Args:
        manholes: Preprocessed manhole GeoDataFrame
        network: Preprocessed network GeoDataFrame

    Returns:
        dict with junctions, conduits, xsections, outfalls DataFrames
    """
    logger.info("=" * 60)
    logger.info("Building network topology")
    logger.info("=" * 60)

    # Stage 3: Resolve duplicate manholes
    manholes, network = _resolve_duplicate_manholes(manholes, network)

    # Stage 4: Individualize Korean sinks
    network = _resolve_korean_virtual_sinks(network)

    with DEMSampler() as dem:
        # Stage 5: Identify outfalls
        outfalls, removed_nodes = identify_outfalls(network, manholes, dem)

        # Remove conduits connected to removed nodes
        n_before = len(network)
        network = network[
            ~network["sat_mhe"].isin(removed_nodes)
            & ~network["end_mhe"].isin(removed_nodes)
        ].copy()
        n_removed = n_before - len(network)
        if n_removed > 0:
            logger.info(f"Removed {n_removed} conduits from small components")

        # Stage 6: Build junctions
        outfall_ids = set(outfalls["Name"])
        junctions = build_junctions(manholes, network, outfall_ids, dem)

    # Build conduits
    conduits, xsections = build_conduits(network)

    # Filter invalid references
    all_valid_nodes = set(junctions["Name"]) | set(outfalls["Name"])
    valid_mask = conduits["FromNode"].isin(all_valid_nodes) & conduits["ToNode"].isin(all_valid_nodes)
    n_invalid = (~valid_mask).sum()
    if n_invalid > 0:
        logger.warning(f"Removed {n_invalid} conduits with unregistered nodes")
        conduits = conduits[valid_mask].copy()
        xsections = xsections[xsections["Link"].isin(conduits["Name"])].copy()

    # Validate
    validate_topology(junctions, conduits, outfalls)

    # Save intermediate results
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    junctions.to_parquet(DATA_PROCESSED / "junctions.parquet", index=False)
    conduits.to_parquet(DATA_PROCESSED / "conduits_swmm.parquet", index=False)
    xsections.to_parquet(DATA_PROCESSED / "xsections.parquet", index=False)
    outfalls.to_parquet(DATA_PROCESSED / "outfalls.parquet", index=False)

    logger.info(f"Result: {len(junctions)} Junctions, {len(conduits)} Conduits, {len(outfalls)} Outfalls")
    return {
        "junctions": junctions,
        "conduits": conduits,
        "xsections": xsections,
        "outfalls": outfalls,
    }
