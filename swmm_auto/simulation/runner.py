"""SWMM simulation runner using pyswmm"""
import time
from pathlib import Path

from pyswmm import Simulation
from swmm_auto.utils.logger import setup_logger

logger = setup_logger("runner")


def run_simulation(inp_path: Path, label: str = None) -> dict:
    """Run a single SWMM simulation.

    Args:
        inp_path: Path to .inp file
        label: Label for logging

    Returns:
        dict with inp_path, rpt_path, out_path, elapsed_sec, success
    """
    label = label or inp_path.stem
    logger.info(f"=== Simulation: {label} ===")

    rpt_path = inp_path.with_suffix(".rpt")
    out_path = inp_path.with_suffix(".out")

    start_time = time.time()
    success = False
    error_msg = None

    try:
        with Simulation(str(inp_path)) as sim:
            for step in sim:
                pass
        success = True
    except Exception as e:
        error_msg = str(e)
        logger.error(f"  Simulation failed: {error_msg}")

    elapsed = time.time() - start_time

    if success:
        logger.info(f"  Completed: {elapsed:.1f}s")
    else:
        logger.error(f"  Failed after {elapsed:.1f}s")

    return {
        "label": label,
        "inp_path": inp_path,
        "rpt_path": rpt_path if rpt_path.exists() else None,
        "out_path": out_path if out_path.exists() else None,
        "elapsed_sec": round(elapsed, 1),
        "success": success,
        "error": error_msg,
    }
