-- Run in the BigQuery console. Then: Save results -> CSV (Google Drive), download it,
-- and save it as data/real/sessions.csv
SELECT
  CONCAT(user_pseudo_id, '-', CAST((SELECT value.int_value FROM UNNEST(event_params)
                                    WHERE key = 'ga_session_id') AS STRING)) AS session_id,
  ANY_VALUE(user_pseudo_id) AS user_id,
  FORMAT_DATE('%F', MIN(PARSE_DATE('%Y%m%d', event_date))) AS date,
  ANY_VALUE(device.category) AS device,
  ANY_VALUE(geo.country) AS country,
  ANY_VALUE(traffic_source.medium) AS channel,   -- first-touch medium of the user
  MAX(IF(event_name = 'view_item', 1, 0)) AS viewed_product,
  MAX(IF(event_name = 'add_to_cart', 1, 0)) AS added_to_cart,
  MAX(IF(event_name = 'begin_checkout', 1, 0)) AS began_checkout,
  MAX(IF(event_name = 'purchase', 1, 0)) AS purchased
FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
GROUP BY session_id
HAVING session_id IS NOT NULL;
