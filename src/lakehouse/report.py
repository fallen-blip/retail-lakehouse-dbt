"""Write results/summary.md, results/metrics.json and a chart from the built warehouse."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def _table(cols: list[str], rows: list[tuple]) -> str:
    def fmt(v):
        if isinstance(v, float):
            return f"{v:,.2f}"
        if isinstance(v, int):
            return f"{v:,}"
        return "" if v is None else str(v)

    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in rows]
    return "\n".join(lines)


def _q(con, sql: str) -> tuple[list[str], list[tuple]]:
    cur = con.execute(sql)
    return [d[0] for d in cur.description], cur.fetchall()


def build_report(db_path: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        m = {}
        m["bronze_rows"] = con.execute("select count(*) from bronze.raw_transactions").fetchone()[0]
        m["fact_rows"] = con.execute("select count(*) from gold.fct_sales").fetchone()[0]
        m["quarantined_rows"] = con.execute("select count(*) from silver.quarantine_transactions").fetchone()[0]
        m["batches"] = con.execute("select count(distinct _batch_id) from bronze.raw_transactions").fetchone()[0]
        m["products"] = con.execute("select count(distinct stock_code) from gold.dim_product").fetchone()[0]
        m["product_versions"] = con.execute("select count(*) from gold.dim_product").fetchone()[0]
        m["products_with_history"] = con.execute(
            "select count(*) from (select stock_code from gold.dim_product group by 1 having count(*) > 1)"
        ).fetchone()[0]
        m["customers"] = con.execute("select count(*) from gold.dim_customer where not is_guest").fetchone()[0]
        m["net_revenue"] = round(con.execute(
            "select sum(revenue) from gold.fct_sales where is_merchandise").fetchone()[0], 2)
        runs_cols, runs = _q(con, """
            select batch_id, load_status, rows_loaded, models_ok, tests_passed, tests_failed,
                   round(load_seconds, 1) as load_s, round(dbt_seconds, 1) as dbt_s
            from ops.pipeline_runs order by finished_at""")
        m["dbt_tests_per_build"] = runs[-1][4] if runs else 0
        m["dbt_test_failures"] = sum(r[5] for r in runs)
        q_cols, q_rows = _q(con, """
            select dq_reason, count(*) as rows, round(sum(quantity * unit_price), 2) as value
            from silver.quarantine_transactions group by 1 order by 2 desc""")
        y_cols, y_rows = _q(con, """
            select left(year_month, 4) as year, market,
                   round(sum(gross_revenue), 0) as gross_revenue, round(sum(returns_value), 0) as returns,
                   round(sum(net_revenue), 0) as net_revenue, sum(orders) as orders,
                   round(sum(returns_value) / sum(gross_revenue), 4) as return_rate
            from gold.mart_monthly_kpis group by 1, 2 order by 1, 2""")
        s_cols, s_rows = _q(con, """
            select segment, count(*) as customers, round(sum(net_revenue), 0) as net_revenue,
                   round(100.0 * sum(net_revenue) / sum(sum(net_revenue)) over (), 1) as revenue_share_pct
            from gold.mart_customer_rfm group by 1 order by 3 desc""")
        h_cols, h_rows = _q(con, """
            select stock_code, description, list_price, cast(valid_from as date) as valid_from,
                   cast(valid_to as date) as valid_to
            from gold.dim_product
            where stock_code in (
                select stock_code from gold.dim_product group by 1 order by count(*) desc, 1 limit 1)
            order by valid_from""")
        kpi = con.execute("""
            select year_month, market, net_revenue from gold.mart_monthly_kpis order by 1, 2""").fetchall()
    finally:
        con.close()

    _chart(kpi, out_dir / "monthly_net_revenue.png")
    (out_dir / "metrics.json").write_text(json.dumps(m, indent=2, default=str))

    md = [
        "# Pipeline results",
        "",
        f"Written by `rlh report` on {date.today().isoformat()}.",
        "",
        "## Totals",
        "",
        _table(["Metric", "Value"], [(k.replace("_", " "), v) for k, v in m.items()]),
        "",
        "Every bronze row ends up either in `fct_sales` or in quarantine; a dbt test checks this per batch.",
        "",
        "## Quarantined lines by rule",
        "",
        _table(q_cols, q_rows),
        "",
        "## Net sales by year and market (merchandise only)",
        "",
        _table(y_cols, y_rows),
        "",
        "![Monthly net revenue](monthly_net_revenue.png)",
        "",
        "## Customer segments (RFM)",
        "",
        _table(s_cols, s_rows),
        "",
        "## Product history example (SCD type 2)",
        "",
        "The product with the most versions in the snapshot:",
        "",
        _table(h_cols, h_rows),
        "",
        "## Batch runs",
        "",
        "One `dbt build` per monthly batch, in order. Each build runs every model, snapshot and test.",
        "",
        _table(runs_cols, runs),
        "",
    ]
    (out_dir / "summary.md").write_text("\n".join(md))
    return m


def _chart(rows: list[tuple], path: Path) -> None:
    months = sorted({r[0] for r in rows})
    fig, ax = plt.subplots(figsize=(10, 4))
    for market in ("United Kingdom", "International"):
        vals = {r[0]: r[2] for r in rows if r[1] == market}
        ax.plot(months, [vals.get(mo, 0) / 1000 for mo in months], marker="o", ms=3, label=market)
    ax.set_ylabel("Net revenue (GBP thousands)")
    ax.set_title("Monthly net revenue, merchandise only")
    ax.set_xticks(range(0, len(months), max(1, len(months) // 12)))
    ax.set_xticklabels(months[:: max(1, len(months) // 12)], rotation=45, ha="right")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
