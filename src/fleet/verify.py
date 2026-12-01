"""Independent verification of the detectors written by the experimenter agents.

The verifier runs in its own GitHub Actions job, from a clean checkout, and is the only job
that receives the holdout split. It never calls an LLM. For each detector it checks:

1. static audit      - allowed imports only, no file / network / command access   (reject)
2. it runs           - correct shapes, finite scores, within the time budget        (reject)
3. reproducibility   - the dev score claimed by the agent is found again            (reject)
4. holdout           - score on unseen series, mean and std over several seeds
5. warnings          - large dev -> holdout drop, unstable across seeds, too good to be true

Verdicts: ``accepted``, ``to_check`` (accepted with warnings, a human must look) or ``rejected``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from fleet.data import FAMILIES
from fleet.detector import audit_source, detector_path, source_hash
from fleet.evaluate import METRICS, run_detector

HOLDOUT_SEEDS = (42, 7, 2026)
TIME_BUDGET_S = 900.0
REPRO_TOL = 0.005
MAX_DEV_HOLDOUT_GAP = 0.15
MAX_SEED_STD = 0.05
TOO_GOOD = 0.98


def _mean_std(values: list[float]) -> tuple[float, float]:
    arr = np.asarray(values, dtype=float)
    if not np.isfinite(arr).any():
        return float("nan"), float("nan")
    return float(np.nanmean(arr)), float(np.nanstd(arr))


def verify_detector(
    name: str,
    data_dir: str | Path,
    claim: dict | None = None,
    detectors_dir: str | Path = "research/detectors",
    seeds: tuple[int, ...] = HOLDOUT_SEEDS,
    time_budget_s: float = TIME_BUDGET_S,
) -> dict:
    """Verify one detector and return its verdict, with the holdout results if it ran."""
    path = detector_path(name, detectors_dir)
    verdict = {"detector": name, "verdict": "rejected", "reasons": [], "warnings": []}
    if not path.exists():
        verdict["reasons"].append("detector file missing")
        return verdict
    verdict["code_sha256"] = source_hash(path)

    problems = audit_source(path.read_text())
    if problems:
        verdict["reasons"] += [f"static audit: {p}" for p in problems]
        return verdict

    try:
        dev = run_detector(name, data_dir, "dev", seed=42, detectors_dir=detectors_dir)
        holdout = [run_detector(name, data_dir, "holdout", s, detectors_dir) for s in seeds]
    except Exception as exc:  # the verifier must survive any bug in agent code
        verdict["reasons"].append(f"crash: {type(exc).__name__}: {exc}"[:500])
        return verdict

    runtime = max([dev["runtime_s"]] + [h["runtime_s"] for h in holdout])
    verdict["runtime_s"] = runtime
    if runtime > time_budget_s:
        verdict["reasons"].append(f"too slow: {runtime:.0f}s > {time_budget_s:.0f}s budget")

    dev_vus = dev["overall"]["vus_pr"]
    if claim is not None:
        claimed = claim.get("overall", {}).get("vus_pr", float("nan"))
        verdict["claimed_dev_vus_pr"] = claimed
        if claim.get("code_sha256") != verdict["code_sha256"]:
            verdict["reasons"].append("the claimed result was produced by different code")
        elif not math.isclose(claimed, dev_vus, abs_tol=REPRO_TOL):
            verdict["reasons"].append(
                f"not reproducible: claimed dev VUS-PR {claimed:.4f}, re-run gives {dev_vus:.4f}"
            )
    else:
        verdict["warnings"].append("no claimed dev result to compare with")

    summary = {"dev": dev["overall"], "holdout": {}, "holdout_per_family": {}}
    for m in METRICS:
        mean, std = _mean_std([h["overall"][m] for h in holdout])
        summary["holdout"][m] = {"mean": mean, "std": std}
    for fam in FAMILIES:
        mean, _ = _mean_std([h["per_family"][fam]["vus_pr"] for h in holdout])
        summary["holdout_per_family"][fam] = {"vus_pr": mean}
    verdict["results"] = summary

    hold_vus = summary["holdout"]["vus_pr"]
    if dev_vus - hold_vus["mean"] > MAX_DEV_HOLDOUT_GAP:
        verdict["warnings"].append(
            f"possible overfitting to dev: VUS-PR {dev_vus:.3f} on dev vs {hold_vus['mean']:.3f} "
            "on holdout"
        )
    if hold_vus["std"] > MAX_SEED_STD:
        verdict["warnings"].append(f"unstable across seeds: std {hold_vus['std']:.3f}")
    if hold_vus["mean"] > TOO_GOOD:
        verdict["warnings"].append("too good to be true: check for label leakage by hand")

    if not verdict["reasons"]:
        verdict["verdict"] = "to_check" if verdict["warnings"] else "accepted"
    return verdict


def verdict_table(verdicts: list[dict]) -> str:
    """Markdown table of the verdicts, for the pull request."""
    icon = {"accepted": "✅ accepted", "to_check": "⚠️ to check", "rejected": "❌ rejected"}
    lines = [
        "| Detector | Verdict | VUS-PR dev | VUS-PR holdout (mean ± std) | Disk | Server | SNode "
        "| NDCG | Notes |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for v in verdicts:
        r = v.get("results")
        notes = "; ".join(v["reasons"] + v["warnings"]) or "-"
        if r is None:
            lines.append(f"| `{v['detector']}` | {icon[v['verdict']]} | | | | | | | {notes} |")
            continue
        h, fam = r["holdout"], r["holdout_per_family"]
        lines.append(
            f"| `{v['detector']}` | {icon[v['verdict']]} | {r['dev']['vus_pr']:.3f} "
            f"| {h['vus_pr']['mean']:.3f} ± {h['vus_pr']['std']:.3f} "
            f"| {fam['Disk']['vus_pr']:.3f} | {fam['Server']['vus_pr']:.3f} "
            f"| {fam['SNode']['vus_pr']:.3f} | {_fmt(h['ndcg']['mean'])} | {notes} |"
        )
    return "\n".join(lines)


def _fmt(x: float) -> str:
    return "-" if not np.isfinite(x) else f"{x:.3f}"
