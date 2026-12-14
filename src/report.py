"""
report.py
---------
Automated reporting: turns the analysis results into
  * PNG charts in reports/charts/ (used in the README)
  * a one-page dashboard image: reports/charts/dashboard_overview.png
  * a formatted Excel workbook: reports/Sales_Analysis_Report.xlsx
    (KPI summary, insights, every analysis table, native Excel charts)

Run:  python src/report.py   (after analysis.py)
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import analysis

ROOT = Path(__file__).resolve().parents[1]
CHARTS_DIR = ROOT / "reports" / "charts"
EXCEL_PATH = ROOT / "reports" / "Sales_Analysis_Report.xlsx"

# Colour palette (validated categorical palette, light mode)
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
SEQ_BLUES = ["#eaf2fc", "#bcd6f6", "#7fb1ec", "#4a8fe3", "#257de0", "#1559a8"]

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.edgecolor": GRID,
        "axes.labelcolor": MUTED,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.titlecolor": TEXT,
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "axes.axisbelow": True,
        "figure.dpi": 110,
        "savefig.bbox": "tight",
    }
)

lakh = mticker.FuncFormatter(lambda x, _: f"₹{x / 1e5:.0f}L")
crore = mticker.FuncFormatter(lambda x, _: f"₹{x / 1e7:.1f}Cr")


# --------------------------------------------------------------------------- #
# Charts
# --------------------------------------------------------------------------- #
def plot_monthly_trend(ax, monthly: pd.DataFrame) -> None:
    x = range(len(monthly))
    ax.plot(x, monthly["revenue"], color=BLUE, lw=2, marker="o", ms=4, label="Monthly revenue")
    ax.plot(x, monthly["moving_avg_3m"], color=ORANGE, lw=2, ls="--", label="3-month moving average")
    ax.yaxis.set_major_formatter(lakh)
    ticks = list(range(0, len(monthly), 3))
    ax.set_xticks(ticks, [monthly["year_month"].iloc[i] for i in ticks], rotation=0)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, loc="upper left")
    peak = monthly["revenue"].idxmax()
    ax.annotate(
        f"Peak {monthly['year_month'][peak]}\n₹{monthly['revenue'][peak] / 1e7:.2f} Cr",
        (peak, monthly["revenue"][peak]),
        xytext=(-95, -12), textcoords="offset points", color=TEXT, fontsize=9,
        arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8),
    )
    ax.set_title("Monthly revenue — festive peaks every Oct–Nov")


def plot_category(ax, cat: pd.DataFrame) -> None:
    c = cat.sort_values("revenue")
    bars = ax.barh(c["category"], c["revenue"], color=BLUE, height=0.6)
    ax.xaxis.set_major_formatter(crore)
    ax.grid(axis="y", visible=False)
    for b, m in zip(bars, c["margin_pct"]):
        ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f"  {m}% margin", va="center", color=MUTED, fontsize=9)
    ax.set_xlim(0, c["revenue"].max() * 1.28)
    ax.set_title("Revenue by category")


def plot_segments(ax, seg: pd.DataFrame) -> None:
    s = seg.sort_values("revenue_share_pct")
    bars = ax.barh(s["segment"], s["revenue_share_pct"], color=AQUA, height=0.6)
    ax.xaxis.set_major_formatter(mticker.PercentFormatter(decimals=0))
    ax.grid(axis="y", visible=False)
    for b, n in zip(bars, s["customers"]):
        ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f"  {n:,} customers", va="center", color=MUTED, fontsize=9)
    ax.set_xlim(0, s["revenue_share_pct"].max() * 1.35)
    ax.set_title("Revenue share by RFM customer segment")


def plot_payment(ax, pay: pd.DataFrame) -> None:
    p = pay.sort_values("failed_order_pct")
    colors = [ORANGE if m == "Cash on Delivery" else BLUE for m in p["payment_method"]]
    bars = ax.barh(p["payment_method"], p["failed_order_pct"], color=colors, height=0.6)
    ax.xaxis.set_major_locator(mticker.MultipleLocator(5))
    ax.xaxis.set_major_formatter(mticker.PercentFormatter(decimals=0))
    ax.grid(axis="y", visible=False)
    for b in bars:
        ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f" {b.get_width():.1f}%", va="center", color=TEXT, fontsize=9)
    ax.set_xlim(0, p["failed_order_pct"].max() * 1.2)
    ax.set_title("Returned + cancelled orders by payment method")


def plot_cohort(ax, cohort: pd.DataFrame) -> None:
    from matplotlib.colors import LinearSegmentedColormap

    piv = cohort.pivot(index="cohort_month", columns="months_since_first", values="retention_pct")
    piv = piv.loc[piv.index < "2025-07"].drop(columns=0)  # cohorts with 6 full months of history
    cmap = LinearSegmentedColormap.from_list("blues", SEQ_BLUES)
    im = ax.imshow(piv.values, cmap=cmap, aspect="auto", vmin=0, vmax=max(40, piv.values.max()))
    ax.set_xticks(range(piv.shape[1]), [f"+{c}m" for c in piv.columns])
    ax.set_yticks(range(piv.shape[0]), piv.index)
    ax.grid(False)
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            v = piv.values[i, j]
            if pd.notna(v):
                ax.text(j, i, f"{v:.0f}%", ha="center", va="center", fontsize=7.5, color="white" if v > 28 else TEXT)
    plt.colorbar(im, ax=ax, fraction=0.03, format=mticker.PercentFormatter(decimals=0))
    ax.set_title("Customer retention by first-purchase month")


def save_single(plot_fn, data, name: str, size=(9, 4.5)) -> Path:
    fig, ax = plt.subplots(figsize=size)
    plot_fn(ax, data)
    path = CHARTS_DIR / name
    fig.savefig(path)
    plt.close(fig)
    return path


def dashboard_overview(sql: dict[str, pd.DataFrame], seg: pd.DataFrame) -> Path:
    k = sql["kpi_summary"].iloc[0]
    yoy = sql["yoy_growth"]["revenue_growth_pct"].dropna().iloc[-1]
    fig = plt.figure(figsize=(16, 10))
    gs = fig.add_gridspec(3, 2, height_ratios=[0.3, 1, 1], hspace=0.42, wspace=0.28, top=0.9)
    fig.suptitle("E-commerce Sales Dashboard  ·  Jan 2024 – Dec 2025", x=0.06, y=0.965, ha="left", fontsize=17, fontweight="bold", color=TEXT)

    tiles = [
        ("Revenue", analysis.inr(k.total_revenue)),
        ("YoY growth", f"+{yoy}%"),
        ("Profit margin", f"{k.profit_margin_pct}%"),
        ("Orders delivered", f"{int(k.delivered_orders):,}"),
        ("Avg order value", analysis.inr(k.avg_order_value)),
        ("Return rate", f"{k.return_rate_pct}%"),
    ]
    tile_ax = fig.add_subplot(gs[0, :])
    tile_ax.axis("off")
    for i, (label, value) in enumerate(tiles):
        x = i / len(tiles)
        tile_ax.add_patch(plt.Rectangle((x + 0.005, 0.05), 1 / len(tiles) - 0.012, 0.9, transform=tile_ax.transAxes,
                                        facecolor="#f5f7fa", edgecolor=GRID, lw=1))
        tile_ax.text(x + 0.02, 0.68, label, transform=tile_ax.transAxes, color=MUTED, fontsize=11)
        tile_ax.text(x + 0.02, 0.2, value, transform=tile_ax.transAxes, color=TEXT, fontsize=20, fontweight="bold")

    plot_monthly_trend(fig.add_subplot(gs[1, 0]), sql["monthly_trend"])
    plot_category(fig.add_subplot(gs[1, 1]), sql["category_performance"])
    plot_segments(fig.add_subplot(gs[2, 0]), seg)
    plot_payment(fig.add_subplot(gs[2, 1]), sql["payment_method_analysis"])
    fig.text(0.06, 0.035, "Source: synthetic dataset generated by src/generate_data.py · Revenue = delivered orders only",
             color=MUTED, fontsize=9)
    path = CHARTS_DIR / "dashboard_overview.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def make_charts(sql: dict[str, pd.DataFrame], seg: pd.DataFrame) -> list[Path]:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    return [
        save_single(plot_monthly_trend, sql["monthly_trend"], "monthly_revenue_trend.png"),
        save_single(plot_category, sql["category_performance"], "category_revenue.png"),
        save_single(plot_segments, seg, "rfm_segments.png"),
        save_single(plot_payment, sql["payment_method_analysis"], "payment_failures.png"),
        save_single(plot_cohort, sql["cohort_retention"], "cohort_retention.png", size=(9, 6)),
        dashboard_overview(sql, seg),
    ]


# --------------------------------------------------------------------------- #
# Excel report
# --------------------------------------------------------------------------- #
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
THIN = Side(style="thin", color="D9D9D9")


def write_table(ws, df: pd.DataFrame, start_row: int = 1) -> None:
    for j, col in enumerate(df.columns, start=1):
        c = ws.cell(row=start_row, column=j, value=col.replace("_", " ").title())
        c.fill, c.font = HEADER_FILL, HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, row in enumerate(df.itertuples(index=False), start=start_row + 1):
        for j, val in enumerate(row, start=1):
            val = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
            c = ws.cell(row=i, column=j, value=val)
            c.border = Border(bottom=THIN)
            col = df.columns[j - 1]
            if isinstance(val, (int, float)):
                if "pct" in col:
                    c.number_format = '0.0"%"'
                elif any(w in col for w in ["revenue", "profit", "monetary", "value"]):
                    c.number_format = '"₹"#,##,##0'
                else:
                    c.number_format = "#,##0.####" if isinstance(val, float) else "#,##0"
    for j, col in enumerate(df.columns, start=1):
        width = max(len(str(col)), *(len(str(v)) for v in df[col].head(200))) + 3
        ws.column_dimensions[get_column_letter(j)].width = min(width, 45)
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)


def build_excel(results: dict) -> Path:
    sql, seg = results["sql"], results["segments"]
    wb = Workbook()

    # --- Summary sheet ---
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = "E-commerce Sales Analysis Report"
    ws["A1"].font = Font(size=16, bold=True, color="1F4E78")
    ws["A2"] = f"Generated automatically on {datetime.now():%d %b %Y %H:%M} · Period: Jan 2024 – Dec 2025"
    ws["A2"].font = Font(italic=True, color="666666")
    k = sql["kpi_summary"].T.reset_index()
    k.columns = ["metric", "value"]
    write_table(ws, k, start_row=4)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 26, 18

    ws["D4"] = "Key insights"
    ws["D4"].font = Font(size=13, bold=True, color="1F4E78")
    insight_lines = [
        l.split(". ", 1)[1].replace("**", "")
        for l in (analysis.REPORTS_DIR / "insights.md").read_text(encoding="utf-8").splitlines()
        if l[:2] in {f"{i}." for i in range(1, 10)}
    ]
    for i, line in enumerate(insight_lines, start=5):
        ws.cell(row=i, column=4, value=f"• {line}").alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[i].height = 45
    ws.column_dimensions["D"].width = 110

    # --- one sheet per analysis ---
    sheets = {
        "Monthly Trend": sql["monthly_trend"],
        "YoY Growth": sql["yoy_growth"],
        "Categories": sql["category_performance"],
        "Top Products": sql["top_products_by_category"],
        "Cities": sql["city_performance"],
        "Payments": sql["payment_method_analysis"],
        "Festive vs Regular": sql["festive_vs_regular"],
        "Customer Pareto": sql["customer_pareto"],
        "RFM Segments": seg,
        "Cohort Retention": sql["cohort_retention"],
        "Statistical Tests": results["stats_table"],
    }
    for name, df in sheets.items():
        write_table(wb.create_sheet(name), df)

    # --- native Excel charts ---
    ws = wb["Monthly Trend"]
    n = len(sql["monthly_trend"])
    line = LineChart()
    line.title, line.height, line.width = "Monthly revenue (₹)", 9, 22
    line.add_data(Reference(ws, min_col=2, min_row=1, max_row=n + 1), titles_from_data=True)
    line.add_data(Reference(ws, min_col=5, min_row=1, max_row=n + 1), titles_from_data=True)
    line.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n + 1))
    ws.add_chart(line, "H2")

    ws = wb["Categories"]
    n = len(sql["category_performance"])
    bar = BarChart()
    bar.type, bar.title, bar.height, bar.width = "bar", "Revenue by category (₹)", 8, 16
    bar.add_data(Reference(ws, min_col=2, min_row=1, max_row=n + 1), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n + 1))
    bar.legend = None
    ws.add_chart(bar, "J2")

    wb.save(EXCEL_PATH)
    return EXCEL_PATH


def run(results: dict | None = None) -> None:
    results = results or analysis.run()
    charts = make_charts(results["sql"], results["segments"])
    xlsx = build_excel(results)
    print(f"Report complete: {len(charts)} charts in {CHARTS_DIR.relative_to(ROOT)}, workbook {xlsx.relative_to(ROOT)}")


if __name__ == "__main__":
    run()
