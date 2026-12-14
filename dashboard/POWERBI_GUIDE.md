# Building the Power BI Dashboard

The pipeline exports a clean star schema to `data/processed/`. Power BI (free *Power BI Desktop*)
or Tableau Public can load it directly. Follow these steps to build the interactive dashboard,
then save it as `dashboard/Sales_Dashboard.pbix` and add a screenshot to the README.

## 1. Load the data

1. Run `python run_pipeline.py` so `data/processed/` is up to date.
2. Power BI Desktop → **Get Data → Text/CSV** → load all four files:
   `fact_sales.csv`, `dim_customer.csv`, `dim_product.csv`, `dim_date.csv`.
3. In **Power Query**, check the data types:
   * `dim_date[full_date]` → Date, `fact_sales[order_ts]` → Date/Time
   * money columns → Fixed decimal number
   * `date_key`, `customer_key`, `product_key` → Whole number

## 2. Model (star schema)

In **Model view** create one-to-many relationships (single direction):

| From (one side) | To (many side) |
|---|---|
| `dim_date[date_key]` | `fact_sales[date_key]` |
| `dim_customer[customer_key]` | `fact_sales[customer_key]` |
| `dim_product[product_key]` | `fact_sales[product_key]` |

Then **Mark as date table**: `dim_date`, column `full_date`.
Sort `dim_date[month_name]` by `dim_date[month]`.

## 3. DAX measures

Create a blank table called `_Measures` and add:

```DAX
Revenue =
CALCULATE ( SUM ( fact_sales[net_revenue] ), fact_sales[order_status] = "Delivered" )

Profit =
CALCULATE ( SUM ( fact_sales[profit] ), fact_sales[order_status] = "Delivered" )

Profit Margin % = DIVIDE ( [Profit], [Revenue] )

Orders = COUNTROWS ( fact_sales )

Delivered Orders =
CALCULATE ( COUNTROWS ( fact_sales ), fact_sales[order_status] = "Delivered" )

Avg Order Value = DIVIDE ( [Revenue], [Delivered Orders] )

Return Rate % =
DIVIDE ( CALCULATE ( [Orders], fact_sales[order_status] = "Returned" ), [Orders] )

Active Customers = DISTINCTCOUNT ( fact_sales[customer_key] )

Revenue LY =
CALCULATE ( [Revenue], SAMEPERIODLASTYEAR ( dim_date[full_date] ) )

YoY Growth % = DIVIDE ( [Revenue] - [Revenue LY], [Revenue LY] )

Revenue MTD = TOTALMTD ( [Revenue], dim_date[full_date] )

Revenue 3M Moving Avg =
AVERAGEX (
    DATESINPERIOD ( dim_date[full_date], MAX ( dim_date[full_date] ), -3, MONTH ),
    [Revenue]
)
```

Format: `Revenue`, `Profit`, `Avg Order Value` as currency (₹, 0 decimals); the `%` measures as percentage (1 decimal).

## 4. Report pages

**Page 1 – Executive Overview**
* KPI cards: Revenue, YoY Growth %, Profit Margin %, Delivered Orders, Avg Order Value, Return Rate %
* Line chart: `dim_date[year_month]` × Revenue and Revenue 3M Moving Avg
* Bar chart: `dim_product[category]` × Revenue (tooltip: Profit Margin %)
* Map or bar chart: `dim_customer[city]` × Revenue
* Slicers (one row at the top): Year, Region, Category, Channel

**Page 2 – Customers**
* Table / bar: RFM segments (import `reports/tables/rfm_segments.csv` and relate on `customer_id`)
* Matrix heatmap: cohort retention (import `reports/tables/cohort_retention.csv`; rows = cohort_month,
  columns = months_since_first, values = retention_pct, conditional formatting = background colour)
* Donut: gender split, bar: age_group × Revenue

**Page 3 – Operations**
* Bar: payment_method × Return Rate % (highlight Cash on Delivery)
* Column: day_name × Orders
* Card + bar: Festive vs Regular (use `dim_date[is_festive_season]`)

## 5. Publish

* Save as `dashboard/Sales_Dashboard.pbix` and commit it.
* Export a screenshot to `dashboard/powerbi_dashboard.png` and add it to the README.
* Optional: *Publish to web* (Power BI Service) or rebuild in **Tableau Public** and put the public link
  in the README — recruiters can then click and explore it without installing anything.
