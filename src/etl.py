"""
etl.py
------
Extract -> Transform -> Load pipeline.

  Extract   : read raw CSVs from data/raw/
  Transform : clean the data (dates, text, duplicates, missing values, invalid
              prices), derive business columns (revenue, discount, profit) and
              model it as a star schema (1 fact table + 3 dimensions)
  Validate  : run data-quality checks and write reports/data_quality_report.md
  Load      : load the star schema into a SQLite warehouse (warehouse/warehouse.db)
              and export clean CSVs to data/processed/ for Power BI / Tableau

Run:  python src/etl.py
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
WAREHOUSE = ROOT / "warehouse" / "warehouse.db"
SCHEMA_SQL = ROOT / "sql" / "schema.sql"
REPORTS_DIR = ROOT / "reports"

CITY_LOOKUP = {
    "mumbai": ("Mumbai", "Maharashtra", "West"),
    "pune": ("Pune", "Maharashtra", "West"),
    "nagpur": ("Nagpur", "Maharashtra", "West"),
    "ahmedabad": ("Ahmedabad", "Gujarat", "West"),
    "delhi": ("Delhi", "Delhi", "North"),
    "jaipur": ("Jaipur", "Rajasthan", "North"),
    "lucknow": ("Lucknow", "Uttar Pradesh", "North"),
    "bengaluru": ("Bengaluru", "Karnataka", "South"),
    "hyderabad": ("Hyderabad", "Telangana", "South"),
    "chennai": ("Chennai", "Tamil Nadu", "South"),
    "kochi": ("Kochi", "Kerala", "South"),
    "kolkata": ("Kolkata", "West Bengal", "East"),
    "bhubaneswar": ("Bhubaneswar", "Odisha", "East"),
    "indore": ("Indore", "Madhya Pradesh", "Central"),
}

PAYMENT_LOOKUP = {
    "upi": "UPI",
    "credit card": "Credit Card",
    "debit card": "Debit Card",
    "cash on delivery": "Cash on Delivery",
    "cod": "Cash on Delivery",
    "net banking": "Net Banking",
    "wallet": "Wallet",
}

DATE_FORMATS = ["%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y"]


@dataclass
class QualityLog:
    """Collects what the cleaning step found and fixed, for the data-quality report."""

    items: list[tuple[str, int, str]] = field(default_factory=list)

    def add(self, issue: str, count: int, action: str) -> None:
        self.items.append((issue, int(count), action))


# --------------------------------------------------------------------------- #
# Extract
# --------------------------------------------------------------------------- #
def extract(raw_dir: Path = RAW_DIR) -> dict[str, pd.DataFrame]:
    return {
        "orders": pd.read_csv(raw_dir / "orders.csv"),
        "customers": pd.read_csv(raw_dir / "customers.csv"),
        "products": pd.read_csv(raw_dir / "products.csv"),
    }


# --------------------------------------------------------------------------- #
# Transform
# --------------------------------------------------------------------------- #
def parse_mixed_dates(s: pd.Series) -> pd.Series:
    """Parse a column that contains several date formats; try each format in turn."""
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    for fmt in DATE_FORMATS:
        missing = out.isna()
        out.loc[missing] = pd.to_datetime(s[missing], format=fmt, errors="coerce")
    return out


def clean_customers(df: pd.DataFrame, log: QualityLog) -> pd.DataFrame:
    df = df.copy()
    key = df["city"].str.strip().str.lower()
    changed = (df["city"].notna()) & (df["city"] != key.map(lambda k: CITY_LOOKUP.get(k, (None,))[0]))
    log.add("Customer city with wrong casing / extra spaces", changed.sum(), "Trimmed and standardised to proper case")

    mapped = key.map(CITY_LOOKUP)
    df["city"] = mapped.map(lambda t: t[0] if isinstance(t, tuple) else "Unknown")
    df["state"] = mapped.map(lambda t: t[1] if isinstance(t, tuple) else "Unknown")
    df["region"] = mapped.map(lambda t: t[2] if isinstance(t, tuple) else "Unknown")
    log.add("Customer city missing", (df["city"] == "Unknown").sum(), "Labelled as 'Unknown' (kept the customer)")

    df["age_group"] = pd.cut(df["age"], bins=[17, 24, 34, 44, 60], labels=["18-24", "25-34", "35-44", "45-60"]).astype(str)
    df["signup_date"] = pd.to_datetime(df["signup_date"]).dt.date
    return df


def clean_orders(df: pd.DataFrame, products: pd.DataFrame, log: QualityLog) -> pd.DataFrame:
    df = df.copy()

    # 1. exact duplicate rows
    dup = df.duplicated()
    log.add("Exact duplicate order rows", dup.sum(), "Removed")
    df = df[~dup]
    # any remaining duplicate order_id (same id, different values) -> keep first
    dup_id = df.duplicated("order_id")
    log.add("Duplicate order_id with conflicting values", dup_id.sum(), "Kept first occurrence")
    df = df[~dup_id]

    # 2. mixed date formats
    non_iso = ~df["order_date"].str.match(r"^\d{4}-\d{2}-\d{2}")
    log.add("Order dates not in ISO format (DD-MM-YYYY, DD/MM/YYYY)", non_iso.sum(), "Parsed with multiple formats")
    df["order_ts"] = parse_mixed_dates(df["order_date"])
    bad_date = df["order_ts"].isna()
    log.add("Unparseable order dates", bad_date.sum(), "Removed")
    df = df[~bad_date]

    # 3. payment method labels
    key = df["payment_method"].str.strip().str.lower()
    std = key.map(PAYMENT_LOOKUP).fillna("Other")
    log.add("Inconsistent payment method labels", (std != df["payment_method"]).sum(), "Standardised (e.g. 'upi ', 'COD')")
    df["payment_method"] = std

    # 4. missing quantity -> median (orders exist, quantity is the most common value)
    miss_q = df["quantity"].isna()
    median_q = int(df["quantity"].median())
    log.add("Missing quantity", miss_q.sum(), f"Imputed with median quantity ({median_q})")
    df["quantity"] = df["quantity"].fillna(median_q).astype(int)

    # 5. invalid unit price -> replace with product list price
    bad_price = df["unit_price"] <= 0
    log.add("Zero / negative unit price", bad_price.sum(), "Replaced with product list price")
    list_price = df["product_id"].map(products.set_index("product_id")["list_price"])
    df.loc[bad_price, "unit_price"] = list_price[bad_price]

    # 6. derived business columns
    cost = df["product_id"].map(products.set_index("product_id")["unit_cost"])
    df["gross_amount"] = (df["quantity"] * df["unit_price"]).round(2)
    df["discount_amount"] = (df["gross_amount"] * df["discount_pct"]).round(2)
    df["net_revenue"] = (df["gross_amount"] - df["discount_amount"]).round(2)
    df["cost_amount"] = (df["quantity"] * cost).round(2)
    df["profit"] = (df["net_revenue"] - df["cost_amount"]).round(2)
    return df.drop(columns=["order_date"])


def build_dim_date(dates: pd.Series) -> pd.DataFrame:
    full = pd.date_range(dates.min().normalize(), dates.max().normalize(), freq="D")
    return pd.DataFrame(
        {
            "date_key": full.strftime("%Y%m%d").astype(int),
            "full_date": full.date,
            "year": full.year,
            "quarter": "Q" + full.quarter.astype(str),
            "month": full.month,
            "month_name": full.strftime("%b"),
            "year_month": full.strftime("%Y-%m"),
            "week_of_year": full.isocalendar().week.astype(int).values,
            "day_name": full.strftime("%A"),
            "is_weekend": (full.dayofweek >= 5).astype(int),
            "is_festive_season": full.month.isin([10, 11]).astype(int),
        }
    )


def transform(raw: dict[str, pd.DataFrame], log: QualityLog) -> dict[str, pd.DataFrame]:
    products = raw["products"].copy()
    customers = clean_customers(raw["customers"], log)
    orders = clean_orders(raw["orders"], products, log)

    unknown_cust = ~orders["customer_id"].isin(customers["customer_id"])
    log.add("Orders with unknown customer_id", unknown_cust.sum(), "Removed")
    orders = orders[~unknown_cust]

    customers.insert(0, "customer_key", range(1, len(customers) + 1))
    products.insert(0, "product_key", range(1, len(products) + 1))
    dim_date = build_dim_date(orders["order_ts"])

    fact = (
        orders.merge(customers[["customer_id", "customer_key"]], on="customer_id")
        .merge(products[["product_id", "product_key"]], on="product_id")
        .assign(date_key=lambda d: d["order_ts"].dt.strftime("%Y%m%d").astype(int))
    )
    fact = fact[
        [
            "order_id", "date_key", "customer_key", "product_key", "order_ts", "quantity",
            "unit_price", "discount_pct", "gross_amount", "discount_amount", "net_revenue",
            "cost_amount", "profit", "payment_method", "channel", "order_status",
        ]
    ].sort_values("order_ts", ignore_index=True)

    dim_customer = customers[
        ["customer_key", "customer_id", "gender", "age", "age_group", "city", "state", "region", "signup_date"]
    ]
    return {"dim_customer": dim_customer, "dim_product": products, "dim_date": dim_date, "fact_sales": fact}


# --------------------------------------------------------------------------- #
# Validate
# --------------------------------------------------------------------------- #
def validate(tables: dict[str, pd.DataFrame]) -> list[tuple[str, bool, str]]:
    """Return (check, passed, detail) for each data-quality rule. The pipeline stops if any fails."""
    f = tables["fact_sales"]
    checks = [
        ("order_id is unique", f["order_id"].is_unique, f"{len(f):,} rows"),
        ("No nulls in key columns", not f[["order_id", "date_key", "customer_key", "product_key"]].isna().any().any(), ""),
        ("All quantities > 0", bool((f["quantity"] > 0).all()), f"min={f['quantity'].min()}"),
        ("All unit prices > 0", bool((f["unit_price"] > 0).all()), f"min={f['unit_price'].min():.2f}"),
        ("Discount between 0 and 100%", bool(f["discount_pct"].between(0, 1).all()), ""),
        (
            "net_revenue = gross - discount",
            bool(np.allclose(f["net_revenue"], f["gross_amount"] - f["discount_amount"], atol=0.02)),
            "",
        ),
        ("Every date_key exists in dim_date", bool(f["date_key"].isin(tables["dim_date"]["date_key"]).all()), ""),
        (
            "Payment methods standardised",
            set(f["payment_method"]) <= set(PAYMENT_LOOKUP.values()),
            ", ".join(sorted(f["payment_method"].unique())),
        ),
    ]
    return checks


def write_quality_report(log: QualityLog, checks, raw_rows: int, clean_rows: int) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Data Quality Report",
        "",
        f"Raw order rows: **{raw_rows:,}**  →  Clean order rows loaded: **{clean_rows:,}**",
        "",
        "## Issues found and fixed",
        "",
        "| Issue | Rows affected | Action taken |",
        "|---|---:|---|",
        *[f"| {i} | {c:,} | {a} |" for i, c, a in log.items],
        "",
        "## Validation checks after cleaning",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
        *[f"| {name} | {'✅ PASS' if ok else '❌ FAIL'} | {detail} |" for name, ok, detail in checks],
        "",
    ]
    path = REPORTS_DIR / "data_quality_report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# Load
# --------------------------------------------------------------------------- #
def load(tables: dict[str, pd.DataFrame], db_path: Path = WAREHOUSE) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as con:
        con.executescript(SCHEMA_SQL.read_text())
        for name in ["dim_customer", "dim_product", "dim_date", "fact_sales"]:
            df = tables[name].copy()
            if name == "fact_sales":
                df["order_ts"] = df["order_ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
            df.to_sql(name, con, if_exists="append", index=False)
            df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False)  # for Power BI / Tableau


def run() -> dict[str, pd.DataFrame]:
    log = QualityLog()
    raw = extract()
    tables = transform(raw, log)
    checks = validate(tables)
    report = write_quality_report(log, checks, len(raw["orders"]), len(tables["fact_sales"]))
    failed = [c for c in checks if not c[1]]
    if failed:
        raise ValueError(f"Data-quality checks failed: {failed}. See {report}")
    load(tables)
    print(f"ETL complete: {len(tables['fact_sales']):,} orders loaded into {WAREHOUSE.relative_to(ROOT)}")
    print(f"Data-quality report: {report.relative_to(ROOT)}")
    return tables


if __name__ == "__main__":
    run()
