"""Paths and settings. Everything can be overridden with environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOURCE_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    db_path: Path
    results_dir: Path
    dbt_dir: Path

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def landing_dir(self) -> Path:
        """Monthly batch files, the way a source system would drop them."""
        return self.data_dir / "landing"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "exports"


def load_settings(sample: bool = False) -> Settings:
    env = os.environ.get
    data_dir = Path(env("LAKEHOUSE_DATA_DIR", str(ROOT / ("data/sample" if sample else "data"))))
    return Settings(
        data_dir=data_dir,
        db_path=Path(env("LAKEHOUSE_DB", str(data_dir / "warehouse.duckdb"))),
        results_dir=Path(env("LAKEHOUSE_RESULTS", str(ROOT / ("results_sample" if sample else "results")))),
        dbt_dir=ROOT / "dbt",
    )
