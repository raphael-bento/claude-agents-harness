"""K-means distance (simplified KMeansAD baseline).

Hypothesis: nominal states form a few clusters; an anomalous timestamp is far from all of them.
Points are robust-scaled, clustered with k-means on the nominal data, and scored by the
distance to the nearest centroid, smoothed over 5 minutes. The attribution is the squared
per-dimension gap to that centroid.
"""

import numpy as np
from sklearn.cluster import KMeans
from sklearn.preprocessing import RobustScaler

from fleet.detector import BaseDetector


class Detector(BaseDetector):
    n_clusters = 20
    smooth = 5
    max_train_points = 30000

    def fit(self, train):
        X = np.concatenate(train)
        rng = np.random.default_rng(self.seed)
        if len(X) > self.max_train_points:
            X = X[rng.choice(len(X), self.max_train_points, replace=False)]
        self.scaler = RobustScaler().fit(X)
        self.km = KMeans(self.n_clusters, n_init=4, random_state=self.seed).fit(self._scale(X))

    def _scale(self, X):
        return np.clip(self.scaler.transform(X), -50, 50)

    def _gap(self, X):
        Xs = self._scale(X)
        centers = self.km.cluster_centers_[self.km.predict(Xs)]
        return (Xs - centers) ** 2

    def _smooth(self, a):
        kernel = np.ones(self.smooth) / self.smooth
        if a.ndim == 1:
            return np.convolve(a, kernel, mode="same")
        return np.apply_along_axis(lambda c: np.convolve(c, kernel, mode="same"), 0, a)

    def score(self, X):
        return self._smooth(np.sqrt(self._gap(X).sum(axis=1)))

    def attribute(self, X):
        return self._smooth(self._gap(X))
