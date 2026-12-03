"""Builds the assistant's document corpus: policy clauses, the application guide and live metric facts."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..config import get_project_root

ROOT = get_project_root()
POLICY_FILE = ROOT / "data" / "policy" / "clauses.json"
GUIDE_DIR = ROOT / "docs" / "knowledge"
REPORTS = ROOT / "reports"
BUNDLE = ROOT / "models" / "artifacts" / "bundle.json"


@dataclass
class Doc:
    id: str            # stable id, e.g. MD-3.4.2, guide:router-and-expected-payoff, metrics:routing
    kind: str          # regulation | internal_rule | guide | metrics
    cite: str          # what the answer shows as the citation
    title: str
    text: str
    meta: dict = field(default_factory=dict)

    @property
    def body(self) -> str:
        return f"{self.title}. {self.text}"


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def load_policy() -> tuple[list[Doc], dict]:
    data = json.loads(POLICY_FILE.read_text())
    docs = []
    for c in data["clauses"]:
        kind = c.get("kind") or ("internal_rule" if c["id"].startswith("FS-") else "regulation")
        title = c.get("title") or c.get("topic", "").replace("_", " ").capitalize()
        para = f" (para {c['para']})" if c.get("para") else ""
        docs.append(Doc(c["id"], kind, c["id"], f"{title}{para}", c["summary"],
                        {"para": c.get("para"), "source": c.get("source"), "review": c.get("review"),
                         "topic": c.get("topic"), "verified": c.get("verified", True)}))
    return docs, {k: v for k, v in data.items() if k != "clauses"}


def load_guide() -> list[Doc]:
    docs = []
    for path in sorted(GUIDE_DIR.glob("*.md")):
        for block in re.split(r"^## ", path.read_text(), flags=re.M)[1:]:
            title, _, text = block.partition("\n")
            text = " ".join(text.split())
            if text:
                docs.append(Doc(f"guide:{_slug(title)}", "guide", f"Guide: {title.strip()}", title.strip(), text))
    return docs


def _pct(v, d=1):
    return "n/a" if v is None else f"{v * 100:.{d}f}%"


def load_metric_facts() -> list[Doc]:
    """Turns the evaluation reports into retrievable sentences so numbers always match the model."""
    docs: list[Doc] = []
    try:
        m = json.loads((REPORTS / "model_metrics.json").read_text())
    except FileNotFoundError:
        return docs
    names = {"gbdt_baseline": "the no-graph baseline (gradient-boosted trees on payment and payer-history features)",
             "gbdt_graph": "gradient-boosted trees with relational features", "gat": "the GAT alone",
             "fraudsense": "the deployed FraudSense ensemble"}
    lines = [f"On the held-out test days ({m['dataset']['splits']['test']['rows']:,} payments, "
             f"{m['dataset']['splits']['test']['laundering']} laundering), {names[k]} reached ROC-AUC {s['roc_auc']}, "
             f"PR-AUC {s['pr_auc']}, and recall {_pct(s['recall_at_1pct_fpr'])} at 1% false-positive rate."
             for k, s in m["models"].items() if k in names]
    docs.append(Doc("metrics:accuracy", "metrics", "Model metrics", "Model accuracy, AUC and PR-AUC on test days", " ".join(lines)))
    r = m["router"]["results"]["fraudsense_router"]
    docs.append(Doc("metrics:routing", "metrics", "Model metrics", "Routing results and hold rates on test days",
                    f"On the test days the router allowed {_pct(r['allow_rate'])}, challenged {_pct(r['challenge_rate'])} and held "
                    f"{_pct(r['hold_rate'], 2)} of payments. It held {_pct(r['fraud_held'])} of laundering payments, held or challenged "
                    f"{_pct(r['fraud_challenged_or_held'])}, and allowed (missed) {_pct(r['fraud_missed_allowed'])}. "
                    f"It held {_pct(r['legit_hold_rate'], 2)} of legitimate payments and challenged {_pct(r['legit_challenge_rate'])}. "
                    f"Hold precision was {_pct(r['hold_precision'])}, and {_pct(r['fraud_amount_stopped_pct'])} of laundered value was held."))
    c = m["conformal"]
    docs.append(Doc("metrics:conformal", "metrics", "Model metrics", "Conformal coverage results",
                    f"Conformal prediction targets {_pct(c['target_coverage'], 0)} coverage. On test days the set contained FRAUD for "
                    f"{_pct(c['test_fraud_coverage'])} of laundering payments and LEGIT for {_pct(c['test_legit_coverage'])} of legitimate "
                    f"payments. {_pct(c['singleton_rate'])} of sets had a single label, with accuracy {_pct(c['singleton_accuracy'])}; "
                    f"{_pct(c['empty_set_rate'])} were empty and routed to challenge."))
    th = f"The hold threshold is a calibrated risk of {m['router']['theta_hold']:.4f} and the challenge threshold (FRAUD enters the conformal set) is {m['router']['theta_challenge']:.6f}."
    try:
        b = json.loads(BUNDLE.read_text())
        th += (f" The ensemble puts weight {b['ensemble_weight_gat']} on the GAT and {1 - b['ensemble_weight_gat']:.2f} on the gradient-boosted trees. "
               f"LEGIT is in the conformal set when risk is at most {b['conformal']['legit']['p_max']:.6f}. "
               f"The supervisor gate applies from ₹{b['high_value_threshold_inr']:,.0f}. Model version {b['version']}.")
    except (FileNotFoundError, KeyError):
        pass
    docs.append(Doc("metrics:thresholds", "metrics", "Model metrics", "Current thresholds, ensemble weight and model version", th))
    if m.get("by_pattern_type_test"):
        parts = [f"{k.replace('_', ' ').lower()}: {v['tx']} payments, {_pct(v['held'])} held, {_pct(v['held_or_challenged'])} held or challenged"
                 for k, v in m["by_pattern_type_test"].items()]
        docs.append(Doc("metrics:by-pattern", "metrics", "Model metrics", "Laundering caught by ground-truth pattern type",
                        "On test days, laundering payments by ground-truth pattern type: " + "; ".join(parts) + "."))
    sp = m["dataset"]["splits"]
    docs.append(Doc("metrics:dataset", "metrics", "Model metrics", "Dataset size and time splits",
                    f"The model uses {m['dataset']['rows_used']:,} payments between {m['dataset']['accounts']:,} accounts with "
                    f"{m['dataset']['laundering_rows']:,} laundering payments ({_pct(m['dataset']['laundering_rate'], 3)}). "
                    + " ".join(f"{k}: {v['rows']:,} payments with {v['laundering']} laundering, {str(v['from'])[:10]} to {str(v['to'])[:10]}." for k, v in sp.items())))
    lat = m.get("latency_ms_single_tx", {})
    if lat:
        docs.append(Doc("metrics:latency", "metrics", "Model metrics", "Scoring latency",
                        f"Model inference takes {lat['p50']} ms at the median and {lat['p99']} ms at p99 per payment. {lat.get('note', '')}"))
    try:
        v = json.loads((REPORTS / "pattern_validation.json").read_text())
        parts = [f"{k}: {r['attempts']} attempts, {_pct(r['attempt_detected_family'])} detected by the matching detector"
                 for k, r in v["by_ground_truth_type"].items()]
        fire = ", ".join(f"{k.replace('_', ' ').lower()} {_pct(x, 2)}" for k, x in v["legit_fire_rate_by_detector"].items())
        docs.append(Doc("metrics:pattern-validation", "metrics", "Pattern validation", "Pattern detector accuracy against ground truth",
                        "Pattern detectors against ground-truth laundering attempts: " + "; ".join(parts)
                        + f". On random legitimate payments the detectors fire at: {fire}; any detector fires on {_pct(v['legit_any_structural_rate'])}."))
    except FileNotFoundError:
        pass
    return docs


def build_corpus() -> tuple[list[Doc], dict, str]:
    policy, meta = load_policy()
    docs = policy + load_guide() + load_metric_facts()
    digest = hashlib.sha1("\n".join(d.id + d.body for d in docs).encode()).hexdigest()[:12]
    return docs, meta, digest
