"""
analysis.py
-----------
1. Runs every business query in sql/analysis_queries.sql against the warehouse
   and saves each result to reports/tables/<name>.csv
2. Runs statistical analysis in Python (Pandas, NumPy, SciPy):
     * Welch's t-test  – is festive-season order value really different?
     * Chi-square test – are Cash-on-Delivery orders more likely to fail?
     * Spearman correlation – does a bigger discount mean more units per order?
     * Linear trend    – how fast is monthly revenue growing?
     * RFM segmentation – group customers into Champions, Loyal, At Risk, ...
3. Writes the key findings to reports/insights.md

Run:  python src/analysis.py   (after etl.py)
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "warehouse" / "warehouse.db"
QUERIES_SQL = ROOT / "sql" / "analysis_queries.sql"
TABLES_DIR = ROOT / "reports" / "tables"
REPORTS_DIR = ROOT / "reports"


# --------------------------------------------------------------------------- #
# SQL layer
# --------------------------------------------------------------------------- #
def load_queries(path: Path = QUERIES_SQL) -> dict[str, str]:
    """Split the .sql file into {name: query} using the '-- name:' markers."""
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"^-- name:\s*(\w+)\s*$", text, flags=re.MULTILINE)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


def run_sql_queries(con: sqlite3.Connection) -> dict[str, pd.DataFrame]:
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, query in load_queries().items():
        df = pd.read_sql_query(query, con)
        df.to_csv(TABLES_DIR / f"{name}.csv", index=False)
        results[name] = df
    return results


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #
def load_sales(con: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT f.*, d.year_month, d.is_festive_season, p.category
        FROM fact_sales f
        JOIN dim_date d    ON d.date_key = f.date_key
        JOIN dim_product p ON p.product_key = f.product_key
        """,
        con,
    )


def festive_ttest(sales: pd.DataFrame) -> dict:
    d = sales[sales["order_status"] == "Delivered"]
    fest = d.loc[d["is_festive_season"] == 1, "net_revenue"]
    reg = d.loc[d["is_festive_season"] == 0, "net_revenue"]
    t, p = stats.ttest_ind(fest, reg, equal_var=False)  # Welch's t-test
    return {"festive_aov": fest.mean(), "regular_aov": reg.mean(), "t_stat": t, "p_value": p}


def cod_chi_square(sales: pd.DataFrame) -> dict:
    s = sales.assign(
        is_cod=sales["payment_method"].eq("Cash on Delivery"),
        failed=sales["order_status"].ne("Delivered"),
    )
    table = pd.crosstab(s["is_cod"], s["failed"])
    chi2, p, dof, _ = stats.chi2_contingency(table)
    rates = s.groupby("is_cod")["failed"].mean()
    return {"cod_fail_rate": rates.get(True, np.nan), "other_fail_rate": rates.get(False, np.nan), "chi2": chi2, "p_value": p}


def discount_quantity_corr(sales: pd.DataFrame) -> dict:
    rho, p = stats.spearmanr(sales["discount_pct"], sales["quantity"])
    return {"spearman_rho": rho, "p_value": p}


def revenue_trend(monthly: pd.DataFrame) -> dict:
    y = monthly["revenue"].to_numpy(dtype=float)
    x = np.arange(len(y))
    fit = stats.linregress(x, y)
    return {"slope_per_month": fit.slope, "r_squared": fit.rvalue**2, "p_value": fit.pvalue}


def rfm_segments(rfm: pd.DataFrame) -> pd.DataFrame:
    """Score Recency, Frequency, Monetary 1-5 using quintiles and map to segments."""
    df = rfm.copy()
    # rank(method='first') avoids duplicate bin edges when many customers share a value
    df["R"] = pd.qcut(df["recency_days"].rank(method="first"), 5, labels=[5, 4, 3, 2, 1]).astype(int)
    df["F"] = pd.qcut(df["frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    df["M"] = pd.qcut(df["monetary"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)

    def segment(row) -> str:
        r, f, m = row["R"], row["F"], row["M"]
        if r >= 4 and f >= 4 and m >= 4:
            return "Champions"
        if f >= 4 and m >= 3:
            return "Loyal Customers"
        if r >= 4 and f <= 2:
            return "New / Promising"
        if r <= 2 and f >= 3:
            return "At Risk"
        if r <= 2 and f <= 2:
            return "Hibernating"
        return "Needs Attention"

    df["segment"] = df.apply(segment, axis=1)
    return df


# --------------------------------------------------------------------------- #
# Insights
# --------------------------------------------------------------------------- #
def inr(x: float) -> str:
    """Format a rupee amount in lakhs / crores, the way Indian businesses report it."""
    if abs(x) >= 1e7:
        return f"₹{x / 1e7:.2f} Cr"
    if abs(x) >= 1e5:
        return f"₹{x / 1e5:.2f} L"
    return f"₹{x:,.0f}"


def sig(p: float) -> str:
    return "statistically significant (p < 0.05)" if p < 0.05 else "not statistically significant (p ≥ 0.05)"


def write_insights(res: dict[str, pd.DataFrame], st: dict, seg_summary: pd.DataFrame) -> Path:
    k = res["kpi_summary"].iloc[0]
    yoy = res["yoy_growth"].dropna(subset=["revenue_growth_pct"]).iloc[-1]
    cat = res["category_performance"]
    top_cat = cat.iloc[0]
    worst_return = cat.sort_values("return_rate_pct", ascending=False).iloc[0]
    best_margin = cat.sort_values("margin_pct", ascending=False).iloc[0]
    city = res["city_performance"].iloc[0]
    pareto = res["customer_pareto"]
    top20 = pareto.loc[pareto["customer_decile"] == 2, "cumulative_share_pct"].iloc[0]
    monthly = res["monthly_trend"]
    peak = monthly.loc[monthly["revenue"].idxmax()]
    fvr = res["festive_vs_regular"].set_index("season")
    lift = fvr.loc["Festive (Oct-Nov)", "revenue_per_day"] / fvr.loc["Regular", "revenue_per_day"] - 1
    t, chi, corr, trend = st["ttest"], st["chi"], st["corr"], st["trend"]
    champions = seg_summary.loc[seg_summary["segment"] == "Champions"].iloc[0]
    at_risk = seg_summary.loc[seg_summary["segment"] == "At Risk"].iloc[0]

    lines = [
        "# Key Insights",
        "",
        "_Auto-generated by `src/analysis.py` from the warehouse. Numbers come from a synthetic dataset._",
        "",
        "## Headline KPIs",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Total revenue (delivered orders) | {inr(k.total_revenue)} |",
        f"| Total profit | {inr(k.total_profit)} ({k.profit_margin_pct}% margin) |",
        f"| Delivered orders | {int(k.delivered_orders):,} |",
        f"| Active customers | {int(k.active_customers):,} |",
        f"| Average order value | {inr(k.avg_order_value)} |",
        f"| Return rate / Cancellation rate | {k.return_rate_pct}% / {k.cancel_rate_pct}% |",
        "",
        "## Findings",
        "",
        f"1. **Growth:** revenue grew **{yoy.revenue_growth_pct}%** year over year in {int(yoy.year)}. "
        f"The monthly trend adds about {inr(trend['slope_per_month'])} per month (R² = {trend['r_squared']:.2f}).",
        f"2. **Seasonality:** the festive season (Oct–Nov) earns **{lift * 100:.0f}% more revenue per day** than the rest "
        f"of the year; the best month was **{peak.year_month}** ({inr(peak.revenue)}).",
        f"3. **Festive order value:** average order value is {inr(t['festive_aov'])} in the festive season vs "
        f"{inr(t['regular_aov'])} otherwise — Welch's t-test says this difference is {sig(t['p_value'])}.",
        f"4. **Categories:** **{top_cat.category}** brings the most revenue ({inr(top_cat.revenue)}), "
        f"but **{best_margin.category}** has the best margin ({best_margin.margin_pct}%). "
        f"**{worst_return.category}** has the highest return rate ({worst_return.return_rate_pct}%).",
        f"5. **Customers:** the top 20% of customers bring **{top20}%** of revenue. "
        f"{int(champions.customers):,} 'Champions' generate {champions.revenue_share_pct}% of revenue, while "
        f"{int(at_risk.customers):,} customers are 'At Risk' (used to buy often, not recently).",
        f"6. **Cities:** **{city.city}** is the top city with {city.revenue_share_pct}% of revenue.",
        f"7. **Payments:** {chi['cod_fail_rate'] * 100:.1f}% of Cash-on-Delivery orders fail (returned/cancelled) vs "
        f"{chi['other_fail_rate'] * 100:.1f}% for prepaid orders — chi-square test: {sig(chi['p_value'])}.",
        f"8. **Discounts:** discount and units per order have a Spearman correlation of {corr['spearman_rho']:.2f} "
        f"({sig(corr['p_value'])}): bigger discounts go with bigger baskets.",
        "",
        "## Recommendations",
        "",
        f"- Plan inventory, delivery staff and ad budget for **Oct–Nov** — demand is far above normal.",
        f"- Run a win-back campaign (coupon / email) for the **{int(at_risk.customers):,} At-Risk** customers.",
        f"- Investigate **{worst_return.category}** returns (sizing guides, better product photos).",
        (
            "- Offer a small prepaid (UPI) discount to move customers away from Cash on Delivery, "
            "which fails significantly more often."
            if chi["p_value"] < 0.05 and chi["cod_fail_rate"] > chi["other_fail_rate"]
            else "- Cash on Delivery does not fail more often than prepaid orders, so no payment change is needed."
        ),
        "",
    ]
    path = REPORTS_DIR / "insights.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run() -> dict:
    with sqlite3.connect(WAREHOUSE) as con:
        res = run_sql_queries(con)
        sales = load_sales(con)

    st = {
        "ttest": festive_ttest(sales),
        "chi": cod_chi_square(sales),
        "corr": discount_quantity_corr(sales),
        "trend": revenue_trend(res["monthly_trend"]),
    }

    rfm = rfm_segments(res["rfm_base"])
    rfm.to_csv(TABLES_DIR / "rfm_segments.csv", index=False)
    seg = (
        rfm.groupby("segment")
        .agg(customers=("customer_id", "count"), revenue=("monetary", "sum"), avg_recency_days=("recency_days", "mean"))
        .assign(revenue_share_pct=lambda d: (100 * d["revenue"] / d["revenue"].sum()).round(1))
        .sort_values("revenue", ascending=False)
        .reset_index()
    )
    seg["avg_recency_days"] = seg["avg_recency_days"].round(0)
    seg.to_csv(TABLES_DIR / "rfm_segment_summary.csv", index=False)

    stats_df = pd.DataFrame(
        [
            ["Festive vs regular order value", "Welch's t-test", st["ttest"]["t_stat"], st["ttest"]["p_value"]],
            ["COD vs prepaid failed orders", "Chi-square test", st["chi"]["chi2"], st["chi"]["p_value"]],
            ["Discount vs quantity", "Spearman correlation", st["corr"]["spearman_rho"], st["corr"]["p_value"]],
            ["Monthly revenue trend", "Linear regression (R²)", st["trend"]["r_squared"], st["trend"]["p_value"]],
        ],
        columns=["question", "method", "statistic", "p_value"],
    )
    stats_df.to_csv(TABLES_DIR / "statistical_tests.csv", index=False)

    path = write_insights(res, st, seg)
    print(f"Analysis complete: {len(res)} SQL queries + statistical tests. Insights: {path.relative_to(ROOT)}")
    return {"sql": res, "stats": st, "stats_table": stats_df, "rfm": rfm, "segments": seg}


if __name__ == "__main__":
    run()
