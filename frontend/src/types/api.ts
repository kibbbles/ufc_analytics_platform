// TypeScript interfaces mirroring the backend Pydantic schemas.
// Keep in sync with backend/schemas/*.py

// ── Shared ──────────────────────────────────────────────────────────────────

export interface PaginationMeta {
  page: number
  page_size: number
  total: number
  total_pages: number
}

// ── Fighters ─────────────────────────────────────────────────────────────────

export interface FighterListItem {
  id: string
  first_name: string | null
  last_name: string | null
  nickname: string | null
  weight_class: string | null
  wins: number | null
  losses: number | null
}

export interface FighterListResponse {
  data: FighterListItem[]
  meta: PaginationMeta
}

export interface FighterResponse {
  id: string
  first_name: string | null
  last_name: string | null
  nickname: string | null
  // Physical stats (fighter_tott typed columns)
  height_inches: number | null
  weight_lbs: number | null
  reach_inches: number | null
  stance: string | null
  dob_date: string | null // ISO date string "YYYY-MM-DD"
  // Career averages
  slpm: number | null
  str_acc: string | null
  sapm: number | null
  str_def: string | null
  td_avg: number | null
  td_acc: string | null
  td_def: string | null
  sub_avg: number | null
  // Record (UFC bouts only)
  wins: number | null
  losses: number | null
  draws: number | null
  no_contests: number | null
  avg_fight_time_seconds: number | null
  // All-time career record (includes non-UFC bouts, null until bulk scrape runs)
  career_wins: number | null
  career_losses: number | null
  career_draws: number | null
}

// ── Events ───────────────────────────────────────────────────────────────────

export interface EventResponse {
  id: string
  name: string | null
  event_date: string | null // ISO date string
  location: string | null
}

export interface EventListResponse {
  data: EventResponse[]
  meta: PaginationMeta
}

export interface EventWithFightsResponse extends EventResponse {
  fights: FightListItem[]
}

// ── Fights ───────────────────────────────────────────────────────────────────

export interface FightStatsResponse {
  fighter_id: string | null
  round: string | null
  kd_int: number | null
  sig_str_landed: number | null
  sig_str_attempted: number | null
  sig_str_pct: number | null
  total_str_landed: number | null
  total_str_attempted: number | null
  td_landed: number | null
  td_attempted: number | null
  td_pct: number | null
  ctrl_seconds: number | null
  head_landed: number | null
  head_attempted: number | null
  body_landed: number | null
  body_attempted: number | null
  leg_landed: number | null
  leg_attempted: number | null
  distance_landed: number | null
  distance_attempted: number | null
  clinch_landed: number | null
  clinch_attempted: number | null
  ground_landed: number | null
  ground_attempted: number | null
}

export interface FightListItem {
  id: string
  event_id: string | null
  bout: string | null
  fighter_a_id: string | null
  fighter_b_id: string | null
  /** fighter_details name for fighter_a_id. Optional so an older API still type-checks. */
  fighter_a_name?: string | null
  fighter_b_name?: string | null
  weight_class: string | null
  method: string | null
  round: number | null
  winner_id: string | null
  is_title_fight: boolean | null
  is_interim_title: boolean | null
}

export interface FightListResponse {
  data: FightListItem[]
  meta: PaginationMeta
}

export interface FightSearchItem {
  fight_id: string
  event_id: string | null
  event_name: string | null
  event_date: string | null
  fighter_a_id: string | null
  fighter_b_id: string | null
  fighter_a_name: string | null
  fighter_b_name: string | null
  weight_class: string | null
  method: string | null
  winner_id: string | null
  winner_name: string | null
  round: number | null
  is_title_fight: boolean | null
  is_interim_title: boolean | null
  // null when no past_prediction exists
  win_prob_a: number | null
  win_prob_b: number | null
  predicted_winner_id: string | null
  conviction: number | null
}

export interface FightSearchResponse {
  data: FightSearchItem[]
  meta: PaginationMeta
}

export interface FightResponse {
  id: string
  event_id: string | null
  bout: string | null
  fighter_a_id: string | null
  fighter_b_id: string | null
  // Joined by id from fighter_details. Optional so the page still renders
  // against an API deployed before these fields existed.
  fighter_a_name?: string | null
  fighter_b_name?: string | null
  winner_id: string | null
  weight_class: string | null
  method: string | null
  round: number | null
  time: string | null
  is_title_fight: boolean | null
  is_interim_title: boolean | null
  is_championship_rounds: boolean | null
  total_fight_time_seconds: number | null
  stats: FightStatsResponse[]
}

// ── Analytics ────────────────────────────────────────────────────────────────

export interface StyleEvolutionPoint {
  year: number
  ko_tko_rate: number
  submission_rate: number
  decision_rate: number
  finish_rate: number
  total_fights: number
  is_partial_year: boolean
  weight_class: string | null
}

export interface FighterOutputPoint {
  year: number
  avg_sig_str_per_fight: number
  avg_td_attempts_per_fight: number
  avg_ctrl_seconds_per_fight: number
  total_fights: number
  is_partial_year: boolean
}

export interface RoundDistributionPoint {
  year: number
  r1_pct: number
  r2_pct: number
  r3_pct: number
  r4plus_pct: number
  total_finishes: number
  is_partial_year: boolean
}

export interface WeightClassYearPoint {
  year: number
  weight_class: string
  finish_rate: number
  ko_tko_rate: number
  submission_rate: number
  decision_rate: number
  total_fights: number
}

export interface PhysicalStatPoint {
  year: number
  weight_class: string
  avg_height_inches: number
  avg_reach_inches: number
  fighter_count: number
}

export interface AgeByWeightClassPoint {
  year: number
  weight_class: string
  avg_age: number
  fighter_count: number
}

export interface FighterStatsByWeightClass {
  weight_class: string
  avg_slpm: number
  avg_str_acc: number    // 0–1
  avg_sapm: number
  avg_str_def: number    // 0–1
  avg_td_avg: number
  avg_td_acc: number     // 0–1
  avg_td_def: number     // 0–1
  avg_sub_avg: number
  fighter_count: number
}

export interface StyleStatsByWeightClassPoint {
  year: number
  weight_class: string
  avg_slpm: number
  avg_str_acc: number         // 0–1
  avg_sapm: number
  avg_str_def: number         // 0–1
  avg_td_per_fight: number
  avg_td_acc: number          // 0–1
  avg_td_def: number          // 0–1
  avg_sub_per_fight: number
  avg_ctrl_seconds: number
  fight_count: number
}

export interface StyleEvolutionResponse {
  data: StyleEvolutionPoint[]
  fighter_outputs: FighterOutputPoint[]
  round_distribution: RoundDistributionPoint[]
  heatmap_data: WeightClassYearPoint[]
  physical_stats: PhysicalStatPoint[]
  age_data: AgeByWeightClassPoint[]
  fighter_stats: FighterStatsByWeightClass[]
  style_stats: StyleStatsByWeightClassPoint[]
  weight_class: string | null
}

export interface EnduranceRoundData {
  round: number
  avg_sig_str_landed: number | null
  avg_sig_str_pct: number | null
  avg_ctrl_seconds: number | null
  avg_kd: number | null
  fight_count: number | null
}

export interface FighterEnduranceResponse {
  fighter_id: string
  fighter_name: string | null
  rounds: EnduranceRoundData[]
  note: string | null
}

// ── Betting Insights ─────────────────────────────────────────────────────────

export interface StrategyRoiRow {
  strategy_key: string
  strategy_name: string
  strategy_order: number
  bets: number
  wins: number
  pnl: number
  roi: number
}

export interface VegasCalibrationRow {
  bucket: string
  bucket_order: number
  avg_implied_prob: number
  fights: number
  wins: number
  actual_win_rate: number
}

export interface UpsetRateRow {
  weight_class: string
  weight_class_order: number
  total_fights: number
  upset_count: number
  upset_rate: number
}

export interface RoiOverTimeRow {
  event_id: string
  event_name: string | null
  event_date: string | null
  bets: number
  pnl: number
  cumulative_pnl: number
  cumulative_bets: number
}

export interface BettingInsightsResponse {
  sample_size: number
  tracked_since: string | null
  avg_edge_qualifying: number
  upset_count_20pp: number
  upset_rate_20pp: number
  strategies: StrategyRoiRow[]
  calibration: VegasCalibrationRow[]
  upset_rates: UpsetRateRow[]
  roi_over_time: RoiOverTimeRow[]
}

export interface BettingRoiResponse {
  bets: number
  wins: number
  pnl: number
  roi: number
}

export interface RoiEventEntry {
  event_id: string
  event_name: string | null
  event_date: string | null
  bets: number
  pnl: number
}

export interface RoiOverTimeResponse {
  strategy: string
  events: RoiEventEntry[]
}

export interface UpsetFightCard {
  fight_id: string
  event_id: string | null
  event_name: string | null
  event_date: string | null
  weight_class: string | null
  fighter_a_name: string | null
  fighter_b_name: string | null
  model_pick_name: string | null
  winner_name: string | null
  method: string | null
  conviction: number
  model_pick_odds: number | null
}

export interface BettingUpsetsResponse {
  fights: UpsetFightCard[]
  total: number
}

export interface BettingFightRow {
  fight_id: string
  event_id: string | null
  event_name: string | null
  event_date: string | null
  weight_class: string | null
  is_title: boolean
  fighter_a_name: string | null
  fighter_b_name: string | null
  win_prob_a: number
  win_prob_b: number
  pick: string | null
  opponent: string | null
  pick_prob: number
  opp_prob: number
  conviction_pp: number
  edge_pp: number
  vegas_implied_pct: number
  model_pick_odds: number | null
  is_correct: boolean
  actual_winner_name: string | null
  result_method: string | null
  pl_model: number
  pl_fav: number
  pl_dog: number
  pl_younger: number | null
  age_diff: number | null
  younger_name: string | null
}

export interface BettingFightsResponse {
  fights: BettingFightRow[]
  total: number
}

// ── Upcoming Events ──────────────────────────────────────────────────────────

export interface UpcomingEventListItem {
  id: string
  event_name: string | null
  event_date: string | null
  location: string | null
  is_numbered: boolean | null
  fight_count: number
}

export interface UpcomingEventListResponse {
  data: UpcomingEventListItem[]
}

export interface UpcomingFightPrediction {
  win_prob_a: number | null
  win_prob_b: number | null
  method_ko_tko: number | null
  method_sub: number | null
  method_dec: number | null
  model_version: string | null
  features_json: Record<string, number | null> | null
}

export interface UpcomingFight {
  id: string
  event_id: string
  fighter_a_name: string | null
  fighter_b_name: string | null
  fighter_a_id: string | null
  fighter_b_id: string | null
  weight_class: string | null
  is_title_fight: boolean
  is_interim_title: boolean
  odds_a: number | null
  odds_b: number | null
  implied_prob_a: number | null
  implied_prob_b: number | null
  prediction: UpcomingFightPrediction | null
}

export interface UpcomingEventWithFights extends UpcomingEventListItem {
  fights: UpcomingFight[]
}

// ── Past Predictions (Model Scorecard) ───────────────────────────────────────

export interface PastPredictionItem {
  fight_id: string
  event_id: string | null
  event_name: string | null
  event_date: string | null
  fighter_a_id: string | null
  fighter_b_id: string | null
  fighter_a_name: string | null
  fighter_b_name: string | null
  weight_class: string | null
  is_title_fight: boolean | null
  is_interim_title: boolean | null
  win_prob_a: number | null
  win_prob_b: number | null
  pred_method_ko_tko: number | null
  pred_method_sub: number | null
  pred_method_dec: number | null
  predicted_winner_id: string | null
  predicted_method: string | null
  actual_winner_id: string | null
  actual_method: string | null
  is_correct: boolean | null
  confidence: number | null
  is_upset: boolean | null
  model_version: string | null
  features_json: Record<string, number | null> | null
  // Data quality provenance
  prediction_source: 'pre_fight_archive' | 'backfill' | null
  pre_fight_predicted_at: string | null
  // Listed but not scored: the live prediction was written after the fight's
  // card section began, so every prediction field is null (event pages only).
  not_scored_reason?: 'written_after_start' | null
}

export interface PastPredictionSummary {
  total_fights: number
  correct: number
  accuracy: number
  model_name: string
  n_features: number
  test_ece: number | null
  avg_confidence: number
  high_conf_fights: number
  high_conf_correct: number
  high_conf_accuracy: number
  date_from: string
  date_to: string
  available_years: number[]
  // Live track record (prediction_source = 'pre_fight_archive')
  pre_fight_total: number
  pre_fight_correct: number
  pre_fight_accuracy: number
  pre_fight_avg_confidence: number
  // Live predictions split at the July 2026 feature fixes
  pre_fight_legacy_total: number
  pre_fight_corrected_total: number
  pre_fight_corrected_correct: number
  pre_fight_corrected_accuracy: number
  pre_fight_high_conf_fights: number
  pre_fight_high_conf_correct: number
  pre_fight_high_conf_accuracy: number
  // Backtested (prediction_source = 'backfill') — corrected model, reconstructed
  backtest_total: number
  backtest_correct: number
  backtest_accuracy: number
  backtest_avg_confidence: number
  backtest_high_conf_fights: number
  backtest_high_conf_correct: number
  backtest_high_conf_accuracy: number
  // Live vs Vegas baseline (live fights that carry odds)
  baseline_sample: number
  baseline_vegas_accuracy: number
  baseline_model_accuracy: number
  baseline_disagree_count: number
  baseline_disagree_accuracy: number | null
  baseline_vegas_correct: number
  baseline_model_correct: number
  /** Live method pick vs always guessing Decision. */
  method_total: number
  method_correct: number
  method_decision_count: number
}

export interface PastPredictionsResponse {
  summary: PastPredictionSummary
  recent: PastPredictionItem[]
}

export interface PastPredictionEventItem {
  event_id: string
  event_name: string | null
  event_date: string | null
  fight_count: number
  correct_count: number
  accuracy: number
}

export interface PastPredictionEventsResponse {
  data: PastPredictionEventItem[]
  total: number
  total_pages: number
  page: number
  page_size: number
}

export interface PastPredictionEventDetail extends PastPredictionEventItem {
  fights: PastPredictionItem[]
}

export interface PastPredictionFightsResponse {
  data: PastPredictionItem[]
  total: number
  total_pages: number
  page: number
  page_size: number
}

// ── Past Prediction Modal Stats ───────────────────────────────────────────────

export interface ConfBucket {
  label: string
  fights: number
  correct: number
  accuracy: number
}

export interface WeightClassStat {
  weight_class: string
  fights: number
  correct: number
  accuracy: number
}

export interface ModalStatsSection {
  conf_buckets: ConfBucket[]
  weight_classes: WeightClassStat[]
  avg_conf_correct: number | null
  avg_conf_incorrect: number | null
  brier_score: number | null
  brier_skill_score: number | null
  roc_auc: number | null
}

export interface VegasBucketStat {
  label: string
  sample_size: number
  model_accuracy: number
  vegas_accuracy: number
  disagree_count: number
  disagree_accuracy: number | null
}

export interface VegasComparison {
  sample_size: number
  vegas_accuracy: number
  model_accuracy: number
  disagree_count: number
  disagree_accuracy: number | null
  by_conviction: VegasBucketStat[]
}

export interface CalibrationBin {
  label: string
  predicted: number
  actual: number
  fights: number
}

export interface PastPredictionModalStats {
  all: ModalStatsSection
  pre_fight: ModalStatsSection
  backtest: ModalStatsSection
  vegas: VegasComparison | null
  vegas_pre_fight: VegasComparison | null
  vegas_backtest: VegasComparison | null
  calibration_pre_fight: CalibrationBin[]
}

// ── Predictions ──────────────────────────────────────────────────────────────

export interface PredictionRequest {
  fighter_a_id: string
  fighter_b_id: string
  weight_class?: string
  fighter_a_weight_lbs?: number
  fighter_a_reach_inches?: number
  fighter_a_age?: number
  fighter_b_weight_lbs?: number
  fighter_b_reach_inches?: number
  fighter_b_age?: number
}

export interface MethodProbabilities {
  ko_tko: number
  submission: number
  decision: number
}

export interface PredictionResponse {
  fighter_a_id: string
  fighter_b_id: string
  predicted_winner_id: string
  win_probability: number
  confidence: number
  method_probabilities: MethodProbabilities
  similar_fight_ids: string[]
}

// -- Fight detail breakdown (GET /upcoming/fights/{id}/breakdown) -------------

export interface StyleAxis {
  key: string
  label: string
  unit: string
  value_a: string | null
  pct_a: number | null
  value_b: string | null
  pct_b: number | null
}

/** Descriptive style percentiles within the weight class. Not the model's inputs. */
export interface StyleProfile {
  weight_class: string
  population: number
  min_fights: number
  active_years: number
  fights_at_weight_a: number
  fights_at_weight_b: number
  note_a: string | null
  note_b: string | null
  axes: StyleAxis[]
}

export interface ModelContribution {
  feature: string
  label: string
  group: string
  /** Log-odds toward fighter A; negative favors fighter B. */
  value: number
  imputed: boolean
}

export interface ModelExplanation {
  items: ModelContribution[]
  total: number
  win_prob_a: number
}

export interface UpcomingFightBreakdown {
  style: StyleProfile | null
  style_note: string | null
  explanation: ModelExplanation | null
  explanation_note: string | null
}
