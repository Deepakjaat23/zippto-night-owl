-- The 12 questions. Run after 01_views.sql. Each block starts with "-- name:".

-- name: Q1
SELECT count(*) AS delivered_orders FROM fact;

-- name: Q2
SELECT rank() OVER (ORDER BY sum(gmv - refund_amount) DESC) AS rank, city,
       round(sum(gmv - refund_amount), 2) AS net_gmv
FROM fact WHERE since_launch GROUP BY city ORDER BY rank;

-- name: Q3
SELECT round(100.0 * count(*) FILTER (WHERE day_part = 'night') / count(*), 4) AS night_share_pct
FROM fact WHERE since_launch;

-- name: Q4
SELECT day_part, round(avg(gmv), 2) AS aov FROM fact WHERE since_launch GROUP BY day_part ORDER BY day_part;

-- name: Q5
SELECT day_part, round(100.0 * avg(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END), 4) AS on_time_pct
FROM fact WHERE since_launch GROUP BY day_part ORDER BY day_part;

-- name: Q6
WITH orders AS (
  SELECT day_part, count(*) AS n, sum(net_revenue - rider_cost - packaging_cost) AS before_store
  FROM fact WHERE since_launch GROUP BY day_part
)
SELECT day_part,
       round((before_store - CASE WHEN day_part = 'night'
             THEN (SELECT sum(night_store_cost) FROM store_nights) ELSE 0 END) / n, 4) AS cm_per_order
FROM orders ORDER BY day_part;

-- name: Q7
WITH o AS (
  SELECT city, count(*) AS n, sum(net_revenue - rider_cost - packaging_cost) AS before_store
  FROM fact WHERE since_launch AND day_part = 'night' GROUP BY city
),
s AS (SELECT city, sum(night_store_cost) AS store_cost FROM store_nights GROUP BY city)
SELECT city, round((before_store - store_cost) / n, 4) AS night_cm_per_order
FROM o JOIN s USING (city) ORDER BY night_cm_per_order;

-- name: Q8
WITH c AS (
  SELECT customer_id, count(*) AS n FROM fact
  WHERE since_launch AND day_part = 'night' GROUP BY customer_id
)
SELECT count(*) AS night_customers, count(*) FILTER (WHERE n >= 2) AS repeaters,
       round(100.0 * count(*) FILTER (WHERE n >= 2) / count(*), 4) AS repeat_rate_pct
FROM c;

-- name: Q9
-- Refunds take the day/night label of the ORIGINAL order (refund rows are stamped later).
SELECT day_part, round(100.0 * sum(refund_amount) / sum(gmv), 4) AS refund_rate_pct
FROM fact WHERE since_launch GROUP BY day_part ORDER BY day_part;

-- name: Q10
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows_removed FROM raw_flags;

-- name: Q11
SELECT count(*) AS utc_rows FROM raw_flags WHERE created_at LIKE '%Z';

-- name: Q12
WITH per_user AS (
  SELECT a.experiment_group, a.customer_id, count(f.order_id) AS n
  FROM assignment a
  LEFT JOIN fact f ON f.customer_id = a.customer_id AND f.since_launch AND f.day_part = 'night'
  GROUP BY ALL
),
g AS (SELECT experiment_group, count(*) AS users, avg(n) AS per_user FROM per_user GROUP BY 1)
SELECT experiment_group, users, round(per_user, 6) AS night_orders_per_user,
       round(100 * (per_user / max(per_user) FILTER (WHERE experiment_group = 'control') OVER () - 1), 4) AS lift_pct
FROM g ORDER BY experiment_group;
