"""GIS-to-SWMM: Automated SWMM .inp generation from Korean sewer GIS data

Usage:
    python run.py --manhole data/manhole.shp --network data/network.shp \
                  --dem data/dem.tif --rainfall data/rainfall.inp \
                  --output output/

Required inputs:
    --manhole   : Manhole shapefile (Korean sewer GIS, SB101, EPSG:5181)
    --network   : Sewer pipe network shapefile (SB001, EPSG:5181)
    --dem       : DEM raster (.img or .tif, EPSG:5186)

Optional:
    --rainfall  : .inp file with [TIMESERIES] section for rainfall data
    --output    : Output directory (default: ./output)
    --simulate  : Run SWMM simulation after .inp generation
    --imperv    : Percent imperviousness (default: 75)
    --encoding  : Shapefile DBF encoding (default: cp949)
"""
import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="GIS-to-SWMM: Automated SWMM model from Korean sewer GIS",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--manhole", required=True, help="Manhole shapefile (.shp)")
    parser.add_argument("--network", required=True, help="Sewer network shapefile (.shp)")
    parser.add_argument("--dem", required=True, help="DEM raster (.img/.tif)")
    parser.add_argument("--rainfall", default=None, help=".inp file with TIMESERIES")
    parser.add_argument("--output", default="./output", help="Output directory")
    parser.add_argument("--simulate", action="store_true", help="Run SWMM simulation")
    parser.add_argument("--imperv", type=int, default=75, help="Percent imperviousness")
    parser.add_argument("--encoding", default="cp949", help="DBF encoding")

    args = parser.parse_args()

    # ── Configure ──
    from swmm_auto.config import configure
    configure(
        manhole_shp=args.manhole,
        network_shp=args.network,
        dem_file=args.dem,
        timeseries_inp=args.rainfall,
        output_dir=args.output,
        PCT_IMPERV=args.imperv,
        DBF_ENCODING=args.encoding,
    )

    from swmm_auto.utils.logger import setup_logger
    logger = setup_logger("pipeline")

    logger.info("=" * 60)
    logger.info("GIS-to-SWMM Pipeline Start")
    logger.info(f"  Manhole: {args.manhole}")
    logger.info(f"  Network: {args.network}")
    logger.info(f"  DEM:     {args.dem}")
    logger.info(f"  Output:  {args.output}")
    logger.info("=" * 60)

    # ── Step 1: Load GIS data ──
    from swmm_auto.core.gis_loader import load_manholes, load_network
    from swmm_auto.utils.dem_sampler import DEMSampler

    logger.info("STEP 1: Loading GIS data...")
    with DEMSampler() as dem:
        manholes = load_manholes(dem_sampler=dem)
    network = load_network()
    logger.info(f"  Manholes: {len(manholes)}, Conduits: {len(network)}")

    # ── Step 2: Build network topology ──
    from swmm_auto.core.network_builder import run_network_builder

    logger.info("STEP 2: Building network topology...")
    topo = run_network_builder(manholes, network)
    junctions = topo["junctions"]
    conduits = topo["conduits"]
    xsections = topo["xsections"]
    outfalls = topo["outfalls"]
    logger.info(
        f"  Junctions: {len(junctions)}, Conduits: {len(conduits)}, "
        f"Outfalls: {len(outfalls)}"
    )

    # ── Step 3: Build subcatchments ──
    from swmm_auto.core.catchment_builder import build_subcatchments

    logger.info("STEP 3: Building subcatchments...")
    sc_gdf, subareas, infiltration = build_subcatchments(junctions, conduits, outfalls)
    logger.info(f"  Subcatchments: {len(sc_gdf)}, Total area: {sc_gdf['Area'].sum():.1f}ha")

    # ── Step 4: Write .inp file ──
    from swmm_auto.core.inp_writer import (
        write_inp, fix_short_conduits, fix_extreme_reverse_slopes,
        fix_multi_inlet_outfalls,
    )
    from swmm_auto.config import OUTPUT_MODELS

    logger.info("STEP 4: Writing .inp file...")

    # Stability fixes
    conduits = fix_short_conduits(conduits, min_length=3.0)
    junctions = fix_extreme_reverse_slopes(junctions, conduits, outfalls, max_adverse=2.0)
    junctions, conduits, xsections = fix_multi_inlet_outfalls(
        junctions, conduits, xsections, outfalls
    )

    # Write .inp (real Manning's n)
    inp_path = write_inp(
        junctions, conduits, xsections, outfalls,
        sc_gdf, subareas, infiltration,
        OUTPUT_MODELS / "auto_model.inp",
        uniform_n=None,
    )

    logger.info("=" * 60)
    logger.info(f"SWMM .inp generated: {inp_path}")
    logger.info(f"  Junctions: {len(junctions)}")
    logger.info(f"  Conduits:  {len(conduits)}")
    logger.info(f"  Outfalls:  {len(outfalls)}")
    logger.info(f"  Subcatchments: {len(sc_gdf)}")
    logger.info("=" * 60)

    # ── Step 5 (optional): Run simulation ──
    if args.simulate:
        from swmm_auto.simulation.runner import run_simulation

        logger.info("STEP 5: Running SWMM simulation...")
        result = run_simulation(inp_path, label="auto_model")

        if result["success"]:
            logger.info(f"  Simulation OK: {result['elapsed_sec']}s")
            logger.info(f"  RPT: {result['rpt_path']}")
        else:
            logger.error(f"  Simulation FAILED: {result['error']}")
            sys.exit(1)

    logger.info("Pipeline complete.")


if __name__ == "__main__":
    main()
