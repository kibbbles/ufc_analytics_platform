"""schemas/analytics.py — Analytics response schemas.

Powers Product 2 (Style Evolution Timeline) and Product 3 (Fighter Endurance).
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict


# ── Product 2: Style Evolution Timeline ───────────────────────────────────────

class StyleEvolutionPoint(BaseModel):
    """Finish-rate breakdown for a single year (optionally filtered by weight class)."""
    model_config = ConfigDict(from_attributes=False)

    year: int
    ko_tko_rate: float
    submission_rate: float
    decision_rate: float
    finish_rate: float          # ko_tko_rate + submission_rate
    total_fights: int
    is_partial_year: bool = False
    weight_class: Optional[str] = None  # None = all weight classes combined


class FighterOutputPoint(BaseModel):
    """Average per-fighter outputs per fight, aggregated by year (fight_stats, 2015+)."""
    model_config = ConfigDict(from_attributes=False)

    year: int
    avg_sig_str_per_fight: float        # significant strikes landed
    avg_td_attempts_per_fight: float    # takedown attempts
    avg_ctrl_seconds_per_fight: float   # control time in seconds
    total_fights: int
    is_partial_year: bool = False


class RoundDistributionPoint(BaseModel):
    """Share of finishes by round for a given year."""
    model_config = ConfigDict(from_attributes=False)

    year: int
    r1_pct: float       # % of finishes that ended in round 1
    r2_pct: float
    r3_pct: float
    r4plus_pct: float   # round 4 or 5 (championship rounds)
    total_finishes: int
    is_partial_year: bool = False


class WeightClassYearPoint(BaseModel):
    """Finish rates for one weight class in one year — used for the heatmap."""
    model_config = ConfigDict(from_attributes=False)

    year: int
    weight_class: str
    finish_rate: float
    ko_tko_rate: float
    submission_rate: float
    decision_rate: float
    total_fights: int


class PhysicalStatPoint(BaseModel):
    """Average height and reach for fighters active in a given weight class and year."""
    model_config = ConfigDict(from_attributes=False)

    year: int
    weight_class: str
    avg_height_inches: float
    avg_reach_inches: float
    fighter_count: int


class AgeByWeightClassPoint(BaseModel):
    """Average fighter age per weight class per year."""
    model_config = ConfigDict(from_attributes=False)

    year: int
    weight_class: str
    avg_age: float
    fighter_count: int


class FighterStatsByWeightClass(BaseModel):
    """Average career stats (from fighter_tott) for fighters in a given weight class."""
    model_config = ConfigDict(from_attributes=False)

    weight_class: str
    avg_slpm: float             # sig strikes landed per minute
    avg_str_acc: float          # striking accuracy (0–1)
    avg_sapm: float             # sig strikes absorbed per minute
    avg_str_def: float          # striking defence (0–1)
    avg_td_avg: float           # takedowns per 15 min
    avg_td_acc: float           # takedown accuracy (0–1)
    avg_td_def: float           # takedown defence (0–1)
    avg_sub_avg: float          # submission attempts per 15 min
    fighter_count: int


class StyleStatsByWeightClassPoint(BaseModel):
    """Per-year striking/grappling metrics by weight class, computed from fight_stats."""
    model_config = ConfigDict(from_attributes=False)

    year: int
    weight_class: str
    avg_slpm: float           # sig strikes landed per minute
    avg_str_acc: float        # striking accuracy (0–1)
    avg_sapm: float           # sig strikes absorbed per minute (opponent's landed)
    avg_str_def: float        # striking defence (0–1): % of opponent strikes avoided
    avg_td_per_fight: float   # takedowns landed per fight per fighter
    avg_td_acc: float         # takedown accuracy (0–1)
    avg_td_def: float         # takedown defence (0–1): % of opponent attempts stuffed
    avg_sub_per_fight: float  # submission attempts per fight per fighter
    avg_ctrl_seconds: float   # avg ctrl seconds per fight per fighter
    fight_count: int


class StyleEvolutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    data: list[StyleEvolutionPoint]                       # finish rates by year (all years, filtered by wc)
    fighter_outputs: list[FighterOutputPoint]             # avg fighter outputs by year (2015+, filtered by wc)
    round_distribution: list[RoundDistributionPoint]      # finish round breakdown by year (filtered by wc)
    heatmap_data: list[WeightClassYearPoint]              # finish rates by wc × year (always all wcs)
    physical_stats: list[PhysicalStatPoint]               # avg height/reach by wc × year (always all wcs)
    age_data: list[AgeByWeightClassPoint]                 # avg age by wc × year (always all wcs)
    fighter_stats: list[FighterStatsByWeightClass]        # career stats snapshot by wc (always all wcs)
    style_stats: list[StyleStatsByWeightClassPoint]       # per-year style metrics by wc (always all wcs)
    weight_class: Optional[str] = None                    # echoes the filter applied


# ── Product 3: Fighter Endurance & Pacing ─────────────────────────────────────

class EnduranceRoundData(BaseModel):
    """Average per-round performance metrics for one fighter across all their fights."""
    model_config = ConfigDict(from_attributes=False)

    round: int
    avg_sig_str_landed: Optional[float] = None
    avg_sig_str_pct: Optional[float] = None
    avg_ctrl_seconds: Optional[float] = None
    avg_kd: Optional[float] = None
    fight_count: Optional[int] = None  # how many fights contributed to this round


class FighterEnduranceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    fighter_id: str
    fighter_name: Optional[str] = None
    rounds: list[EnduranceRoundData]
    note: Optional[str] = None


# ── Betting Insights ──────────────────────────────────────────────────────────

class BettingPick(BaseModel):
    """One settled live pick with a pre-fight Vegas line. Diffs are fighter A minus B."""
    model_config = ConfigDict(from_attributes=False)

    fight_id: str
    event_name: Optional[str] = None
    event_date: date
    weight_class: Optional[str] = None
    is_title_fight: bool
    is_interim_title: bool = False
    is_bmf: bool = False
    is_main_event: bool = False
    fighter_a_id: Optional[str] = None
    fighter_a_name: Optional[str] = None
    fighter_b_id: Optional[str] = None
    fighter_b_name: Optional[str] = None
    fighter_a_last: Optional[str] = None  # fighter_details "LAST" by id
    fighter_b_last: Optional[str] = None
    a_won: bool
    actual_method: Optional[str] = None
    model_picked_a: Optional[bool] = None
    win_prob_a: Optional[float] = None
    conviction: Optional[float] = None
    odds_a: int
    odds_b: int
    implied_prob_a: float
    implied_prob_b: float
    age_diff_years: Optional[float] = None
    reach_diff_inches: Optional[float] = None
    height_diff_inches: Optional[float] = None
    win_streak_diff: Optional[float] = None
    # Each fighter coming in, from their UFC record before the bout.
    ufc_debut_a: bool = False
    ufc_debut_b: bool = False
    layoff_days_a: Optional[int] = None  # days since their last UFC fight; null on a debut
    layoff_days_b: Optional[int] = None
    ko_loss_last_a: bool = False  # their last fight was a KO/TKO loss
    ko_loss_last_b: bool = False
    weight_move_a: Optional[int] = None  # 1 up, -1 down, 0 same division as last time; null unknown
    weight_move_b: Optional[int] = None
    # Style axis key -> [fighter A percentile, fighter B percentile] in their
    # division as of the day before the bout; null when unranked.
    style: Optional[dict[str, list[Optional[int]]]] = None


class BettingPicksResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    picks: list[BettingPick]
    # Draws and no contests with odds: refunded at a sportsbook, so not in picks.
    refunded: int = 0
