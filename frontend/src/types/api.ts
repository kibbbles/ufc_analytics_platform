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
  /** fighter_details "LAST" for each id, for lists that show surnames only. */
  fighter_a_last?: string | null
  fighter_b_last?: string | null
  weight_class: string | null
  method: string | null
  round: number | null
  winner_id: string | null
  is_title_fight: boolean | null
  is_interim_title: boolean | null
  /** The BMF belt: never a title fight, shown with its own badge. */
  is_bmf?: boolean | null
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
  /** fighter_details "LAST" by id, for lists that show surnames only. */
  fighter_a_last?: string | null
  fighter_b_last?: string | null
  weight_class: string | null
  method: string | null
  winner_id: string | null
  winner_name: string | null
  round: number | null
  is_title_fight: boolean | null
  is_interim_title: boolean | null
  /** The BMF belt: never a title fight, shown with its own badge. */
  is_bmf?: boolean | null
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
  /** The BMF belt: never a title fight, shown with its own badge. */
  is_bmf?: boolean | null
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
  avg_str_acc: number // 0–1
  avg_sapm: number
  avg_str_def: number // 0–1
  avg_td_avg: number
  avg_td_acc: number // 0–1
  avg_td_def: number // 0–1
  avg_sub_avg: number
  fighter_count: number
}

export interface StyleStatsByWeightClassPoint {
  year: number
  weight_class: string
  avg_slpm: number
  avg_str_acc: number // 0–1
  avg_sapm: number
  avg_str_def: number // 0–1
  avg_td_per_fight: number
  avg_td_acc: number // 0–1
  avg_td_def: number // 0–1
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

/** Style axis key -> [fighter A percentile, fighter B percentile], null when unranked. */
export type StylePercentiles = Record<string, [number | null, number | null]>

/**
 * One settled live pick with a pre-fight Vegas line. Diffs are fighter A minus
 * fighter B; style percentiles are as of the day before the bout.
 */
export interface BettingPick {
  fight_id: string
  event_name: string | null
  event_date: string
  weight_class: string | null
  is_title_fight: boolean
  is_interim_title: boolean
  /** The BMF belt: never a title fight, shown with its own badge. */
  is_bmf?: boolean | null
  is_main_event: boolean
  fighter_a_id: string | null
  fighter_a_name: string | null
  fighter_b_id: string | null
  fighter_b_name: string | null
  /** fighter_details "LAST" by id, for lists that show surnames only. */
  fighter_a_last?: string | null
  fighter_b_last?: string | null
  a_won: boolean
  actual_method: string | null
  model_picked_a: boolean | null
  win_prob_a: number | null
  conviction: number | null
  odds_a: number
  odds_b: number
  implied_prob_a: number
  implied_prob_b: number
  age_diff_years: number | null
  reach_diff_inches: number | null
  height_diff_inches: number | null
  win_streak_diff: number | null
  /** Each fighter coming in, from their UFC record before the bout. */
  ufc_debut_a: boolean
  ufc_debut_b: boolean
  /** Days since their last UFC fight; null on a debut. */
  layoff_days_a: number | null
  layoff_days_b: number | null
  /** Their last fight was a KO/TKO loss. */
  ko_loss_last_a: boolean
  ko_loss_last_b: boolean
  /** 1 moving up, -1 down, 0 same division as last time, null unknown. */
  weight_move_a: number | null
  weight_move_b: number | null
  style: StylePercentiles | null
}

export interface BettingPicksResponse {
  picks: BettingPick[]
  /** Draws and no contests with odds: refunded at a sportsbook, so not in picks. */
  refunded: number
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

/** One predicted upcoming bout, with only what the odds calculator needs. */
export interface UpcomingBout {
  id: string
  event_id: string
  event_name: string | null
  fighter_a_name: string | null
  fighter_b_name: string | null
  /** fighter_details "LAST"; null for a fighter not in the DB yet. */
  fighter_a_last?: string | null
  fighter_b_last?: string | null
  odds_a: number | null
  odds_b: number | null
  win_prob_a: number
  win_prob_b: number
}

export interface UpcomingBoutListResponse {
  data: UpcomingBout[]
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
  /** fighter_details "LAST" for each id; null for a fighter not in the DB yet. */
  fighter_a_last?: string | null
  fighter_b_last?: string | null
  weight_class: string | null
  is_title_fight: boolean
  is_interim_title: boolean
  /** The BMF belt: never a title fight, shown with its own badge. */
  is_bmf?: boolean | null
  odds_a: number | null
  odds_b: number | null
  implied_prob_a: number | null
  implied_prob_b: number | null
  prediction: UpcomingFightPrediction | null
  /**
   * Everything a Betting Insights strategy reads about the bout before it,
   * with the same names and meanings as a settled pick. Null when either
   * fighter is not in the database yet; absent from an API older than it.
   */
  traits?: UpcomingFightTraits | null
}

/** A bout's pre-fight traits: fighter A minus fighter B for each gap. */
export interface UpcomingFightTraits {
  /** Null when the card order is unknown. */
  is_main_event: boolean | null
  age_diff_years: number | null
  reach_diff_inches: number | null
  height_diff_inches: number | null
  win_streak_diff: number | null
  ufc_debut_a: boolean
  ufc_debut_b: boolean
  layoff_days_a: number | null
  layoff_days_b: number | null
  ko_loss_last_a: boolean
  ko_loss_last_b: boolean
  weight_move_a: number | null
  weight_move_b: number | null
  style: StylePercentiles | null
}

export interface UpcomingEventWithFights extends UpcomingEventListItem {
  fights: UpcomingFight[]
}

// ── Live fight night (GET /live/events/{id}) ─────────────────────────────────

export type LiveBoutStatus =
  | 'upcoming'
  | 'in_progress'
  | 'final'
  | 'pending'
  | 'cancelled'
  | 'off_card'

/** What a corrected result said before UFC.com changed it. */
export interface LivePreviousResult {
  outcome: 'win' | 'draw' | 'no_contest' | null
  winner_name: string | null
  method: string | null
  end_round: number | null
  end_time: string | null
}

export interface LiveResult {
  outcome: 'win' | 'draw' | 'no_contest'
  winner_side: 'a' | 'b' | null
  winner_name: string | null
  method: string | null
  end_round: number | null
  end_time: string | null
  /** ESPN posted the same result. False: shown from UFC.com alone, after the ESPN wait. */
  cross_checked: boolean
  /** Set when UFC.com changed this result after it was first shown. */
  corrected_at: string | null
  /** The result before that change; set with corrected_at. */
  previous: LivePreviousResult | null
}

export interface LiveSection {
  key: string
  label: string
  starts_at: string | null
}

export interface LiveBout {
  upcoming_fight_id: string | null // null: on UFC.com's card but not ours
  section: string | null
  fighter_a_name: string | null
  fighter_b_name: string | null
  status: LiveBoutStatus
  live_round: number | null // the round under way, or the one just finished while between_rounds
  between_rounds: boolean
  has_prediction: boolean
  result: LiveResult | null // only when status is 'final'
  note: string | null
}

export interface LiveEvent {
  event_id: string
  event_name: string | null
  now: string
  state: 'not_started' | 'live' | 'complete'
  updates_paused: boolean
  provisional: boolean
  last_polled_at: string | null
  sections: LiveSection[]
  /** Card order, main event first. Bouts are fought in reverse, so the next to start is the last upcoming one. */
  bouts: LiveBout[]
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
  /** fighter_details "LAST" by id, for lists that show surnames only. */
  fighter_a_last?: string | null
  fighter_b_last?: string | null
  weight_class: string | null
  is_title_fight: boolean | null
  is_interim_title: boolean | null
  /** The BMF belt: never a title fight, shown with its own badge. */
  is_bmf?: boolean | null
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
  /** Vegas moneyline (American odds) captured before the fight's section started; null without one. */
  odds_a: number | null
  odds_b: number | null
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

export interface FightBreakdown {
  style: StyleProfile | null
  style_note: string | null
  explanation: ModelExplanation | null
  explanation_note: string | null
}
