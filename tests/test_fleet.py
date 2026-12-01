"""Tests of the research fleet, on a small synthetic dataset (no SHAD download needed)."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("TSB_AD", reason="pip install --no-deps 'TSB-AD==1.5'")

from fleet.data import SeriesData, load_split, make_split, save_split  # noqa: E402
from fleet.detector import audit_source, load_detector  # noqa: E402
from fleet.evaluate import run_detector  # noqa: E402
from fleet.leaderboard import render  # noqa: E402
from fleet.plan import validate_plan  # noqa: E402
from fleet.verify import verify_detector  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
DETECTORS = REPO / "research" / "detectors"
D = 6


def _series(sid, family, rng, anomalous):
    n = 200
    X = rng.normal(size=(n, D)).astype(np.float32)
    y = np.zeros(n, np.uint8)
    Y = np.zeros((n, D), np.uint8)
    if anomalous:
        y[80:110] = 1
        Y[80:110, :2] = 1
        X[80:110, :2] += 6.0
    return SeriesData(sid, f"Single {family}", family, X, y, Y)


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    rng = np.random.default_rng(0)
    out = tmp_path_factory.mktemp("data")
    dims = [f"m{i}" for i in range(D)]
    save_split([_series(f"n{i}", "None", rng, False) for i in range(5)], dims, out / "train.npz")
    for split, k in (("dev", 3), ("holdout", 6)):
        series = [
            _series(f"{split}{i}", ("Disk", "Server", "SNode")[i % 3], rng, True) for i in range(k)
        ]
        save_split(series, dims, out / f"{split}.npz")
    return out


@pytest.fixture
def detectors(tmp_path):
    for name in ("robust_zscore", "random_scores"):
        shutil.copy(DETECTORS / f"{name}.py", tmp_path / f"{name}.py")
    return tmp_path


def test_split_is_deterministic_stratified_and_excludes_broken():
    catalog = [
        {"id": f"n{i}", "group": "Nominal", "family": "None", "broken": False} for i in range(4)
    ]
    catalog += [
        {"id": f"d{i}", "group": "Single Disk", "family": "Disk", "broken": i == 0}
        for i in range(7)
    ]
    catalog += [
        {"id": f"s{i}", "group": "Single Server", "family": "Server", "broken": False}
        for i in range(6)
    ]
    a, b = make_split(catalog), make_split(catalog)
    assert a == b
    assert a["train"] == [f"n{i}" for i in range(4)]
    assert a["excluded_broken"] == ["d0"]
    assert "d0" not in a["dev"] + a["holdout"]
    assert not set(a["dev"]) & set(a["holdout"])
    assert sum(i.startswith("d") for i in a["dev"]) == 2  # 6 usable disk series, one third in dev
    assert sum(i.startswith("s") for i in a["dev"]) == 2


def test_load_split_roundtrip(data_dir):
    dev = load_split(data_dir, "dev")
    assert len(dev) == 3 and dev[0].X.shape == (200, D) and dev[0].y.sum() == 30


@pytest.mark.parametrize(
    "source, problem",
    [
        ("import os\nclass Detector: pass", "forbidden import: os"),
        ("import numpy as np\nclass Detector:\n    x = np.load('data/holdout.npz')", ".load"),
        ("class Detector:\n    f = open('x')", "forbidden name: open"),
        ("from urllib import request\nclass Detector: pass", "forbidden import: urllib"),
        ("import numpy as np\n", "no top-level class named Detector"),
    ],
)
def test_audit_rejects_cheating_code(source, problem):
    assert any(problem in p for p in audit_source(source))


def test_baseline_detectors_pass_the_audit():
    for path in DETECTORS.glob("*.py"):
        assert audit_source(path.read_text()) == [], path.name


def test_load_detector_refuses_an_audit_failure(tmp_path):
    (tmp_path / "bad_one.py").write_text("import subprocess\nclass Detector: pass\n")
    with pytest.raises(PermissionError):
        load_detector("bad_one", detectors_dir=tmp_path)


def test_run_detector_beats_chance_on_obvious_anomalies(data_dir, detectors):
    good = run_detector("robust_zscore", data_dir, "dev", detectors_dir=detectors)
    rand = run_detector("random_scores", data_dir, "dev", detectors_dir=detectors)
    assert good["overall"]["vus_pr"] > 0.9 > rand["overall"]["vus_pr"]
    assert good["overall"]["hit1"] == 1.0
    assert good["overall"]["n_series"] == 3


def test_verify_accepts_a_reproducible_claim(data_dir, detectors):
    claim = run_detector("random_scores", data_dir, "dev", detectors_dir=detectors)
    v = verify_detector("random_scores", data_dir, claim, detectors, seeds=(42, 7))
    assert v["verdict"] == "accepted", v
    assert v["results"]["holdout"]["vus_pr"]["mean"] < 0.9


def test_verify_flags_a_score_too_good_to_be_true(data_dir, detectors):
    claim = run_detector("robust_zscore", data_dir, "dev", detectors_dir=detectors)
    v = verify_detector("robust_zscore", data_dir, claim, detectors, seeds=(42, 7))
    assert v["reasons"] == [] and v["verdict"] == "to_check"
    assert any("too good" in w for w in v["warnings"])


def test_verify_rejects_an_inflated_claim(data_dir, detectors):
    claim = run_detector("random_scores", data_dir, "dev", detectors_dir=detectors)
    claim["overall"]["vus_pr"] = 0.99
    v = verify_detector("random_scores", data_dir, claim, detectors, seeds=(42,))
    assert v["verdict"] == "rejected"
    assert any("not reproducible" in r for r in v["reasons"])


def test_verify_rejects_a_claim_from_other_code(data_dir, detectors):
    claim = run_detector("robust_zscore", data_dir, "dev", detectors_dir=detectors)
    path = detectors / "robust_zscore.py"
    path.write_text(path.read_text() + "\n# edited after the claim\n")
    v = verify_detector("robust_zscore", data_dir, claim, detectors, seeds=(42,))
    assert v["verdict"] == "rejected"


def test_verify_survives_a_crashing_detector(data_dir, tmp_path):
    (tmp_path / "crashy.py").write_text(
        "from fleet.detector import BaseDetector\n"
        "class Detector(BaseDetector):\n"
        "    def fit(self, train):\n        pass\n"
        "    def score(self, X):\n        return X[:, 0][:3]\n"
    )
    v = verify_detector("crashy", data_dir, None, tmp_path, seeds=(42,))
    assert v["verdict"] == "rejected" and "crash" in v["reasons"][0]


def test_validate_plan():
    ok = {"experiments": [{"id": "pca_recon", "hypothesis": "h" * 20, "approach": "a" * 20}]}
    assert validate_plan(ok, existing={"kmeans_ad"})[0]["id"] == "pca_recon"
    with pytest.raises(ValueError):
        validate_plan({"experiments": []}, set())
    with pytest.raises(ValueError):
        validate_plan(ok, existing={"pca_recon"})
    with pytest.raises(ValueError):
        bad = {"experiments": [{"id": "../etc", "hypothesis": "h" * 20, "approach": "a" * 20}]}
        validate_plan(bad, set())
    with pytest.raises(ValueError):
        validate_plan({"experiments": [ok["experiments"][0]] * 4}, set())


def test_leaderboard_orders_by_holdout_score(tmp_path):
    def result(name, vus):
        fam = {f: {"vus_pr": vus} for f in ("Disk", "Server", "SNode")}
        hold = {m: {"mean": vus, "std": 0.0} for m in ("vus_pr", "auc_pr", "ndcg", "hit1")}
        return {
            "detector": name,
            "verdict": "accepted",
            "origin": "baseline",
            "results": {"holdout": hold, "holdout_per_family": fam},
        }

    for name, vus in (("low_one", 0.2), ("high_one", 0.7)):
        (tmp_path / f"{name}.json").write_text(json.dumps(result(name, vus)))
    md = render(tmp_path)
    assert md.index("high_one") < md.index("low_one")
