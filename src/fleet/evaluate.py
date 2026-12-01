"""Run one detector on one split and compute the SHAD metrics."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from fleet.data import FAMILIES, load_split
from fleet.detector import detector_path, load_detector, source_hash
from fleet.metrics import attribution_metrics, detection_metrics, nanmean

METRICS = ("vus_pr", "auc_pr", "ndcg", "hit1")


def _summary(rows: list[dict]) -> dict[str, float]:
    return {m: nanmean(r[m] for r in rows) for m in METRICS} | {"n_series": len(rows)}


def run_detector(
    name: str,
    data_dir: str | Path,
    split: str = "dev",
    seed: int = 42,
    detectors_dir: str | Path = "research/detectors",
) -> dict:
    """Fit ``name`` on the train split, score every series of ``split`` and return a result dict."""
    if split == "train":
        raise ValueError("The train split has no anomaly: evaluate on dev or holdout")
    train = load_split(data_dir, "train")
    test = load_split(data_dir, split)
    det = load_detector(name, seed=seed, detectors_dir=detectors_dir)

    t0 = time.perf_counter()
    det.fit([s.X.copy() for s in train])
    fit_s = time.perf_counter() - t0

    rows = []
    for s in test:
        score = np.asarray(det.score(s.X.copy()), dtype=float)
        if score.shape != (len(s.y),):
            raise ValueError(f"score() returned shape {score.shape}, expected ({len(s.y)},)")
        if not np.isfinite(score).all():
            raise ValueError(f"score() returned NaN or inf on series {s.id}")
        row = {"id": s.id, "group": s.group, "family": s.family}
        row |= detection_metrics(s.y, score)
        attr = det.attribute(s.X.copy())
        if attr is None:
            row |= {"ndcg": float("nan"), "hit1": float("nan")}
        else:
            attr = np.asarray(attr, dtype=float)
            if attr.shape != s.X.shape or not np.isfinite(attr).all():
                raise ValueError(f"attribute() must return finite values of shape {s.X.shape}")
            row |= attribution_metrics(s.y, s.Y, attr)
        rows.append(row)
    total_s = time.perf_counter() - t0

    return {
        "detector": name,
        "split": split,
        "seed": seed,
        "code_sha256": source_hash(detector_path(name, detectors_dir)),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runtime_s": round(total_s, 2),
        "fit_s": round(fit_s, 2),
        "overall": _summary(rows),
        "per_family": {f: _summary([r for r in rows if r["family"] == f]) for f in FAMILIES},
        "per_series": rows,
    }


def format_result(result: dict) -> str:
    """Short human-readable table of a result (printed for the experimenter agents)."""
    o = result["overall"]
    lines = [
        f"detector={result['detector']} split={result['split']} seed={result['seed']} "
        f"runtime={result['runtime_s']}s",
        f"{'':8s} {'VUS-PR':>7s} {'AUC-PR':>7s} {'NDCG':>6s} {'hit@1':>6s} {'n':>4s}",
        f"{'ALL':8s} {o['vus_pr']:7.3f} {o['auc_pr']:7.3f} {o['ndcg']:6.3f} {o['hit1']:6.2f} "
        f"{o['n_series']:4d}",
    ]
    for fam, r in result["per_family"].items():
        lines.append(
            f"{fam:8s} {r['vus_pr']:7.3f} {r['auc_pr']:7.3f} {r['ndcg']:6.3f} {r['hit1']:6.2f} "
            f"{r['n_series']:4d}"
        )
    return "\n".join(lines)
