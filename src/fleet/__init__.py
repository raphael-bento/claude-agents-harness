"""Research fleet: autonomous Claude agents that run anomaly-detection experiments on SHAD.

Pipeline (see `.github/workflows/research-fleet.yml`):

    issue labelled `experiment`
      -> planner agent        : splits the request into 1-3 experiments (fleet_plan.json)
      -> experimenter agents  : one GitHub Actions job each, in parallel, write a detector
                                and evaluate it on the *dev* split only
      -> verifier (no LLM)    : re-runs every detector in a clean job, on the hidden
                                *holdout* split, with several seeds, and applies guardrails
      -> auditor agent        : read-only code review of the detectors (leakage, cheating)
      -> report               : PR with the results table + updated leaderboard

This package holds every deterministic part of the pipeline. Nothing here calls an LLM.
"""

__all__ = ["data", "detector", "evaluate", "metrics", "verify", "leaderboard", "plan"]
