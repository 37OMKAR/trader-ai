"""Real signal model: no look-ahead in features, purged walk-forward test, honest 'no edge' on noise."""

import numpy as np

from services.prediction_engine import learned


def _series(seed, n=400, drift=0.0):
    rng = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + rng.normal(drift, 0.015, n))
    return c, rng.integers(1e5, 2e5, n).astype(float)


def test_features_have_no_lookahead():
    c, v = _series(1)
    b, _ = _series(2)
    F1 = learned.build_features(c, v, b)
    c2 = c.copy()
    c2[-1] *= 3                                            # change only the LAST day
    F2 = learned.build_features(c2, v, b)
    assert np.allclose(F1[:-1], F2[:-1], equal_nan=True)  # earlier rows can't see the future


def test_random_walk_has_no_edge():
    dates = np.arange(np.datetime64("2024-01-01"), np.datetime64("2024-01-01") + np.timedelta64(400, "D"))
    b, _ = _series(99)
    series = {f"S{i}": (dates, *_series(i)) for i in range(12)}
    X, y, d, latest = learned.dataset(series, b, dates, 5)
    m = learned.train_and_test(X, y, d, 5)
    assert 0.45 < m["card"]["test_auc"] < 0.56            # noise must not look like skill
    assert m["card"]["test_samples"] > 500


def test_learns_a_real_pattern():
    """If momentum genuinely persists, the model must find it out of sample."""
    rng = np.random.default_rng(5)
    dates = np.arange(np.datetime64("2023-01-01"), np.datetime64("2023-01-01") + np.timedelta64(500, "D"))
    b = 100 * np.cumprod(1 + rng.normal(0, 0.01, 500))
    series = {}
    for i in range(15):
        r = np.zeros(500)
        for t in range(1, 500):                            # strongly autocorrelated excess returns
            r[t] = 0.6 * r[t - 1] + rng.normal(0, 0.01)
        c = b * np.cumprod(1 + r)
        series[f"M{i}"] = (dates, c, rng.integers(1e5, 2e5, 500).astype(float))
    X, y, d, _ = learned.dataset(series, b, dates, 1)
    m = learned.train_and_test(X, y, d, 1)
    assert m["card"]["test_auc"] > 0.6 and m["card"]["skill"] in ("modest", "notable")
