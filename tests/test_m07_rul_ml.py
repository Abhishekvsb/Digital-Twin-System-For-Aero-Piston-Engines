"""M7: quantile-regression RUL with a conformal band."""
import numpy as np

import degradation_dataset as dd
from rul_ml import QuantileRUL, feature_table


def test_features_point_towards_the_limit():
    flights, _ = dd.build(3, seed=2)
    F = feature_table(flights)
    late = F.groupby("engine").tail(1)
    # at the end of life the failing part is at (or past) its limit: level close to 1
    for _, r in late.iterrows():
        assert r[f"{r['true_part']}_level"] > 0.8
    assert not F.drop(columns=["true_part"]).isna().any().any()


def test_band_is_ordered_and_calibration_widens_it():
    flights, _ = dd.build(16, seed=5)
    F = feature_table(flights)
    tr, te = F[F["engine"] < 12], F[F["engine"] >= 12]
    m = QuantileRUL().fit(tr)
    raw = m.predict(te, raw=True)
    m.calibrate(tr, folds=3)
    cal = m.predict(te)
    assert (cal["q10"] <= cal["q50"]).all() and (cal["q50"] <= cal["q90"]).all()
    assert m.widen >= 0
    assert ((cal["q90"] - cal["q10"]) >= (raw["q90"] - raw["q10"]) - 1e-9).all()
    assert np.isfinite(cal.to_numpy()).all()
