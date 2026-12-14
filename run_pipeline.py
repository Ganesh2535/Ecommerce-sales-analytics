"""
run_pipeline.py
---------------
One command to run the whole project end to end:

    python run_pipeline.py            # uses existing raw data (or generates it)
    python run_pipeline.py --fresh    # regenerate the raw data first

Steps: generate data -> ETL (clean + star schema + quality checks) -> SQL & statistical
analysis -> automated report (charts + Excel). Schedule this script (cron / Windows
Task Scheduler) to refresh the report automatically.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import analysis  # noqa: E402
import etl  # noqa: E402
import generate_data  # noqa: E402
import report  # noqa: E402


def main() -> None:
    t0 = time.perf_counter()
    if "--fresh" in sys.argv or not (etl.RAW_DIR / "orders.csv").exists():
        print("[1/4] Generating raw data ...")
        generate_data.main()
    else:
        print("[1/4] Raw data found, skipping generation")
    print("[2/4] Running ETL ...")
    etl.run()
    print("[3/4] Running analysis ...")
    results = analysis.run()
    print("[4/4] Building report ...")
    report.run(results)
    print(f"Done in {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
