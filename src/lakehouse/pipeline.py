"""The batch loop: land, load to bronze, then build silver and gold with dbt.

`replay` walks the monthly batches oldest first and runs `dbt build` after each
one, the way a monthly (or daily) job would. Incremental models only process the
new batch, and the product snapshot records changes as they appear. Each step is
timed and written to ops.pipeline_runs.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from .config import Settings
from .dbt_runner import DbtRun, run_dbt
from .ingest import load_batch
from .source import landing_batches

log = logging.getLogger(__name__)

RUNS_DDL = """
CREATE SCHEMA IF NOT EXISTS ops;
CREATE TABLE IF NOT EXISTS ops.pipeline_runs (
    batch_id        VARCHAR,
    load_status     VARCHAR,
    rows_loaded     BIGINT,
    dbt_success     BOOLEAN,
    models_ok       INTEGER,
    tests_passed    INTEGER,
    tests_failed    INTEGER,
    load_seconds    DOUBLE,
    dbt_seconds     DOUBLE,
    finished_at     TIMESTAMP
);
"""


def _record(db_path: Path, row: list) -> None:
    con = duckdb.connect(str(db_path))
    try:
        con.execute(RUNS_DDL)
        con.execute("INSERT INTO ops.pipeline_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
    finally:
        con.close()


def seed(settings: Settings) -> DbtRun:
    return run_dbt(["seed"], settings.dbt_dir, settings.db_path)


def process_batch(settings: Settings, batch_id: str, path: Path, full_refresh: bool = False) -> dict:
    t0 = time.perf_counter()
    load = load_batch(settings.db_path, batch_id, path)
    t1 = time.perf_counter()
    if load.status == "rejected":
        _record(settings.db_path, [batch_id, load.status, 0, False, 0, 0, 0, t1 - t0, 0.0, _now()])
        raise RuntimeError(f"Batch {batch_id} rejected by the data contract: {load.message}")
    args = ["build", "--exclude", "resource_type:seed"]
    if full_refresh:
        args.append("--full-refresh")
    dbt = run_dbt(args, settings.dbt_dir, settings.db_path)
    t2 = time.perf_counter()
    summary = {
        "batch_id": batch_id,
        "load_status": load.status,
        "rows_loaded": load.rows,
        "dbt_success": dbt.success,
        "models_ok": dbt.count("model", "success") + dbt.count("snapshot", "success"),
        "tests_passed": dbt.count("test", "pass") + dbt.count("unit_test", "pass"),
        "tests_failed": len([f for f in dbt.failures if f["resource_type"] in ("test", "unit_test")]),
        "load_seconds": round(t1 - t0, 2),
        "dbt_seconds": round(t2 - t1, 2),
    }
    _record(settings.db_path, [*summary.values(), _now()])
    if not dbt.success:
        raise RuntimeError(f"dbt build failed after batch {batch_id}: {[f['name'] for f in dbt.failures]}")
    return summary


def replay(settings: Settings, limit: int | None = None) -> list[dict]:
    """Load and build every landing batch in order. Stops at the first failure."""
    batches = landing_batches(settings.landing_dir)
    if not batches:
        raise FileNotFoundError(f"No landing batches in {settings.landing_dir}; run `rlh land` first")
    if limit:
        batches = batches[:limit]
    seed_run = seed(settings)
    if not seed_run.success:
        raise RuntimeError("dbt seed failed")
    summaries = []
    for batch_id, path in batches:
        log.info("Batch %s", batch_id)
        summaries.append(process_batch(settings, batch_id, path))
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    (settings.results_dir / "batches.json").write_text(json.dumps(summaries, indent=2))
    return summaries


def export_gold(settings: Settings) -> list[Path]:
    """Write every gold table to parquet, the files a BI tool or another team would read."""
    settings.export_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(settings.db_path), read_only=True)
    paths = []
    try:
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'gold' ORDER BY 1"
        ).fetchall()]
        for t in tables:
            p = settings.export_dir / f"{t}.parquet"
            con.execute(f"COPY gold.{t} TO '{p.as_posix()}' (FORMAT parquet)")
            paths.append(p)
    finally:
        con.close()
    return paths


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
