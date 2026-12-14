# Data Quality Report

Raw order rows: **25,300**  →  Clean order rows loaded: **25,000**

## Issues found and fixed

| Issue | Rows affected | Action taken |
|---|---:|---|
| Customer city with wrong casing / extra spaces | 334 | Trimmed and standardised to proper case |
| Customer city missing | 58 | Labelled as 'Unknown' (kept the customer) |
| Exact duplicate order rows | 300 | Removed |
| Duplicate order_id with conflicting values | 0 | Kept first occurrence |
| Order dates not in ISO format (DD-MM-YYYY, DD/MM/YYYY) | 4,950 | Parsed with multiple formats |
| Unparseable order dates | 0 | Removed |
| Inconsistent payment method labels | 1,590 | Standardised (e.g. 'upi ', 'COD') |
| Missing quantity | 247 | Imputed with median quantity (2) |
| Zero / negative unit price | 25 | Replaced with product list price |
| Orders with unknown customer_id | 0 | Removed |

## Validation checks after cleaning

| Check | Result | Detail |
|---|---|---|
| order_id is unique | ✅ PASS | 25,000 rows |
| No nulls in key columns | ✅ PASS |  |
| All quantities > 0 | ✅ PASS | min=1 |
| All unit prices > 0 | ✅ PASS | min=119.00 |
| Discount between 0 and 100% | ✅ PASS |  |
| net_revenue = gross - discount | ✅ PASS |  |
| Every date_key exists in dim_date | ✅ PASS |  |
| Payment methods standardised | ✅ PASS | Cash on Delivery, Credit Card, Debit Card, Net Banking, UPI, Wallet |
