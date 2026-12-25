-- Model layer. {P} = processed folder. Constants mirror src/config.py and cost_sheet.json.
CREATE OR REPLACE TABLE orders_clean AS SELECT * FROM '{P}/orders_clean.parquet';
CREATE OR REPLACE TABLE stores       AS SELECT * FROM '{P}/stores.parquet';
CREATE OR REPLACE TABLE assignment   AS SELECT * FROM '{P}/assignment.parquet';
CREATE OR REPLACE TABLE rider_cost   AS SELECT * FROM '{P}/rider_cost.parquet';
CREATE OR REPLACE TABLE raw_flags    AS SELECT * FROM '{P}/raw_flags.parquet';

CREATE OR REPLACE TABLE fact AS
WITH d AS (
  SELECT o.*, CAST(created_ist AS DATE) AS order_date, hour(created_ist) AS hour,
         CASE WHEN hour(created_ist) < 4 THEN 'night' ELSE 'day' END AS day_part,
         created_ist >= TIMESTAMP '2026-09-28 00:00:00' AS since_launch,
         date_diff('day', DATE '2026-08-03', CAST(created_ist AS DATE)) // 7 + 1 AS week
  FROM orders_clean o WHERE status = 'DELIVERED'
),
c AS (
  SELECT d.*, s.night_enabled,
         0.22 * (d.gmv - d.discount) + d.delivery_fee AS net_revenue,
         r.rider_cost_per_order AS rider_cost,
         7.0::DOUBLE AS packaging_cost,
         CASE WHEN d.day_part = 'night' AND d.since_launch AND s.night_enabled
              THEN 2300.0 / count(*) OVER (PARTITION BY d.store_id, d.order_date, d.day_part)
              ELSE 0 END AS store_cost
  FROM d JOIN stores s USING (store_id) JOIN rider_cost r USING (hour)
)
SELECT *, net_revenue - rider_cost - packaging_cost - store_cost AS contribution_margin FROM c;

-- Every night-enabled store x every night since launch, including nights with no orders.
CREATE OR REPLACE TABLE store_nights AS
WITH nights AS (
  SELECT CAST(range AS DATE) AS order_date FROM range(DATE '2026-09-28', DATE '2026-11-23', INTERVAL 1 DAY)
),
o AS (
  SELECT store_id, order_date, count(*) AS orders FROM fact
  WHERE day_part = 'night' AND since_launch GROUP BY ALL
)
SELECT s.store_id, s.city, n.order_date,
       date_diff('day', DATE '2026-08-03', n.order_date) // 7 + 1 AS week,
       coalesce(o.orders, 0) AS orders, 2300.0::DOUBLE AS night_store_cost
FROM stores s CROSS JOIN nights n LEFT JOIN o USING (store_id, order_date)
WHERE s.night_enabled;
