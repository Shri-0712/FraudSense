"""
Tests for the IBM-AML pipeline pieces that do not need the 500 MB dataset:
causal features, live/offline feature parity, pattern detectors and the router.
"""
import numpy as np
import pandas as pd
import pytest

from fraudsense.aml.data import START_DATE
from fraudsense.aml.features import GRAPH_FEATURES, compute_features
from fraudsense.aml.live import LiveFeatureStore
from fraudsense.aml.patterns import EdgeIndex, detect_all
from fraudsense.aml.serving import expected_payoff_matrix, route_vectorized

R = {"alpha": 1.0, "lambda": 0.2, "u": 5, "gamma": 0.9, "c_a": 150, "h": 300, "rho": 0.01}


def frame(rows):
    """rows: (minute, src, dst, amount_inr[, fmt]) -> normalised transaction frame."""
    recs = []
    for i, r in enumerate(sorted(rows, key=lambda x: x[0])):
        m, s, d, a = r[:4]
        fmt = r[4] if len(r) > 4 else "ACH"
        recs.append({
            "event_id": i, "ts": START_DATE + pd.Timedelta(minutes=m), "ts_min": m, "src": s, "dst": d,
            "src_bank": s.split("-")[0], "dst_bank": d.split("-")[0], "amount_paid": a, "currency": "Rupee",
            "currency_recv": "Rupee", "amount_inr": float(a), "fmt": fmt, "label": 0,
        })
    return pd.DataFrame(recs)


def background(n=300, seed=0):
    rng = np.random.default_rng(seed)
    accs = [f"{b}-{i:04d}" for b in (10, 20, 30) for i in range(20)]
    return [(int(rng.integers(0, 3000)), *rng.choice(accs, 2, replace=False), float(rng.integers(500, 90000)),
             rng.choice(["ACH", "Wire", "Cheque"])) for _ in range(n)]


def test_features_are_causal():
    """Adding later payments must not change any earlier payment's features."""
    base = background()
    df = frame(base)
    later = frame(base + [(5000 + k, "10-0001", f"20-{k:04d}", 9999.0) for k in range(15)])
    f1 = compute_features(df)[GRAPH_FEATURES].to_numpy()
    f2 = compute_features(later)[GRAPH_FEATURES].to_numpy()[: len(df)]
    np.testing.assert_allclose(f1, f2, rtol=1e-5, atol=1e-5)


def test_live_feature_store_matches_offline_features():
    """Serving-time features for a new payment equal the offline batch features for that row."""
    rows = background(400, seed=1)
    rows.append((3100, rows[5][1], rows[7][2], 51234.0, "Wire"))  # known accounts, new pair
    df = frame(rows)
    offline = compute_features(df)[GRAPH_FEATURES].iloc[-1].to_numpy(np.float64)
    store = LiveFeatureStore(df.iloc[:-1].reset_index(drop=True))
    r = df.iloc[-1]
    live = store.features(r.src, r.dst, r.ts, int(r.ts_min), r.amount_inr, r.amount_paid, r.fmt, r.currency,
                          r.currency_recv, r.src_bank, r.dst_bank)[GRAPH_FEATURES].iloc[0].to_numpy(np.float64)
    mismatched = [(n, o, v) for n, o, v in zip(GRAPH_FEATURES, offline, live) if not np.isclose(o, v, rtol=1e-4, atol=1e-4)]
    assert not mismatched, mismatched


def test_cycle_detector_finds_planted_ring():
    ring = [(4000, "10-0900", "20-0901", 80000.0), (4030, "20-0901", "30-0902", 79000.0),
            (4065, "30-0902", "10-0903", 78000.0), (4100, "10-0903", "10-0900", 77000.0)]
    df = frame(background() + ring)
    ix = EdgeIndex(df)
    last = int(df.loc[(df.src == "10-0903") & (df.dst == "10-0900"), "event_id"].iloc[0])
    types = {p["type"] for p in detect_all(ix, last)}
    assert "CYCLE" in types


def test_fan_out_detector_finds_dispersal():
    fan = [(4000 + 7 * k, "10-0777", f"30-{800 + k:04d}", 9500.0) for k in range(9)]
    df = frame(background() + fan)
    ix = EdgeIndex(df)
    eid = int(df.loc[df.src == "10-0777", "event_id"].iloc[4])
    pats = detect_all(ix, eid)
    fan_out = [p for p in pats if p["type"] == "FAN_OUT"]
    assert fan_out and fan_out[0]["center"] == "10-0777"
    assert len(fan_out[0]["accounts"]) >= 6


def test_quiet_payment_has_no_structural_pattern():
    df = frame([(10, "10-0001", "20-0002", 1000.0), (2000, "20-0003", "30-0004", 2000.0)])
    assert detect_all(EdgeIndex(df), 0) == []


@pytest.mark.parametrize("p,amount,expected", [
    (0.0001, 5_000.0, 0),      # confident legit -> ALLOW
    (0.0100, 5_000.0, 1),      # FRAUD in conformal set, below hold threshold -> CHALLENGE
    (0.5000, 500_000.0, 2),    # high risk, large amount -> HOLD
])
def test_router(p, amount, expected):
    bundle = {"conformal": {"fraud": {"p_min": 0.001}, "legit": {"p_max": 0.0005}}, "theta_hold": 0.02}
    assert route_vectorized(np.array([p]), np.array([amount]), bundle, R)[0] == expected


def test_hold_payoff_beats_allow_for_likely_fraud():
    ev = expected_payoff_matrix(np.array([0.6]), np.array([100_000.0]), R)[0]
    assert ev[2] > ev[1] > ev[0]
