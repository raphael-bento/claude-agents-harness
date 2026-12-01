"""Robust z-score (baseline adapted from SHAD's examples/baseline_detector.py).

Hypothesis: a failure pushes some metrics far from their nominal distribution. Per-dimension
median / MAD are learnt on the nominal series; the score is the mean absolute robust z-score
over the 171 dimensions, and the attribution is the per-dimension z-score itself.
"""

import numpy as np

from fleet.detector import BaseDetector


class Detector(BaseDetector):
    clip = 50.0

    def fit(self, train):
        X = np.concatenate(train).astype(np.float64)
        self.med = np.median(X, axis=0)
        mad = np.median(np.abs(X - self.med), axis=0) * 1.4826
        std = X.std(axis=0)
        self.scale = np.where(mad > 1e-9, mad, std + 1e-9)

    def _z(self, X):
        return np.clip(np.abs((X - self.med) / self.scale), 0, self.clip)

    def score(self, X):
        return self._z(X).mean(axis=1)

    def attribute(self, X):
        return self._z(X)
