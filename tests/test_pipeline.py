"""Unit tests for the cleaning logic and the data-quality rules.  Run:  pytest -q"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import analysis  # noqa: E402
import etl  # noqa: E402
import generate_data  # noqa: E402


@pytest.fixture(scope="module")
def raw():
    rng = np.random.default_rng(generate_data.SEED)
    customers = generate_data.make_customers(rng)
    products = generate_data.make_products(rng)
    orders = generate_data.make_orders(rng, customers, products)
    return {"customers": customers, "products": products, "orders": orders}


@pytest.fixture(scope="module")
def tables(raw):
    return etl.transform(raw, etl.QualityLog())


def test_parse_mixed_dates():
    s = pd.Series(["2025-10-05 14:30:00", "05-10-2025 14:30", "05/10/2025", "not a date"])
    out = etl.parse_mixed_dates(s)
    assert out.iloc[0] == pd.Timestamp("2025-10-05 14:30:00")
    assert out.iloc[1] == pd.Timestamp("2025-10-05 14:30:00")
    assert out.iloc[2] == pd.Timestamp("2025-10-05")  # day-first, not 10 May
    assert pd.isna(out.iloc[3])


def test_duplicates_removed(raw, tables):
    fact = tables["fact_sales"]
    assert fact["order_id"].is_unique
    assert len(fact) == raw["orders"]["order_id"].nunique()


def test_payment_methods_standardised(tables):
    assert set(tables["fact_sales"]["payment_method"]) <= set(etl.PAYMENT_LOOKUP.values())


def test_no_invalid_values(tables):
    fact = tables["fact_sales"]
    assert (fact["quantity"] > 0).all()
    assert (fact["unit_price"] > 0).all()
    assert fact["discount_pct"].between(0, 1).all()


def test_revenue_math(tables):
    f = tables["fact_sales"]
    assert np.allclose(f["net_revenue"], f["gross_amount"] - f["discount_amount"], atol=0.02)
    assert np.allclose(f["profit"], f["net_revenue"] - f["cost_amount"], atol=0.02)


def test_city_cleaning(tables):
    cities = set(tables["dim_customer"]["city"])
    assert all(c == "Unknown" or c.istitle() for c in cities)
    assert not any(c != c.strip() for c in cities)


def test_all_validation_checks_pass(tables):
    failed = [name for name, ok, _ in etl.validate(tables) if not ok]
    assert failed == []


def test_rfm_scores_in_range():
    rfm = pd.DataFrame(
        {
            "customer_id": [f"C{i}" for i in range(50)],
            "recency_days": range(50),
            "frequency": [i % 7 + 1 for i in range(50)],
            "monetary": [1000 * (i + 1) for i in range(50)],
        }
    )
    out = analysis.rfm_segments(rfm)
    for col in ["R", "F", "M"]:
        assert out[col].between(1, 5).all()
    assert out["segment"].notna().all()


def test_sql_file_has_named_queries():
    queries = analysis.load_queries()
    assert {"kpi_summary", "monthly_trend", "cohort_retention", "rfm_base"} <= set(queries)
