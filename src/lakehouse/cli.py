"""Command line: rlh land | replay | report | export | run."""

from __future__ import annotations

import argparse
import logging
import sys

from .config import load_settings
from .pipeline import export_gold, replay
from .report import build_report
from .source import download, read_workbook, synthetic_source, write_batches


def cmd_land(args, settings) -> int:
    df = synthetic_source() if args.sample else read_workbook(download(settings))
    write_batches(df, settings.landing_dir)
    return 0


def cmd_replay(args, settings) -> int:
    for s in replay(settings, limit=args.limit):
        print(f"{s['batch_id']}: {s['load_status']:9} {s['rows_loaded']:>7} rows, "
              f"{s['tests_passed']} tests passed, dbt {s['dbt_seconds']}s")
    return 0


def cmd_report(args, settings) -> int:
    metrics = build_report(settings.db_path, settings.results_dir)
    print((settings.results_dir / "summary.md").read_text()[:2000])
    return 0 if metrics["fact_rows"] else 1


def cmd_export(args, settings) -> int:
    for p in export_gold(settings):
        print(p)
    return 0


def cmd_run(args, settings) -> int:
    cmd_land(args, settings)
    cmd_replay(args, settings)
    export_gold(settings)
    return cmd_report(args, settings)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rlh", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, help_ in [
        ("land", cmd_land, "Download the workbook and split it into monthly landing files."),
        ("replay", cmd_replay, "Load each monthly batch to bronze and run dbt build after each one."),
        ("report", cmd_report, "Write results/summary.md, metrics.json and a chart."),
        ("export", cmd_export, "Write the gold tables to parquet."),
        ("run", cmd_run, "land + replay + export + report."),
    ]:
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("--sample", action="store_true", help="Use the small synthetic source (offline).")
        sp.set_defaults(fn=fn)
        if name in ("replay", "run"):
            sp.add_argument("--limit", type=int, default=None, help="Only the first N batches.")
    return p


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    settings = load_settings(sample=args.sample)
    return args.fn(args, settings)


if __name__ == "__main__":
    sys.exit(main())
