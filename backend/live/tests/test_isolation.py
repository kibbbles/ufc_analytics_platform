"""Provisional live results must never reach model training or feature building."""

import os
import re

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def test_features_and_training_never_read_live_tables():
    offenders = []
    for folder in ("features", "ml"):
        for root, _, files in os.walk(os.path.join(BACKEND, folder)):
            for name in files:
                if name.endswith(".py"):
                    path = os.path.join(root, name)
                    src = open(path, encoding="utf-8").read()
                    if re.search(r"\blive_(bouts|events|poll_log|feed_snapshots)\b|\bfrom live\b|\bimport live\b", src):
                        offenders.append(os.path.relpath(path, BACKEND))
    assert offenders == []
