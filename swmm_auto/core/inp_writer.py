"""SWMM .inp file writer - assembles all sections from GIS-derived data"""
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd

from swmm_auto.config import (
    OUTPUT_MODELS, TIMESERIES_INP, SWMM_OPTIONS,
)
from swmm_auto.utils.logger import setup_logger

logger = setup_logger("inp_writer")


def _parse_timeseries(inp_path: Path) -> list[str]:
    """Parse [TIMESERIES] section from an existing .inp file."""
    if inp_path is None or not inp_path.exists():
        logger.warning(f"Timeseries file not found: {inp_path}")
        return []

    logger.info(f"Parsing TIMESERIES from: {inp_path.name}")
    lines = inp_path.read_text(encoding="utf-8", errors="replace").splitlines()

    ts_lines = []
    in_ts = False
    for line in lines:
        if line.strip().startswith("[TIMESERIES]"):
            in_ts = True
            continue
        elif in_ts and line.strip().startswith("["):
            break
        elif in_ts:
            stripped = line.strip()
            if stripped and not stripped.startswith(";;"):
                ts_lines.append(stripped)

    logger.info(f"  TIMESERIES rows: {len(ts_lines)}")
    return ts_lines


def write_inp(
    junctions: pd.DataFrame,
    conduits: pd.DataFrame,
    xsections: pd.DataFrame,
    outfalls: pd.DataFrame,
    subcatchments: gpd.GeoDataFrame,
    subareas: pd.DataFrame,
    infiltration: pd.DataFrame,
    output_path: Path,
    uniform_n: float = None,
) -> Path:
    """Write SWMM .inp file.

    Args:
        uniform_n: If None, use per-pipe Manning's n. If set, apply uniform value.
    """
    logger.info(f"=== Writing .inp: {output_path.name} ===")
    n_label = f"n={uniform_n}" if uniform_n else "real_n"

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        # [TITLE]
        f.write("[TITLE]\n;;Project Title/Notes\n")
        f.write(f"Auto-generated SWMM model ({n_label})\n")

        # [OPTIONS]
        f.write("\n[OPTIONS]\n;;Option             Value\n")
        for key, val in SWMM_OPTIONS.items():
            f.write(f"{key:<21s}{val}\n")

        # [EVAPORATION]
        f.write("\n[EVAPORATION]\n;;Data Source    Parameters\n")
        f.write("CONSTANT         0\nDRY_ONLY         NO\n")

        # [RAINGAGES]
        f.write("\n[RAINGAGES]\n;;Name           Format    Interval SCF      Source\n")
        f.write("Gage1            INTENSITY 1:00     1.0      TIMESERIES 2022_flooding\n")

        # [SUBCATCHMENTS]
        f.write("\n[SUBCATCHMENTS]\n")
        f.write(";;Name           Rain Gage        Outlet           Area     %Imperv  Width    %Slope   CurbLen  SnowPack\n")
        for _, row in subcatchments.iterrows():
            name = str(row['Name'])[:16]
            outlet = str(row['Outlet'])[:16]
            f.write(
                f"{name:<17s}{row['RainGage']:<17s}{outlet:<17s}"
                f"{row['Area']:<9.4f}{row['PctImperv']:<9d}{row['Width']:<9.2f}"
                f"{row['PctSlope']:<9.4f}{row['CurbLen']}\n"
            )

        # [SUBAREAS]
        f.write("\n[SUBAREAS]\n")
        f.write(";;Subcatchment   N-Imperv   N-Perv     S-Imperv   S-Perv     PctZero    RouteTo    PctRouted\n")
        for _, row in subareas.iterrows():
            sc_name = str(row['Subcatchment'])[:16]
            f.write(
                f"{sc_name:<17s}{row['N_Imperv']:<11.4f}{row['N_Perv']:<11.4f}"
                f"{row['S_Imperv']:<11.4f}{row['S_Perv']:<11.4f}{row['PctZero']:<11d}"
                f"{row['RouteTo']}\n"
            )

        # [INFILTRATION]
        f.write("\n[INFILTRATION]\n")
        f.write(";;Subcatchment   MaxRate    MinRate    Decay      DryTime    MaxInfil\n")
        for _, row in infiltration.iterrows():
            sc_name = str(row['Subcatchment'])[:16]
            f.write(
                f"{sc_name:<17s}{row['MaxRate']:<11.1f}{row['MinRate']:<11.1f}"
                f"{row['Decay']:<11d}{row['DryTime']:<11d}{row['MaxInfil']}\n"
            )

        # [JUNCTIONS]
        f.write("\n[JUNCTIONS]\n")
        f.write(";;Name           Elevation  MaxDepth   InitDepth  SurDepth   Aponded\n")
        for _, row in junctions.iterrows():
            f.write(
                f"{row['Name']:<17s}{row['Elevation']:<11.3f}{row['MaxDepth']:<11.3f}"
                f"{row['InitDepth']:<11d}{row['SurDepth']:<11d}{row['Aponded']}\n"
            )

        # [OUTFALLS]
        f.write("\n[OUTFALLS]\n")
        f.write(";;Name           Elevation  Type       Stage/Table  Gated\n")
        for _, row in outfalls.iterrows():
            of_type = row["Type"]
            if of_type == "FIXED":
                stage = row.get("Stage", row["Elevation"])
                f.write(f"{row['Name']:<17s}{row['Elevation']:<11.3f}{of_type:<11s}{stage:<13.3f}{row['Gated']}\n")
            else:
                f.write(f"{row['Name']:<17s}{row['Elevation']:<11.3f}{of_type:<11s}{'':13s}{row['Gated']}\n")

        # [CONDUITS]
        f.write("\n[CONDUITS]\n")
        f.write(";;Name           From Node        To Node          Length     Roughness  InOffset   OutOffset  InitFlow   MaxFlow\n")
        for _, row in conduits.iterrows():
            roughness = uniform_n if uniform_n is not None else row["Roughness"]
            f.write(
                f"{row['Name']:<17s}{row['FromNode']:<17s}{row['ToNode']:<17s}"
                f"{row['Length']:<11.3f}{roughness:<11.4f}{row['InOffset']:<11d}"
                f"{row['OutOffset']:<11d}{row['InitFlow']:<11d}{row['MaxFlow']}\n"
            )

        # [XSECTIONS]
        f.write("\n[XSECTIONS]\n")
        f.write(";;Link           Shape        Geom1      Geom2      Geom3      Geom4      Barrels\n")
        for _, row in xsections.iterrows():
            f.write(
                f"{row['Link']:<17s}{row['Shape']:<13s}{row['Geom1']:<11.3f}"
                f"{row['Geom2']:<11.3f}{row['Geom3']:<11d}{row['Geom4']:<11d}"
                f"{row['Barrels']}\n"
            )

        # [TIMESERIES]
        ts_lines = _parse_timeseries(TIMESERIES_INP)
        if ts_lines:
            f.write("\n[TIMESERIES]\n;;Name           Date       Time       Value\n")
            for line in ts_lines:
                f.write(f"{line}\n")

        # [REPORT]
        f.write("\n[REPORT]\nINPUT      YES\nCONTROLS   NO\n")
        f.write("SUBCATCHMENTS ALL\nNODES ALL\nLINKS ALL\n")

        # [COORDINATES]
        f.write("\n[COORDINATES]\n;;Node           X-Coord            Y-Coord\n")
        for _, row in junctions.iterrows():
            f.write(f"{row['Name']:<17s}{row['X']:<19.3f}{row['Y']:.3f}\n")
        for _, row in outfalls.iterrows():
            f.write(f"{row['Name']:<17s}{row['X']:<19.3f}{row['Y']:.3f}\n")

        # [POLYGONS]
        f.write("\n[POLYGONS]\n;;Subcatchment   X-Coord            Y-Coord\n")
        for _, row in subcatchments.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
            for poly in polys:
                coords = list(poly.exterior.coords)
                if len(coords) > 50:
                    step = max(1, len(coords) // 50)
                    coords = coords[::step]
                for x, y in coords:
                    f.write(f"{row['Name']:<17s}{x:<19.3f}{y:.3f}\n")

        # [SYMBOLS]
        f.write("\n[SYMBOLS]\n;;Gage           X-Coord            Y-Coord\n")
        centroid = subcatchments.geometry.unary_union.centroid
        f.write(f"{'Gage1':<17s}{centroid.x:<19.3f}{centroid.y:.3f}\n")

    logger.info(f"  Written: {output_path} ({output_path.stat().st_size:,} bytes)")
    return output_path


def fix_short_conduits(conduits: pd.DataFrame, min_length: float = 3.0) -> pd.DataFrame:
    """Extend very short conduits to min_length for DYNWAVE stability."""
    conduits = conduits.copy()
    short_mask = conduits["Length"] < min_length
    n_short = short_mask.sum()
    if n_short > 0:
        conduits.loc[short_mask, "Length"] = min_length
        logger.info(f"Short conduit fix: {n_short} pipes -> {min_length}m")
    return conduits


def fix_extreme_reverse_slopes(
    junctions: pd.DataFrame,
    conduits: pd.DataFrame,
    outfalls: pd.DataFrame,
    max_adverse: float = 2.0,
) -> pd.DataFrame:
    """Fix extreme adverse slopes (> max_adverse meters)."""
    junctions = junctions.copy()
    junction_lookup = junctions.set_index("Name")["Elevation"].to_dict()
    outfall_lookup = outfalls.set_index("Name")["Elevation"].to_dict()
    all_elev = {**junction_lookup, **outfall_lookup}

    n_fixed = 0
    for _, row in conduits.iterrows():
        fn, tn = row["FromNode"], row["ToNode"]
        fe, te = all_elev.get(fn), all_elev.get(tn)
        if fe is None or te is None:
            continue
        adverse = te - fe
        if adverse > max_adverse and tn in junction_lookup:
            junction_lookup[tn] = round(fe, 3)
            all_elev[tn] = round(fe, 3)
            n_fixed += 1

    if n_fixed > 0:
        for idx, row in junctions.iterrows():
            name = row["Name"]
            if name in junction_lookup:
                new_elev = junction_lookup[name]
                if abs(new_elev - row["Elevation"]) > 0.001:
                    junctions.at[idx, "Elevation"] = new_elev
                    ground = row.get("GroundElev", row["Elevation"] + row["MaxDepth"])
                    new_depth = ground - new_elev
                    if new_depth > 0:
                        junctions.at[idx, "MaxDepth"] = round(new_depth, 3)
        logger.info(f"Extreme adverse slope fix: {n_fixed} junctions")

    return junctions


def fix_multi_inlet_outfalls(
    junctions: pd.DataFrame,
    conduits: pd.DataFrame,
    xsections: pd.DataFrame,
    outfalls: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Insert collector junctions for multi-inlet outfalls (SWMM limit: 1 inlet per outfall)."""
    outfall_names = set(outfalls["Name"])
    inlet_counts = conduits[conduits["ToNode"].isin(outfall_names)]["ToNode"].value_counts()
    multi_inlets = inlet_counts[inlet_counts > 1]

    if multi_inlets.empty:
        return junctions, conduits, xsections

    logger.info(f"Multi-inlet outfall fix: {len(multi_inlets)} outfalls")
    new_j, new_c, new_x = [], [], []
    conduits = conduits.copy()

    for outfall_name, n_inlets in multi_inlets.items():
        of_row = outfalls[outfalls["Name"] == outfall_name].iloc[0]
        coll_name = f"CJ_{outfall_name}".replace("?", "").replace(" ", "_")

        new_j.append({
            "Name": coll_name, "Elevation": of_row["Elevation"],
            "MaxDepth": 2.0, "InitDepth": 0, "SurDepth": 0, "Aponded": 0,
            "X": of_row["X"] - 1.0, "Y": of_row["Y"],
        })
        conduits.loc[conduits["ToNode"] == outfall_name, "ToNode"] = coll_name

        link_name = f"CL_{outfall_name}".replace("?", "").replace(" ", "_")
        new_c.append({
            "Name": link_name, "FromNode": coll_name, "ToNode": outfall_name,
            "Length": 1.0, "Roughness": 0.013,
            "InOffset": 0, "OutOffset": 0, "InitFlow": 0, "MaxFlow": 0,
        })
        new_x.append({
            "Link": link_name, "Shape": "CIRCULAR", "Geom1": 3.0,
            "Geom2": 0.0, "Geom3": 0, "Geom4": 0, "Barrels": 1,
        })

    if new_j:
        junctions = pd.concat([junctions, pd.DataFrame(new_j)], ignore_index=True)
    if new_c:
        conduits = pd.concat([conduits, pd.DataFrame(new_c)], ignore_index=True)
    if new_x:
        xsections = pd.concat([xsections, pd.DataFrame(new_x)], ignore_index=True)

    return junctions, conduits, xsections
