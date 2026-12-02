"""
Build the FraudSense SQLite database from the real dataset and trained models.

    python scripts/build_database.py

Requires: data/raw/ibm_aml (scripts/download_data.py) and models/artifacts (scripts/train_models.py).

What goes in (data/processed/fraudsense.db):
  * payment_event   - every held / laundering payment of the held-out days (Sept 9-10), samples of
                      challenged and allowed payments, and the full Sept 1-10 history of every account
                      involved (very high-volume hub accounts keep only their links into this set),
                      plus every payment that belongs to a detected pattern.
  * score_record    - out-of-sample model scores (ensemble, GAT, GBDT, baseline) for Sept 7-10 payments.
  * decision_record - routed action + full reasoning bundle (drivers, patterns, policy clauses).
  * case_record     - one case per HOLD_FOR_REVIEW on the held-out days.
  * pattern_instance / transaction_pattern - detected money-movement structures.
  * account_profile - per-account aggregates, bank and entity names.
  * audit_log       - PAYMENT_SCORED / CASE_OPENED records with the model version.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import torch  # noqa: E402

from fraudsense.aml.data import (  # noqa: E402
    PAYMENT_FORMATS, PROCESSED_DIR, load_account_directory, load_transactions, temporal_split,
)
from fraudsense.aml.features import GRAPH_FEATURES  # noqa: E402
from fraudsense.aml.gnn import EdgeStream  # noqa: E402
from fraudsense.aml.patterns import EdgeIndex, detect_all  # noqa: E402
from fraudsense.aml.serving import (  # noqa: E402
    ACTIONS, FEATURE_GROUPS, ART, FraudModel, build_reasons, route_vectorized,
)
from fraudsense.audit.log import DatabaseManager  # noqa: E402
from fraudsense.config import load_config  # noqa: E402

HUB = 400
SEED = 11
N_CHALLENGE_SAMPLE = 2500
N_ALLOW_SAMPLE = 4000


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def tx_id(e) -> str:
    return f"TX{int(e):07d}"


def main():
    t0 = time.time()
    cfg = load_config()
    R = cfg["reward"]
    df = load_transactions()
    X = pd.read_parquet(PROCESSED_DIR / "aml_features.parquet")
    sp = temporal_split(df)
    y = df["label"].to_numpy()
    amount = df["amount_inr"].to_numpy()
    scores = pd.read_parquet(ART / "scores.parquet").set_index("event_id")
    bundle_path = ART / "bundle.json"
    bundle = json.loads(bundle_path.read_text())

    # Reference statistics used in plain-language reasons (training period only)
    tr = df[sp["train"]]
    bundle["reference_stats"] = {
        "overall_rate": float(tr["label"].mean()),
        "fmt_rate": tr.groupby("fmt")["label"].mean().round(6).to_dict(),
    }
    bundle_path.write_text(json.dumps(bundle, indent=2))

    # ---------------------------------------------------------------- routed actions (Sept 7-10)
    scored = np.zeros(len(df), dtype=bool)
    scored[scores.index.to_numpy()] = True
    p_all = np.full(len(df), np.nan)
    p_all[scores.index.to_numpy()] = scores["p_fraudsense"].to_numpy()
    act = np.full(len(df), -1, dtype=np.int8)
    act[scored] = route_vectorized(p_all[scored], amount[scored], bundle, R)
    test = sp["test"]
    log(f"Held-out days: {test.sum():,d} payments, actions ALLOW/CHALLENGE/HOLD = "
        f"{[(int(((act == k) & test).sum())) for k in range(3)]}")

    # ---------------------------------------------------------------- scope
    rng = np.random.default_rng(SEED)
    hold_rows = np.where(test & (act == 2))[0]
    laund_rows = np.where(test & (y == 1))[0]
    ch = np.where(test & (act == 1))[0]
    al = np.where(test & (act == 0))[0]
    focus = np.unique(np.concatenate([
        hold_rows, laund_rows,
        rng.choice(ch, min(N_CHALLENGE_SAMPLE, len(ch)), replace=False),
        rng.choice(al, min(N_ALLOW_SAMPLE, len(al)), replace=False),
    ]))
    log(f"Focus payments: {len(focus):,d} (holds {len(hold_rows):,d}, laundering {len(laund_rows):,d})")

    full_cnt = pd.concat([df["src"], df["dst"]]).value_counts()
    focus_acc = pd.Index(pd.unique(np.concatenate([df["src"].to_numpy()[focus], df["dst"].to_numpy()[focus]])))
    hubs = set(focus_acc[full_cnt.reindex(focus_acc).to_numpy() > HUB])
    core = set(focus_acc) - hubs
    src_core = df["src"].isin(core).to_numpy()
    dst_core = df["dst"].isin(core).to_numpy()
    in_db = src_core | dst_core
    in_db[focus] = True
    log(f"Focus accounts: {len(focus_acc):,d} ({len(hubs):,d} hubs truncated); rows so far {in_db.sum():,d}")

    # ---------------------------------------------------------------- patterns (full-data index)
    log("Building pattern index over the full dataset ...")
    ix = EdgeIndex(df)
    pat_targets = np.unique(np.concatenate([hold_rows, laund_rows, rng.choice(ch, min(800, len(ch)), replace=False)]))
    patterns: dict[str, dict] = {}
    links: list[tuple[int, str]] = []
    for i, r in enumerate(pat_targets):
        eid = int(df["event_id"].iat[r])
        for ptn in detect_all(ix, eid):
            key = ptn["type"] + ":" + ",".join(map(str, sorted(ptn["edges"])))
            pid = "PAT-" + hashlib.sha1(key.encode()).hexdigest()[:10].upper()
            if pid not in patterns:
                patterns[pid] = ptn
            links.append((eid, pid))
        if (i + 1) % 2000 == 0:
            log(f"  patterns for {i + 1:,d}/{len(pat_targets):,d} payments, {len(patterns):,d} unique instances")
    pat_edges = np.unique(np.concatenate([np.asarray(p["edges"], dtype=np.int64) for p in patterns.values()])) if patterns else np.array([], dtype=np.int64)
    in_db[pat_edges] = True   # event_id == row index
    rows = np.where(in_db)[0]
    log(f"{len(patterns):,d} pattern instances; database rows {len(rows):,d}")

    # ---------------------------------------------------------------- exact snapshot embeddings for explanations
    model = FraudModel()
    explain_rows = np.unique(np.concatenate([hold_rows, laund_rows, focus[act[focus] == 1], focus[act[focus] == 0][:1500]]))
    log(f"Explaining {len(explain_rows):,d} payments with exact hourly-snapshot GAT embeddings ...")
    accounts = pd.read_parquet(ART / "account_index.parquet")["account_id"]
    acc_index = {a: i for i, a in enumerate(accounts)}
    stream = EdgeStream.from_frame(df, acc_index)
    hs_all = np.zeros((len(explain_rows), model.gat.encoder.out_dim), np.float32)
    hd_all = np.zeros_like(hs_all)
    starts = (stream.ts[explain_rows] // 60) * 60
    with torch.no_grad():
        for T in np.unique(starts):
            m = starts == T
            snap = stream.snapshot(int(T))
            h = model.gat.encoder(snap["x"], snap["edge_index"], snap["edge_attr"]).numpy()
            hs_all[m] = h[stream.src[explain_rows[m]]]
            hd_all[m] = h[stream.dst[explain_rows[m]]]
    Xe = X.iloc[explain_rows][GRAPH_FEATURES].reset_index(drop=True)
    z_gb, z_gat = model._z_components(Xe, hs_all, hd_all)
    p_check = model._ensemble(z_gb, z_gat, False)
    drift = float(np.max(np.abs(p_check - p_all[explain_rows])))
    log(f"  serving model reproduces stored scores: max |dp| = {drift:.2e}")

    # batched occlusion: every group for every row
    n = len(explain_rows)
    deltas = {}
    for g, cols in FEATURE_GROUPS.items():
        Xo = Xe.copy()
        for c in cols:
            Xo[c] = np.float32(model.typical[c])
        zg, zt = model._z_components(Xo, hs_all, hd_all)
        deltas[g] = p_check - model._ensemble(zg, zt, False)
    mean = np.broadcast_to(model.mean_emb.astype(np.float32), hs_all.shape)
    zg, zt = model._z_components(Xe, mean, mean)
    deltas["network"] = p_check - model._ensemble(zg, zt, False)

    pat_by_event: dict[int, list[str]] = {}
    for eid, pid in links:
        pat_by_event.setdefault(eid, []).append(pid)

    reasons_by_row = {}
    from fraudsense.aml.serving import GROUP_LABELS, POLICY_FOR_GROUP
    for j, r in enumerate(explain_rows):
        x = Xe.iloc[j]
        p = float(p_all[r])
        a = int(act[r])
        attrs = []
        for g in list(FEATURE_GROUPS) + ["network"]:
            attrs.append({"group": g, "label": GROUP_LABELS[g], "delta": round(float(deltas[g][j]), 5),
                          "text": model.describe(g, x), "policy_clause": POLICY_FOR_GROUP.get(g, "MD-3.1.1")})
        attrs.sort(key=lambda d: -d["delta"])
        action, rules, why = model.route(p, float(amount[r]))
        assert action == ACTIONS[a], (action, a)
        sc = {"p_fraud": p, "risk_band": model.risk_band(p), "conformal_set": model.conformal_set(p),
              "action": action, "decision_reason": why, "policy_rules": rules, "attributions": attrs}
        eid = int(df["event_id"].iat[r])
        pats = [dict(patterns[pid], pattern_id=pid) for pid in pat_by_event.get(eid, [])]
        reasons_by_row[r] = {**build_reasons(sc, pats, float(amount[r])),
                             "attributions": attrs, "conformal_set": sc["conformal_set"],
                             "risk_band": sc["risk_band"], "decision_reason": why}

    # ---------------------------------------------------------------- write database
    db_path = PROCESSED_DIR / "fraudsense.db"
    if db_path.exists():
        db_path.unlink()
    dbm = DatabaseManager(db_path)
    eng = dbm.engine
    sub = df.iloc[rows]
    ev = pd.DataFrame({
        "event_id": sub["event_id"].map(tx_id).to_numpy(),
        "ts": sub["ts"].to_numpy(),
        "amount": sub["amount_inr"].round(2).to_numpy(),
        "payer_id": sub["src"].to_numpy(), "payee_id": sub["dst"].to_numpy(),
        "channel": sub["fmt"].to_numpy(), "device_id": "",
        "label": sub["label"].astype(int).to_numpy(),
        "meta_json": None,
        "amount_paid": sub["amount_paid"].to_numpy(), "currency": sub["currency"].to_numpy(),
        "payer_bank": sub["src_bank"].to_numpy(), "payee_bank": sub["dst_bank"].to_numpy(),
        "pattern_type": sub["pattern_type"].replace("", None).to_numpy(),
        "attempt_id": sub["attempt_id"].where(sub["attempt_id"] >= 0).astype("Int64").to_numpy(),
        "split": np.select([sp["train"][rows], sp["val_a"][rows], sp["val_b"][rows]], ["history", "val_a", "val_b"], "test"),
    })
    ev.to_sql("payment_event", eng, if_exists="append", index=False, chunksize=20000)

    sc_rows = rows[scored[rows]]
    srows = scores.loc[sc_rows]
    p_s = p_all[sc_rows]
    band = np.where(p_s >= bundle["theta_hold"], "HIGH", np.where(p_s >= bundle["conformal"]["fraud"]["p_min"], "ELEVATED", "LOW"))
    cset = [json.dumps((["LEGIT"] if p <= bundle["conformal"]["legit"]["p_max"] else []) +
                       (["FRAUD"] if p >= bundle["conformal"]["fraud"]["p_min"] else [])) for p in p_s]
    pd.DataFrame({
        "event_id": [tx_id(e) for e in sc_rows], "p_fraud": p_s, "conformal_set_json": cset,
        "model_version": bundle["version"], "latency_ms": 0.0,
        "p_gbdt": srows["p_gbdt_graph"].to_numpy(), "p_gat": srows["p_gat"].to_numpy(),
        "p_baseline": srows["p_gbdt_baseline"].to_numpy(), "risk_band": band,
        "created_at": df["ts"].to_numpy()[sc_rows],
    }).to_sql("score_record", eng, if_exists="append", index=False, chunksize=20000)

    dec = pd.DataFrame({
        "decision_id": ["DEC" + tx_id(e)[2:] for e in sc_rows],
        "event_id": [tx_id(e) for e in sc_rows],
        "action": [ACTIONS[a] for a in act[sc_rows]],
        "reason": [reasons_by_row[r]["decision_reason"] if r in reasons_by_row else
                   ("Conformal set is {LEGIT}." if act[r] == 0 else "Routed by model risk.") for r in sc_rows],
        "policy_clauses_json": [json.dumps(reasons_by_row[r]["policy_clauses"]) if r in reasons_by_row else "[]" for r in sc_rows],
        "is_fail_safe": False,
        "was_overridden": False,
        "reasons_json": [json.dumps(reasons_by_row[r]) if r in reasons_by_row else None for r in sc_rows],
        "created_at": df["ts"].to_numpy()[sc_rows],
    })
    dec.to_sql("decision_record", eng, if_exists="append", index=False, chunksize=5000)

    case_rows = hold_rows
    cases = pd.DataFrame({
        "case_id": ["CASE-" + tx_id(e)[2:] for e in case_rows],
        "event_id": [tx_id(e) for e in case_rows],
        "decision_id": ["DEC" + tx_id(e)[2:] for e in case_rows],
        "state": "OPENED",
        "amount": amount[case_rows].round(2),
        "assigned_analyst": None,
        "requires_supervisor": amount[case_rows] >= bundle["high_value_threshold_inr"],
        "supervisor_approved": False,
        "created_at": df["ts"].to_numpy()[case_rows],
        "updated_at": df["ts"].to_numpy()[case_rows],
    })
    cases.to_sql("case_record", eng, if_exists="append", index=False, chunksize=5000)

    feats = pd.DataFrame({
        "event_id": [tx_id(df["event_id"].iat[r]) for r in explain_rows],
        "features_json": [json.dumps({k: round(float(v), 5) for k, v in Xe.iloc[j].items()}) for j in range(n)],
        "created_at": df["ts"].to_numpy()[explain_rows],
    })
    feats.to_sql("feature_snapshot", eng, if_exists="append", index=False, chunksize=5000)

    # patterns
    ts_of = df["ts"].to_numpy()
    prow = []
    for pid, p in patterns.items():
        e = np.asarray(p["edges"], dtype=np.int64)
        risk = np.nanmax(p_all[e]) if np.isfinite(p_all[e]).any() else 0.0
        prow.append({
            "pattern_id": pid, "pattern_type": p["type"], "center_account": p.get("center"),
            "accounts_json": json.dumps(p["accounts"]), "edges_json": json.dumps([tx_id(x) for x in e]),
            "n_accounts": len(set(p["accounts"])), "n_edges": len(e), "score": p["score"], "summary": p["summary"],
            "evidence_json": json.dumps(p["evidence"]), "first_ts": ts_of[e].min(), "last_ts": ts_of[e].max(),
            "total_amount_inr": float(amount[e].sum()), "laundering_edge_share": float(y[e].mean()),
            "max_risk": float(risk),
        })
    pd.DataFrame(prow).to_sql("pattern_instance", eng, if_exists="append", index=False, chunksize=5000)
    pd.DataFrame([{"event_id": tx_id(e), "pattern_id": pid} for e, pid in set(links)]).to_sql(
        "transaction_pattern", eng, if_exists="append", index=False, chunksize=10000)

    # account profiles
    accdir = load_account_directory()
    s_ = sub.assign(p=p_all[rows], a=act[rows])
    out_g = s_.groupby("src").agg(tx_out=("event_id", "size"), total_out_inr=("amount_inr", "sum"),
                                  distinct_payees=("dst", "nunique"), first_o=("ts", "min"), last_o=("ts", "max"),
                                  max_p_o=("p", "max"), held_o=("a", lambda v: int((v == 2).sum())),
                                  ch_o=("a", lambda v: int((v == 1).sum())), l_o=("label", "sum"))
    in_g = s_.groupby("dst").agg(tx_in=("event_id", "size"), total_in_inr=("amount_inr", "sum"),
                                 distinct_payers=("src", "nunique"), first_i=("ts", "min"), last_i=("ts", "max"),
                                 max_p_i=("p", "max"), held_i=("a", lambda v: int((v == 2).sum())),
                                 ch_i=("a", lambda v: int((v == 1).sum())), l_i=("label", "sum"))
    acc = out_g.join(in_g, how="outer")
    acc.index.name = "account_id"
    acc = acc.reset_index()
    d = accdir.reindex(acc["account_id"])
    prof = pd.DataFrame({
        "account_id": acc["account_id"],
        "bank_id": acc["account_id"].str.split("-").str[0],
        "bank_name": d["bank_name"].to_numpy(), "entity_name": d["entity_name"].to_numpy(),
        "tx_out": acc["tx_out"].fillna(0).astype(int), "tx_in": acc["tx_in"].fillna(0).astype(int),
        "total_out_inr": acc["total_out_inr"].fillna(0).round(2), "total_in_inr": acc["total_in_inr"].fillna(0).round(2),
        "distinct_payees": acc["distinct_payees"].fillna(0).astype(int), "distinct_payers": acc["distinct_payers"].fillna(0).astype(int),
        "first_seen": acc[["first_o", "first_i"]].min(axis=1), "last_seen": acc[["last_o", "last_i"]].max(axis=1),
        "max_risk": acc[["max_p_o", "max_p_i"]].max(axis=1).fillna(0.0),
        "held_count": (acc["held_o"].fillna(0) + acc["held_i"].fillna(0)).astype(int),
        "challenged_count": (acc["ch_o"].fillna(0) + acc["ch_i"].fillna(0)).astype(int),
        "laundering_count": (acc["l_o"].fillna(0) + acc["l_i"].fillna(0)).astype(int),
        "full_history_count": full_cnt.reindex(acc["account_id"]).fillna(0).astype(int).to_numpy(),
        "is_hub": acc["account_id"].isin(hubs).to_numpy(),
    })
    prof.to_sql("account_profile", eng, if_exists="append", index=False, chunksize=10000)

    # audit trail for held payments
    audit = []
    for r in hold_rows:
        e = tx_id(df["event_id"].iat[r])
        t = df["ts"].iat[r]
        audit.append({"entity_type": "PAYMENT", "entity_id": e, "action": "PAYMENT_SCORED",
                      "details_json": json.dumps({"p_fraud": round(float(p_all[r]), 5), "action": "HOLD_FOR_REVIEW",
                                                  "payer_id": df["src"].iat[r], "amount_inr": round(float(amount[r]), 2)}),
                      "model_version": bundle["version"], "timestamp": t})
        audit.append({"entity_type": "CASE", "entity_id": "CASE-" + e[2:], "action": "CASE_OPENED",
                      "details_json": json.dumps({"event_id": e, "amount_inr": round(float(amount[r]), 2),
                                                  "payer_id": df["src"].iat[r], "requires_supervisor": bool(amount[r] >= bundle["high_value_threshold_inr"])}),
                      "model_version": bundle["version"], "timestamp": t})
    pd.DataFrame(audit).to_sql("audit_log", eng, if_exists="append", index=False, chunksize=10000)

    # serving embeddings for the accounts in the database (latest graph refresh)
    h_final = np.load(ART / "node_embeddings.npy")
    db_accounts = prof["account_id"].to_numpy()
    idx = np.array([acc_index[a] for a in db_accounts])
    np.savez_compressed(ART / "serving_embeddings.npz", emb=h_final[idx], accounts=db_accounts,
                        history=full_cnt.reindex(db_accounts).fillna(0).astype(int).to_numpy())

    summary = {
        "payment_events": int(len(ev)), "scored_events": int(len(sc_rows)), "cases": int(len(cases)),
        "pattern_instances": int(len(prow)), "accounts": int(len(prof)), "hub_accounts_truncated": int(len(hubs)),
        "explained_events": int(n), "laundering_events": int(ev["label"].sum()),
        "score_reproduction_max_abs_diff": drift, "build_seconds": round(time.time() - t0, 1),
    }
    (ROOT / "reports" / "database_summary.json").write_text(json.dumps(summary, indent=2))
    log(f"Database ready at {db_path}: {json.dumps(summary)}")


if __name__ == "__main__":
    main()
