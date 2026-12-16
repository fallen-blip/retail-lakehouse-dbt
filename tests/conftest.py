from __future__ import annotations

from pathlib import Path

import pytest

from lakehouse.config import ROOT, Settings
from lakehouse.source import synthetic_source, write_batches


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "warehouse.duckdb",
        results_dir=tmp_path / "results",
        dbt_dir=ROOT / "dbt",
    )


@pytest.fixture()
def landed(settings: Settings) -> list[Path]:
    return write_batches(synthetic_source(), settings.landing_dir)
