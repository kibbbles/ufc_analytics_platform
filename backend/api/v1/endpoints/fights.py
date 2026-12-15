"""api/v1/endpoints/fights.py — Fight endpoints.

Routes:
    GET /fights             Paginated list; filters: event_id, fighter_id,
                            weight_class, method, date_from, date_to
    GET /fights/{id}        Single fight + round-by-round stats for both fighters
"""

from __future__ import annotations

import logging
import math
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.dependencies import get_db
from schemas.fight import (
    FightListItem, FightListResponse, FightResponse, FightStatsResponse,
    FightSearchItem, FightSearchResponse,
)
from schemas.shared import PaginationMeta

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=FightListResponse, summary="List fights")
def list_fights(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    event_id: str | None = Query(None, description="Filter by event ID"),
    fighter_id: str | None = Query(None, description="Filter to fights involving a fighter"),
    weight_class: str | None = Query(None, description="Filter by weight class"),
    method: str | None = Query(None, description="Filter by finish method (partial match)"),
    date_from: date | None = Query(None, description="Fights on or after this date (YYYY-MM-DD)"),
    date_to: date | None = Query(None, description="Fights on or before this date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    offset = (page - 1) * page_size
    conditions: list[str] = []
    params: dict = {"limit": page_size, "offset": offset}

    if event_id:
        conditions.append("fd.event_id = :event_id")
        params["event_id"] = event_id
    if fighter_id:
        conditions.append(
            "(fd.fighter_a_id = :fighter_id OR fd.fighter_b_id = :fighter_id)"
        )
        params["fighter_id"] = fighter_id
    if weight_class:
        conditions.append("fr.weight_class = :weight_class")
        params["weight_class"] = weight_class
    if method:
        conditions.append('fr."METHOD" ILIKE :method')
        params["method"] = f"%{method}%"
    if date_from:
        conditions.append("ed.date_proper >= :date_from")
        params["date_from"] = date_from
    if date_to:
        conditions.append("ed.date_proper <= :date_to")
        params["date_to"] = date_to

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM fight_details fd
            LEFT JOIN fight_results fr ON fr.fight_id = fd.id
            LEFT JOIN event_details ed ON ed.id        = fd.event_id
            {where}
        """),
        params,
    ).scalar() or 0

    rows = db.execute(text(f"""
        SELECT
            fd.id,
            fd.event_id,
            fd."BOUT"          AS bout,
            fd.fighter_a_id,
            fd.fighter_b_id,
            -- Names joined by id, so a caller never has to split BOUT by position.
            NULLIF(TRIM(COALESCE(fa."FIRST", '') || ' ' || COALESCE(fa."LAST", '')), '') AS fighter_a_name,
            NULLIF(TRIM(COALESCE(fb."FIRST", '') || ' ' || COALESCE(fb."LAST", '')), '') AS fighter_b_name,
            -- Stored surnames, for compact lists: "Du Plessis" has a space in it,
            -- so the last word of the full name is not the surname.
            NULLIF(TRIM(fa."LAST"), '') AS fighter_a_last,
            NULLIF(TRIM(fb."LAST"), '') AS fighter_b_last,
            CASE WHEN fr.is_winner = TRUE THEN fr.fighter_id ELSE NULL END AS winner_id,
            fr.weight_class,
            fr."METHOD"        AS method,
            fr."ROUND"::int    AS round,
            fr."TIME"          AS time,
            fr.is_title_fight,
            fr.is_interim_title,
            fr.is_bmf,
            fr.is_championship_rounds
        FROM fight_details fd
        LEFT JOIN fight_results fr ON fr.fight_id = fd.id
        LEFT JOIN event_details ed ON ed.id        = fd.event_id
        LEFT JOIN fighter_details fa ON fa.id = fd.fighter_a_id
        LEFT JOIN fighter_details fb ON fb.id = fd.fighter_b_id
        {where}
        ORDER BY ed.date_proper DESC, fd.id
        LIMIT :limit OFFSET :offset
    """), params).mappings().all()

    return FightListResponse(
        data=[FightListItem(**dict(r)) for r in rows],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if total else 0,
        ),
    )


@router.get("/search", response_model=FightSearchResponse, summary="Search all fights with optional prediction data")
def search_fights(
    fighter_name: str | None = Query(None, description="Partial match on either fighter name"),
    event_name: str | None = Query(None, description="Partial match on event name"),
    weight_class: str | None = Query(None, description="Exact weight class"),
    method: str | None = Query(None, description="Partial match on finish method"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    offset = (page - 1) * page_size
    conditions: list[str] = []
    params: dict = {"limit": page_size, "offset": offset}

    if fighter_name:
        conditions.append('fd."BOUT" ILIKE :fighter_name')
        params["fighter_name"] = f"%{fighter_name}%"
    if event_name:
        conditions.append('ed."EVENT" ILIKE :event_name')
        params["event_name"] = f"%{event_name}%"
    if weight_class:
        conditions.append("fr.weight_class = :weight_class")
        params["weight_class"] = weight_class
    if method:
        conditions.append('fr."METHOD" ILIKE :method')
        params["method"] = f"%{method}%"

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    base_joins = """
        FROM fight_details fd
        LEFT JOIN fight_results fr  ON fr.fight_id   = fd.id
        LEFT JOIN event_details ed  ON ed.id          = fd.event_id
        LEFT JOIN fighter_details fa ON fa.id          = fd.fighter_a_id
        LEFT JOIN fighter_details fb ON fb.id          = fd.fighter_b_id
        LEFT JOIN fighter_details fw ON fw.id          = fr.fighter_id
        LEFT JOIN LATERAL (
            SELECT win_prob_a, win_prob_b, predicted_winner_id, confidence
            FROM scored_predictions
            WHERE fight_id = fd.id
            ORDER BY CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
            LIMIT 1
        ) pp ON TRUE
    """

    total = db.execute(
        text(f"SELECT COUNT(*) {base_joins} {where}"),
        params,
    ).scalar() or 0

    rows = db.execute(text(f"""
        SELECT
            fd.id                                                           AS fight_id,
            ed.id                                                           AS event_id,
            ed."EVENT"                                                      AS event_name,
            ed.date_proper                                                  AS event_date,
            fd.fighter_a_id,
            fd.fighter_b_id,
            TRIM(COALESCE(fa."FIRST", '') || ' ' || COALESCE(fa."LAST", '')) AS fighter_a_name,
            TRIM(COALESCE(fb."FIRST", '') || ' ' || COALESCE(fb."LAST", '')) AS fighter_b_name,
            NULLIF(TRIM(fa."LAST"), '')                                     AS fighter_a_last,
            NULLIF(TRIM(fb."LAST"), '')                                     AS fighter_b_last,
            fr.weight_class,
            fr."METHOD"                                                     AS method,
            -- A draw or no contest has no winner; fighter_id is then just the first fighter.
            CASE WHEN fr."OUTCOME" IN ('D/D', 'NC/NC') THEN NULL ELSE fr.fighter_id END AS winner_id,
            CASE WHEN fr."OUTCOME" IN ('D/D', 'NC/NC') THEN NULL
                 ELSE TRIM(COALESCE(fw."FIRST", '') || ' ' || COALESCE(fw."LAST", '')) END AS winner_name,
            fr."ROUND"::int                                                 AS round,
            fr.is_title_fight,
            fr.is_interim_title,
            fr.is_bmf,
            pp.win_prob_a,
            pp.win_prob_b,
            pp.predicted_winner_id,
            pp.confidence                                                   AS conviction
        {base_joins}
        {where}
        ORDER BY ed.date_proper DESC NULLS LAST, fd.id
        LIMIT :limit OFFSET :offset
    """), params).mappings().all()

    return FightSearchResponse(
        data=[FightSearchItem(**dict(r)) for r in rows],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if total else 0,
        ),
    )


@router.get("/{fight_id}", response_model=FightResponse, summary="Get fight")
def get_fight(fight_id: str, db: Session = Depends(get_db)):
    row = db.execute(text("""
        SELECT
            fd.id,
            fd.event_id,
            fd."BOUT"                    AS bout,
            fd.fighter_a_id,
            fd.fighter_b_id,
            -- Names joined by id, so a caller never has to split BOUT by position.
            NULLIF(TRIM(COALESCE(fa."FIRST", '') || ' ' || COALESCE(fa."LAST", '')), '') AS fighter_a_name,
            NULLIF(TRIM(COALESCE(fb."FIRST", '') || ' ' || COALESCE(fb."LAST", '')), '') AS fighter_b_name,
            CASE WHEN fr.is_winner = TRUE THEN fr.fighter_id ELSE NULL END AS winner_id,
            fr.weight_class,
            fr."METHOD"                  AS method,
            fr."ROUND"::int              AS round,
            fr."TIME"                    AS time,
            fr.is_title_fight,
            fr.is_interim_title,
            fr.is_bmf,
            fr.is_championship_rounds,
            fr.total_fight_time_seconds
        FROM fight_details fd
        LEFT JOIN fight_results fr ON fr.fight_id = fd.id
        LEFT JOIN fighter_details fa ON fa.id = fd.fighter_a_id
        LEFT JOIN fighter_details fb ON fb.id = fd.fighter_b_id
        WHERE fd.id = :fight_id
    """), {"fight_id": fight_id}).mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Fight '{fight_id}' not found")

    # ROUND is stored as "Round 1" (most fights) or a bare "1"; both count.
    stats_rows = db.execute(text("""
        SELECT
            fighter_id,
            substring("ROUND" from '[0-9]+$')::int AS round,
            kd_int,
            sig_str_landed,
            sig_str_attempted,
            sig_str_pct,
            total_str_landed,
            total_str_attempted,
            td_landed,
            td_attempted,
            td_pct,
            ctrl_seconds,
            head_landed,
            head_attempted,
            body_landed,
            body_attempted,
            leg_landed,
            leg_attempted,
            distance_landed,
            distance_attempted,
            clinch_landed,
            clinch_attempted,
            ground_landed,
            ground_attempted
        FROM fight_stats
        WHERE fight_id = :fight_id
          AND "ROUND" ~ '^(Round )?[0-9]+$'
        ORDER BY fighter_id, round
    """), {"fight_id": fight_id}).mappings().all()

    return FightResponse(
        **dict(row),
        stats=[FightStatsResponse(**dict(s)) for s in stats_rows],
    )
