"""Isolation Forest on robust-scaled points (classic unsupervised baseline).

Hypothesis: anomalous timestamps are isolated in few random splits. Trained on a subsample of
the nominal timestamps; no per-dimension attribution.
"""

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from fleet.detector import BaseDetector


class Detector(BaseDetector):
    max_train_points = 30000

    def fit(self, train):
        X = np.concatenate(train)
        rng = np.random.default_rng(self.seed)
        if len(X) > self.max_train_points:
            X = X[rng.choice(len(X), self.max_train_points, replace=False)]
        self.scaler = RobustScaler().fit(X)
        Xs = np.clip(self.scaler.transform(X), -50, 50)
        self.model = IsolationForest(n_estimators=200, random_state=self.seed, n_jobs=-1)
        self.model.fit(Xs)

    def score(self, X):
        Xs = np.clip(self.scaler.transform(X), -50, 50)
        return -self.model.score_samples(Xs)
