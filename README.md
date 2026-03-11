# GIS-to-SWMM: Automated SWMM Model Generation

Korean sewer GIS data (manhole + pipe network + DEM) to EPA SWMM .inp file.

## Required Inputs

| Input | Format | Description |
|-------|--------|-------------|
| Manhole SHP | Shapefile (EPSG:5181) | Korean sewer manhole data (SB101). Required fields: `mhe_idn` (ID), `hsl` (ground elevation), geometry (POINT) |
| Network SHP | Shapefile (EPSG:5181) | Sewer pipe network (SB001). Required fields: `idn`, `sat_mhe`/`end_mhe` (from/to node), `om_pe_dtr` (diameter mm), `lenx` (length m), `st_pip_hit`/`et_pip_hit` (invert elevation), `mop_cde` (material code), `ty_jl_cde` (type code), geometry (LINESTRING) |
| DEM | GeoTIFF/IMG (EPSG:5186) | Digital Elevation Model, 1m resolution recommended |
| Rainfall (optional) | .inp file | Any SWMM .inp with `[TIMESERIES]` section containing rainfall data |

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### Command Line

```bash
# Basic (generate .inp only)
python run.py \
    --manhole data/sb101_manhole.shp \
    --network data/sb101_network.shp \
    --dem data/dem.tif

# With rainfall and simulation
python run.py \
    --manhole data/sb101_manhole.shp \
    --network data/sb101_network.shp \
    --dem data/dem.tif \
    --rainfall data/rainfall.inp \
    --output ./my_output \
    --simulate

# Custom parameters
python run.py \
    --manhole data/manhole.shp \
    --network data/network.shp \
    --dem data/dem.tif \
    --imperv 85 \
    --encoding utf-8
```

### Python API

```python
from swmm_auto.config import configure

configure(
    manhole_shp="data/manhole.shp",
    network_shp="data/network.shp",
    dem_file="data/dem.tif",
    timeseries_inp="data/rainfall.inp",
    output_dir="./output",
    PCT_IMPERV=85,              # Override any config parameter
    OUTFALL_ELEV_THRESHOLD=15,  # Adjust outfall detection
)

from swmm_auto.core.gis_loader import load_manholes, load_network
from swmm_auto.core.network_builder import run_network_builder
from swmm_auto.core.catchment_builder import build_subcatchments
from swmm_auto.core.inp_writer import write_inp

# Run pipeline step by step
manholes = load_manholes()
network = load_network()
topo = run_network_builder(manholes, network)
sc, subareas, infil = build_subcatchments(topo["junctions"], topo["conduits"], topo["outfalls"])

write_inp(
    topo["junctions"], topo["conduits"], topo["xsections"], topo["outfalls"],
    sc, subareas, infil,
    output_path=Path("output/model.inp"),
)
```

## Pipeline Overview

```
Input GIS Data
  |
  v
[Step 1] GIS Load & Filter
  - Manhole SHP: mhe_idn, hsl, geometry
  - Network SHP: filter lenx>0, remove NaN/self-loops
  - Manning's n mapping by material code (mop_cde)
  - Cross-section type: SB001/SB030 -> RECT_OPEN, others -> CIRCULAR
  |
  v
[Step 2] Network Topology Build (Attribute-Based Direct Mapping)
  - Stage 3: Duplicate manhole resolution (spatial proximity)
  - Stage 4: Korean virtual sink individualization
  - Stage 5: Outfall identification (Korean names / low-elevation / small components)
  - Stage 6: Junction table (coordinates, invert elevation from pipes, MaxDepth)
  - Topology validation (4 checks)
  |
  v
[Step 3] Subcatchment Generation
  - Voronoi polygons from junction locations
  - Graph trace: each junction -> downstream outfall
  - Merge Voronoi polygons by outfall drainage area
  - DEM-based slope computation
  |
  v
[Step 4] .inp File Assembly
  - All SWMM sections from GIS-derived data
  - Stability fixes: short conduits, extreme adverse slopes, multi-inlet outfalls
  - Rainfall TIMESERIES parsed from external .inp (if provided)
  |
  v
[Step 5] SWMM Simulation (optional)
  - pyswmm DYNWAVE execution
  - .rpt/.out output files
```

## Key Design Decisions

| Item | Decision | Rationale |
|------|----------|-----------|
| Node matching | Exact attribute match (no normalization) | `-01` and `-1` are different nodes in Korean sewer GIS |
| Virtual node coords | Extracted from pipe geometry endpoints | `-01`/`-00` suffix nodes don't exist in manhole SHP |
| DEM Y-offset | +100000 for EPSG:5181->5186 | Confirmed by field validation |
| Invert elevation | Min of all connected pipe inverts | Manhole SHP has no invert field |
| Outfall detection | Korean name / elevation < 13m / small component removal | Automatic from GIS topology |
| Subcatchment | Voronoi + outfall-merge | Independent of expert model |

## CRS Configuration

Default for Korean sewer GIS:
- Shapefiles: EPSG:5181 (Korea TM, False Northing=500000)
- DEM: EPSG:5186 (Korea TM, False Northing=600000)
- Y-offset: +100000 (5181 -> 5186)

For different CRS, override in `configure()`:
```python
configure(..., CRS_SHAPEFILE="EPSG:5186", DEM_Y_OFFSET=0)
```

## Output

```
output/
  models/
    auto_model.inp     # SWMM input file
    auto_model.rpt     # Simulation report (if --simulate)
    auto_model.out     # Binary output (if --simulate)
  processed/
    junctions.parquet  # Intermediate data
    conduits_swmm.parquet
    outfalls.parquet
    xsections.parquet
logs/
  pipeline_YYYYMMDD_HHMMSS.log
```
