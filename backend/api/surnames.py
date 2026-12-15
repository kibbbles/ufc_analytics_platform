"""Stored surnames for rows that name two fighters by id.

A compact list shows surnames only, and a surname can have spaces in it
("Du Plessis", "Della Maddalena"), so the page cannot take the last word of a
full name. fighter_details "LAST" is the surname; this adds it to rows whose
names come from somewhere else, such as the copies stored on past_predictions.
"""

from sqlalchemy import text


def with_surnames(db, rows) -> list[dict]:
    """The rows as dicts, each with fighter_a_last and fighter_b_last from
    fighter_details by fighter id (None when the id is unknown or has no surname)."""
    rows = [dict(r) for r in rows]
    ids = sorted({r.get(k) for r in rows for k in ("fighter_a_id", "fighter_b_id")} - {None})
    last: dict[str, str | None] = {}
    if ids:
        last = dict(db.execute(
            text("""SELECT id, NULLIF(TRIM("LAST"), '') FROM fighter_details WHERE id = ANY(:ids)"""),
            {"ids": ids},
        ).all())
    for r in rows:
        r["fighter_a_last"] = last.get(r.get("fighter_a_id"))
        r["fighter_b_last"] = last.get(r.get("fighter_b_id"))
    return rows
