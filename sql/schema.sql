-- =====================================================================
-- schema.sql  —  Star schema for the e-commerce sales data warehouse
-- ---------------------------------------------------------------------
-- Written in standard ANSI SQL so it runs on SQLite (used locally in this
-- project) and needs only small type changes for Snowflake / PostgreSQL
-- (e.g. TEXT -> VARCHAR, REAL -> NUMBER(12,2)).
--
--                 dim_date
--                    |
--   dim_customer — fact_sales — dim_product
-- =====================================================================

DROP TABLE IF EXISTS fact_sales;
DROP TABLE IF EXISTS dim_customer;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_date;

CREATE TABLE dim_customer (
    customer_key   INTEGER PRIMARY KEY,
    customer_id    TEXT NOT NULL UNIQUE,
    gender         TEXT,
    age            INTEGER,
    age_group      TEXT,
    city           TEXT,
    state          TEXT,
    region         TEXT,
    signup_date    DATE
);

CREATE TABLE dim_product (
    product_key    INTEGER PRIMARY KEY,
    product_id     TEXT NOT NULL UNIQUE,
    product_name   TEXT,
    category       TEXT,
    sub_category   TEXT,
    list_price     REAL,
    unit_cost      REAL
);

CREATE TABLE dim_date (
    date_key          INTEGER PRIMARY KEY,   -- YYYYMMDD
    full_date         DATE NOT NULL,
    year              INTEGER,
    quarter           TEXT,
    month             INTEGER,
    month_name        TEXT,
    year_month        TEXT,                  -- 'YYYY-MM'
    week_of_year      INTEGER,
    day_name          TEXT,
    is_weekend        INTEGER,
    is_festive_season INTEGER                -- Oct–Nov (Diwali sales)
);

CREATE TABLE fact_sales (
    order_id        TEXT PRIMARY KEY,
    date_key        INTEGER NOT NULL REFERENCES dim_date(date_key),
    customer_key    INTEGER NOT NULL REFERENCES dim_customer(customer_key),
    product_key     INTEGER NOT NULL REFERENCES dim_product(product_key),
    order_ts        TIMESTAMP,
    quantity        INTEGER,
    unit_price      REAL,
    discount_pct    REAL,
    gross_amount    REAL,
    discount_amount REAL,
    net_revenue     REAL,
    cost_amount     REAL,
    profit          REAL,
    payment_method  TEXT,
    channel         TEXT,
    order_status    TEXT
);

CREATE INDEX idx_fact_date     ON fact_sales(date_key);
CREATE INDEX idx_fact_customer ON fact_sales(customer_key);
CREATE INDEX idx_fact_product  ON fact_sales(product_key);
