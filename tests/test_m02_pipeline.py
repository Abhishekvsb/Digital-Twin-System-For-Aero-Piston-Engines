"""M2: synthetic data generator, preprocessing, residual features."""
import numpy as np

from feature_extraction import ExpectedModel, build_features, clean, feature_columns
from preprocessing import SENSORS, HealthyScaler, remove_outliers
from synthetic_data_generator import FAULTS, MISSION, generate


def test_generator_is_reproducible_and_complete():
    a, b = generate("oil_leak", dt=5, seed=3), generate("oil_leak", dt=5, seed=3)
    assert a.equals(b)
    assert len(a) == sum(m[1] for m in MISSION) * 60 // 5
    assert set(SENSORS) <= set(a.columns)
    assert not a[SENSORS].isna().any().any()


def test_fault_starts_at_onset_and_grows():
    df = generate("cooling_fault", onset=0.5, severity=0.8, dt=5, seed=0)
    k = len(df) // 2
    assert (df["fault_severity"].iloc[:k] == 0).all()
    assert df["fault_severity"].iloc[-1] == np.float64(0.8)
    assert (np.diff(df["fault_severity"].iloc[k:]) >= 0).all()


def test_oil_leak_lowers_oil_pressure():
    healthy, faulty = generate("none", dt=5, seed=0), generate("oil_leak", onset=0.3, dt=5, seed=0)
    end = slice(-60, None)
    assert faulty["oil_press_bar"].iloc[end].mean() < healthy["oil_press_bar"].iloc[end].mean() - 1.5


def test_spike_removal_fixes_spike_and_counts_it():
    df = generate("none", dt=5, seed=0)
    i = 1000
    orig = df.loc[i, "egt_c"]
    df.loc[i, "egt_c"] = orig + 400
    out = remove_outliers(df)
    assert abs(out.loc[i, "egt_c"] - orig) < 30
    assert out.loc[i, "spike_count"] >= 1


def test_healthy_scaler_gives_zero_mean():
    df = generate("none", dt=5, seed=0)
    out = HealthyScaler().fit(df).transform(df)
    assert np.allclose(out[SENSORS].mean(), 0, atol=1e-9)


def test_residuals_small_when_healthy_large_when_faulty():
    train = [clean(generate("none", dt=5, seed=s)) for s in (100, 101)]
    model = ExpectedModel().fit(train)
    healthy = clean(generate("none", dt=5, seed=7))
    faulty = clean(generate("cooling_fault", onset=0.3, dt=5, seed=7))
    r_h = model.residuals(healthy)["r_cht_c"].iloc[-100:].abs().mean()
    r_f = model.residuals(faulty)["r_cht_c"].iloc[-100:].abs().mean()
    assert r_h < 2 and r_f > 5 * r_h


def test_feature_table_shape():
    train = {"t": clean(generate("none", dt=5, seed=100))}
    model = ExpectedModel().fit(list(train.values()))
    feats = build_features(train, model, window=12, step=6)
    assert len(feature_columns(feats)) == 28
    assert len(feats) == (len(train["t"]) - 12) // 6 + 1
    assert set(FAULTS) >= set(feats["fault"])
