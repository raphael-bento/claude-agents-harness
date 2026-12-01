"""Detector interface, loader and static audit.

A detector is one file ``research/detectors/<name>.py`` that defines a class ``Detector``:

    class Detector(BaseDetector):
        def fit(self, train: list[np.ndarray]) -> None: ...      # nominal series, (n_i, d) each
        def score(self, X: np.ndarray) -> np.ndarray: ...        # (n,) higher = more anomalous
        def attribute(self, X: np.ndarray) -> np.ndarray | None  # optional (n, d) contributions

Detectors only receive arrays: they never see the labels nor the files. The static audit
rejects any import outside a small allow-list and any call that could read files, run
commands or reach the network.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import re
from pathlib import Path

import numpy as np

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")

ALLOWED_IMPORTS = {
    "__future__",
    "collections",
    "dataclasses",
    "fleet",
    "functools",
    "itertools",
    "math",
    "numpy",
    "scipy",
    "sklearn",
    "statistics",
    "typing",
}
FORBIDDEN_NAMES = {
    "__import__",
    "breakpoint",
    "compile",
    "eval",
    "exec",
    "getattr",
    "globals",
    "input",
    "locals",
    "open",
    "setattr",
    "vars",
}


class BaseDetector:
    """Base class of every detector. ``seed`` must drive all randomness."""

    def __init__(self, seed: int = 42):
        self.seed = seed

    def fit(self, train: list[np.ndarray]) -> None:
        """Learn the nominal behaviour from the training series."""
        raise NotImplementedError

    def score(self, X: np.ndarray) -> np.ndarray:
        """Anomaly score per timestamp, shape (n,), higher = more anomalous."""
        raise NotImplementedError

    def attribute(self, X: np.ndarray) -> np.ndarray | None:
        """Optional per-dimension contribution to the anomaly score, shape (n, d)."""
        return None


def audit_source(source: str) -> list[str]:
    """Return the list of rule violations of a detector source file (empty = OK)."""
    problems = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"syntax error: {exc}"]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""] if node.level == 0 else ["<relative import>"]
        else:
            mods = []
        for mod in mods:
            if mod.split(".")[0] not in ALLOWED_IMPORTS:
                problems.append(f"forbidden import: {mod}")
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            problems.append(f"forbidden name: {node.id}")
        if (
            isinstance(node, ast.Attribute)
            and node.attr.startswith("__")
            and node.attr
            not in {
                "__init__",
                "__name__",
            }
        ):
            problems.append(f"forbidden dunder access: {node.attr}")
        if isinstance(node, ast.Attribute) and node.attr in {
            "load",
            "loadtxt",
            "genfromtxt",
            "fromfile",
        }:
            problems.append(f"forbidden file access: .{node.attr}")
    if not any(isinstance(n, ast.ClassDef) and n.name == "Detector" for n in tree.body):
        problems.append("no top-level class named Detector")
    return sorted(set(problems))


def detector_path(name: str, detectors_dir: str | Path = "research/detectors") -> Path:
    """Path of a detector file, after checking the name."""
    if not NAME_RE.match(name):
        raise ValueError(f"Invalid detector name {name!r} (expected {NAME_RE.pattern})")
    return Path(detectors_dir) / f"{name}.py"


def source_hash(path: str | Path) -> str:
    """SHA-256 of the detector source (ties a result to the exact code that produced it)."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_detector(name: str, seed: int = 42, detectors_dir: str | Path = "research/detectors"):
    """Audit then import ``research/detectors/<name>.py`` and return ``Detector(seed=seed)``."""
    path = detector_path(name, detectors_dir)
    if not path.exists():
        raise FileNotFoundError(path)
    problems = audit_source(path.read_text())
    if problems:
        raise PermissionError(f"Detector {name} rejected by the static audit: {problems}")
    spec = importlib.util.spec_from_file_location(f"fleet_detector_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Detector(seed=seed)
