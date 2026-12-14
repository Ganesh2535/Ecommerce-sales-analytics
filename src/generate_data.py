"""
generate_data.py
----------------
Creates a realistic *synthetic* Indian e-commerce dataset (2024-2025) and saves it
as raw CSV files in data/raw/.

The raw data is intentionally "messy" so that the ETL step has real cleaning work
to do, just like data coming from production systems:
  * duplicate order rows
  * mixed date formats
  * inconsistent text casing / extra spaces in city and payment fields
  * missing quantities and missing customer cities
  * a few invalid (negative / zero) prices

Run:  python src/generate_data.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
N_CUSTOMERS = 4_000
N_ORDERS = 25_000
START, END = "2024-01-01", "2025-12-31"

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"

CITIES = {
    # city: (state, region, weight)
    "Mumbai": ("Maharashtra", "West", 14),
    "Pune": ("Maharashtra", "West", 9),
    "Nagpur": ("Maharashtra", "West", 3),
    "Delhi": ("Delhi", "North", 14),
    "Jaipur": ("Rajasthan", "North", 4),
    "Lucknow": ("Uttar Pradesh", "North", 4),
    "Bengaluru": ("Karnataka", "South", 13),
    "Hyderabad": ("Telangana", "South", 9),
    "Chennai": ("Tamil Nadu", "South", 8),
    "Kochi": ("Kerala", "South", 3),
    "Kolkata": ("West Bengal", "East", 7),
    "Bhubaneswar": ("Odisha", "East", 2),
    "Ahmedabad": ("Gujarat", "West", 6),
    "Indore": ("Madhya Pradesh", "Central", 4),
}

CATEGORIES = {
    # category: (sub-categories, price range INR, avg return rate)
    "Electronics": (["Mobiles", "Laptops", "Headphones", "Smartwatches"], (999, 75_000), 0.08),
    "Fashion": (["Men's Wear", "Women's Wear", "Footwear", "Accessories"], (299, 4_999), 0.15),
    "Home & Kitchen": (["Cookware", "Furniture", "Decor", "Appliances"], (199, 25_000), 0.06),
    "Beauty": (["Skincare", "Haircare", "Makeup", "Fragrance"], (149, 2_999), 0.04),
    "Books": (["Fiction", "Exam Prep", "Self Help", "Technology"], (99, 1_499), 0.02),
    "Sports": (["Fitness", "Cricket", "Cycling", "Yoga"], (249, 15_000), 0.05),
}

PAYMENT_METHODS = ["UPI", "Credit Card", "Debit Card", "Cash on Delivery", "Net Banking", "Wallet"]
PAYMENT_WEIGHTS = [0.45, 0.17, 0.12, 0.15, 0.05, 0.06]
CHANNELS = ["Mobile App", "Website"]


def make_customers(rng: np.random.Generator) -> pd.DataFrame:
    names = list(CITIES)
    weights = np.array([CITIES[c][2] for c in names], dtype=float)
    cities = rng.choice(names, size=N_CUSTOMERS, p=weights / weights.sum())
    signup = pd.to_datetime(START) - pd.to_timedelta(rng.integers(0, 900, N_CUSTOMERS), unit="D")
    df = pd.DataFrame(
        {
            "customer_id": [f"C{i:05d}" for i in range(1, N_CUSTOMERS + 1)],
            "gender": rng.choice(["Male", "Female"], N_CUSTOMERS, p=[0.55, 0.45]),
            "age": rng.integers(18, 61, N_CUSTOMERS),
            "city": cities,
            "signup_date": signup.strftime("%Y-%m-%d"),
        }
    )
    # Messiness: random casing / whitespace and some missing cities
    mess = rng.random(N_CUSTOMERS)
    df.loc[mess < 0.05, "city"] = df.loc[mess < 0.05, "city"].str.upper()
    df.loc[(mess >= 0.05) & (mess < 0.09), "city"] = "  " + df.loc[(mess >= 0.05) & (mess < 0.09), "city"].str.lower() + " "
    df.loc[mess > 0.985, "city"] = np.nan
    return df


def make_products(rng: np.random.Generator) -> pd.DataFrame:
    rows, pid = [], 1
    for cat, (subs, (lo, hi), _) in CATEGORIES.items():
        for sub in subs:
            for _ in range(12):
                # log-uniform prices look more realistic than uniform
                price = float(np.exp(rng.uniform(np.log(lo), np.log(hi))))
                price = round(price / 10) * 10 - 1  # e.g. 1,499 style pricing
                cost = round(price * rng.uniform(0.55, 0.8), 2)
                rows.append(
                    {
                        "product_id": f"P{pid:04d}",
                        "product_name": f"{sub} Item {pid:04d}",
                        "category": cat,
                        "sub_category": sub,
                        "list_price": price,
                        "unit_cost": cost,
                    }
                )
                pid += 1
    return pd.DataFrame(rows)


def seasonal_weight(dates: pd.DatetimeIndex) -> np.ndarray:
    """Higher sales in Oct-Nov (Diwali / festive sales) and a smaller spike in Jan (Republic Day sales)."""
    w = np.ones(len(dates))
    w[dates.month.isin([10, 11])] = 2.3
    w[dates.month == 12] = 1.3
    w[dates.month == 1] = 1.2
    w[dates.month.isin([6, 7])] = 0.85
    w[dates.dayofweek >= 5] *= 1.2  # weekends
    w[dates.year == 2025] *= 1.18  # year-over-year growth
    return w


def make_orders(rng, customers: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    days = pd.date_range(START, END, freq="D")
    w = seasonal_weight(days)
    order_dates = rng.choice(days, size=N_ORDERS, p=w / w.sum())
    order_dates = pd.to_datetime(order_dates) + pd.to_timedelta(rng.integers(0, 86_400, N_ORDERS), unit="s")

    # Some customers buy much more often than others (Pareto-like behaviour)
    cust_w = rng.pareto(1.6, len(customers)) + 0.2
    cust_ids = rng.choice(customers["customer_id"], size=N_ORDERS, p=cust_w / cust_w.sum())

    cat_w = np.array([0.22, 0.27, 0.17, 0.13, 0.09, 0.12])
    cats = rng.choice(list(CATEGORIES), size=N_ORDERS, p=cat_w)
    prod_by_cat = products.groupby("category")["product_id"].apply(list).to_dict()
    prod_ids = [rng.choice(prod_by_cat[c]) for c in cats]
    price_map = products.set_index("product_id")["list_price"]

    festive = pd.DatetimeIndex(order_dates).month.isin([10, 11])
    discount = np.where(
        festive,
        rng.choice([0.10, 0.20, 0.30, 0.40], N_ORDERS, p=[0.2, 0.35, 0.3, 0.15]),
        rng.choice([0.0, 0.05, 0.10, 0.20], N_ORDERS, p=[0.45, 0.25, 0.2, 0.1]),
    )
    qty = rng.choice([1, 1, 1, 1, 2, 2, 3, 4], N_ORDERS) + (discount >= 0.3)

    payment = rng.choice(PAYMENT_METHODS, N_ORDERS, p=PAYMENT_WEIGHTS)
    is_cod = payment == "Cash on Delivery"
    # Cash-on-Delivery orders are refused / returned more often than prepaid ones
    return_rate = pd.Series({c: v[2] for c, v in CATEGORIES.items()})[cats].values * np.where(is_cod, 1.6, 1.0)
    cancel_rate = np.where(is_cod, 0.055, 0.02)
    r = rng.random(N_ORDERS)
    status = np.where(
        r < return_rate,
        "Returned",
        np.where(r > 1 - cancel_rate, "Cancelled", "Delivered"),
    )

    df = pd.DataFrame(
        {
            "order_id": [f"ORD{i:06d}" for i in range(1, N_ORDERS + 1)],
            "order_date": order_dates,
            "customer_id": cust_ids,
            "product_id": prod_ids,
            "quantity": qty.astype(float),
            "unit_price": price_map[prod_ids].values.astype(float),
            "discount_pct": discount,
            "payment_method": payment,
            "channel": rng.choice(CHANNELS, N_ORDERS, p=[0.68, 0.32]),
            "order_status": status,
        }
    ).sort_values("order_date", ignore_index=True)

    # ---------- inject realistic data-quality problems ----------
    n = len(df)
    # 1. mixed date formats (ISO vs DD-MM-YYYY vs DD/MM/YYYY)
    fmt_pick = rng.random(n)
    df["order_date"] = np.where(
        fmt_pick < 0.80,
        df["order_date"].dt.strftime("%Y-%m-%d %H:%M:%S"),
        np.where(
            fmt_pick < 0.92,
            df["order_date"].dt.strftime("%d-%m-%Y %H:%M"),
            df["order_date"].dt.strftime("%d/%m/%Y"),
        ),
    )
    # 2. inconsistent payment labels
    pm = rng.random(n)
    df.loc[pm < 0.04, "payment_method"] = df.loc[pm < 0.04, "payment_method"].str.lower()
    df.loc[(pm >= 0.04) & (pm < 0.06), "payment_method"] = df.loc[(pm >= 0.04) & (pm < 0.06), "payment_method"] + " "
    df.loc[df["payment_method"].str.strip().str.lower().eq("cash on delivery") & (pm > 0.97), "payment_method"] = "COD"
    # 3. missing quantities
    df.loc[rng.random(n) < 0.01, "quantity"] = np.nan
    # 4. invalid prices
    bad = rng.choice(n, 25, replace=False)
    df.loc[bad, "unit_price"] = rng.choice([0.0, -1.0], 25)
    # 5. duplicate rows (system double-writes)
    dupes = df.sample(300, random_state=SEED)
    df = pd.concat([df, dupes], ignore_index=True).sample(frac=1, random_state=SEED).reset_index(drop=True)
    return df


def main() -> None:
    rng = np.random.default_rng(SEED)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    customers = make_customers(rng)
    products = make_products(rng)
    orders = make_orders(rng, customers, products)

    customers.to_csv(RAW_DIR / "customers.csv", index=False)
    products.to_csv(RAW_DIR / "products.csv", index=False)
    orders.to_csv(RAW_DIR / "orders.csv", index=False)
    print(f"Raw data written to {RAW_DIR}")
    print(f"  customers: {len(customers):,}  products: {len(products):,}  orders: {len(orders):,}")


if __name__ == "__main__":
    main()
