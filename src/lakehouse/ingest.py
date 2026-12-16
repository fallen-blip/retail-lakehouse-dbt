"""Bronze load: one landing batch into bronze.raw_transactions, with an audit trail.

Loads are idempotent. Each batch file is hashed; loading the same file twice is a
no-op, and loading a changed file for a month already in bronze replaces that
month (a restatement). Either way ops.load_audit records what happened.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from .contract import ContractError, enforce

log = logging.getLogger(__name__)

DDL = """
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS ops;
CREATE TABLE IF NOT EXISTS bronze.raw_transactions (
    invoice       VARCHAR,
    stock_code    VARCHAR,
    description   VARCHAR,
    quantity      BIGINT,
    invoice_date  TIMESTAMP,
    price         DOUBLE,
    customer_id   VARCHAR,
    country       VARCHAR,
    _batch_id     VARCHAR NOT NULL,
    _source_file  VARCHAR NOT NULL,
    _source_row   BIGINT NOT NULL,
    _loaded_at    TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS ops.load_audit (
    batch_id     VARCHAR,
    source_file  VARCHAR,
    file_sha256  VARCHAR,
    status       VARCHAR,   -- loaded | reloaded | skipped | rejected
    rows_loaded  BIGINT,
    message      VARCHAR,
    started_at   TIMESTAMP,
    finished_at  TIMESTAMP
);
"""


@dataclass
class LoadResult:
    batch_id: str
    status: str
    rows: int
    message: str = ""


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def init_db(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(DDL)


def _audit(con, batch_id, path, sha, status, rows, message, started) -> None:
    con.execute(
        "INSERT INTO ops.load_audit VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [batch_id, path.name, sha, status, rows, message, started, _now()],
    )


def load_batch(db_path: Path, batch_id: str, path: Path, frame: pd.DataFrame | None = None) -> LoadResult:
    """Load one landing file into bronze. `frame` can be passed to skip reading the file again."""
    from .source import read_batch

    started = _now()
    sha = file_sha256(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        init_db(con)
        previous = con.execute(
            """SELECT file_sha256 FROM ops.load_audit
               WHERE batch_id = ? AND status IN ('loaded', 'reloaded')
               ORDER BY finished_at DESC LIMIT 1""",
            [batch_id],
        ).fetchone()
        if previous and previous[0] == sha:
            _audit(con, batch_id, path, sha, "skipped", 0, "same file already loaded", started)
            return LoadResult(batch_id, "skipped", 0, "same file already loaded")

        df = frame if frame is not None else read_batch(path)
        try:
            bronze = enforce(df, batch_id)
        except ContractError as err:
            _audit(con, batch_id, path, sha, "rejected", 0, str(err), started)
            log.error("%s", err)
            return LoadResult(batch_id, "rejected", 0, str(err))

        bronze = bronze.reset_index(drop=True)
        bronze["_batch_id"] = batch_id
        bronze["_source_file"] = path.name
        bronze["_source_row"] = range(1, len(bronze) + 1)
        bronze["_loaded_at"] = _now()
        status = "reloaded" if previous else "loaded"
        con.execute("BEGIN TRANSACTION")
        con.execute("DELETE FROM bronze.raw_transactions WHERE _batch_id = ?", [batch_id])
        con.register("incoming", bronze)
        con.execute("INSERT INTO bronze.raw_transactions SELECT * FROM incoming")
        con.unregister("incoming")
        _audit(con, batch_id, path, sha, status, len(bronze), "", started)
        con.execute("COMMIT")
        log.info("Batch %s %s: %d rows", batch_id, status, len(bronze))
        return LoadResult(batch_id, status, len(bronze))
    finally:
        con.close()
