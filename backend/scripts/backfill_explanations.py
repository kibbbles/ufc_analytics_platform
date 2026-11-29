"""scripts/backfill_explanations.py - Store model reasons on predictions made before 015.

From migration 015 on, every prediction is written with the reasons of the
model that made it. This fills in the rows written before that, by finding
each row's model in git history (retrain.yml commits every model it trains).

How a row's model is found:
- model_version 'win_loss_v1@<fingerprint>': the committed artefacts with that
  fingerprint. They must reproduce the stored probability, or the row is
  marked model_not_found rather than explained by a model that disagrees.
- no fingerprint (older rows): every committed win model that reproduces the
  stored probability within 0.0005. Exactly one distinct win model: that one.
  More than one: model_ambiguous, because their reasons differ and nothing
  records which one made the pick. None: model_not_found.
Then a logistic-regression model gets its exact reasons, and any other model
type is marked nonlinear_model.

Rows with no stored features are left alone; there is nothing to explain.

Needs a full git clone (the model history) and DATABASE_URL. Run from backend/:
    python scripts/backfill_explanations.py           # dry run: counts only
    python scripts/backfill_explanations.py --write   # store the results

Safe to rerun: only rows whose explanation_status is NULL are touched.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
import subprocess
import sys
import warnings
from collections import Counter
from dataclasses import dataclass
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db.database import engine
from ml.explain import stored_explanation

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WIN_PATH = "backend/models/win_loss_v1.joblib"
METHOD_PATH = "backend/models/method_v1.joblib"
SEL_PATH = "backend/features/selected_features.json"
TOLERANCE = 0.0005  # same as the breakdown endpoint's reproduction check


@dataclass
class ArchivedModel:
    fingerprint: str      # ModelStore fingerprint: win + method artefact bytes
    win_hash: str         # win artefact alone; the reasons depend only on it
    win_pipeline: Any
    sel: dict
    commit: str


def _git(*args: str, binary: bool = False):
    r = subprocess.run(["git", "-C", REPO_ROOT, *args], capture_output=True, text=not binary)
    return r.stdout if r.returncode == 0 else None


def load_model_history() -> dict[str, ArchivedModel]:
    """Every committed model version that still loads, keyed by fingerprint."""
    log = _git("log", "--format=%h", "HEAD", "--", WIN_PATH)
    if not log:
        raise SystemExit("No model history in git. Run from a full clone, not a shallow one.")
    models: dict[str, ArchivedModel] = {}
    skipped = 0
    for commit in log.split():
        win = _git("show", f"{commit}:{WIN_PATH}", binary=True)
        method = _git("show", f"{commit}:{METHOD_PATH}", binary=True)
        sel = _git("show", f"{commit}:{SEL_PATH}")
        if not (win and method and sel):
            skipped += 1
            continue
        fp = hashlib.sha256(win + method).hexdigest()[:12]  # as ModelStore.fingerprint_of
        if fp in models:
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                pipe = joblib.load(io.BytesIO(win))
        except Exception as e:  # pickled by an older scikit-learn
            logger.info("Model at %s does not load here (%s); skipped", commit, type(e).__name__)
            skipped += 1
            continue
        models[fp] = ArchivedModel(fp, hashlib.sha256(win).hexdigest()[:12], pipe, json.loads(sel), commit)
    logger.info("%d model versions loaded from git, %d skipped", len(models), skipped)
    return models


def _probabilities(model: ArchivedModel, feats: list[dict]) -> np.ndarray:
    """P(A wins) for every row at once, symmetrized exactly as ml.predictor.predict."""
    cols = model.sel["feature_names"] + model.sel["categorical_features"]
    diff = [c for c in cols if "diff" in c]
    ab = pd.DataFrame([{c: f.get(c) for c in cols} for f in feats])
    ba = ab.copy()
    ba[diff] = -ba[diff].astype(float)
    idx = list(model.win_pipeline.classes_).index(1)
    return (model.win_pipeline.predict_proba(ab)[:, idx] + 1 - model.win_pipeline.predict_proba(ba)[:, idx]) / 2


def resolve(rows: pd.DataFrame, models: dict[str, ArchivedModel]) -> list[tuple[dict | None, str]]:
    """(explanation_json, explanation_status) for each row, in order."""
    feats = rows["features_json"].tolist()
    stored = rows["win_prob_a"].to_numpy(dtype=float)
    reproduces: dict[str, np.ndarray] = {}
    for fp, m in models.items():
        try:
            reproduces[fp] = np.abs(_probabilities(m, feats) - stored) <= TOLERANCE
        except Exception as e:  # a model whose pipeline cannot score these columns
            logger.info("Model %s (%s) cannot score these rows: %s", fp, m.commit, str(e)[:80])

    out = []
    for i, row in enumerate(rows.itertuples(index=False)):
        fp = row.model_version.split("@", 1)[1] if "@" in (row.model_version or "") else None
        if fp is not None:
            ok = fp in reproduces and bool(reproduces[fp][i])
            if not ok:
                logger.warning("%s %s: recorded model %s %s", row.table, row.id, fp,
                               "is not in git" if fp not in models else "does not reproduce it")
            candidates = [models[fp]] if ok else []
        else:
            candidates = [models[k] for k, hit in reproduces.items() if hit[i]]
        distinct = {m.win_hash: m for m in candidates}
        if not distinct:
            out.append((None, "model_not_found"))
        elif len(distinct) > 1:
            out.append((None, "model_ambiguous"))
        else:
            m = next(iter(distinct.values()))
            store = type("Store", (), {"win_pipeline": m.win_pipeline, "fingerprint": m.fingerprint})()
            out.append(stored_explanation(store, row.features_json, m.sel))
    return out


def _pending(conn, table: str) -> pd.DataFrame:
    df = pd.DataFrame(conn.execute(text(f"""
        SELECT id, model_version, win_prob_a, features_json
        FROM {table}
        WHERE explanation_status IS NULL AND features_json IS NOT NULL AND win_prob_a IS NOT NULL
    """)).mappings().all())
    if not df.empty:
        df.insert(0, "table", table)
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="store the results (default: dry run)")
    args = parser.parse_args()

    models = load_model_history()
    with engine.connect() as conn:
        pending = {t: _pending(conn, t) for t in ("past_predictions", "upcoming_predictions")}

    results: dict[str, list] = {}
    for table, rows in pending.items():
        results[table] = resolve(rows, models) if not rows.empty else []
        counts = Counter(status for _, status in results[table])
        logger.info("%s: %d rows to fill: %s", table, len(rows), dict(sorted(counts.items())))

    if not args.write:
        logger.info("Dry run; nothing written. Rerun with --write to store these.")
        return

    sql = "UPDATE {t} SET explanation_json = :expl, explanation_status = :status WHERE id = :id AND explanation_status IS NULL"
    for table, rows in pending.items():
        written = refused = 0
        with engine.begin() as conn:
            for row, (expl, status) in zip(rows.itertuples(index=False), results[table]):
                params = {"id": row.id, "expl": json.dumps(expl) if expl else None, "status": status}
                try:
                    # upcoming_predictions refuses any write once a fight's
                    # section has started; skip that fight, keep the rest.
                    with conn.begin_nested():
                        conn.execute(text(sql.format(t=table)), params)
                    written += 1
                except DBAPIError as e:
                    refused += 1
                    logger.warning("%s %s: write refused: %s", table, row.id, e.orig)
        logger.info("%s: %d written, %d refused", table, written, refused)


if __name__ == "__main__":
    main()
