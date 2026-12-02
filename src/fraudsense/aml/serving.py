"""
Fast-path model bundle: score -> calibrate -> conformal set -> route -> explain.

Loaded once by the API. Everything here is CPU-only and runs in a few ms per
transaction (see reports/model_metrics.json -> latency_ms_single_tx).

Explanations are occlusion attributions: each feature group (and the GAT
network embedding) is replaced by its typical legitimate value and the drop
in calibrated risk is reported. They are faithful to the deployed ensemble,
not a separate surrogate model.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch

from ..config import get_project_root, load_config
from .data import CURRENCIES, PAYMENT_FORMATS
from .features import GRAPH_FEATURES
from .gnn import GATEdgeClassifier, TxFeatureEncoder, logit, sigmoid

ART = get_project_root() / "models" / "artifacts"
ACTIONS = ["ALLOW", "CHALLENGE", "HOLD_FOR_REVIEW"]

FEATURE_GROUPS: dict[str, list[str]] = {
    "payment_format": ["fmt_code", "src_fmt_share"],
    "amount": ["log_amount", "amount_round", "src_amt_ratio", "dst_amt_ratio"],
    "currency_bank": ["currency_code", "currency_mismatch", "cross_bank", "self_transfer"],
    "new_relationship": ["new_pair", "pair_prior_cnt"],
    "payer_velocity": ["src_out_cnt_1h", "src_out_cnt_24h", "src_out_amt_24h", "src_mins_since_out", "src_out_cnt_all"],
    "payee_fan_in": ["dst_in_cnt_1h", "dst_in_cnt_24h", "dst_in_amt_24h", "dst_new_senders_24h", "dst_in_cnt_all", "dst_mins_since_in"],
    "payer_fan_out": ["src_new_payees_24h"],
    "pass_through": ["src_in_cnt_24h", "src_in_amt_24h", "passthrough_ratio", "dst_out_cnt_24h"],
    "timing": ["hour", "weekday"],
}
GROUP_LABELS = {
    "payment_format": "Payment format",
    "amount": "Amount profile",
    "currency_bank": "Currency / bank routing",
    "new_relationship": "First-time payee",
    "payer_velocity": "Payer velocity",
    "payee_fan_in": "Payee fan-in",
    "payer_fan_out": "Payer fan-out",
    "pass_through": "Pass-through (mule) behaviour",
    "timing": "Timing",
    "network": "Network position (GAT embedding)",
}
POLICY_FOR_GROUP = {
    "payee_fan_in": "MD-3.4.2", "pass_through": "MD-3.4.2", "network": "MD-3.4.2", "payer_fan_out": "MD-3.4.2",
    "new_relationship": "MD-3.1.1", "payer_velocity": "MD-3.1.1", "payment_format": "MD-3.1.1",
    "amount": "MD-3.1.1", "currency_bank": "MD-3.1.1", "timing": "MD-3.1.1",
}


def _fmt_inr(x: float) -> str:
    return f"₹{x:,.0f}"


class FraudModel:
    def __init__(self, art_dir: Path | None = None):
        art = Path(art_dir or ART)
        self.bundle = json.loads((art / "bundle.json").read_text())
        self.version = self.bundle["version"]
        self.gb_graph = joblib.load(art / "gbdt_graph.joblib")["model"]
        self.gb_base = joblib.load(art / "gbdt_baseline.joblib")
        self.enc = TxFeatureEncoder.from_state(self.bundle["tx_encoder"])
        self.gat = GATEdgeClassifier(tx_dim=self.enc.dim)
        self.gat.load_state_dict(torch.load(art / "gat.pt", map_location="cpu"))
        self.gat.eval()
        self.w = float(self.bundle["ensemble_weight_gat"])
        self.platt = self.bundle["platt"]
        self.conf = self.bundle["conformal"]
        self.theta_hold = float(self.bundle["theta_hold"])
        self.high_value = float(self.bundle["high_value_threshold_inr"])
        self.typical = self.bundle["typical_legit_feature_values"]
        self.ref = self.bundle.get("reference_stats", {})
        self.reward = load_config()["reward"]
        emb_path = art / "serving_embeddings.npz"
        self.emb_index: dict[str, int] = {}
        self.emb = np.zeros((1, self.gat.encoder.out_dim), dtype=np.float32)
        if emb_path.exists():
            z = np.load(emb_path, allow_pickle=True)
            self.emb = z["emb"].astype(np.float32)
            self.emb_index = {a: i for i, a in enumerate(z["accounts"].tolist())}
            self.emb_history = dict(zip(z["accounts"].tolist(), z["history"].tolist()))
        else:
            self.emb_history = {}
        self.mean_emb = self.emb.mean(0) if len(self.emb) else np.zeros(self.gat.encoder.out_dim, np.float32)

    # ------------------------------------------------------------------ core scoring
    def embeddings_for(self, payer: str, payee: str) -> tuple[np.ndarray, np.ndarray, bool]:
        """
        Cached node embeddings from the latest graph refresh. An account that is
        not in the graph yet (cold start) has no embedding: the score then falls
        back to the gradient-boosted model alone, as in the design.
        """
        def get(a):
            i = self.emb_index.get(a)
            if i is None:
                return self.mean_emb, True
            return self.emb[i], False
        hs, cs = get(payer)
        hd, cd = get(payee)
        return hs, hd, (cs or cd)

    def _z_components(self, X: pd.DataFrame, hs: np.ndarray, hd: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        xg = X[GRAPH_FEATURES].to_numpy(np.float32)
        p_gb = self.gb_graph.predict_proba(xg)[:, 1]
        z_gb = logit(p_gb)
        m = torch.from_numpy(self.enc.transform(X))
        with torch.no_grad():
            hs_t, hd_t = torch.from_numpy(np.atleast_2d(hs).astype(np.float32)), torch.from_numpy(np.atleast_2d(hd).astype(np.float32))
            if len(hs_t) == 1 and len(X) > 1:
                hs_t, hd_t = hs_t.expand(len(X), -1), hd_t.expand(len(X), -1)
            z_gat = self.gat.head(torch.cat([hs_t, hd_t, hs_t * hd_t, m], dim=1)).squeeze(-1).numpy()
        return z_gb, z_gat

    def _calibrate(self, name: str, z):
        c = self.platt[name]
        return sigmoid(c["a"] * np.asarray(z) + c["b"])

    def _ensemble(self, z_gb, z_gat, cold: bool | np.ndarray = False):
        a_gat, a_gb = self.platt["gat"]["a"], self.platt["gbdt_graph"]["a"]
        w = np.where(cold, 0.0, self.w)
        z = w * a_gat * z_gat + (1 - w) * a_gb * z_gb
        # Cold start: the deck's design falls back to the tree model when an account has < 5 payments
        p = np.where(cold, self._calibrate("gbdt_graph", z_gb), self._calibrate("fraudsense", z))
        return p

    def conformal_set(self, p: float) -> list[str]:
        s = []
        if p <= self.conf["legit"]["p_max"]:
            s.append("LEGIT")
        if p >= self.conf["fraud"]["p_min"]:
            s.append("FRAUD")
        return s

    def expected_payoff(self, p: float, amount: float) -> dict[str, float]:
        R = self.reward
        return {
            "ALLOW": -R["alpha"] * p * amount,
            "CHALLENGE": -(1 - p) * R["u"] - p * R["lambda"] * amount,
            "HOLD_FOR_REVIEW": p * (R["gamma"] * amount - R["c_a"]) - (1 - p) * (R["h"] + R["rho"] * amount),
        }

    def route(self, p: float, amount: float) -> tuple[str, list[str], str]:
        cset = self.conformal_set(p)
        ev = self.expected_payoff(p, amount)
        rules = []
        if cset == ["LEGIT"]:
            action = "ALLOW"
            why = "Conformal set is {LEGIT}: fraud is not plausible at the 90% coverage level."
        else:
            action = "CHALLENGE"
            why = ("Conformal set includes FRAUD" if "FRAUD" in cset else
                   "Conformal set is empty (payment unlike calibrated legitimate or fraud examples)") + "; step-up verification."
            if p >= self.theta_hold and ev["HOLD_FOR_REVIEW"] >= ev["CHALLENGE"]:
                action = "HOLD_FOR_REVIEW"
                why = (f"Risk {p:.3f} is above the hold threshold {self.theta_hold:.3f} and holding has the higher "
                       f"expected payoff ({_fmt_inr(ev['HOLD_FOR_REVIEW'])} vs {_fmt_inr(ev['CHALLENGE'])} for a challenge).")
        if action == "HOLD_FOR_REVIEW" and amount >= self.high_value:
            rules.append("FS-RULE-SUP-01")
            why += f" Amount ≥ {_fmt_inr(self.high_value)}: release requires supervisor approval."
        return action, rules, why

    def score(self, X: pd.DataFrame, payer: str, payee: str, amount: float, explain: bool = True) -> dict:
        t0 = time.perf_counter()
        hs, hd, cold = self.embeddings_for(payer, payee)
        z_gb, z_gat = self._z_components(X, hs, hd)
        p = float(self._ensemble(z_gb, z_gat, cold)[0])
        p_tab = float(self._calibrate("gbdt_graph", z_gb)[0])
        p_base = float(self.gb_base["model"].predict_proba(X[self.gb_base["features"]].to_numpy(np.float32))[:, 1][0])
        action, rules, why = self.route(p, amount)
        latency = (time.perf_counter() - t0) * 1000
        out = {
            "p_fraud": round(p, 6),
            "p_components": {"gbdt_graph": round(p_tab, 6),
                             "gat": round(float(self._calibrate("gat", z_gat)[0]), 6),
                             "baseline_no_graph_raw": round(p_base, 6)},
            "risk_band": self.risk_band(p),
            "conformal_set": self.conformal_set(p),
            "action": action,
            "decision_reason": why,
            "policy_rules": rules,
            "expected_payoff_inr": {k: round(v, 2) for k, v in self.expected_payoff(p, amount).items()},
            "cold_start_fallback": bool(cold),
            "model_version": self.version,
            "latency_ms": round(latency, 3),
        }
        if explain:
            out["attributions"] = self.attribute(X, hs, hd, cold, p)
        return out

    def risk_band(self, p: float) -> str:
        if p >= self.theta_hold:
            return "HIGH"
        if p >= self.conf["fraud"]["p_min"]:
            return "ELEVATED"
        return "LOW"

    # ------------------------------------------------------------------ explanations
    def attribute(self, X: pd.DataFrame, hs, hd, cold, p_full: float) -> list[dict]:
        """Occlusion: risk drop when a group is set to its typical legitimate value."""
        rows, names = [], []
        for g, cols in FEATURE_GROUPS.items():
            r = X.iloc[[0]].copy()
            for c in cols:
                r[c] = self.typical[c]
            rows.append(r)
            names.append(g)
        Xo = pd.concat(rows, ignore_index=True)
        z_gb, z_gat = self._z_components(Xo, hs, hd)
        p_occ = self._ensemble(z_gb, z_gat, cold)
        res = [{"group": g, "delta": float(p_full - po)} for g, po in zip(names, p_occ)]
        if not cold:
            z_gb1, z_gat1 = self._z_components(X.iloc[[0]], self.mean_emb, self.mean_emb)
            p_net = float(self._ensemble(z_gb1, z_gat1, False)[0])
            res.append({"group": "network", "delta": float(p_full - p_net)})
        for r in res:
            r["label"] = GROUP_LABELS[r["group"]]
            r["text"] = self.describe(r["group"], X.iloc[0])
            r["policy_clause"] = POLICY_FOR_GROUP.get(r["group"], "MD-3.1.1")
            r["delta"] = round(r["delta"], 5)
        return sorted(res, key=lambda r: -r["delta"])

    def describe(self, group: str, x: pd.Series) -> str:
        fmt = PAYMENT_FORMATS[int(x["fmt_code"])] if 0 <= int(x["fmt_code"]) < len(PAYMENT_FORMATS) else "Unknown"
        ref = self.ref
        if group == "payment_format":
            r = ref.get("fmt_rate", {}).get(fmt)
            base = ref.get("overall_rate")
            if r is not None and base:
                return f"Paid by {fmt}; {r:.2%} of {fmt} payments in the training period were laundering (overall {base:.3%})."
            return f"Paid by {fmt}."
        if group == "amount":
            def rel(r, has_hist, who):
                if not has_hist:
                    return f"{who} has no earlier history"
                if r >= 0.95:
                    return f"{r:.1f}× the {who}'s average"
                return f"about 1/{max(1.0, 1 / max(r, 1e-6)):.0f} of the {who}'s average" if r < 0.5 else f"{r:.2f}× the {who}'s average"
            return (f"Amount ≈ {_fmt_inr(float(np.expm1(x['log_amount'])))}; "
                    f"{rel(x['src_amt_ratio'], x['src_out_cnt_all'] > 0, 'payer')} payment, "
                    f"{rel(x['dst_amt_ratio'], x['dst_in_cnt_all'] > 0, 'payee')} receipt.")
        if group == "currency_bank":
            cur = CURRENCIES[int(x["currency_code"])] if 0 <= int(x["currency_code"]) < len(CURRENCIES) else "?"
            parts = [f"Currency {cur}", "cross-bank" if x["cross_bank"] else "same bank"]
            if x["currency_mismatch"]:
                parts.append("paid/received currencies differ")
            return ", ".join(parts) + "."
        if group == "new_relationship":
            if x["new_pair"]:
                return "First ever payment from this payer to this payee."
            return f"Payer has paid this payee {int(x['pair_prior_cnt'])} times before."
        if group == "payer_velocity":
            return (f"Payer made {int(x['src_out_cnt_1h'])} payments in the previous hour and {int(x['src_out_cnt_24h'])} "
                    f"in the previous 24 h; {x['src_mins_since_out'] / 60:.1f} h since its last payment.")
        if group == "payee_fan_in":
            return (f"Payee received {int(x['dst_in_cnt_24h'])} payments in the previous 24 h, "
                    f"{int(x['dst_new_senders_24h'])} of them from first-time senders.")
        if group == "payer_fan_out":
            return f"Payer started paying {int(x['src_new_payees_24h'])} new payees in the previous 24 h."
        if group == "pass_through":
            return (f"Payer received {int(x['src_in_cnt_24h'])} payments in the previous 24 h and is sending out "
                    f"{x['passthrough_ratio']:.1f}× what it received; payee made {int(x['dst_out_cnt_24h'])} onward payments.")
        if group == "timing":
            return f"Sent at {int(x['hour']):02d}:00 on {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][int(x['weekday'])]}."
        if group == "network":
            return "Where the payer and payee sit in the account graph (learned by the GAT from their neighbours' activity)."
        return ""


def expected_payoff_matrix(p, amount, R):
    allow = -R["alpha"] * p * amount
    chal = -(1 - p) * R["u"] - p * R["lambda"] * amount
    hold = p * (R["gamma"] * amount - R["c_a"]) - (1 - p) * (R["h"] + R["rho"] * amount)
    return np.stack([allow, chal, hold], axis=1)


def route_vectorized(p: np.ndarray, amount: np.ndarray, bundle: dict, R: dict) -> np.ndarray:
    """Same rule as FraudModel.route for many rows: 0 ALLOW, 1 CHALLENGE, 2 HOLD_FOR_REVIEW."""
    conf = bundle["conformal"]
    has_f = p >= conf["fraud"]["p_min"]
    has_l = p <= conf["legit"]["p_max"]
    a = np.zeros(len(p), dtype=np.int8)
    a[has_f | ~has_l] = 1
    ev = expected_payoff_matrix(p, amount, R)
    a[(p >= bundle["theta_hold"]) & (ev[:, 2] >= ev[:, 1])] = 2
    return a


def build_reasons(score: dict, patterns: list[dict], amount: float, top_k: int = 4) -> dict:
    """Plain-language reasoning bundle for a scored transaction."""
    drivers = [a for a in score.get("attributions", []) if a["delta"] > 0.002][:top_k]
    mitigating = [a for a in score.get("attributions", []) if a["delta"] < -0.002][-2:]
    clauses = sorted({d["policy_clause"] for d in drivers} | set(score.get("policy_rules", [])))
    lines = []
    p = score["p_fraud"]
    lines.append(f"Calibrated laundering risk {p:.1%} ({score['risk_band']}); conformal set "
                 f"{{{', '.join(score['conformal_set']) or '∅'}}} at 90% coverage.")
    for d in drivers:
        lines.append(f"{d['label']} raised risk by {d['delta'] * 100:.1f} pts: {d['text']}")
    for pt in patterns[:3]:
        lines.append(f"{pt['type'].replace('_', ' ').title()} pattern: {pt['summary']}")
    if any(pt["type"] in ("CYCLE", "FAN_IN", "FAN_OUT", "SCATTER_GATHER", "GATHER_SCATTER", "RAPID_PASS_THROUGH", "LAYERING_CHAIN")
           for pt in patterns):
        clauses = sorted(set(clauses) | {"MD-3.4.2"})
    lines.append(score["decision_reason"])
    headline = {
        "HOLD_FOR_REVIEW": "Held for analyst review",
        "CHALLENGE": "Step-up challenge sent to payer",
        "ALLOW": "Allowed",
    }[score["action"]]
    return {
        "headline": headline,
        "summary": lines,
        "drivers": drivers,
        "mitigating": mitigating,
        "patterns": patterns,
        "policy_clauses": clauses,
    }
