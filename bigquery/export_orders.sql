-- One row per purchase event. Save the result as data/real/orders.csv
-- Duplicates and missing ids are kept on purpose: the data checks must see them.
SELECT
  IFNULL(ecommerce.transaction_id, '') AS order_id,
  CONCAT(user_pseudo_id, '-', CAST((SELECT value.int_value FROM UNNEST(event_params)
                                    WHERE key = 'ga_session_id') AS STRING)) AS session_id,
  ecommerce.purchase_revenue_in_usd AS revenue_usd,
  IFNULL(ecommerce.total_item_quantity, 0) AS items
FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
WHERE event_name = 'purchase'
ORDER BY event_timestamp;
