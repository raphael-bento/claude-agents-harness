"""Validation of the plan written by the planner agent (``fleet_plan.json``).

The plan is untrusted LLM output: it is checked here before it becomes the job matrix.
"""

from __future__ import annotations

import json
from pathlib import Path

from fleet.detector import NAME_RE

MAX_EXPERIMENTS = 3


def validate_plan(plan: dict, existing: set[str], max_experiments: int = MAX_EXPERIMENTS) -> list:
    """Return the list of experiments of a valid plan, or raise ``ValueError``."""
    exps = plan.get("experiments") if isinstance(plan, dict) else None
    if not isinstance(exps, list) or not 1 <= len(exps) <= max_experiments:
        raise ValueError(f"'experiments' must be a list of 1 to {max_experiments} items")
    seen, out = set(), []
    for e in exps:
        if not isinstance(e, dict):
            raise ValueError("each experiment must be an object")
        name = str(e.get("id", ""))
        if not NAME_RE.match(name):
            raise ValueError(f"invalid experiment id {name!r} (expected {NAME_RE.pattern})")
        if name in existing or name in seen:
            raise ValueError(f"experiment id {name!r} already used")
        for field in ("hypothesis", "approach"):
            if not isinstance(e.get(field), str) or not 10 <= len(e[field]) <= 1500:
                raise ValueError(f"experiment {name}: '{field}' must be a 10-1500 char string")
        seen.add(name)
        out.append({"id": name, "hypothesis": e["hypothesis"], "approach": e["approach"]})
    return out


def existing_detectors(detectors_dir: str | Path = "research/detectors") -> set[str]:
    """Names of the detectors already in the repository."""
    return {p.stem for p in Path(detectors_dir).glob("*.py") if not p.stem.startswith("_")}


def read_plan(path: str | Path) -> dict:
    """Load the plan file; a missing or malformed file is a planning failure."""
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read plan {path}: {exc}") from exc
