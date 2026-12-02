"""
Train, calibrate, evaluate and export the FraudSense models.

    python scripts/train_models.py            # full run (~25-35 min on a laptop CPU)
    python scripts/train_models.py --gat-steps 60   # quicker smoke run

Pipeline (strict temporal split, see fraudsense.aml.data.temporal_split):
  1. Causal features for all 5.08M transactions (Sept 1-10).
  2. Baseline A  : gradient-boosted trees on transaction + payer-history features ("no graph").
  3. Baseline B  : gradient-boosted trees + relational (counterparty/network) features.
  4. GAT         : temporal-snapshot Graph Attention Network edge classifier.
  5. FraudSense  : calibrated ensemble of GAT and Baseline B (weight chosen on val_a).
  6. Calibration : Platt / temperature scaling on val_a.
  7. Conformal   : class-conditional split conformal (alpha = 0.10) on val_b.
  8. Router      : HOLD / CHALLENGE / ALLOW thresholds chosen on val_b by the payoff matrix.
  9. Test        : every metric reported once on Sept 9-10.

Artifacts go to models/artifacts/, metrics to reports/model_metrics.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import torch  # noqa: E402
from sklearn.ensemble import HistGradientBoostingClassifier  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score  # noqa: E402

from fraudsense.aml.data import PROCESSED_DIR, load_transactions, temporal_split  # noqa: E402
from fraudsense.aml.features import (  # noqa: E402
    BASELINE_FEATURES, CATEGORICAL, FEATURE_DESCRIPTIONS, GRAPH_FEATURES, compute_features,
)
from fraudsense.aml.gnn import (  # noqa: E402
    EdgeStream, TxFeatureEncoder, count_parameters, infer_gat, logit, sigmoid, train_gat,
)
from fraudsense.config import load_config  # noqa: E402

ART = ROOT / "models" / "artifacts"
REPORTS = ROOT / "reports"
LOG_LINES: list[str] = []


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    LOG_LINES.append(line)


# ----------------------------------------------------------------------------- helpers
def recall_at_fpr(y, p, fpr):
    thr = np.quantile(p[y == 0], 1 - fpr)
    return float((p[y == 1] >= thr).mean())


def ece(y, p, bins=15):
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    edges[0], edges[-1] = -1, 2
    idx = np.digitize(p, edges[1:-1])
    tot = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            tot += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(tot)


def ranking_metrics(y, p):
    return {
        "roc_auc": round(float(roc_auc_score(y, p)), 4),
        "pr_auc": round(float(average_precision_score(y, p)), 4),
        "recall_at_0.1pct_fpr": round(recall_at_fpr(y, p, 0.001), 4),
        "recall_at_0.5pct_fpr": round(recall_at_fpr(y, p, 0.005), 4),
        "recall_at_1pct_fpr": round(recall_at_fpr(y, p, 0.01), 4),
    }


def fit_gbdt(X, y, cols, train_idx, seed=42):
    m = HistGradientBoostingClassifier(
        learning_rate=0.06, max_iter=800, max_leaf_nodes=63, min_samples_leaf=40,
        l2_regularization=1.0, categorical_features=[cols.index(c) for c in CATEGORICAL],
        early_stopping=True, validation_fraction=0.1, n_iter_no_change=40,
        class_weight={0: 1, 1: 5}, random_state=seed,
    )
    m.fit(X.iloc[train_idx][cols].to_numpy(np.float32), y[train_idx])
    return m


class Platt:
    """Temperature scaling with bias: p = sigmoid(a * logit + b), fitted by max likelihood."""

    def fit(self, z, y):
        lr = LogisticRegression(C=1e6, max_iter=1000)
        lr.fit(z.reshape(-1, 1), y)
        self.a, self.b = float(lr.coef_[0, 0]), float(lr.intercept_[0])
        return self

    def __call__(self, z):
        return sigmoid(self.a * np.asarray(z) + self.b)


def conformal_thresholds(p, y, alpha):
    """Class-conditional (Mondrian) split conformal with s(x, y) = 1 - p_y."""
    out = {}
    for cls, name in [(1, "fraud"), (0, "legit")]:
        s = 1.0 - (p[y == 1] if cls == 1 else 1.0 - p[y == 0])
        n = len(s)
        q = float(np.quantile(s, min(1.0, np.ceil((n + 1) * (1 - alpha)) / n), method="higher"))
        out[name] = {"qhat": q, "n_cal": int(n)}
    out["fraud"]["p_min"] = 1.0 - out["fraud"]["qhat"]          # FRAUD in set  iff p >= p_min
    out["legit"]["p_max"] = out["legit"]["qhat"]                  # LEGIT in set  iff p <= p_max
    return out


def prediction_sets(p, conf):
    has_f = p >= conf["fraud"]["p_min"]
    has_l = p <= conf["legit"]["p_max"]
    return has_f, has_l


def payoff(action, y, amount, R):
    """Operational payoff from config/params.yaml (positive = good). Vectorised."""
    allow = np.where(y == 1, -R["alpha"] * amount, 0.0)
    chal = np.where(y == 1, -R["lambda"] * amount, -R["u"])
    hold = np.where(y == 1, R["gamma"] * amount - R["c_a"], -R["h"] - R["rho"] * amount)
    return np.select([action == 0, action == 1, action == 2], [allow, chal, hold])


def expected_payoff(p, amount, R):
    """E[payoff | action] for calibrated p (columns: ALLOW, CHALLENGE, HOLD)."""
    allow = -R["alpha"] * p * amount
    chal = -(1 - p) * R["u"] - p * R["lambda"] * amount
    hold = p * (R["gamma"] * amount - R["c_a"]) - (1 - p) * (R["h"] + R["rho"] * amount)
    return np.stack([allow, chal, hold], axis=1)


def route(p, conf, theta_hold, amount=None, R=None):
    """
    0 = ALLOW, 1 = CHALLENGE, 2 = HOLD_FOR_REVIEW.
      * LEGIT is the only label in the conformal set           -> ALLOW
      * FRAUD in the set, or the set is empty (novel payment)  -> CHALLENGE or HOLD
      * HOLD is only available when p >= theta_hold (review-capacity floor) and,
        when amounts are given, is chosen over CHALLENGE only if its expected
        payoff is higher (cost-sensitive, amount-aware; the gamma = 0 bandit optimum).
    """
    has_f = p >= conf["fraud"]["p_min"]
    has_l = p <= conf["legit"]["p_max"]
    a = np.zeros(len(p), dtype=np.int8)
    a[has_f | ~has_l] = 1
    can_hold = p >= theta_hold
    if amount is None:
        a[can_hold] = 2
    else:
        ev = expected_payoff(p, amount, R)
        a[can_hold & (ev[:, 2] >= ev[:, 1])] = 2
    return a


def action_stats(a, y, amount, R):
    n = len(y)
    pay = payoff(a, y, amount, R)
    fraud = y == 1
    return {
        "allow_rate": round(float((a == 0).mean()), 5),
        "challenge_rate": round(float((a == 1).mean()), 5),
        "hold_rate": round(float((a == 2).mean()), 5),
        "fraud_held": round(float((a[fraud] == 2).mean()), 4),
        "fraud_challenged_or_held": round(float((a[fraud] >= 1).mean()), 4),
        "fraud_missed_allowed": round(float((a[fraud] == 0).mean()), 4),
        "legit_hold_rate": round(float((a[~fraud] == 2).mean()), 5),
        "legit_challenge_rate": round(float((a[~fraud] == 1).mean()), 5),
        "hold_precision": round(float(y[a == 2].mean()) if (a == 2).any() else 0.0, 4),
        "fraud_amount_stopped_pct": round(float(amount[fraud & (a == 2)].sum() / max(amount[fraud].sum(), 1)), 4),
        "net_payoff_inr_per_10k_tx": round(float(pay.sum() / n * 10_000), 0),
    }


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gat-steps", type=int, default=260)
    ap.add_argument("--posthoc-only", action="store_true", help="reuse saved models/logits; redo calibration, conformal, router, metrics")
    ap.add_argument("--neg-frac", type=float, default=0.25, help="share of legit training rows kept for GBDT")
    args = ap.parse_args()

    cfg = load_config()
    R = cfg["reward"]
    alpha = 1.0 - float(cfg["decision"]["conformal_coverage"])
    ART.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(max(1, torch.get_num_threads()))

    t_all = time.time()
    log("Loading IBM AML HI-Small (Sept 1-10) ...")
    df = load_transactions()
    feat_path = PROCESSED_DIR / "aml_features.parquet"
    if feat_path.exists():
        X = pd.read_parquet(feat_path)
    else:
        log("Computing causal features ...")
        X = compute_features(df)
        X.to_parquet(feat_path)
    y = df["label"].to_numpy(np.int8)
    amount = df["amount_inr"].to_numpy(np.float64)
    sp = temporal_split(df)
    split_info = {k: {"rows": int(m.sum()), "laundering": int(y[m].sum()),
                      "from": str(df.loc[m, "ts"].min()), "to": str(df.loc[m, "ts"].max())} for k, m in sp.items()}
    for k, v in split_info.items():
        log(f"  {k:6s} {v['rows']:>9,d} rows  {v['laundering']:>5,d} laundering  {v['from']} -> {v['to']}")

    rng = np.random.default_rng(42)
    tr = np.where(sp["train"])[0]
    gb_train = tr[(y[tr] == 1) | (rng.random(len(tr)) < args.neg_frac)]

    accounts = pd.Index(pd.unique(pd.concat([df["src"], df["dst"]], ignore_index=True)))
    acc_index = {a: i for i, a in enumerate(accounts)}
    raw_path = ART / "raw_logits.npz"
    if args.posthoc_only:
        log("Reusing saved models and raw logits (--posthoc-only)")
        z = np.load(raw_path)
        raw = {n: {s_: z[f"{n}__{s_}"] for s_ in ("val_a", "val_b", "test")} for n in ("gbdt_baseline", "gbdt_graph", "gat")}
        gbdts = {n: joblib.load(ART / f"{n}.joblib")["model"] for n in ("gbdt_baseline", "gbdt_graph")}
        enc = TxFeatureEncoder.from_state(json.loads((ART / "bundle.json").read_text())["tx_encoder"])
        M = enc.transform(X)
        stream = EdgeStream.from_frame(df, acc_index)
        from fraudsense.aml.gnn import GATEdgeClassifier
        gat = GATEdgeClassifier(tx_dim=M.shape[1])
        gat.load_state_dict(torch.load(ART / "gat.pt"))
        gat_hist = json.loads((ART / "bundle.json").read_text())["gat_training"]
        end_T = int(stream.ts.max()) + 1
        h_final = np.load(ART / "node_embeddings.npy")
    else:
        # ---- 1. gradient-boosted baselines
        results: dict[str, dict] = {}
        raw: dict[str, dict[str, np.ndarray]] = {}
        gbdts = {}
        for name, cols in [("gbdt_baseline", BASELINE_FEATURES), ("gbdt_graph", GRAPH_FEATURES)]:
            t = time.time()
            m = fit_gbdt(X, y, cols, gb_train)
            gbdts[name] = m
            raw[name] = {}
            for split in ("val_a", "val_b", "test"):
                p = m.predict_proba(X.loc[sp[split], cols].to_numpy(np.float32))[:, 1]
                raw[name][split] = logit(p)
            log(f"{name}: {m.n_iter_} trees, {len(cols)} features, test AUC "
                f"{roc_auc_score(y[sp['test']], raw[name]['test']):.4f} [{time.time() - t:.0f}s]")
            joblib.dump({"model": m, "features": cols}, ART / f"{name}.joblib", compress=3)

        # ---- 2. GAT
        log("Building temporal edge stream for the GAT ...")
        stream = EdgeStream.from_frame(df, acc_index)
        enc = TxFeatureEncoder().fit(X.loc[sp["train"]].sample(400_000, random_state=0))
        M = enc.transform(X)
        log(f"  {stream.n_nodes:,d} account nodes, {stream.n_pairs:,d} directed account pairs, tx-feature dim {M.shape[1]}")
        log(f"Training GAT for {args.gat_steps} steps ...")
        t = time.time()
        gat, gat_hist = train_gat(stream, M, y, sp["train"], sp["val_a"], steps=args.gat_steps, log=log)
        log(f"  GAT trained: {count_parameters(gat):,d} parameters, best step {gat_hist['best_step']} [{time.time() - t:.0f}s]")
        torch.save(gat.state_dict(), ART / "gat.pt")

        log("GAT inference with hourly graph refresh (val_a, val_b, test) ...")
        eval_rows = np.where(sp["val_a"] | sp["val_b"] | sp["test"])[0]
        end_T = int(stream.ts.max()) + 1
        z_all, kept = infer_gat(gat, stream, M, eval_rows, refresh=60, log=log, keep_embeddings_at=end_T)
        pos = {r: i for i, r in enumerate(eval_rows)}
        raw["gat"] = {}
        for split in ("val_a", "val_b", "test"):
            r = np.where(sp[split])[0]
            raw["gat"][split] = z_all[np.searchsorted(eval_rows, r)]
        del pos
        # Serving: final snapshot embeddings (all history up to the end of Sept 10)
        with torch.no_grad():
            snap = stream.snapshot(end_T)
            h_final = gat.encoder(snap["x"], snap["edge_index"], snap["edge_attr"]).numpy().astype(np.float16)
        np.save(ART / "node_embeddings.npy", h_final)
        pd.DataFrame({"account_id": accounts}).to_parquet(ART / "account_index.parquet", index=False)

        np.savez_compressed(raw_path, **{f"{n}__{s_}": raw[n][s_] for n in raw for s_ in raw[n]})

    # ---- 3. calibration + ensemble (val_a)
    ya, yb, yt = y[sp["val_a"]], y[sp["val_b"]], y[sp["test"]]
    cal = {name: Platt().fit(raw[name]["val_a"], ya) for name in raw}
    best_w, best_ap = 0.0, -1.0
    for w in np.linspace(0, 1, 21):
        z = w * cal["gat"].a * raw["gat"]["val_a"] + (1 - w) * cal["gbdt_graph"].a * raw["gbdt_graph"]["val_a"]
        ap_ = average_precision_score(ya, z)
        if ap_ > best_ap:
            best_w, best_ap = float(w), ap_
    log(f"Ensemble weight on GAT chosen on val_a: w = {best_w:.2f} (val_a PR-AUC {best_ap:.4f})")

    def ens_z(split):
        return best_w * cal["gat"].a * raw["gat"][split] + (1 - best_w) * cal["gbdt_graph"].a * raw["gbdt_graph"][split]

    raw["fraudsense"] = {s: ens_z(s) for s in ("val_a", "val_b", "test")}
    cal["fraudsense"] = Platt().fit(raw["fraudsense"]["val_a"], ya)

    probs = {name: {s: cal[name](raw[name][s]) for s in ("val_a", "val_b", "test")} for name in raw}

    # ---- 4. conformal + router on val_b
    p_cal = np.concatenate([probs["fraudsense"]["val_a"], probs["fraudsense"]["val_b"]])
    conf = conformal_thresholds(p_cal, np.concatenate([ya, yb]), alpha)
    log(f"Conformal (alpha={alpha:.2f}) on val_a+val_b: FRAUD in set iff p >= {conf['fraud']['p_min']:.4f}; "
        f"LEGIT in set iff p <= {conf['legit']['p_max']:.4f}")
    pb, amt_b = probs["fraudsense"]["val_b"], amount[sp["val_b"]]
    grid = np.unique(np.quantile(pb, np.linspace(0.95, 0.99999, 400)))
    best_theta, best_pay = None, -np.inf
    for th in grid:
        if th <= conf["fraud"]["p_min"]:
            continue
        a = route(pb, conf, th, amt_b, R)
        # The operating constraint: at most 0.5% of legitimate customers held.
        if (a[yb == 0] == 2).mean() > 0.005:
            continue
        pay = payoff(a, yb, amt_b, R).sum()
        if pay > best_pay:
            best_theta, best_pay = float(th), pay
    log(f"HOLD threshold chosen on val_b by payoff (legit hold-rate <= 0.5%): theta_hold = {best_theta:.4f}")

    # ---- 5. test evaluation
    metrics = {"dataset": {
        "name": "IBM Transactions for Anti-Money Laundering (AMLworld) HI-Small",
        "citation": "Altman et al., Realistic Synthetic Financial Transactions for Anti-Money Laundering Models, NeurIPS 2023",
        "rows_used": int(len(df)), "accounts": int(stream.n_nodes), "account_pairs": int(stream.n_pairs),
        "laundering_rows": int(y.sum()), "laundering_rate": round(float(y.mean()), 6),
        "pattern_annotated_rows": int((df["attempt_id"] >= 0).sum()),
        "splits": split_info,
    }}
    model_rows = {}
    for name in ("gbdt_baseline", "gbdt_graph", "gat", "fraudsense"):
        pt = probs[name]["test"]
        model_rows[name] = {
            **ranking_metrics(yt, pt),
            "brier": round(float(brier_score_loss(yt, pt)), 6),
            "ece": round(ece(yt, pt), 6),
        }
        log(f"TEST {name:14s} " + " ".join(f"{k}={v}" for k, v in model_rows[name].items()))
    metrics["models"] = model_rows
    metrics["model_notes"] = {
        "gbdt_baseline": f"Gradient-boosted trees, {len(BASELINE_FEATURES)} transaction + payer-history features, no counterparty or graph information.",
        "gbdt_graph": f"Gradient-boosted trees, {len(GRAPH_FEATURES)} features incl. {len(GRAPH_FEATURES) - len(BASELINE_FEATURES)} relational (counterparty / network) features.",
        "gat": f"2-layer, 4-head GAT (64-dim) on hourly account-graph snapshots + MLP risk head over {M.shape[1]} tx features; {count_parameters(gat):,d} parameters.",
        "fraudsense": f"Calibrated ensemble: {best_w:.2f} x GAT + {1 - best_w:.2f} x gbdt_graph (weight chosen on val_a).",
    }

    pt = probs["fraudsense"]["test"]
    has_f, has_l = prediction_sets(pt, conf)
    size = has_f.astype(int) + has_l.astype(int)
    covered = np.where(yt == 1, has_f, has_l)
    metrics["conformal"] = {
        "alpha": alpha, "target_coverage": 1 - alpha, "method": "class-conditional (Mondrian) split conformal, s(x,y) = 1 - p_y, calibrated on val_a + val_b (Sept 7-8)",
        "p_min_fraud": round(conf["fraud"]["p_min"], 6), "p_max_legit": round(conf["legit"]["p_max"], 6),
        "test_marginal_coverage": round(float(covered.mean()), 5),
        "test_fraud_coverage": round(float(has_f[yt == 1].mean()), 4),
        "test_legit_coverage": round(float(has_l[yt == 0].mean()), 5),
        "singleton_rate": round(float((size == 1).mean()), 5),
        "ambiguous_set_rate": round(float((size == 2).mean()), 5),
        "empty_set_rate": round(float((size == 0).mean()), 5),
        "singleton_accuracy": round(float(np.where(has_f & ~has_l, yt == 1, yt == 0)[size == 1].mean()), 5),
    }
    log("Conformal on test: " + json.dumps(metrics["conformal"]))

    a = route(pt, conf, best_theta, amount[sp["test"]], R)
    amt_t = amount[sp["test"]]
    router_rows = {"fraudsense_router": action_stats(a, yt, amt_t, R)}
    router_rows["always_allow"] = action_stats(np.zeros_like(a), yt, amt_t, R)
    # Same-capacity comparison: baseline with the identical hold volume
    for name in ("gbdt_baseline", "gbdt_graph", "gat"):
        pb_ = probs[name]["test"]
        k_hold = int((a == 2).sum())
        k_ch = int((a >= 1).sum())
        order = np.argsort(-pb_)
        a2 = np.zeros_like(a)
        a2[order[:k_ch]] = 1
        a2[order[:k_hold]] = 2
        router_rows[f"{name}_same_volume"] = action_stats(a2, yt, amt_t, R)
    metrics["router"] = {
        "theta_hold": round(best_theta, 6), "theta_challenge": round(conf["fraud"]["p_min"], 6),
        "rule": "ALLOW if the conformal set is {LEGIT}; otherwise CHALLENGE, upgraded to HOLD when p >= theta_hold and the expected payoff of HOLD exceeds CHALLENGE (amount-aware). Releasing a HOLD of INR 50,000 or more needs supervisor approval.",
        "payoff_params": R, "results": router_rows,
    }
    for k, v in router_rows.items():
        log(f"ROUTER {k:28s} " + json.dumps(v))

    # Per ground-truth laundering structure: share caught on test
    tdf = df.loc[sp["test"], ["pattern_type"]].assign(action=a, y=yt)
    per_pat = {}
    for ptype, g in tdf[tdf["pattern_type"] != ""].groupby("pattern_type"):
        per_pat[ptype] = {"tx": int(len(g)), "held": round(float((g.action == 2).mean()), 3),
                          "held_or_challenged": round(float((g.action >= 1).mean()), 3)}
    unann = tdf[(tdf.y == 1) & (tdf.pattern_type == "")]
    per_pat["UNANNOTATED_LAUNDERING"] = {"tx": int(len(unann)), "held": round(float((unann.action == 2).mean()), 3),
                                         "held_or_challenged": round(float((unann.action >= 1).mean()), 3)}
    metrics["by_pattern_type_test"] = per_pat
    log("By pattern type: " + json.dumps(per_pat))

    # Latency of the serving path (GBDT + GAT head on a cached embedding), single transaction
    gb = gbdts["gbdt_graph"]
    xrow = X.loc[sp["test"], GRAPH_FEATURES].to_numpy(np.float32)[:1]
    hs = torch.from_numpy(h_final[:1].astype(np.float32))
    mrow = torch.from_numpy(M[np.where(sp["test"])[0][:1]])
    lat = []
    for _ in range(300):
        t0 = time.perf_counter()
        gb.predict_proba(xrow)
        with torch.no_grad():
            gat.head(torch.cat([hs, hs, hs * hs, mrow], dim=1))
        lat.append((time.perf_counter() - t0) * 1000)
    metrics["latency_ms_single_tx"] = {"p50": round(float(np.percentile(lat, 50)), 3),
                                       "p99": round(float(np.percentile(lat, 99)), 3),
                                       "note": "Model inference only (GBDT + GAT risk head with cached node embeddings); excludes feature lookups and HTTP."}
    log(f"Latency: {metrics['latency_ms_single_tx']}")

    # Typical legitimate values for occlusion explanations
    legit_val = X.loc[sp["val_b"] & (df["label"] == 0).to_numpy(), GRAPH_FEATURES]
    typical = legit_val.median().to_dict()

    bundle = {
        "version": time.strftime("fraudsense-%Y%m%d-%H%M"),
        "platt": {k: {"a": v.a, "b": v.b} for k, v in cal.items()},
        "ensemble_weight_gat": best_w,
        "conformal": conf,
        "theta_hold": best_theta,
        "theta_challenge": conf["fraud"]["p_min"],
        "high_value_threshold_inr": float(cfg["decision"]["high_value_threshold"]),
        "tx_encoder": enc.state(),
        "typical_legit_feature_values": {k: float(v) for k, v in typical.items()},
        "feature_descriptions": FEATURE_DESCRIPTIONS,
        "embedding_snapshot_minute": end_T,
        "gat_training": gat_hist,
    }
    (ART / "bundle.json").write_text(json.dumps(bundle, indent=2))

    # Scores for every val/test row (used to build the demo database)
    out = df.loc[sp["val_a"] | sp["val_b"] | sp["test"], ["event_id"]].copy()
    split_name = np.select([sp["val_a"], sp["val_b"], sp["test"]], ["val_a", "val_b", "test"], "train")
    out["split"] = split_name[out.index]
    for name in ("gbdt_baseline", "gbdt_graph", "gat", "fraudsense"):
        out[f"p_{name}"] = np.concatenate([probs[name][s] for s in ("val_a", "val_b", "test")]).astype(np.float32)
    out.to_parquet(ART / "scores.parquet", index=False)

    metrics["runtime_minutes"] = round((time.time() - t_all) / 60, 1)
    metrics["model_version"] = bundle["version"]
    (REPORTS / "model_metrics.json").write_text(json.dumps(metrics, indent=2))
    (REPORTS / "training_log.txt").write_text("\n".join(LOG_LINES) + "\n")
    log(f"Done in {metrics['runtime_minutes']} min. Metrics: reports/model_metrics.json")


if __name__ == "__main__":
    main()
