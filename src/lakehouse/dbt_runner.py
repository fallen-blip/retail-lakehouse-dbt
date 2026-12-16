"""Run dbt in a subprocess and collect what happened to each node.

A subprocess, not dbt's in-process runner: dbt-duckdb keeps its database handle
open for the life of the process, which would block the next Python load step.
Per-node results come from target/run_results.json.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class DbtRun:
    command: str
    success: bool
    results: list[dict] = field(default_factory=list)

    def count(self, resource_type: str, status: str | None = None) -> int:
        return sum(
            1 for r in self.results if r["resource_type"] == resource_type and (status is None or r["status"] == status)
        )

    @property
    def failures(self) -> list[dict]:
        return [r for r in self.results if r["status"] in ("fail", "error")]


def _resource_type(unique_id: str) -> str:
    return unique_id.split(".", 1)[0]


def parse_run_results(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    out = []
    for r in data.get("results", []):
        uid = r["unique_id"]
        out.append(
            {
                "name": uid.split(".")[-1],
                "resource_type": _resource_type(uid),
                "status": r["status"],
                "failures": r.get("failures"),
                "message": (r.get("message") or "")[:300],
                "seconds": round(float(r.get("execution_time") or 0), 2),
            }
        )
    return out


def _dbt_executable() -> str:
    """The dbt script installed next to this Python, so the same environment is used."""
    local = Path(sys.executable).with_name("dbt")
    return str(local) if local.exists() else (shutil.which("dbt") or "dbt")


def run_dbt(args: list[str], dbt_dir: Path, db_path: Path) -> DbtRun:
    """Run a dbt command against the given DuckDB file."""
    env = {**os.environ, "LAKEHOUSE_DB": str(db_path.resolve()), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    target = dbt_dir / "target"
    results_file = target / "run_results.json"
    results_file.unlink(missing_ok=True)
    cmd = [_dbt_executable(), *args, "--project-dir", str(dbt_dir), "--profiles-dir", str(dbt_dir)]
    log.info("dbt %s", " ".join(args))
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    results = parse_run_results(results_file) if results_file.exists() else []
    run = DbtRun(command=" ".join(args), success=proc.returncode == 0, results=results)
    if not run.success:
        log.error("dbt %s failed:\n%s", " ".join(args), proc.stdout[-3000:] + proc.stderr[-2000:])
    for f in run.failures:
        log.error("dbt %s %s: %s", f["resource_type"], f["name"], f["message"])
    return run
