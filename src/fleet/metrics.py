"""Metrics of the SHAD benchmark.

- Detection: VUS-PR with a 25-point window (SHAD protocol), plus point-wise AUC-PR.
  Both come from TSB-AD (https://github.com/TheDatumOrg/TSB-AD, Apache-2.0), installed with
  ``pip install --no-deps TSB-AD==1.5`` (only its numpy/scikit-learn metric module is used).
- Explanation: NDCG of the per-dimension attribution against the root-cause labels, and hit@1.
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import ndcg_score

VUS_WINDOW = 25

try:
    from TSB_AD.evaluation.basic_metrics import basic_metricor, generate_curve
except ImportError as exc:  # pragma: no cover - depends on the environment
    raise ImportError("TSB-AD is required for VUS-PR: pip install --no-deps 'TSB-AD==1.5'") from exc


def detection_metrics(y: np.ndarray, score: np.ndarray) -> dict[str, float]:
    """VUS-PR and AUC-PR of an anomaly score against the top-level label of one series."""
    y = np.asarray(y).astype(int)
    score = np.asarray(score, dtype=float)
    if y.sum() == 0 or y.sum() == len(y):
        return {"vus_pr": float("nan"), "auc_pr": float("nan")}
    vus_pr = generate_curve(y, score, VUS_WINDOW, "opt", 250)[-1]
    auc_pr = basic_metricor().metric_PR(y, score)
    return {"vus_pr": float(vus_pr), "auc_pr": float(auc_pr)}


def attribution_metrics(y: np.ndarray, Y: np.ndarray, attribution: np.ndarray) -> dict[str, float]:
    """NDCG and hit@1 of a per-dimension attribution, averaged over the anomalous rows.

    The dimensions are ranked by their mean attribution while an anomaly is ongoing; the
    relevant dimensions are those labelled as root cause at any anomalous row.
    """
    mask = np.asarray(y).astype(bool)
    if not mask.any():
        return {"ndcg": float("nan"), "hit1": float("nan")}
    relevance = Y[mask].max(axis=0).astype(float)
    if relevance.sum() == 0:
        return {"ndcg": float("nan"), "hit1": float("nan")}
    dim_score = np.asarray(attribution, dtype=float)[mask].mean(axis=0)
    ndcg = ndcg_score(relevance[None, :], dim_score[None, :])
    hit1 = float(relevance[int(np.argmax(dim_score))] > 0)
    return {"ndcg": float(ndcg), "hit1": hit1}


def nanmean(values) -> float:
    """Mean ignoring NaN; NaN when every value is NaN."""
    arr = np.asarray(list(values), dtype=float)
    return float(np.nanmean(arr)) if np.isfinite(arr).any() else float("nan")
