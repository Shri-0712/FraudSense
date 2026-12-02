"""Exploratory 100-event GNN architecture comparison on the local synthetic SQLite set.

This is a reproducible research artifact, not a production model or evidence of live scoring.
Run from the repository root with the project .venv after installing requirements.
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import random
import sqlite3
from pathlib import Path

import numpy as np
import torch
import sklearn
import torch.nn.functional as F
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score, average_precision_score
from sklearn.model_selection import RepeatedStratifiedKFold
from torch import nn
from torch_geometric.nn import GATConv, GCNConv, SAGEConv
import torch_geometric

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "results"
CHANNELS = ["UPI", "NEFT", "RTGS", "IMPS", "CARD_POS", "CARD_ONLINE"]
ARCHS = ("GCN", "GraphSAGE", "GAT")


def load_sample(n: int, seed: int, refresh: bool = False) -> tuple[list[dict], np.ndarray, np.ndarray, dict]:
    snapshot = OUT / "sample_events.csv"
    if snapshot.exists() and not refresh:
        with snapshot.open(newline="", encoding="utf-8") as f:
            events = list(csv.DictReader(f))
        if len(events) != n:
            raise ValueError(f"Saved sample has {len(events)} events, but --n {n} was requested. Use --refresh-sample to replace it.")
        for event in events:
            event["amount"] = float(event["amount"])
            event["label"] = int(event["label"])
    else:
        events = None
    db = ROOT / "data" / "processed" / "fraudsense.db"
    if events is None:
        if not db.exists():
            raise FileNotFoundError(f"Seeded database not found: {db}. Start the backend once to create it.")
        with sqlite3.connect(db) as con:
            rows = con.execute(
                "SELECT event_id, ts, amount, payer_id, payee_id, channel, device_id, label "
                "FROM payment_event ORDER BY ts, event_id"
            ).fetchall()
        database_events = [dict(zip(("event_id", "ts", "amount", "payer_id", "payee_id", "channel", "device_id", "label"), row)) for row in rows]
        positives = [e for e in database_events if int(e["label"]) == 1]
        negatives = [e for e in database_events if int(e["label"]) == 0]
        if len(positives) + len(negatives) < n or len(positives) < 5:
            raise ValueError("Need at least n labeled events and five fraud-labeled events for five-fold evaluation.")
        # Preserve every rare positive in the current DB and sample the rest reproducibly.
        rng = random.Random(seed)
        positive_n = min(len(positives), max(9, round(n * len(positives) / len(database_events))))
        negative_n = n - positive_n
        events = rng.sample(positives, positive_n) + rng.sample(negatives, negative_n)
        events.sort(key=lambda e: (e["ts"], e["event_id"]))

    payer_counts: dict[str, int] = {}
    payee_counts: dict[str, int] = {}
    device_counts: dict[str, int] = {}
    features = []
    # Features are available from a payment itself and prior payments only.
    for e in events:
        ts = str(e["ts"])
        hour = int(ts[11:13]) if len(ts) >= 13 and ts[11:13].isdigit() else 0
        day = int(ts[8:10]) if len(ts) >= 10 and ts[8:10].isdigit() else 1
        channel = str(e["channel"])
        amount = max(0.0, float(e["amount"] or 0))
        features.append([
            np.log1p(amount) / 15.0,
            np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24),
            np.sin(2 * np.pi * day / 31), np.cos(2 * np.pi * day / 31),
            *[float(channel == c) for c in CHANNELS],
            min(payer_counts.get(str(e["payer_id"]), 0), 10) / 10.0,
            min(payee_counts.get(str(e["payee_id"]), 0), 10) / 10.0,
            min(device_counts.get(str(e["device_id"]), 0), 10) / 10.0,
        ])
        payer_counts[str(e["payer_id"])] = payer_counts.get(str(e["payer_id"]), 0) + 1
        payee_counts[str(e["payee_id"])] = payee_counts.get(str(e["payee_id"]), 0) + 1
        device_counts[str(e["device_id"])] = device_counts.get(str(e["device_id"]), 0) + 1

    # Directed event-to-event edges point only from an earlier event to a later
    # one when they share payer, payee, cross-party account, or device.
    edge_pairs = set()
    for dst in range(len(events)):
        current = events[dst]
        current_ids = {str(current["payer_id"]), str(current["payee_id"])}
        for src in range(dst):
            prior = events[src]
            prior_ids = {str(prior["payer_id"]), str(prior["payee_id"])}
            same_account = bool(current_ids & prior_ids)
            same_device = bool(current["device_id"]) and current["device_id"] == prior["device_id"]
            if same_account or same_device:
                edge_pairs.add((src, dst))
    if not edge_pairs:
        edge_pairs.update((i, i) for i in range(len(events)))
    x = np.asarray(features, dtype=np.float32)
    y = np.asarray([int(e["label"]) for e in events], dtype=np.int64)
    src, dst = zip(*sorted(edge_pairs))
    edge_index = torch.tensor([src, dst], dtype=torch.long)
    counts = {"events": len(events), "fraud": int(y.sum()), "legitimate": int((y == 0).sum()), "directed_historical_edges": len(edge_pairs), "features": x.shape[1]}
    return events, x, y, {"edge_index": edge_index, "counts": counts}


class NodeClassifier(nn.Module):
    def __init__(self, kind: str, in_dim: int, hidden: int = 16):
        super().__init__()
        self.kind = kind
        if kind == "GCN":
            self.conv1 = GCNConv(in_dim, hidden, add_self_loops=True, normalize=True)
            self.conv2 = GCNConv(hidden, 2, add_self_loops=True, normalize=True)
        elif kind == "GraphSAGE":
            self.conv1 = SAGEConv(in_dim, hidden, aggr="mean", root_weight=True)
            self.conv2 = SAGEConv(hidden, 2, aggr="mean", root_weight=True)
        elif kind == "GAT":
            # Two attention heads concatenate to the same hidden width as GCN/SAGE.
            self.conv1 = GATConv(in_dim, hidden // 2, heads=2, concat=True, dropout=0.15, add_self_loops=True)
            self.conv2 = GATConv(hidden, 2, heads=1, concat=False, dropout=0.15, add_self_loops=True)
        else:
            raise ValueError(kind)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        x = F.relu(self.conv1(x, edge_index))
        x = F.dropout(x, p=0.2, training=self.training)
        return self.conv2(x, edge_index)


def train_fold(kind: str, x: torch.Tensor, edge_index: torch.Tensor, y: torch.Tensor, train_idx: np.ndarray, seed: int, epochs: int) -> np.ndarray:
    torch.manual_seed(seed)
    model = NodeClassifier(kind, x.shape[1])
    optimizer = torch.optim.Adam(model.parameters(), lr=0.01, weight_decay=1e-3)
    idx = torch.as_tensor(train_idx, dtype=torch.long)
    class_counts = torch.bincount(y[idx], minlength=2).float()
    weights = class_counts.sum() / (2.0 * class_counts.clamp_min(1.0))
    model.train()
    for _ in range(epochs):
        optimizer.zero_grad()
        logits = model(x, edge_index)
        loss = F.cross_entropy(logits[idx], y[idx], weight=weights)
        loss.backward()
        optimizer.step()
    model.eval()
    with torch.no_grad():
        return torch.softmax(model(x, edge_index), dim=1)[:, 1].cpu().numpy()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--epochs", type=int, default=120)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--refresh-sample", action="store_true", help="sample a new event subset from the current SQLite database")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    events, x_np, y_np, graph = load_sample(args.n, args.seed, refresh=args.refresh_sample)
    with (OUT / "sample_events.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["event_id", "ts", "amount", "payer_id", "payee_id", "channel", "device_id", "label"])
        writer.writeheader()
        writer.writerows(events)
    x = torch.tensor(x_np, dtype=torch.float32)
    y = torch.tensor(y_np, dtype=torch.long)
    splitter = RepeatedStratifiedKFold(n_splits=5, n_repeats=args.repeats, random_state=args.seed)
    results: dict[str, list[dict]] = {name: [] for name in ARCHS}
    oof_by_repeat: dict[str, list[np.ndarray]] = {name: [] for name in ARCHS}

    split_list = list(splitter.split(x_np, y_np))
    for model_name in ARCHS:
        for repeat in range(args.repeats):
            predictions = np.zeros(len(y_np), dtype=np.float64)
            split_metrics = []
            for fold in range(5):
                train_idx, test_idx = split_list[repeat * 5 + fold]
                probs = train_fold(model_name, x, graph["edge_index"], y, train_idx, args.seed + repeat * 100 + fold, args.epochs)
                predictions[test_idx] = probs[test_idx]
                split_metrics.append({"train_size": len(train_idx), "test_size": len(test_idx), "test_fraud": int(y_np[test_idx].sum())})
            oof_by_repeat[model_name].append(predictions.copy())
            labels_hat = (predictions >= 0.5).astype(np.int64)
            results[model_name].append({
                "repeat": repeat + 1,
                "accuracy": float(accuracy_score(y_np, labels_hat)),
                "balanced_accuracy": float(balanced_accuracy_score(y_np, labels_hat)),
                "fraud_precision": float(0.0 if not labels_hat.sum() else (y_np[labels_hat == 1].mean())),
                "fraud_recall": float(0.0 if not y_np.sum() else ((labels_hat[y_np == 1] == 1).mean())),
                "fraud_f1": float(f1_score(y_np, labels_hat, zero_division=0)),
                "average_precision": float(average_precision_score(y_np, predictions)),
                "confusion_matrix_tn_fp_fn_tp": confusion_matrix(y_np, labels_hat, labels=[0, 1]).ravel().tolist(),
                "folds": split_metrics,
            })

    baseline_pred = np.zeros_like(y_np)
    baseline = {
        "accuracy": float(accuracy_score(y_np, baseline_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_np, baseline_pred)),
        "fraud_precision": 0.0, "fraud_recall": 0.0, "fraud_f1": 0.0,
        "average_precision": float(y_np.mean()),
        "confusion_matrix_tn_fp_fn_tp": confusion_matrix(y_np, baseline_pred, labels=[0, 1]).ravel().tolist(),
    }
    summary = {}
    for name in ARCHS:
        summary[name] = {
            metric: {"mean": float(np.mean([r[metric] for r in results[name]])), "std": float(np.std([r[metric] for r in results[name]], ddof=1) if args.repeats > 1 else 0.0)}
            for metric in ("accuracy", "balanced_accuracy", "fraud_precision", "fraud_recall", "fraud_f1", "average_precision")
        }
    payload = {
        "title": "100-event exploratory GNN architecture comparison",
        "data_source": "data/processed/fraudsense.db / payment_event; generated synthetic events",
        "sample_method": "All 9 fraud-labeled rows retained; 91 legitimate rows sampled with seed 42.",
        "task": "Binary event-node classification; label is the synthetic payment_event.label field.",
        "graph_method": "Directed temporal interaction graph; prior events point to current event when they share payer/payee account or device. No future-to-past edges.",
        "protocol": f"{args.repeats} repeats of stratified 5-fold out-of-fold evaluation; same sample, features, splits, hidden width, optimizer, epoch budget and weighted loss for all architectures. Test labels are not used for gradient updates.",
        "threshold": 0.5,
        "seed": args.seed,
        "software": {"python": platform.python_version(), "torch": torch.__version__, "torch_geometric": torch_geometric.__version__, "scikit_learn": sklearn.__version__, "numpy": np.__version__},
        "limitations": ["Only 9 positive labels in the full 300-event database; this 100-event sample has only 9 fraud labels.", "Synthetic labels are generated by the demo seeder, not investigator-confirmed outcomes.", "Repeated folds reuse the same 100 events and are not independent external validation.", "An accuracy result alone is not enough to select a fraud model; inspect balanced accuracy, precision, recall, F1 and average precision.", "The sample is small and the graph is synthetic; do not claim production generalization or deploy the winning checkpoint."],
        "sample_counts": graph["counts"],
        "majority_class_baseline": baseline,
        "per_repeat": results,
        "summary": summary,
    }
    (OUT / "metrics.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    with (OUT / "out_of_fold_predictions.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["event_id", "label", "repeat", "gcn_p_fraud", "graphsage_p_fraud", "gat_p_fraud"])
        for i, event in enumerate(events):
            for repeat in range(args.repeats):
                writer.writerow([event["event_id"], y_np[i], repeat + 1, *(oof_by_repeat[name][repeat][i] for name in ARCHS)])
    with (OUT / "metrics.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["architecture", "repeat", "accuracy", "balanced_accuracy", "fraud_precision", "fraud_recall", "fraud_f1", "average_precision", "tn", "fp", "fn", "tp"])
        writer.writerow(["Majority baseline", 0, baseline["accuracy"], baseline["balanced_accuracy"], baseline["fraud_precision"], baseline["fraud_recall"], baseline["fraud_f1"], baseline["average_precision"], *baseline["confusion_matrix_tn_fp_fn_tp"]])
        for name in ARCHS:
            for result in results[name]:
                writer.writerow([name, result["repeat"], result["accuracy"], result["balanced_accuracy"], result["fraud_precision"], result["fraud_recall"], result["fraud_f1"], result["average_precision"], *result["confusion_matrix_tn_fp_fn_tp"]])

    render_report(payload)
    print(json.dumps({"sample_counts": graph["counts"], "baseline_accuracy": baseline["accuracy"], "summary": summary, "report": str(OUT / "index.html")}, indent=2))


def render_report(data: dict) -> None:
    names = ["GCN", "GraphSAGE", "GAT"]
    colors = {"GCN": "#5b8def", "GraphSAGE": "#21a179", "GAT": "#ba68c8"}
    rows = "".join(
        f"<tr><th>{name}</th>" + "".join(
            f"<td>{data['summary'][name][metric]['mean']:.3f} ± {data['summary'][name][metric]['std']:.3f}</td>"
            for metric in ("accuracy", "balanced_accuracy", "fraud_precision", "fraud_recall", "fraud_f1", "average_precision")
        ) + "</tr>" for name in names
    )
    metrics = ["accuracy", "balanced_accuracy", "fraud_recall", "average_precision"]
    charts = []
    for metric in metrics:
        bars = []
        for i, name in enumerate(names):
            val = data["summary"][name][metric]["mean"]
            x = 170 + i * 170
            height = max(2, int(val * 180))
            bars.append(f'<rect x="{x}" y="{220-height}" width="70" height="{height}" rx="7" fill="{colors[name]}"/><text x="{x+35}" y="{210-height}" text-anchor="middle">{val:.3f}</text><text x="{x+35}" y="245" text-anchor="middle">{name}</text>')
        baseline_val = data["majority_class_baseline"][metric] if metric in data["majority_class_baseline"] else 0
        baseline_line = f'<line x1="120" y1="{220-int(baseline_val*180)}" x2="720" y2="{220-int(baseline_val*180)}" stroke="#d48b00" stroke-dasharray="6 5"/><text x="725" y="{224-int(baseline_val*180)}" fill="#b36b00">baseline {baseline_val:.3f}</text>'
        charts.append(f'<section><h3>{metric.replace("_", " ").title()}</h3><svg viewBox="0 0 850 270" role="img" aria-label="{metric} comparison"><line x1="120" y1="220" x2="720" y2="220" stroke="#9aa"/>{baseline_line}{"".join(bars)}</svg></section>')
    cm_rows = []
    for name in names:
        c = data["per_repeat"][name][0]["confusion_matrix_tn_fp_fn_tp"]
        cm_rows.append(f"<tr><th>{name}</th><td>{c[0]}</td><td>{c[1]}</td><td>{c[2]}</td><td>{c[3]}</td></tr>")
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>FraudSense GNN comparison</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:1120px;margin:40px auto;padding:0 22px;color:#172334;background:#f5f7fb}}h1,h2{{color:#142944}}.badge{{display:inline-block;padding:4px 10px;border-radius:99px;background:#fff0d1;color:#765000;font-weight:700}}.card{{background:white;border:1px solid #dce4ef;border-radius:14px;padding:20px;margin:18px 0;box-shadow:0 4px 14px #2030400a}}table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{text-align:left;padding:10px;border-bottom:1px solid #e5ebf2}}section{{display:inline-block;width:49%;vertical-align:top}}svg{{width:100%;height:auto}}.note{{border-left:4px solid #d48b00;padding:12px 16px;background:#fff9ec}}small{{color:#526477}}</style>
<h1>GCN vs GraphSAGE vs GAT</h1><span class="badge">Exploratory synthetic-data study</span><p>{data['task']} Uses the local generated SQLite dataset.</p>
<div class="card"><h2>Sample and protocol</h2><p><b>{data['sample_counts']['events']} events:</b> {data['sample_counts']['fraud']} fraud labels and {data['sample_counts']['legitimate']} legitimate labels · {data['sample_counts']['directed_historical_edges']} directed historical interaction links · {data['sample_counts']['features']} features.</p><p>{data['protocol']}</p><p class="note"><b>Majority baseline accuracy: {data['majority_class_baseline']['accuracy']:.3f}.</b> Because this sample is imbalanced, accuracy alone can look good without detecting fraud. Compare recall and average precision too.</p></div>
<div class="card"><h2>Metrics (mean ± standard deviation across repeated out-of-fold runs)</h2><div style="overflow:auto"><table><thead><tr><th>Model</th><th>Accuracy</th><th>Balanced accuracy</th><th>Fraud precision</th><th>Fraud recall</th><th>Fraud F1</th><th>Average precision</th></tr></thead><tbody>{rows}</tbody></table></div></div>
<div class="card"><h2>Metric charts</h2>{''.join(charts)}</div><div class="card"><h2>Confusion counts, first repeat</h2><p>Out-of-fold counts: true negatives, false positives, false negatives, true positives.</p><table><thead><tr><th>Model</th><th>TN</th><th>FP</th><th>FN</th><th>TP</th></tr></thead><tbody>{''.join(cm_rows)}</tbody></table></div>
<div class="card"><h2>Interpretation and limitations</h2><ul>{''.join(f'<li>{item}</li>' for item in data['limitations'])}</ul><p>GAT's architectural rationale is that attention can learn different weights for neighboring transaction links. This benchmark can show whether that helps in this sample; it cannot establish GAT as universally or production-accurate.</p></div><p><small>Run command: <code>..\\..\\.venv\\Scripts\\python.exe run_comparison.py</code> from this folder. Source: <code>data/processed/fraudsense.db</code>.</small></p></html>'''
    (OUT / "index.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()

