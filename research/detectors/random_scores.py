"""Chance level: random anomaly scores and random attributions.

Not a real detector. Any method must beat it clearly, on every failure family.
"""

import numpy as np

from fleet.detector import BaseDetector


class Detector(BaseDetector):
    def fit(self, train):
        self.d = train[0].shape[1]

    def score(self, X):
        rng = np.random.default_rng(self.seed + len(X))
        return rng.random(len(X))

    def attribute(self, X):
        rng = np.random.default_rng(self.seed + 1 + len(X))
        return rng.random(X.shape)
