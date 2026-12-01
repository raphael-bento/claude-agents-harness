"""SHAD data: catalog, train/dev/holdout split and compact .npz storage.

The raw benchmark (https://github.com/scality/shad) is read with plain pandas, so the fleet does
not depend on the SHAD package. Each split is stored as one compressed .npz file:

- ``train``   : the 83 nominal series (semi-supervised training data, no anomaly)
- ``dev``     : about one third of the anomalous series, visible to the experimenter agents
- ``holdout`` : the other anomalous series, only ever given to the verifier

Series flagged with broken telemetry in their annotation are excluded from dev and holdout.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

SPLITS = ("train", "dev", "holdout")
FAMILIES = ("Disk", "Server", "SNode")
_LEGACY = re.compile(r"(^|label_)s([0-2])-")


@dataclass
class SeriesData:
    """One SHAD time series, ready for a detector."""

    id: str
    group: str  # scenario folder, e.g. "Single Disk"
    family: str  # "Disk" | "Server" | "SNode" | "None" (nominal)
    X: np.ndarray  # (n, d) float32 telemetry, missing values filled
    y: np.ndarray  # (n,) uint8, 1 when an anomaly is ongoing
    Y: np.ndarray  # (n, d) uint8, 1 when the dimension is a root cause of the ongoing anomaly


def harmonize(name: str) -> str:
    """Map the legacy ``s0-``/``s1-``/``s2-`` prefixes to ``store1-``/``store2-``/``store3-``."""
    return _LEGACY.sub(lambda m: f"{m.group(1)}store{int(m.group(2)) + 1}-", name)


def read_shad_csv(path: str | Path) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray]:
    """Read one SHAD CSV and return ``(dimensions, X, Y, y)`` (dimensions sorted by name)."""
    df = pd.read_csv(path)
    df.columns = [harmonize(c) for c in df.columns]
    dims = sorted(c for c in df.columns if c != "metric_timestamp" and not c.startswith("label"))
    X = df[dims].astype("float64").ffill().bfill().fillna(0.0).to_numpy(np.float32)
    Y = df[[f"label_{d}" for d in dims]].fillna(0).to_numpy(np.uint8)
    y = df["label"].fillna(0).to_numpy(np.uint8)
    return dims, X, Y, y


def build_catalog(shad_root: str | Path) -> list[dict]:
    """List every series of the benchmark with its group, family and broken-telemetry flag."""
    root = Path(shad_root)
    rows = []
    for csv in sorted((root / "Dataset").glob("*/*.csv")):
        sid, group = csv.stem, csv.parent.name
        family, broken = "None", False
        xml = root / "Annotations" / f"{sid}.xml"
        if xml.exists():
            ann = ET.parse(xml).getroot()
            family = (ann.findtext("type") or "None").strip()
            broken = "broken telemetry" in (ann.findtext("textual_explanation") or "").lower()
        rows.append({"id": sid, "group": group, "family": family, "broken": broken})
    if not rows:
        raise FileNotFoundError(f"No SHAD CSV found under {root / 'Dataset'}")
    return rows


def make_split(catalog: list[dict], dev_fraction: float = 1 / 3, seed: int = 42) -> dict:
    """Deterministic split: nominal series -> train; anomalous ones, per group -> dev/holdout."""
    rng = np.random.default_rng(seed)
    meta = {r["id"]: {"group": r["group"], "family": r["family"]} for r in catalog}
    train = sorted(r["id"] for r in catalog if r["group"] == "Nominal")
    dev, holdout = [], []
    groups = sorted({r["group"] for r in catalog if r["group"] != "Nominal"})
    for group in groups:
        ids = sorted(r["id"] for r in catalog if r["group"] == group and not r["broken"])
        ids = [ids[i] for i in rng.permutation(len(ids))]
        n_dev = max(1, round(len(ids) * dev_fraction))
        dev += ids[:n_dev]
        holdout += ids[n_dev:]
    return {
        "seed": seed,
        "dev_fraction": dev_fraction,
        "excluded_broken": sorted(r["id"] for r in catalog if r["broken"]),
        "train": train,
        "dev": sorted(dev),
        "holdout": sorted(holdout),
        "meta": meta,
    }


def save_split(series: list[SeriesData], dims: list[str], path: str | Path) -> None:
    """Store a list of series in one compressed .npz file."""
    np.savez_compressed(
        path,
        X=np.concatenate([s.X for s in series]),
        y=np.concatenate([s.y for s in series]),
        Y=np.concatenate([s.Y for s in series]),
        lengths=np.array([len(s.y) for s in series]),
        ids=np.array([s.id for s in series]),
        groups=np.array([s.group for s in series]),
        families=np.array([s.family for s in series]),
        dims=np.array(dims),
    )


def load_split(data_dir: str | Path, name: str) -> list[SeriesData]:
    """Load one split written by :func:`prepare`."""
    if name not in SPLITS:
        raise ValueError(f"Unknown split {name!r}, expected one of {SPLITS}")
    path = Path(data_dir) / f"{name}.npz"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found (the holdout split is only given to the verifier)"
        )
    with np.load(path) as npz:
        z = {k: npz[k] for k in npz.files}  # decompress each array once
    bounds = np.concatenate([[0], np.cumsum(z["lengths"])])
    return [
        SeriesData(
            id=str(z["ids"][i]),
            group=str(z["groups"][i]),
            family=str(z["families"][i]),
            X=z["X"][a:b],
            y=z["y"][a:b],
            Y=z["Y"][a:b],
        )
        for i, (a, b) in enumerate(zip(bounds[:-1], bounds[1:], strict=True))
    ]


def load_dimensions(data_dir: str | Path) -> list[str]:
    """Names of the 171 dimensions, in the column order of X."""
    return [str(d) for d in np.load(Path(data_dir) / "train.npz")["dims"]]


def prepare(shad_root: str | Path, split: dict, out_dir: str | Path, splits=SPLITS) -> dict:
    """Read the raw SHAD CSVs and write ``<out_dir>/<split>.npz`` for each requested split."""
    root, out = Path(shad_root), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    counts, ref_dims = {}, None
    for name in splits:
        series = []
        for sid in split[name]:
            meta = split["meta"][sid]
            dims, X, Y, y = read_shad_csv(root / "Dataset" / meta["group"] / f"{sid}.csv")
            if ref_dims is None:
                ref_dims = dims
            elif dims != ref_dims:
                raise ValueError(f"Series {sid} does not have the 171 standard dimensions")
            series.append(SeriesData(sid, meta["group"], meta["family"], X, y, Y))
        save_split(series, ref_dims, out / f"{name}.npz")
        counts[name] = len(series)
    return counts


def read_split_file(path: str | Path) -> dict:
    """Load ``research/split.json``."""
    return json.loads(Path(path).read_text())
