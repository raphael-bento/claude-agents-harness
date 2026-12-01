"""Command line of the research fleet: ``python -m fleet <command> ...``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

DETECTORS = "research/detectors"


def _write_json(path: str | Path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, allow_nan=True) + "\n")


def cmd_split(a) -> None:
    from fleet.data import build_catalog, make_split

    split = make_split(build_catalog(a.shad_root), seed=a.seed)
    _write_json(a.out, split)
    print({k: len(split[k]) for k in ("train", "dev", "holdout", "excluded_broken")})


def cmd_prepare(a) -> None:
    from fleet.data import prepare, read_split_file

    print(prepare(a.shad_root, read_split_file(a.split), a.out, splits=a.splits))


def cmd_check(a) -> None:
    from fleet.detector import audit_source, detector_path

    problems = audit_source(detector_path(a.name, a.detectors).read_text())
    print("OK: static audit passed" if not problems else "\n".join(problems))
    sys.exit(1 if problems else 0)


def cmd_run(a) -> None:
    from fleet.evaluate import format_result, run_detector

    result = run_detector(a.name, a.data, a.split, a.seed, a.detectors)
    save = a.save or f"fleet_out/claims/{a.name}.{a.split}.json"
    _write_json(save, result)
    print(format_result(result))
    print(f"(saved to {save})")


def cmd_plan_validate(a) -> None:
    from fleet.plan import existing_detectors, read_plan, validate_plan

    exps = validate_plan(read_plan(a.plan), existing_detectors(a.detectors))
    matrix = json.dumps({"include": exps})
    print(matrix)
    if a.github_output:
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"matrix={matrix}\n")
            fh.write(f"ids={' '.join(e['id'] for e in exps)}\n")


def cmd_verify(a) -> None:
    from fleet.verify import verdict_table, verify_detector

    verdicts = []
    for name in a.names:
        claim_path = Path(a.claims) / f"{name}.dev.json" if a.claims else None
        claim = json.loads(claim_path.read_text()) if claim_path and claim_path.exists() else None
        v = verify_detector(name, a.data, claim, a.detectors)
        v |= {"origin": a.origin, "run_url": a.run_url}
        verdicts.append(v)
        print(f"{name}: {v['verdict']} {v['reasons'] + v['warnings']}")
        if v["verdict"] != "rejected":
            _write_json(Path(a.out) / "results" / f"{name}.json", v)
    _write_json(Path(a.out) / "verdicts.json", verdicts)
    (Path(a.out) / "report.md").write_text(verdict_table(verdicts) + "\n")


def cmd_leaderboard(a) -> None:
    from fleet.leaderboard import render

    Path(a.out).write_text(render(a.results))
    print(f"wrote {a.out}")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m fleet", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("split", help="build research/split.json from the raw SHAD data")
    s.add_argument("--shad-root", required=True)
    s.add_argument("--out", default="research/split.json")
    s.add_argument("--seed", type=int, default=42)
    s.set_defaults(func=cmd_split)

    s = sub.add_parser("prepare", help="convert the SHAD CSVs into data/<split>.npz")
    s.add_argument("--shad-root", required=True)
    s.add_argument("--split", default="research/split.json")
    s.add_argument("--out", default="data")
    s.add_argument("--splits", nargs="+", default=["train", "dev", "holdout"])
    s.set_defaults(func=cmd_prepare)

    s = sub.add_parser("check", help="static audit of a detector")
    s.add_argument("name")
    s.add_argument("--detectors", default=DETECTORS)
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("run", help="evaluate a detector (agents: dev split only)")
    s.add_argument("name")
    s.add_argument("--data", default="data")
    s.add_argument("--split", default="dev", choices=["dev", "holdout"])
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--save")
    s.add_argument("--detectors", default=DETECTORS)
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("plan-validate", help="validate the planner output, print the job matrix")
    s.add_argument("plan")
    s.add_argument("--detectors", default=DETECTORS)
    s.add_argument("--github-output", action="store_true")
    s.set_defaults(func=cmd_plan_validate)

    s = sub.add_parser("verify", help="independent re-run on the holdout split")
    s.add_argument("names", nargs="+")
    s.add_argument("--data", default="data")
    s.add_argument("--claims")
    s.add_argument("--out", default="fleet_out/verify")
    s.add_argument("--origin", default="baseline")
    s.add_argument("--run-url", default=None)
    s.add_argument("--detectors", default=DETECTORS)
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("leaderboard", help="render research/LEADERBOARD.md")
    s.add_argument("--results", default="research/results")
    s.add_argument("--out", default="research/LEADERBOARD.md")
    s.set_defaults(func=cmd_leaderboard)

    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
