-- 016_drop_betting_views.sql
-- Drops the four betting materialized views.
--
-- Why: the Betting Insights page now computes every strategy, the calibration
-- and the upsets in the browser from GET /analytics/betting-insights/picks,
-- which reads scored_predictions directly. Nothing reads these views any more,
-- and post_scrape_clean.py no longer refreshes them. mv_upset_rates also
-- counted backfilled predictions, which the betting page must never show.
--
-- Run once in the Supabase SQL editor, after the code that stopped reading
-- and refreshing them is deployed. 011_prediction_freeze.sql has their last
-- definitions if they are ever needed again.

DROP MATERIALIZED VIEW IF EXISTS mv_betting_roi, mv_vegas_calibration, mv_upset_rates, mv_roi_over_time;
