"""One-command build of the analytical outputs (API -> ETL -> BI -> ML -> PDF)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import requests

from src.dashboard_modern import build_modern_dashboard
from src.etl import run_pipeline
from src.segmentation import build_customer_features, fit_segmentation
from scripts.build_presentation_assets import build_preview
from scripts.build_modern_onepager import build_modern_pdf


ROOT = Path(__file__).resolve().parent


def wait_for_api(url: str, attempts: int = 30) -> None:
    for _ in range(attempts):
        try:
            if requests.get(f"{url}/health", timeout=2).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(0.5)
    raise RuntimeError("Local API did not become ready")


def main() -> None:
    env = os.environ.copy()
    env.setdefault("MPLBACKEND", "Agg")
    env.setdefault("MPLCONFIGDIR", str(ROOT / ".matplotlib"))
    env.setdefault("LOKY_MAX_CPU_COUNT", "4")
    (ROOT / ".matplotlib").mkdir(exist_ok=True)
    api = subprocess.Popen(
        [sys.executable, "api_server.py"], cwd=ROOT / "api", env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        base_url = "http://127.0.0.1:8000"
        wait_for_api(base_url)
        lines, _ = run_pipeline(base_url, ROOT / "data" / "processed", page_size=37)
        features = build_customer_features(lines)
        fit_segmentation(
            features, ROOT / "data" / "processed",
            total_active_customers=int(lines["user_id"].nunique()),
        )
        build_modern_dashboard(
            ROOT / "data" / "processed" / "orders_enriched.parquet",
            ROOT / "outputs" / "dashboard" / "executive_dashboard.html",
        )
        build_preview(lines)
        build_modern_pdf(lines)
        print("Build complete: ETL, dashboard, segments, and business one-pager")
    finally:
        api.terminate()
        api.wait(timeout=10)


if __name__ == "__main__":
    main()
