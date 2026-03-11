"""Configuration module - configurable via configure() or config.yaml

All paths and parameters can be set at runtime via configure().
Default values are provided for hydraulic parameters.
"""
from pathlib import Path

# ============================================================
# Paths (must be set via configure() before running pipeline)
# ============================================================
PROJECT_ROOT = Path(".")
DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
OUTPUT_MODELS = PROJECT_ROOT / "output" / "models"
OUTPUT_FIGURES = PROJECT_ROOT / "output" / "figures"
LOG_DIR = PROJECT_ROOT / "logs"

# Input files (set via configure())
MANHOLE_SHP = None     # Manhole shapefile (.shp)
NETWORK_SHP = None     # Sewer pipe network shapefile (.shp)
DEM_FILE = None        # DEM raster (.img/.tif)
TIMESERIES_INP = None  # .inp file containing [TIMESERIES] section (rainfall)

# ============================================================
# CRS (Coordinate Reference System)
# ============================================================
CRS_SHAPEFILE = "EPSG:5181"  # Korean sewer GIS standard
CRS_DEM = "EPSG:5186"        # Korean DEM standard
DEM_Y_OFFSET = 100000        # Y offset for 5181 -> 5186 conversion

# ============================================================
# Manning's n by pipe material code (mop_cde)
# ============================================================
MANNING_N = {
    "004": 0.009,  # PVC
    "005": 0.009,  # PE (polyethylene)
    "008": 0.013,  # VR (fiberglass)
    "012": 0.013,  # HP (Hume pipe)
    "013": 0.013,  # RC (reinforced concrete)
    "030": 0.013,  # RCB (reinforced concrete box)
    "037": 0.013,  # CP (concrete pipe)
    "040": 0.022,  # THP (corrugated pipe)
    "105": 0.009,  # HDPE
    "107": 0.013,  # PRC
    "108": 0.009,  # FRP
    "999": 0.013,  # etc.
}
DEFAULT_MANNING_N = 0.013

# ============================================================
# Pipe cross-section type mapping (ty_jl_cde -> SWMM shape)
# ============================================================
BOX_PIPE_TYPES = {"SB001", "SB030"}  # -> RECT_OPEN
# Others (SB007, SB004, SB008, SB010) -> CIRCULAR

# ============================================================
# Pipe defaults
# ============================================================
MIN_DIAMETER = 0.2        # Minimum pipe diameter (m)
DEFAULT_DIAMETER = 0.45   # Fallback diameter for NaN/zero (m)
DEFAULT_DEPTH = 1.5       # Default burial depth when invert=0 (m)
DEFAULT_MAX_DEPTH = 2.0   # Default junction max depth (m)

# ============================================================
# Subcatchment defaults
# ============================================================
PCT_IMPERV = 75           # Percent imperviousness (%)
N_IMPERV = 0.01           # Impervious Manning's n
N_PERV = 0.1              # Pervious Manning's n
S_IMPERV = 0.05           # Impervious depression storage (mm)
S_PERV = 0.05             # Pervious depression storage (mm)
PCT_ZERO = 25             # % impervious with no depression storage
ROUTE_TO = "OUTLET"

# ============================================================
# Infiltration (Horton)
# ============================================================
HORTON_MAX_RATE = 3.0
HORTON_MIN_RATE = 0.5
HORTON_DECAY = 4
HORTON_DRY_TIME = 7
HORTON_MAX_INFIL = 0

# ============================================================
# SWMM [OPTIONS] - DYNWAVE simulation settings
# ============================================================
SWMM_OPTIONS = {
    "FLOW_UNITS": "CMS",
    "INFILTRATION": "HORTON",
    "FLOW_ROUTING": "DYNWAVE",
    "LINK_OFFSETS": "DEPTH",
    "MIN_SLOPE": "0",
    "ALLOW_PONDING": "NO",
    "SKIP_STEADY_STATE": "YES",
    "START_DATE": "08/06/2022",
    "START_TIME": "00:01:00",
    "REPORT_START_DATE": "08/07/2022",
    "REPORT_START_TIME": "00:01:00",
    "END_DATE": "08/11/2022",
    "END_TIME": "00:01:00",
    "SWEEP_START": "01/01",
    "SWEEP_END": "12/31",
    "DRY_DAYS": "14",
    "REPORT_STEP": "00:10:00",
    "WET_STEP": "00:05:00",
    "DRY_STEP": "00:10:00",
    "ROUTING_STEP": "1",
    "RULE_STEP": "00:00:00",
    "INERTIAL_DAMPING": "PARTIAL",
    "NORMAL_FLOW_LIMITED": "BOTH",
    "FORCE_MAIN_EQUATION": "H-W",
    "VARIABLE_STEP": "0.75",
    "LENGTHENING_STEP": "0.5",
    "MIN_SURFAREA": "12.566",
    "MAX_TRIALS": "8",
    "HEAD_TOLERANCE": "0.0015",
    "SYS_FLOW_TOL": "5",
    "LAT_FLOW_TOL": "5",
    "MINIMUM_STEP": "0.5",
    "THREADS": "1",
    "IGNORE_SNOWMELT": "YES",
    "IGNORE_GROUNDWATER": "YES",
    "IGNORE_QUALITY": "YES",
    "IGNORE_RDII": "YES",
}

# ============================================================
# Outfall identification thresholds
# ============================================================
OUTFALL_ELEV_THRESHOLD = 13.0  # Low-elevation sink -> Outfall (m)
MIN_COMPONENT_SIZE = 5          # Remove isolated clusters < N nodes

# ============================================================
# Encoding
# ============================================================
DBF_ENCODING = "cp949"  # Korean DBF encoding


def configure(
    manhole_shp: str,
    network_shp: str,
    dem_file: str,
    timeseries_inp: str = None,
    output_dir: str = "./output",
    log_dir: str = "./logs",
    **overrides,
):
    """Set all paths and optional parameter overrides.

    Args:
        manhole_shp:    Path to manhole shapefile (.shp)
        network_shp:    Path to sewer network shapefile (.shp)
        dem_file:       Path to DEM raster (.img or .tif)
        timeseries_inp: Path to .inp file with [TIMESERIES] rainfall data
        output_dir:     Output directory for models/figures
        log_dir:        Log directory
        **overrides:    Override any config constant, e.g.
                        PCT_IMPERV=85, DEM_Y_OFFSET=0, DBF_ENCODING='utf-8'

    Example:
        >>> from swmm_auto.config import configure
        >>> configure(
        ...     manhole_shp="data/manhole.shp",
        ...     network_shp="data/network.shp",
        ...     dem_file="data/dem.tif",
        ...     timeseries_inp="data/rainfall.inp",
        ... )
    """
    import swmm_auto.config as cfg

    cfg.MANHOLE_SHP = Path(manhole_shp)
    cfg.NETWORK_SHP = Path(network_shp)
    cfg.DEM_FILE = Path(dem_file)
    cfg.TIMESERIES_INP = Path(timeseries_inp) if timeseries_inp else None

    out = Path(output_dir)
    cfg.OUTPUT_MODELS = out / "models"
    cfg.OUTPUT_FIGURES = out / "figures"
    cfg.DATA_PROCESSED = out / "processed"
    cfg.LOG_DIR = Path(log_dir)

    # Create directories
    cfg.OUTPUT_MODELS.mkdir(parents=True, exist_ok=True)
    cfg.OUTPUT_FIGURES.mkdir(parents=True, exist_ok=True)
    cfg.DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)

    # Apply overrides
    for key, value in overrides.items():
        if hasattr(cfg, key):
            setattr(cfg, key, value)

    # Validate required files exist
    for name, path in [
        ("manhole_shp", cfg.MANHOLE_SHP),
        ("network_shp", cfg.NETWORK_SHP),
        ("dem_file", cfg.DEM_FILE),
    ]:
        if not path.exists():
            raise FileNotFoundError(f"{name} not found: {path}")
