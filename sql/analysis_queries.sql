-- =====================================================================
-- analysis_queries.sql  —  Business questions answered with SQL
-- ---------------------------------------------------------------------
-- Each query starts with a "-- name:" line. src/analysis.py reads this file,
-- runs every query against the warehouse and saves the results to
-- reports/tables/<name>.csv.
--
-- Revenue = net_revenue of DELIVERED orders (returned / cancelled excluded).
-- Techniques used: CTEs, JOINs, CASE, aggregate + window functions
-- (LAG, ROW_NUMBER, RANK, SUM OVER, AVG OVER with frames), subqueries.
-- =====================================================================


-- name: kpi_summary
-- Q1. Headline KPIs for the whole period.
SELECT
    ROUND(SUM(CASE WHEN order_status = 'Delivered' THEN net_revenue END), 0)            AS total_revenue,
    ROUND(SUM(CASE WHEN order_status = 'Delivered' THEN profit END), 0)                 AS total_profit,
    ROUND(100.0 * SUM(CASE WHEN order_status = 'Delivered' THEN profit END)
          / SUM(CASE WHEN order_status = 'Delivered' THEN net_revenue END), 1)          AS profit_margin_pct,
    SUM(CASE WHEN order_status = 'Delivered' THEN 1 ELSE 0 END)                         AS delivered_orders,
    COUNT(DISTINCT customer_key)                                                        AS active_customers,
    ROUND(AVG(CASE WHEN order_status = 'Delivered' THEN net_revenue END), 0)            AS avg_order_value,
    ROUND(100.0 * SUM(CASE WHEN order_status = 'Returned'  THEN 1 ELSE 0 END) / COUNT(*), 1) AS return_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN order_status = 'Cancelled' THEN 1 ELSE 0 END) / COUNT(*), 1) AS cancel_rate_pct
FROM fact_sales;


-- name: monthly_trend
-- Q2. Monthly revenue with month-over-month growth and a 3-month moving average.
WITH monthly AS (
    SELECT d.year_month,
           SUM(f.net_revenue) AS revenue,
           COUNT(*)           AS orders
    FROM fact_sales f
    JOIN dim_date d ON d.date_key = f.date_key
    WHERE f.order_status = 'Delivered'
    GROUP BY d.year_month
)
SELECT year_month,
       ROUND(revenue, 0) AS revenue,
       orders,
       ROUND(100.0 * (revenue - LAG(revenue) OVER (ORDER BY year_month))
             / LAG(revenue) OVER (ORDER BY year_month), 1)                          AS mom_growth_pct,
       ROUND(AVG(revenue) OVER (ORDER BY year_month
                                ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 0)        AS moving_avg_3m
FROM monthly
ORDER BY year_month;


-- name: yoy_growth
-- Q3. Year-over-year comparison.
WITH yearly AS (
    SELECT d.year,
           SUM(f.net_revenue)             AS revenue,
           SUM(f.profit)                  AS profit,
           COUNT(*)                       AS orders,
           COUNT(DISTINCT f.customer_key) AS customers
    FROM fact_sales f
    JOIN dim_date d ON d.date_key = f.date_key
    WHERE f.order_status = 'Delivered'
    GROUP BY d.year
)
SELECT year,
       ROUND(revenue, 0) AS revenue,
       ROUND(profit, 0)  AS profit,
       orders,
       customers,
       ROUND(100.0 * (revenue - LAG(revenue) OVER (ORDER BY year)) / LAG(revenue) OVER (ORDER BY year), 1) AS revenue_growth_pct
FROM yearly
ORDER BY year;


-- name: category_performance
-- Q4. Which categories drive revenue and profit, and which have return problems?
SELECT p.category,
       ROUND(SUM(CASE WHEN f.order_status = 'Delivered' THEN f.net_revenue END), 0)  AS revenue,
       ROUND(SUM(CASE WHEN f.order_status = 'Delivered' THEN f.profit END), 0)       AS profit,
       ROUND(100.0 * SUM(CASE WHEN f.order_status = 'Delivered' THEN f.profit END)
             / SUM(CASE WHEN f.order_status = 'Delivered' THEN f.net_revenue END), 1) AS margin_pct,
       ROUND(100.0 * SUM(CASE WHEN f.order_status = 'Returned' THEN 1 ELSE 0 END) / COUNT(*), 1) AS return_rate_pct,
       ROUND(AVG(f.discount_pct) * 100, 1)                                            AS avg_discount_pct,
       RANK() OVER (ORDER BY SUM(CASE WHEN f.order_status = 'Delivered' THEN f.net_revenue END) DESC) AS revenue_rank
FROM fact_sales f
JOIN dim_product p ON p.product_key = f.product_key
GROUP BY p.category
ORDER BY revenue DESC;


-- name: top_products_by_category
-- Q5. Top 3 products in every category (ROW_NUMBER with PARTITION BY).
WITH product_rev AS (
    SELECT p.category, p.product_name, p.sub_category,
           SUM(f.net_revenue) AS revenue,
           SUM(f.quantity)    AS units
    FROM fact_sales f
    JOIN dim_product p ON p.product_key = f.product_key
    WHERE f.order_status = 'Delivered'
    GROUP BY p.category, p.product_name, p.sub_category
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY category ORDER BY revenue DESC) AS rn
    FROM product_rev
)
SELECT category, rn AS rank_in_category, product_name, sub_category, ROUND(revenue, 0) AS revenue, units
FROM ranked
WHERE rn <= 3
ORDER BY category, rn;


-- name: city_performance
-- Q6. Revenue by city and its share of the total.
SELECT c.region,
       c.city,
       ROUND(SUM(f.net_revenue), 0)                                         AS revenue,
       COUNT(DISTINCT f.customer_key)                                       AS customers,
       ROUND(SUM(f.net_revenue) / COUNT(*), 0)                              AS avg_order_value,
       ROUND(100.0 * SUM(f.net_revenue) / SUM(SUM(f.net_revenue)) OVER (), 1) AS revenue_share_pct
FROM fact_sales f
JOIN dim_customer c ON c.customer_key = f.customer_key
WHERE f.order_status = 'Delivered'
GROUP BY c.region, c.city
ORDER BY revenue DESC;


-- name: payment_method_analysis
-- Q7. Payment mix — is Cash on Delivery linked to more returns/cancellations?
SELECT payment_method,
       COUNT(*)                                                                   AS orders,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)                         AS order_share_pct,
       ROUND(AVG(net_revenue), 0)                                                 AS avg_order_value,
       ROUND(100.0 * SUM(CASE WHEN order_status <> 'Delivered' THEN 1 ELSE 0 END) / COUNT(*), 1) AS failed_order_pct
FROM fact_sales
GROUP BY payment_method
ORDER BY orders DESC;


-- name: festive_vs_regular
-- Q8. Festive season (Oct–Nov) vs the rest of the year.
SELECT CASE WHEN d.is_festive_season = 1 THEN 'Festive (Oct-Nov)' ELSE 'Regular' END AS season,
       COUNT(DISTINCT d.date_key)                              AS days,
       COUNT(*)                                                AS orders,
       ROUND(1.0 * COUNT(*) / COUNT(DISTINCT d.date_key), 1)   AS orders_per_day,
       ROUND(SUM(f.net_revenue) / COUNT(DISTINCT d.date_key), 0) AS revenue_per_day,
       ROUND(AVG(f.net_revenue), 0)                            AS avg_order_value,
       ROUND(AVG(f.discount_pct) * 100, 1)                     AS avg_discount_pct
FROM fact_sales f
JOIN dim_date d ON d.date_key = f.date_key
WHERE f.order_status = 'Delivered'
GROUP BY season;


-- name: weekday_pattern
-- Q9. Which days of the week sell the most?
SELECT d.day_name,
       COUNT(*)                     AS orders,
       ROUND(SUM(f.net_revenue), 0) AS revenue
FROM fact_sales f
JOIN dim_date d ON d.date_key = f.date_key
WHERE f.order_status = 'Delivered'
GROUP BY d.day_name
ORDER BY orders DESC;


-- name: customer_pareto
-- Q10. How much revenue comes from the top 20% of customers? (80/20 rule)
WITH cust AS (
    SELECT customer_key, SUM(net_revenue) AS revenue
    FROM fact_sales
    WHERE order_status = 'Delivered'
    GROUP BY customer_key
),
ranked AS (
    SELECT revenue,
           NTILE(10) OVER (ORDER BY revenue DESC) AS decile
    FROM cust
)
SELECT decile                                                       AS customer_decile,
       COUNT(*)                                                     AS customers,
       ROUND(SUM(revenue), 0)                                       AS revenue,
       ROUND(100.0 * SUM(revenue) / SUM(SUM(revenue)) OVER (), 1)   AS revenue_share_pct,
       ROUND(100.0 * SUM(SUM(revenue)) OVER (ORDER BY decile) / SUM(SUM(revenue)) OVER (), 1) AS cumulative_share_pct
FROM ranked
GROUP BY decile
ORDER BY decile;


-- name: cohort_retention
-- Q11. Monthly cohort retention: of customers who first bought in month X,
--      what % bought again 1, 2, 3 ... months later?
WITH orders AS (
    SELECT f.customer_key, d.year * 12 + d.month AS month_idx, d.year_month
    FROM fact_sales f
    JOIN dim_date d ON d.date_key = f.date_key
    WHERE f.order_status = 'Delivered'
),
first_order AS (
    SELECT customer_key, MIN(month_idx) AS cohort_idx, MIN(year_month) AS cohort_month
    FROM orders
    GROUP BY customer_key
),
activity AS (
    SELECT DISTINCT o.customer_key, fo.cohort_idx, o.month_idx - fo.cohort_idx AS months_since_first
    FROM orders o
    JOIN first_order fo ON fo.customer_key = o.customer_key
),
cohort_size AS (
    SELECT cohort_idx, cohort_month, COUNT(*) AS customers
    FROM first_order
    GROUP BY cohort_idx, cohort_month
)
SELECT cs.cohort_month,
       cs.customers                                                AS cohort_size,
       a.months_since_first,
       COUNT(*)                                                    AS active_customers,
       ROUND(100.0 * COUNT(*) / cs.customers, 1)                   AS retention_pct
FROM activity a
JOIN cohort_size cs ON cs.cohort_idx = a.cohort_idx
WHERE a.months_since_first <= 6
GROUP BY a.cohort_idx, cs.cohort_month, cs.customers, a.months_since_first
ORDER BY a.cohort_idx, a.months_since_first;


-- name: rfm_base
-- Q12. Recency / Frequency / Monetary value per customer (scored in Python).
--      julianday() is SQLite; in Snowflake use DATEDIFF('day', MAX(order_ts), <max date>).
SELECT c.customer_id,
       c.city,
       c.age_group,
       CAST(julianday((SELECT MAX(order_ts) FROM fact_sales)) - julianday(MAX(f.order_ts)) AS INTEGER) AS recency_days,
       COUNT(*)                     AS frequency,
       ROUND(SUM(f.net_revenue), 0) AS monetary
FROM fact_sales f
JOIN dim_customer c ON c.customer_key = f.customer_key
WHERE f.order_status = 'Delivered'
GROUP BY c.customer_id, c.city, c.age_group;
