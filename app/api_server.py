"""
FraudSense FastAPI gateway - serves the React analyst console.

Everything here is backed by the SQLite database built from the IBM AMLworld
dataset (scripts/build_database.py) and the trained model bundle
(scripts/train_models.py). There are no random or mock data paths.

    uvicorn app.api_server:app --reload --port 8000
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import datetime, UTC
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from sqlalchemy import text  # noqa: E402

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from fraudsense.aml.data import FX_TO_INR, PAYMENT_FORMATS, START_DATE  # noqa: E402
from fraudsense.aml.live import LiveFeatureStore  # noqa: E402
from fraudsense.aml.patterns import EdgeIndex, detect_all  # noqa: E402
from fraudsense.aml.serving import FraudModel, build_reasons  # noqa: E402
from fraudsense.audit.log import AuditLogger, DatabaseManager  # noqa: E402
from fraudsense.assistant import Assistant  # noqa: E402
from fraudsense.aml.gnn import logit, sigmoid  # noqa: E402

DB_PATH = ROOT / "data" / "processed" / "fraudsense.db"
REPORTS = ROOT / "reports"

app = FastAPI(title="FraudSense API", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


class State:
    db: DatabaseManager | None = None
    model: FraudModel | None = None
    store: LiveFeatureStore | None = None
    index: EdgeIndex | None = None
    frame: pd.DataFrame | None = None
    assistant: Assistant | None = None
    logger: AuditLogger | None = None
    clock_min: int = 0
    replay: list[dict] = []
    replay_pos: int = 0
    ready_error: str | None = None


S = State()


# --------------------------------------------------------------------------- helpers
def q_all(sql: str, params: dict | None = None) -> list[dict]:
    with S.db.engine.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params or {}).mappings().all()]


def q_one(sql: str, params: dict | None = None) -> dict | None:
    rows = q_all(sql, params)
    return rows[0] if rows else None


def clean(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [clean(x) for x in v]
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.isoformat()
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def _suffix(event_id: str) -> str:
    """TX0001234 -> 0001234 (matches build_database); live IDs (LIVE00001) are kept whole."""
    return event_id[2:] if event_id.startswith("TX") else event_id


LIVE_BASE = 10_000_000  # above every dataset row index (HI-Small has ~5.1M)


def eid_num(event_id: str) -> int:
    e = str(event_id)
    return LIVE_BASE + int(e[4:]) if e.startswith("LIVE") else int(e.replace("TX", ""))


def eid_str(n: int) -> str:
    n = int(n)
    return f"LIVE{n - LIVE_BASE:05d}" if n >= LIVE_BASE else f"TX{n:07d}"


def _load_frame() -> pd.DataFrame:
    rows = q_all("SELECT event_id, ts, amount, amount_paid, payer_id, payee_id, channel, currency, payer_bank, payee_bank, label FROM payment_event")
    df = pd.DataFrame(rows)
    df["ts"] = pd.to_datetime(df["ts"])
    df["ts_min"] = ((df["ts"] - START_DATE).dt.total_seconds() // 60).astype(np.int64)
    return pd.DataFrame({
        "event_id": df["event_id"].map(eid_num), "ts": df["ts"], "ts_min": df["ts_min"],
        "src": df["payer_id"], "dst": df["payee_id"], "amount_inr": df["amount"].astype(float),
        "amount_paid": df["amount_paid"].astype(float), "fmt": df["channel"], "currency": df["currency"],
        "src_bank": df["payer_bank"], "dst_bank": df["payee_bank"], "label": df["label"],
    }).sort_values("ts_min", kind="mergesort").reset_index(drop=True)


ws_clients: list[WebSocket] = []


async def broadcast(msg: dict) -> None:
    dead = []
    for ws in ws_clients:
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in ws_clients:
            ws_clients.remove(ws)


@app.on_event("startup")
async def startup() -> None:
    t0 = time.time()
    if not DB_PATH.exists():
        S.ready_error = "Database not found. Run: python scripts/download_data.py && python scripts/train_models.py && python scripts/build_database.py"
        print("[startup]", S.ready_error)
        return
    S.db = DatabaseManager(DB_PATH)
    S.logger = AuditLogger(S.db)
    try:
        S.model = FraudModel()
        S.logger.model_version = S.model.version
    except FileNotFoundError as exc:
        S.ready_error = f"Model artifacts missing ({exc}). Run scripts/train_models.py then scripts/build_database.py."
        print("[startup]", S.ready_error)
        return
    S.frame = _load_frame()
    S.store = LiveFeatureStore(S.frame)
    S.index = EdgeIndex(S.frame)
    S.clock_min = int(S.frame["ts_min"].max()) + 1
    S.replay = q_all(
        "SELECT p.event_id, p.ts, p.payer_id, p.payee_id, p.amount, p.channel, p.currency, p.label, "
        "s.p_fraud, d.action FROM payment_event p JOIN score_record s ON s.event_id = p.event_id "
        "JOIN decision_record d ON d.event_id = p.event_id WHERE p.split = 'test' ORDER BY p.ts")
    S.assistant = Assistant(DB_PATH, record_provider=_record_for_context)
    print(f"[startup] {len(S.frame):,d} payments, {len(S.replay):,d} replayable, model {S.model.version} [{time.time() - t0:.1f}s]")
    asyncio.create_task(_replay_loop())


async def _replay_loop() -> None:
    """Streams the held-out payments in timestamp order with their real model decisions."""
    while True:
        await asyncio.sleep(2.5)
        if not ws_clients or not S.replay:
            continue
        r = S.replay[S.replay_pos % len(S.replay)]
        S.replay_pos += 1
        await broadcast({"type": "TRANSACTION", "source": "replay", **clean(r)})


def require_ready() -> None:
    if S.ready_error or S.db is None:
        raise HTTPException(status_code=503, detail=S.ready_error or "Service starting")


# --------------------------------------------------------------------------- status & metrics
@app.get("/api/health")
def health():
    return {"status": "ok" if not S.ready_error else "degraded", "detail": S.ready_error,
            "timestamp": datetime.now(UTC).isoformat(), "model_version": S.model.version if S.model else None}


def _read_json(name: str) -> dict:
    p = REPORTS / name
    return json.loads(p.read_text()) if p.exists() else {}


@app.get("/api/metrics")
def metrics():
    return {"model": _read_json("model_metrics.json"), "patterns": _read_json("pattern_validation.json"),
            "database": _read_json("database_summary.json")}


@app.get("/api/model-status")
def model_status():
    m = _read_json("model_metrics.json")
    loaded = S.model is not None
    fs = m.get("models", {}).get("fraudsense", {})
    return {
        "scenario_scored_live": loaded,
        "model_version": S.model.version if loaded else None,
        "thresholds": {"hold": S.model.theta_hold, "challenge": float(S.model.bundle.get("theta_challenge", 0.0)),
                       "high_value_inr": S.model.high_value, "ensemble_weight_gat": S.model.w} if loaded else None,
        "message": (f"Live model {S.model.version}: GAT + gradient-boosted risk head, calibrated, with split-conformal sets. "
                    f"Held-out test ROC-AUC {fs.get('roc_auc')}, PR-AUC {fs.get('pr_auc')}.") if loaded else S.ready_error,
        "stages": [
            {"name": "GAT graph encoder", "implemented": True, "loaded": loaded, "used": loaded,
             "detail": m.get("model_notes", {}).get("gat", "")},
            {"name": "Risk head (gradient-boosted trees + GAT MLP ensemble)", "implemented": True, "loaded": loaded, "used": loaded,
             "detail": m.get("model_notes", {}).get("fraudsense", "")},
            {"name": "Calibration", "implemented": True, "loaded": loaded, "used": loaded,
             "detail": "Temperature scaling with bias (Platt) fitted on Sept 7."},
            {"name": "Conformal prediction", "implemented": True, "loaded": loaded, "used": loaded,
             "detail": f"Class-conditional split conformal, target {m.get('conformal', {}).get('target_coverage')}, "
                       f"test fraud coverage {m.get('conformal', {}).get('test_fraud_coverage')}."},
            {"name": "Cost-sensitive router", "implemented": True, "loaded": loaded, "used": loaded,
             "detail": m.get("router", {}).get("rule", "")},
            {"name": "Policy mask and supervisor gate", "implemented": True, "loaded": True, "used": True,
             "detail": "Releasing a hold of ₹50,000 or more requires supervisor approval."},
        ],
    }


@app.get("/api/stats")
def stats():
    require_ready()
    actions = {r["action"]: r["n"] for r in q_all("SELECT action, COUNT(*) n FROM decision_record GROUP BY action")}
    cases = {r["state"]: r["n"] for r in q_all("SELECT state, COUNT(*) n FROM case_record GROUP BY state")}
    pats = {r["pattern_type"]: r["n"] for r in q_all("SELECT pattern_type, COUNT(*) n FROM pattern_instance GROUP BY pattern_type")}
    caught = q_one("SELECT SUM(CASE WHEN d.action='HOLD_FOR_REVIEW' THEN 1 ELSE 0 END) held, "
                   "SUM(CASE WHEN d.action='CHALLENGE' THEN 1 ELSE 0 END) challenged, COUNT(*) n "
                   "FROM payment_event p JOIN decision_record d ON d.event_id=p.event_id WHERE p.label=1 AND p.split='test'")
    tot = q_one("SELECT COUNT(*) n, SUM(amount) amt FROM payment_event")
    m = _read_json("model_metrics.json")
    return {
        "payments_in_db": tot["n"], "amount_in_db_inr": tot["amt"],
        "scored_payments": sum(actions.values()), "actions": actions,
        "cases_total": sum(cases.values()), "cases_by_state": cases,
        "cases_open": sum(v for k, v in cases.items() if k in ("OPENED", "ENRICHED", "ASSIGNED", "PENDING_SUPERVISOR")),
        "patterns_by_type": pats, "pattern_instances": sum(pats.values()),
        "test_laundering_in_db": caught["n"], "test_laundering_held": caught["held"], "test_laundering_challenged": caught["challenged"],
        "accounts": q_one("SELECT COUNT(*) n FROM account_profile")["n"],
        "model_version": S.model.version if S.model else None,
        "headline_metrics": {
            "test_window": m.get("dataset", {}).get("splits", {}).get("test", {}),
            "models": m.get("models", {}), "router": m.get("router", {}).get("results", {}).get("fraudsense_router", {}),
            "conformal": m.get("conformal", {}),
        },
    }


# --------------------------------------------------------------------------- transactions
TX_SELECT = ("SELECT p.event_id, p.ts, p.payer_id, p.payee_id, p.amount, p.amount_paid, p.currency, p.channel, "
             "p.payer_bank, p.payee_bank, p.label, p.pattern_type, p.split, s.p_fraud, s.p_gat, s.p_gbdt, s.p_baseline, "
             "s.risk_band, s.conformal_set_json, d.action, d.reason, d.policy_clauses_json "
             "FROM payment_event p LEFT JOIN score_record s ON s.event_id = p.event_id "
             "LEFT JOIN decision_record d ON d.event_id = p.event_id")


def _tx_row(r: dict) -> dict:
    r = clean(r)
    r["conformal_set"] = json.loads(r.pop("conformal_set_json") or "[]")
    r["policy_clauses"] = json.loads(r.pop("policy_clauses_json") or "[]")
    return r


@app.get("/api/transactions")
def list_transactions(action: str | None = None, min_risk: float = 0.0, account: str | None = None,
                      pattern_type: str | None = None, split: str | None = "test", ground_truth: int | None = None,
                      sort: str = "risk", limit: int = Query(50, le=500), offset: int = 0):
    require_ready()
    where, params = ["1=1"], {"lim": limit, "off": offset}
    if split:
        where.append("p.split = :split")
        params["split"] = split
    if action:
        where.append("d.action = :action")
        params["action"] = action
    if min_risk:
        where.append("s.p_fraud >= :mr")
        params["mr"] = min_risk
    if account:
        where.append("(p.payer_id = :acc OR p.payee_id = :acc)")
        params["acc"] = account
    if ground_truth is not None:
        where.append("p.label = :gt")
        params["gt"] = ground_truth
    if pattern_type:
        where.append("p.event_id IN (SELECT tp.event_id FROM transaction_pattern tp JOIN pattern_instance pi "
                     "ON pi.pattern_id = tp.pattern_id WHERE pi.pattern_type = :pt)")
        params["pt"] = pattern_type
    order = {"risk": "s.p_fraud DESC", "time": "p.ts DESC", "amount": "p.amount DESC"}.get(sort, "s.p_fraud DESC")
    w = " AND ".join(where)
    rows = q_all(f"{TX_SELECT} WHERE {w} ORDER BY {order} LIMIT :lim OFFSET :off", params)
    total = q_one(f"SELECT COUNT(*) n FROM payment_event p LEFT JOIN score_record s ON s.event_id=p.event_id "
                  f"LEFT JOIN decision_record d ON d.event_id=p.event_id WHERE {w}",
                  {k: v for k, v in params.items() if k not in ("lim", "off")})["n"]
    return {"transactions": [_tx_row(r) for r in rows], "total": total, "limit": limit, "offset": offset}


def _patterns_for_event(event_id: str) -> list[dict]:
    rows = q_all("SELECT pi.* FROM transaction_pattern tp JOIN pattern_instance pi ON pi.pattern_id = tp.pattern_id "
                 "WHERE tp.event_id = :e ORDER BY pi.score DESC", {"e": event_id})
    return [_pattern_row(r) for r in rows]


def _pattern_row(r: dict) -> dict:
    r = clean(r)
    for k in ("accounts_json", "edges_json", "evidence_json"):
        r[k.replace("_json", "")] = json.loads(r.pop(k) or "null")
    r["type"] = r.get("pattern_type")
    r["center"] = r.get("center_account")
    return r


def _features_for_event(tx: dict) -> pd.DataFrame:
    snap = q_one("SELECT features_json FROM feature_snapshot WHERE event_id = :e", {"e": tx["event_id"]})
    if snap:
        return pd.DataFrame([json.loads(snap["features_json"])])
    ts = pd.Timestamp(tx["ts"])
    return S.store.features(tx["payer_id"], tx["payee_id"], ts, int((ts - START_DATE).total_seconds() // 60),
                            tx["amount"], tx["amount_paid"] or tx["amount"], tx["channel"], tx["currency"] or "US Dollar",
                            tx["currency"] or "US Dollar", tx["payer_bank"] or "", tx["payee_bank"] or "")


@app.get("/api/transactions/{event_id}")
def get_transaction(event_id: str):
    require_ready()
    r = q_one(f"{TX_SELECT} WHERE p.event_id = :e", {"e": event_id})
    if not r:
        raise HTTPException(404, "Transaction not found")
    tx = _tx_row(r)
    dec = q_one("SELECT reasons_json FROM decision_record WHERE event_id = :e", {"e": event_id})
    reasons = json.loads(dec["reasons_json"]) if dec and dec.get("reasons_json") else None
    patterns = _patterns_for_event(event_id)
    source = "stored"
    if reasons is None:
        # Explain on demand from database history (the stored score remains the reference)
        X = _features_for_event(tx)
        sc = S.model.score(X, tx["payer_id"], tx["payee_id"], float(tx["amount"]))
        if not patterns:
            patterns = detect_all(S.index, eid_num(event_id))
            for pt in patterns:
                pt["edges"] = [eid_str(e) for e in pt["edges"]]
        reasons = {**build_reasons(sc, patterns, float(tx["amount"])), "attributions": sc["attributions"],
                   "conformal_set": sc["conformal_set"], "risk_band": sc["risk_band"], "decision_reason": sc["decision_reason"],
                   "recomputed_p_fraud": sc["p_fraud"]}
        source = "recomputed_from_database_history"
    case = q_one("SELECT case_id, state FROM case_record WHERE event_id = :e", {"e": event_id})
    return {"transaction": tx, "reasons": reasons, "reasons_source": source, "patterns": patterns, "case": clean(case) if case else None}


# --------------------------------------------------------------------------- graph
def _node_payload(acc_ids: list[str]) -> dict[str, dict]:
    if not acc_ids:
        return {}
    out = {}
    for i in range(0, len(acc_ids), 800):
        chunk = acc_ids[i:i + 800]
        ph = ",".join(f":a{j}" for j in range(len(chunk)))
        for r in q_all(f"SELECT * FROM account_profile WHERE account_id IN ({ph})", {f"a{j}": a for j, a in enumerate(chunk)}):
            out[r["account_id"]] = clean(r)
    return out


def build_subgraph(seed_events: list[str], seed_accounts: list[str], hops: int = 1, window_hours: int = 72,
                   max_edges: int = 450, include_patterns: bool = True) -> dict:
    seeds = []
    if seed_events:
        ph = ",".join(f":e{i}" for i in range(len(seed_events)))
        seeds = q_all(f"{TX_SELECT} WHERE p.event_id IN ({ph})", {f"e{i}": e for i, e in enumerate(seed_events)})
        if not seeds:
            raise HTTPException(404, "No such transactions")
    accs = set(seed_accounts)
    for s in seeds:
        accs |= {s["payer_id"], s["payee_id"]}
    if seeds:
        t_ref = [pd.Timestamp(s["ts"]) for s in seeds]
        lo, hi = min(t_ref) - pd.Timedelta(hours=window_hours), max(t_ref) + pd.Timedelta(hours=window_hours)
    else:
        last = q_one("SELECT MAX(ts) t FROM payment_event WHERE payer_id IN (" + ",".join(f":a{i}" for i in range(len(accs))) +
                     ") OR payee_id IN (" + ",".join(f":a{i}" for i in range(len(accs))) + ")",
                     {f"a{i}": a for i, a in enumerate(accs)})
        hi = pd.Timestamp(last["t"]) if last and last["t"] else pd.Timestamp("2022-09-11")
        lo = hi - pd.Timedelta(hours=2 * window_hours)

    profiles = _node_payload(list(accs))
    edges: dict[str, dict] = {}
    pattern_list: list[dict] = []

    def fetch(acc_list: list[str], per_node: int) -> list[dict]:
        got = []
        for a in acc_list:
            got += q_all(f"{TX_SELECT} WHERE (p.payer_id = :a OR p.payee_id = :a) AND p.payer_id != p.payee_id "
                         f"AND p.ts BETWEEN :lo AND :hi ORDER BY COALESCE(s.p_fraud, 0) DESC, p.ts DESC LIMIT :k",
                         {"a": a, "lo": str(lo), "hi": str(hi), "k": per_node})
        return got

    for r in seeds:
        edges[r["event_id"]] = {**_tx_row(r), "seed": True}
    for r in fetch(list(accs), 60):
        edges.setdefault(r["event_id"], _tx_row(r))
    frontier = {e["payer_id"] for e in edges.values()} | {e["payee_id"] for e in edges.values()}
    if hops >= 2:
        nxt = [a for a in frontier - accs if not profiles.get(a, {}).get("is_hub")]
        prof2 = _node_payload(nxt)
        nxt = [a for a in nxt if not prof2.get(a, {}).get("is_hub")][:80]
        for r in fetch(nxt, 12):
            edges.setdefault(r["event_id"], _tx_row(r))

    if include_patterns and seeds:
        seen = set()
        for s in seeds:
            for p in _patterns_for_event(s["event_id"]):
                if p["pattern_id"] in seen:
                    continue
                seen.add(p["pattern_id"])
                pattern_list.append(p)
                missing = [e for e in p["edges"] if e not in edges]
                if missing:
                    ph = ",".join(f":m{i}" for i in range(len(missing)))
                    for r in q_all(f"{TX_SELECT} WHERE p.event_id IN ({ph})", {f"m{i}": m for i, m in enumerate(missing)}):
                        edges[r["event_id"]] = _tx_row(r)

    pat_edges = {e: [p["pattern_id"] for p in pattern_list if e in p["edges"]] for e in edges}
    must = [e for e in edges.values() if e.get("seed") or pat_edges.get(e["event_id"])]
    rest = sorted([e for e in edges.values() if not (e.get("seed") or pat_edges.get(e["event_id"]))],
                  key=lambda e: -(e.get("p_fraud") or 0))
    kept = must + rest[:max(0, max_edges - len(must))]
    for e in kept:
        e["patterns"] = pat_edges.get(e["event_id"], [])
        e["seed"] = bool(e.get("seed"))
    node_ids = sorted({e["payer_id"] for e in kept} | {e["payee_id"] for e in kept} | accs)
    profiles = {**profiles, **_node_payload([a for a in node_ids if a not in profiles])}
    nodes = []
    for a in node_ids:
        pr = profiles.get(a, {"account_id": a})
        sub_out = [e for e in kept if e["payer_id"] == a]
        sub_in = [e for e in kept if e["payee_id"] == a]
        nodes.append({
            "id": a, **pr,
            "is_seed_account": a in accs,
            "roles": sorted({"payer" for s in seeds if s["payer_id"] == a} | {"payee" for s in seeds if s["payee_id"] == a}),
            "sub_out": len(sub_out), "sub_in": len(sub_in),
            "max_edge_risk": max([e.get("p_fraud") or 0 for e in sub_out + sub_in] or [0]),
            "patterns": sorted({p["pattern_id"] for p in pattern_list if a in p["accounts"]}),
        })
    kept.sort(key=lambda e: e["ts"])
    return {"nodes": nodes, "edges": kept, "patterns": pattern_list,
            "window": {"from": str(lo), "to": str(hi), "hours": window_hours},
            "seeds": [s["event_id"] for s in seeds], "seed_accounts": sorted(accs),
            "truncated": len(edges) > len(kept)}


@app.get("/api/graph/transactions")
def graph_for_transactions(ids: str, hops: int = 1, window_hours: int = 72, max_edges: int = 450):
    require_ready()
    ev = [x.strip() for x in ids.split(",") if x.strip()][:20]
    return build_subgraph(ev, [], hops=hops, window_hours=window_hours, max_edges=max_edges)


@app.get("/api/graph/account/{account_id}")
def graph_for_account(account_id: str, hops: int = 1, window_hours: int = 72, max_edges: int = 300):
    require_ready()
    return build_subgraph([], [account_id], hops=hops, window_hours=window_hours, max_edges=max_edges, include_patterns=False)


@app.get("/api/graph/pattern/{pattern_id}")
def graph_for_pattern(pattern_id: str, context: bool = False):
    require_ready()
    p = q_one("SELECT * FROM pattern_instance WHERE pattern_id = :p", {"p": pattern_id})
    if not p:
        raise HTTPException(404, "Pattern not found")
    pat = _pattern_row(p)
    ph = ",".join(f":e{i}" for i in range(len(pat["edges"])))
    rows = [_tx_row(r) for r in q_all(f"{TX_SELECT} WHERE p.event_id IN ({ph})", {f"e{i}": e for i, e in enumerate(pat["edges"])})]
    for r in rows:
        r["patterns"] = [pattern_id]
        r["seed"] = False
    profiles = _node_payload(pat["accounts"])
    nodes = [{"id": a, **profiles.get(a, {"account_id": a}), "patterns": [pattern_id],
              "is_seed_account": a == pat["center_account"], "roles": ["center"] if a == pat["center_account"] else [],
              "max_edge_risk": max([r.get("p_fraud") or 0 for r in rows if a in (r["payer_id"], r["payee_id"])] or [0])}
             for a in dict.fromkeys(pat["accounts"])]
    rows.sort(key=lambda e: e["ts"])
    return {"nodes": nodes, "edges": rows, "patterns": [pat], "seeds": [], "seed_accounts": [pat["center_account"]]}


# --------------------------------------------------------------------------- patterns & accounts
@app.get("/api/patterns")
def list_patterns(pattern_type: str | None = None, min_risk: float = 0.0, limit: int = Query(40, le=200), offset: int = 0,
                  sort: str = "risk"):
    require_ready()
    where, params = ["max_risk >= :mr"], {"mr": min_risk, "lim": limit, "off": offset}
    if pattern_type:
        where.append("pattern_type = :pt")
        params["pt"] = pattern_type
    order = {"risk": "max_risk DESC, score DESC", "size": "n_edges DESC", "amount": "total_amount_inr DESC",
             "time": "first_ts DESC"}.get(sort, "max_risk DESC")
    w = " AND ".join(where)
    rows = q_all(f"SELECT * FROM pattern_instance WHERE {w} ORDER BY {order} LIMIT :lim OFFSET :off", params)
    counts = q_all("SELECT pattern_type, COUNT(*) n, AVG(max_risk) avg_risk, AVG(laundering_edge_share) gt_share "
                   "FROM pattern_instance GROUP BY pattern_type ORDER BY n DESC")
    total = q_one(f"SELECT COUNT(*) n FROM pattern_instance WHERE {w}", {k: v for k, v in params.items() if k not in ("lim", "off")})["n"]
    return {"patterns": [_pattern_row(r) for r in rows], "counts": clean(counts), "total": total,
            "validation": _read_json("pattern_validation.json")}


@app.get("/api/patterns/{pattern_id}")
def get_pattern(pattern_id: str):
    require_ready()
    return graph_for_pattern(pattern_id)


@app.get("/api/accounts")
def list_accounts(search: str | None = None, sort: str = "risk", limit: int = Query(30, le=200), offset: int = 0):
    require_ready()
    where, params = "1=1", {"lim": limit, "off": offset}
    if search:
        where = "(account_id LIKE :q OR entity_name LIKE :q OR bank_name LIKE :q)"
        params["q"] = f"%{search}%"
    order = {"risk": "max_risk DESC", "held": "held_count DESC", "volume": "(tx_in + tx_out) DESC"}.get(sort, "max_risk DESC")
    rows = q_all(f"SELECT * FROM account_profile WHERE {where} ORDER BY {order} LIMIT :lim OFFSET :off", params)
    total = q_one(f"SELECT COUNT(*) n FROM account_profile WHERE {where}", {k: v for k, v in params.items() if k not in ("lim", "off")})["n"]
    return {"accounts": clean(rows), "total": total}


@app.get("/api/accounts/{account_id}")
def get_account(account_id: str):
    require_ready()
    prof = q_one("SELECT * FROM account_profile WHERE account_id = :a", {"a": account_id})
    if not prof:
        raise HTTPException(404, "Account not found")
    txs = [_tx_row(r) for r in q_all(f"{TX_SELECT} WHERE p.payer_id = :a OR p.payee_id = :a ORDER BY p.ts DESC LIMIT 200", {"a": account_id})]
    pats = [_pattern_row(r) for r in q_all("SELECT * FROM pattern_instance WHERE accounts_json LIKE :q ORDER BY max_risk DESC LIMIT 50",
                                           {"q": f'%"{account_id}"%'})]
    cases = clean(q_all("SELECT c.case_id, c.state, c.amount, c.created_at, c.event_id FROM case_record c "
                        "JOIN payment_event p ON p.event_id = c.event_id WHERE p.payer_id = :a OR p.payee_id = :a", {"a": account_id}))
    hourly = clean(q_all("SELECT strftime('%Y-%m-%d %H:00', ts) hour, SUM(CASE WHEN payer_id=:a THEN 1 ELSE 0 END) sent, "
                         "SUM(CASE WHEN payee_id=:a THEN 1 ELSE 0 END) received FROM payment_event "
                         "WHERE payer_id=:a OR payee_id=:a GROUP BY hour ORDER BY hour", {"a": account_id}))
    has_emb = bool(S.model and account_id in S.model.emb_index)
    return {"account": clean(prof), "transactions": txs, "patterns": pats, "cases": cases, "activity_by_hour": hourly,
            "graph_embedding_available": has_emb, "audit_trail": S.logger.get_audit_trail(account_id)}


# --------------------------------------------------------------------------- live scoring
class ScoreRequest(BaseModel):
    payer_id: str
    payee_id: str
    amount: float = Field(gt=0)
    currency: str = "Rupee"
    payment_format: str = "ACH"
    timestamp: str | None = None
    commit: bool = True


@app.post("/api/score")
async def score_payment(req: ScoreRequest):
    require_ready()
    if req.payment_format not in PAYMENT_FORMATS:
        raise HTTPException(400, f"payment_format must be one of {PAYMENT_FORMATS}")
    if req.currency not in FX_TO_INR:
        raise HTTPException(400, f"currency must be one of {sorted(FX_TO_INR)}")
    if req.payer_id == req.payee_id:
        raise HTTPException(400, "payer and payee must differ")
    if req.timestamp:
        ts = pd.Timestamp(req.timestamp)
        ts_min = int((ts - START_DATE).total_seconds() // 60)
    else:  # replay clock: one minute after the latest payment seen
        S.clock_min += 1
        ts_min = S.clock_min
        ts = START_DATE + pd.Timedelta(minutes=ts_min)
    amount_inr = float(req.amount) * FX_TO_INR[req.currency]
    bank = lambda a: a.split("-")[0] if "-" in a else ""  # noqa: E731
    t0 = time.perf_counter()
    X = S.store.features(req.payer_id, req.payee_id, ts, ts_min, amount_inr, req.amount, req.payment_format,
                         req.currency, req.currency, bank(req.payer_id), bank(req.payee_id))
    sc = S.model.score(X, req.payer_id, req.payee_id, amount_inr)
    feature_ms = (time.perf_counter() - t0) * 1000 - sc["latency_ms"]
    new_id = q_one("SELECT COUNT(*) n FROM payment_event WHERE split='live'")["n"] + 1
    event_id = f"LIVE{new_id:05d}"
    # temporarily index the new payment so pattern detectors can see it
    row = {"event_id": eid_num(event_id), "ts": ts, "ts_min": ts_min, "src": req.payer_id, "dst": req.payee_id,
           "amount_inr": amount_inr, "amount_paid": req.amount, "fmt": req.payment_format, "currency": req.currency,
           "src_bank": bank(req.payer_id), "dst_bank": bank(req.payee_id), "label": None}
    frame2 = pd.concat([S.frame, pd.DataFrame([row])], ignore_index=True)
    idx2 = EdgeIndex(frame2)
    patterns = detect_all(idx2, row["event_id"])
    for p in patterns:
        p["edges"] = [eid_str(e) for e in p["edges"]]
    reasons = {**build_reasons(sc, patterns, amount_inr), "attributions": sc["attributions"],
               "conformal_set": sc["conformal_set"], "risk_band": sc["risk_band"], "decision_reason": sc["decision_reason"]}
    result = {"event_id": event_id, "ts": ts.isoformat(), "amount_inr": round(amount_inr, 2),
              "features": {k: float(v) for k, v in X.iloc[0].items()}, "score": sc, "reasons": reasons,
              "feature_latency_ms": round(feature_ms, 3), "committed": False}
    if req.commit:
        _commit_live(event_id, ts, req, amount_inr, sc, reasons, X, patterns)
        S.frame, S.index = frame2, idx2
        S.store.add(req.payer_id, req.payee_id, ts_min, amount_inr, req.payment_format)
        result["committed"] = True
        if sc["action"] == "HOLD_FOR_REVIEW":
            result["case_id"] = "CASE-" + _suffix(event_id)
        await broadcast({"type": "TRANSACTION", "source": "live", "event_id": event_id, "ts": ts.isoformat(),
                         "payer_id": req.payer_id, "payee_id": req.payee_id, "amount": amount_inr,
                         "channel": req.payment_format, "currency": req.currency, "p_fraud": sc["p_fraud"],
                         "action": sc["action"], "label": None})
    return result


def _commit_live(event_id, ts, req, amount_inr, sc, reasons, X, patterns):
    import hashlib
    now = datetime.now(UTC)
    with S.db.engine.begin() as c:
        c.execute(text("INSERT INTO payment_event (event_id, ts, amount, payer_id, payee_id, channel, device_id, label, "
                       "amount_paid, currency, payer_bank, payee_bank, split) VALUES (:e,:ts,:a,:p,:q,:ch,'',NULL,:ap,:cur,:pb,:qb,'live')"),
                  {"e": event_id, "ts": ts.to_pydatetime(), "a": amount_inr, "p": req.payer_id, "q": req.payee_id,
                   "ch": req.payment_format, "ap": req.amount, "cur": req.currency,
                   "pb": req.payer_id.split("-")[0], "qb": req.payee_id.split("-")[0]})
        c.execute(text("INSERT INTO score_record (event_id, p_fraud, conformal_set_json, model_version, latency_ms, p_gbdt, p_gat, "
                       "p_baseline, risk_band, created_at) VALUES (:e,:p,:cs,:mv,:lat,:pg,:pt,:pb,:rb,:now)"),
                  {"e": event_id, "p": sc["p_fraud"], "cs": json.dumps(sc["conformal_set"]), "mv": sc["model_version"],
                   "lat": sc["latency_ms"], "pg": sc["p_components"]["gbdt_graph"], "pt": sc["p_components"]["gat"],
                   "pb": sc["p_components"]["baseline_no_graph_raw"], "rb": sc["risk_band"], "now": now})
        c.execute(text("INSERT INTO decision_record (decision_id, event_id, action, reason, policy_clauses_json, is_fail_safe, "
                       "was_overridden, reasons_json, created_at) VALUES (:d,:e,:a,:r,:pc,0,0,:rj,:now)"),
                  {"d": "DEC" + _suffix(event_id), "e": event_id, "a": sc["action"], "r": sc["decision_reason"],
                   "pc": json.dumps(reasons["policy_clauses"]), "rj": json.dumps(reasons), "now": now})
        c.execute(text("INSERT INTO feature_snapshot (event_id, features_json, created_at) VALUES (:e,:f,:now)"),
                  {"e": event_id, "f": json.dumps({k: float(v) for k, v in X.iloc[0].items()}), "now": now})
        for p in patterns:
            key = p["type"] + ":" + ",".join(sorted(map(str, p["edges"])))
            pid = "PAT-" + hashlib.sha1(key.encode()).hexdigest()[:10].upper()
            c.execute(text("INSERT OR IGNORE INTO pattern_instance (pattern_id, pattern_type, center_account, accounts_json, "
                           "edges_json, n_accounts, n_edges, score, summary, evidence_json, first_ts, last_ts, total_amount_inr, "
                           "laundering_edge_share, max_risk) VALUES (:id,:t,:c,:a,:e,:na,:ne,:s,:su,:ev,:f,:l,0,0,:r)"),
                      {"id": pid, "t": p["type"], "c": p.get("center"), "a": json.dumps(p["accounts"]), "e": json.dumps(p["edges"]),
                       "na": len(set(p["accounts"])), "ne": len(p["edges"]), "s": p["score"], "su": p["summary"],
                       "ev": json.dumps(p["evidence"]), "f": ts.to_pydatetime(), "l": ts.to_pydatetime(), "r": sc["p_fraud"]})
            c.execute(text("INSERT INTO transaction_pattern (event_id, pattern_id) VALUES (:e,:p)"), {"e": event_id, "p": pid})
        for acc, out in ((req.payer_id, True), (req.payee_id, False)):
            col = "tx_out" if out else "tx_in"
            amt = "total_out_inr" if out else "total_in_inr"
            upd = c.execute(text(f"UPDATE account_profile SET {col} = {col} + 1, {amt} = {amt} + :a, last_seen = :ts, "
                                 "max_risk = MAX(max_risk, :p), held_count = held_count + :h, challenged_count = challenged_count + :ch "
                                 "WHERE account_id = :acc"),
                            {"a": amount_inr, "ts": ts.to_pydatetime(), "p": sc["p_fraud"], "acc": acc,
                             "h": int(sc["action"] == "HOLD_FOR_REVIEW"), "ch": int(sc["action"] == "CHALLENGE")})
            if upd.rowcount == 0:
                c.execute(text("INSERT INTO account_profile (account_id, bank_id, tx_out, tx_in, total_out_inr, total_in_inr, "
                               "distinct_payees, distinct_payers, first_seen, last_seen, max_risk, held_count, challenged_count, "
                               "laundering_count, full_history_count, is_hub) VALUES "
                               "(:acc, :b, :to, :ti, :ao, :ai, :to, :ti, :ts, :ts, :p, :h, :ch, 0, 0, 0)"),
                          {"acc": acc, "b": acc.split("-")[0], "to": int(out), "ti": int(not out),
                           "ao": amount_inr if out else 0.0, "ai": 0.0 if out else amount_inr,
                           "ts": ts.to_pydatetime(), "p": sc["p_fraud"],
                           "h": int(sc["action"] == "HOLD_FOR_REVIEW"), "ch": int(sc["action"] == "CHALLENGE")})
        if sc["action"] == "HOLD_FOR_REVIEW":
            c.execute(text("INSERT INTO case_record (case_id, event_id, decision_id, state, amount, requires_supervisor, "
                           "supervisor_approved, created_at, updated_at) VALUES (:c,:e,:d,'OPENED',:a,:rs,0,:now,:now)"),
                      {"c": "CASE-" + _suffix(event_id), "e": event_id, "d": "DEC" + _suffix(event_id), "a": amount_inr,
                       "rs": amount_inr >= S.model.high_value, "now": ts.to_pydatetime()})
    S.logger.log("PAYMENT", event_id, "PAYMENT_SCORED", {"p_fraud": sc["p_fraud"], "action": sc["action"],
                                                          "payer_id": req.payer_id, "amount_inr": amount_inr, "source": "live"})
    if sc["action"] == "HOLD_FOR_REVIEW":
        S.logger.log("CASE", "CASE-" + _suffix(event_id), "CASE_OPENED", {"event_id": event_id, "amount_inr": amount_inr})


@app.get("/api/score/options")
def score_options():
    require_ready()
    examples = q_all("SELECT p.payer_id, p.payee_id, p.amount_paid, p.currency, p.channel, s.p_fraud, d.action "
                     "FROM payment_event p JOIN score_record s ON s.event_id=p.event_id JOIN decision_record d ON d.event_id=p.event_id "
                     "WHERE p.split='test' AND d.action='HOLD_FOR_REVIEW' ORDER BY s.p_fraud DESC LIMIT 5")
    return {"payment_formats": PAYMENT_FORMATS, "currencies": sorted(FX_TO_INR), "fx_to_inr": FX_TO_INR,
            "clock": (START_DATE + pd.Timedelta(minutes=S.clock_min)).isoformat(), "examples": clean(examples)}


# --------------------------------------------------------------------------- cases
class DecisionRequest(BaseModel):
    outcome: str
    reason: str
    clause_id: str
    role: str


class SuperviseRequest(BaseModel):
    approved: bool
    note: str = ""


CASE_SELECT = ("SELECT c.case_id, c.state, c.amount, c.assigned_analyst, c.requires_supervisor, c.supervisor_approved, "
               "c.created_at, c.updated_at, c.event_id, p.payer_id, p.payee_id, p.channel, p.currency, p.amount_paid, p.label, "
               "s.p_fraud, s.risk_band, d.action, d.reasons_json FROM case_record c "
               "JOIN payment_event p ON p.event_id = c.event_id LEFT JOIN score_record s ON s.event_id = c.event_id "
               "LEFT JOIN decision_record d ON d.event_id = c.event_id")


def _case_row(r: dict, full: bool = False) -> dict:
    r = clean(r)
    rj = json.loads(r.pop("reasons_json") or "null") or {}
    r["headline_reasons"] = [d["label"] for d in rj.get("drivers", [])[:3]]
    r["pattern_types"] = sorted({p["type"] for p in rj.get("patterns", [])})
    if full:
        r["reasons"] = rj
    return r


@app.get("/api/cases")
def list_cases(state: str | None = None, min_amount: float = 0.0, pattern_type: str | None = None,
               requires_supervisor: bool | None = None, page: int = 1, limit: int = Query(25, le=200), sort: str = "risk"):
    require_ready()
    where, params = ["c.amount >= :ma"], {"ma": min_amount, "lim": limit, "off": (page - 1) * limit}
    if state and state != "All":
        where.append("c.state = :st")
        params["st"] = state
    if requires_supervisor is not None:
        where.append("c.requires_supervisor = :rs")
        params["rs"] = requires_supervisor
    if pattern_type:
        where.append("c.event_id IN (SELECT tp.event_id FROM transaction_pattern tp JOIN pattern_instance pi "
                     "ON pi.pattern_id=tp.pattern_id WHERE pi.pattern_type=:pt)")
        params["pt"] = pattern_type
    order = {"risk": "s.p_fraud DESC", "time": "c.created_at DESC", "amount": "c.amount DESC"}.get(sort, "s.p_fraud DESC")
    w = " AND ".join(where)
    rows = q_all(f"{CASE_SELECT} WHERE {w} ORDER BY {order} LIMIT :lim OFFSET :off", params)
    total = q_one(f"SELECT COUNT(*) n FROM case_record c LEFT JOIN score_record s ON s.event_id=c.event_id WHERE {w}",
                  {k: v for k, v in params.items() if k not in ("lim", "off")})["n"]
    return {"cases": [_case_row(r) for r in rows], "total": total, "page": page, "limit": limit}


@app.get("/api/cases/{case_id}")
def get_case(case_id: str):
    require_ready()
    r = q_one(f"{CASE_SELECT} WHERE c.case_id = :c", {"c": case_id})
    if not r:
        raise HTTPException(404, "Case not found")
    case = _case_row(r, full=True)
    tx = get_transaction(case["event_id"])
    graph = build_subgraph([case["event_id"]], [], hops=1, window_hours=72, max_edges=250)
    payer_hist = [_tx_row(x) for x in q_all(f"{TX_SELECT} WHERE p.payer_id = :a OR p.payee_id = :a ORDER BY p.ts DESC LIMIT 40",
                                            {"a": case["payer_id"]})]
    payee_hist = [_tx_row(x) for x in q_all(f"{TX_SELECT} WHERE p.payer_id = :a OR p.payee_id = :a ORDER BY p.ts DESC LIMIT 40",
                                            {"a": case["payee_id"]})]
    try:
        top = (tx["reasons"] or {}).get("drivers", [{}])
        q = (f"What should a bank do about a {case['channel']} payment of ₹{case['amount']:,.0f} held for suspected money "
             f"mule activity ({', '.join(case['pattern_types']) or (top[0].get('label', '') if top else '')})?")
        rag = S.assistant.ask(q, kinds={"regulation", "internal_rule"})
        rag_check = {"auto_query": q, "answer": rag["answer"], "steps": rag["steps"],
                     "clauses": [{"id": c["id"], "topic": (c.get("meta") or {}).get("topic") or c["title"], "summary": c["text"],
                                  "score": c.get("relevance")} for c in rag["citations"] if c["kind"] in ("regulation", "internal_rule")]}
    except Exception as exc:  # RAG is slow-path enrichment; never block the case view
        rag_check = {"error": str(exc)}
    return {"case": case, "transaction": tx["transaction"], "reasons": tx["reasons"], "patterns": tx["patterns"],
            "graph": graph, "payer_history": payer_hist, "payee_history": payee_hist, "rag_check": rag_check,
            "audit_trail": S.logger.get_audit_trail(case_id)}


@app.post("/api/cases/{case_id}/decision")
def submit_decision(case_id: str, req: DecisionRequest):
    require_ready()
    case = q_one("SELECT * FROM case_record WHERE case_id = :c", {"c": case_id})
    if not case:
        raise HTTPException(404, "Case not found")
    known = {c["id"] for c in S.assistant.clauses()}
    if req.clause_id not in known:
        raise HTTPException(400, f"Unknown clause ID: {req.clause_id}")
    if not req.reason.strip():
        raise HTTPException(400, "A reason is required")
    fraud = req.outcome in ("CONFIRM_FRAUD", "ATTEMPTED_FRAUD")
    new_state = "DECIDED_FRAUD" if fraud else ("ASSIGNED" if req.outcome == "NEED_INFO" else "DECIDED_LEGITIMATE")
    if case["requires_supervisor"] and new_state == "DECIDED_LEGITIMATE" and req.role != "SUPERVISOR":
        new_state = "PENDING_SUPERVISOR"
    with S.db.engine.begin() as c:
        c.execute(text("INSERT INTO outcome_record (case_id, decision_id, analyst_decision, reason_code, clause_ids_json, "
                       "simulated_flag, created_at) VALUES (:c,:d,:o,:r,:cl,'SIMULATED',:now)"),
                  {"c": case_id, "d": case["decision_id"], "o": req.outcome, "r": req.reason, "cl": json.dumps([req.clause_id]),
                   "now": datetime.now(UTC)})
        c.execute(text("UPDATE case_record SET state=:s, updated_at=:now WHERE case_id=:c"),
                  {"s": new_state, "c": case_id, "now": datetime.now(UTC)})
    S.logger.log("CASE", case_id, "ANALYST_DECISION", {"outcome": req.outcome, "reason": req.reason,
                                                        "clause_id": req.clause_id, "role": req.role, "new_state": new_state})
    return {"status": "ok", "new_state": new_state}


@app.post("/api/cases/{case_id}/supervise")
def supervise(case_id: str, req: SuperviseRequest):
    require_ready()
    case = q_one("SELECT * FROM case_record WHERE case_id = :c", {"c": case_id})
    if not case:
        raise HTTPException(404, "Case not found")
    if case["state"] != "PENDING_SUPERVISOR":
        raise HTTPException(409, f"Case is {case['state']}; supervisor review applies only to PENDING_SUPERVISOR")
    new_state = "DECIDED_LEGITIMATE" if req.approved else "ASSIGNED"
    with S.db.engine.begin() as c:
        c.execute(text("UPDATE case_record SET state=:s, supervisor_approved=:a, updated_at=:now WHERE case_id=:c"),
                  {"s": new_state, "a": req.approved, "c": case_id, "now": datetime.now(UTC)})
    S.logger.log("CASE", case_id, "SUPERVISOR_DECISION", {"approved": req.approved, "note": req.note, "new_state": new_state})
    return {"status": "ok", "new_state": new_state}


# --------------------------------------------------------------------------- audit & policy
@app.get("/api/audit")
def recent_audit(limit: int = Query(100, le=500), action: str | None = None):
    require_ready()
    where, params = "", {"lim": limit}
    if action:
        where, params["a"] = "WHERE action = :a", action
    rows = q_all(f"SELECT * FROM audit_log {where} ORDER BY log_id DESC LIMIT :lim", params)
    return {"events": [{**clean({k: v for k, v in r.items() if k != "details_json"}),
                        "details": json.loads(r["details_json"] or "{}")} for r in rows], "count": len(rows)}


@app.get("/api/audit/{entity_id}")
def entity_audit(entity_id: str):
    require_ready()
    trail = S.logger.get_audit_trail(entity_id)
    return {"entity_id": entity_id, "events": trail, "count": len(trail)}


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=600)
    context: dict = Field(default_factory=dict)


def _require_assistant() -> Assistant:
    require_ready()
    if S.assistant is None:
        raise HTTPException(503, "Assistant is loading")
    return S.assistant


@app.get("/api/assistant/status")
def assistant_status():
    return _require_assistant().status()


@app.post("/api/assistant/chat")
async def assistant_chat(req: ChatRequest):
    a = _require_assistant()
    out = await asyncio.to_thread(a.ask, req.question, req.context)
    S.logger.log("ASSISTANT", "chat", "ASSISTANT_QUERY", {"route": out["route"], "cached": out.get("cached", False),
                                                         "citations": [c["id"] for c in out["citations"]][:10]})
    return clean(out)


# Backwards-compatible endpoints used by older clients
class RAGRequest(BaseModel):
    question: str


@app.get("/api/rag/status")
def rag_status():
    return assistant_status()


@app.post("/api/rag/query")
def rag_query(req: RAGRequest):
    out = _require_assistant().ask(req.question, kinds={"regulation", "internal_rule"})
    return clean(out)


@app.get("/api/policy/clauses")
def policy_clauses():
    a = _require_assistant()
    return {"clauses": a.clauses(), "status": a.corpus_meta.get("status"), "source_url": a.corpus_meta.get("source_url")}


def _record_for_context(ctx: dict) -> dict | None:
    """What the assistant knows about the record on screen: payment, case, account or pattern."""
    ev = ctx.get("tx_id")
    case = None
    if not ev and ctx.get("case_id"):
        case = q_one("SELECT case_id, state, event_id FROM case_record WHERE case_id = :c", {"c": ctx["case_id"]})
        ev = case and case["event_id"]
    if ev:
        try:
            d = get_transaction(ev)
        except HTTPException:
            return None
        r = d["reasons"] or {}
        hints = " ".join(sorted({p["type"].replace("_", " ").lower() for p in (d["patterns"] or [])}))
        if d["transaction"].get("action") in ("HOLD_FOR_REVIEW", "CHALLENGE"):
            hints = ("suspected fraudulent payment system transaction reported to CPFIR; money mule accounts real-time monitoring; "
                     + hints)
        return {"kind": "case" if case else "payment", "id": ev, "transaction": d["transaction"], "reasons": r,
                "case": clean(case) if case else d["case"], "query_hints": hints.strip()}
    if ctx.get("account_id"):
        a = q_one("SELECT * FROM account_profile WHERE account_id = :a", {"a": ctx["account_id"]})
        if a:
            pats = q_all("SELECT pattern_id FROM pattern_instance WHERE accounts_json LIKE :q LIMIT 20", {"q": f'%"{ctx["account_id"]}"%'})
            return {"kind": "account", "id": a["account_id"], "account": clean(a), "patterns": pats}
    if ctx.get("pattern_id"):
        p = q_one("SELECT * FROM pattern_instance WHERE pattern_id = :p", {"p": ctx["pattern_id"]})
        if p:
            return {"kind": "pattern", "id": p["pattern_id"], "pattern": _pattern_row(p)}
    return None


# --------------------------------------------------------------------------- decision flow (per-transaction trace)
def _feature_frame(tx: dict) -> tuple[pd.DataFrame, str]:
    snap = q_one("SELECT features_json FROM feature_snapshot WHERE event_id = :e", {"e": tx["event_id"]})
    if snap:
        return pd.DataFrame([json.loads(snap["features_json"])]), "stored snapshot taken at scoring time"
    return _features_for_event(tx), "recomputed from database history"


@app.get("/api/transactions/{event_id}/trace")
def transaction_trace(event_id: str):
    """Every module the payment passed through, with the values it produced there."""
    require_ready()
    d = get_transaction(event_id)
    t, reasons = d["transaction"], d["reasons"] or {}
    M = S.model
    b = M.bundle
    stages: dict[str, dict] = {}
    stages["payment"] = {"title": "Payment received", "values": {
        "Amount": t["amount"], "Paid as": f"{t.get('amount_paid'):,.2f} {t.get('currency')}" if t.get("amount_paid") else None,
        "Format": t["channel"], "Payer": t["payer_id"], "Payee": t["payee_id"], "Time": t["ts"], "Split": t.get("split") or "history"}}
    X, fsrc = _feature_frame(t)
    desc = b["feature_descriptions"]
    key = ["new_pair", "src_amt_ratio", "dst_new_senders_24h", "passthrough_ratio", "src_out_cnt_24h", "dst_in_cnt_24h",
           "src_new_payees_24h", "cross_bank"]
    stages["features"] = {"title": "Feature store", "values": {desc[k]: round(float(X.iloc[0][k]), 3) for k in key if k in X},
                          "note": f"30 causal features, {fsrc}.", "all": {desc.get(k, k): round(float(v), 4) for k, v in X.iloc[0].items() if k in desc}}
    scored = t.get("p_fraud") is not None
    in_s, in_d = t["payer_id"] in M.emb_index, t["payee_id"] in M.emb_index
    cold = not (in_s and in_d)
    deg = lambda a: (S.index.degree(S.index.code[a], -10**9, 10**9) if a in S.index.code else 0)  # noqa: E731
    stages["graph"] = {"title": "Graph snapshot", "values": {
        "Payer in graph": "yes" if in_s else "no (cold start)", "Payee in graph": "yes" if in_d else "no (cold start)",
        "Payer payments in DB": deg(t["payer_id"]), "Payee payments in DB": deg(t["payee_id"])},
        "note": "Hourly account-graph snapshot; nodes = accounts, edges = payments."}
    if not scored:
        return {"event_id": event_id, "scored": False, "stages": stages, "action": None,
                "note": "This payment is shown as history for context and was not scored."}
    w = float(b["ensemble_weight_gat"])
    P = b["platt"]
    pg, pt = float(t["p_gat"] or 0), float(t["p_gbdt"] or 0)
    zg = (float(logit(np.clip(pg, 1e-7, 1 - 1e-7))) - P["gat"]["b"])
    zt = (float(logit(np.clip(pt, 1e-7, 1 - 1e-7))) - P["gbdt_graph"]["b"])
    zens = w * zg + (1 - w) * zt
    p_rec = float(sigmoid(P["fraudsense"]["a"] * zens + P["fraudsense"]["b"]))
    p = float(t["p_fraud"])
    cold_used = abs(p - p_rec) > 1e-3 and abs(p - pt) < 1e-4
    stages["gat"] = {"title": "GAT encoder + edge head", "values": {
        "Embedding": "64-d, 2 layers × 4 heads", "GAT risk (calibrated)": pg, "Status": "skipped: cold start" if cold_used else "used"}}
    stages["gbdt"] = {"title": "Gradient-boosted risk head", "values": {
        "Tree-model risk (calibrated)": pt, "No-graph baseline (reference)": t.get("p_baseline")}}
    stages["ensemble"] = {"title": "Ensemble", "values": {
        "GAT weight": 0.0 if cold_used else w, "Tree weight": 1.0 if cold_used else 1 - w,
        "Combined logit": round(zt if cold_used else zens, 3)}}
    stages["calibration"] = {"title": "Platt calibration", "values": {
        "Calibrated risk": p, "Reconstructed": round(pt if cold_used else p_rec, 6),
        "Risk band": t.get("risk_band")}, "note": f"sigmoid({P['fraudsense']['a']:.3f} · z {P['fraudsense']['b']:+.3f})"}
    cset = M.conformal_set(p)
    stages["conformal"] = {"title": "Conformal prediction set", "values": {
        "Set (90% coverage)": "{" + ", ".join(cset) + "}" if cset else "∅ (empty)",
        "FRAUD in set if risk ≥": b["conformal"]["fraud"]["p_min"], "LEGIT in set if risk ≤": b["conformal"]["legit"]["p_max"]}}
    ev = M.expected_payoff(p, float(t["amount"]))
    stages["router"] = {"title": "Cost-aware router", "values": {
        "Expected payoff · Allow": ev["ALLOW"], "Expected payoff · Challenge": ev["CHALLENGE"], "Expected payoff · Hold": ev["HOLD_FOR_REVIEW"],
        "Hold threshold": M.theta_hold}, "note": reasons.get("decision_reason") or t.get("reason")}
    action = t["action"]
    rules = []
    if action == "HOLD_FOR_REVIEW":
        rules.append("FS-RULE-CASE-01 · case opened")
        if t["amount"] >= M.high_value:
            rules.append("FS-RULE-SUP-01 · release needs supervisor")
    stages["policy"] = {"title": "Policy gate", "values": {"Rules applied": rules or ["none"]}}
    stages["patterns"] = {"title": "Pattern detectors", "values": {"Detected": [f"{p_['type']}: {p_['summary']}" for p_ in d["patterns"]] or ["none"]}}
    drivers = (reasons.get("drivers") or [])[:4]
    stages["explain"] = {"title": "Explainer (occlusion)", "values": {a["label"]: f"{a['delta'] * 100:+.1f} pts" for a in drivers} or {"Drivers": "none above 0.2 pts"}}
    if action == "HOLD_FOR_REVIEW":
        case = d["case"] or {}
        stages["case"] = {"title": "Case & analyst review", "values": {"Case": case.get("case_id"), "State": case.get("state")}}
        stages["rag"] = {"title": "Policy retrieval (RAG)", "values": {"Clauses": reasons.get("policy_clauses") or []},
                         "note": "Slow path: never delays the payment decision."}
    elif action == "CHALLENGE":
        stages["challenge"] = {"title": "Step-up challenge", "values": {"Customer verification": "sent (simulated)",
                               "No answer in 5 min": "escalates to HOLD (FS-RULE-FAILSAFE-01)"}}
    else:
        stages["settle"] = {"title": "Payment settles", "values": {"Friction": "none"}}
    return clean({"event_id": event_id, "scored": True, "action": action, "p_fraud": p, "stages": stages,
                  "ground_truth": t.get("label"), "pattern_type": t.get("pattern_type"),
                  "reconstruction_error": abs((pt if cold_used else p_rec) - p)})


@app.get("/api/flow/summary")
def flow_summary():
    """Volumes through each branch for the held-out test days (overview mode of the decision flow)."""
    require_ready()
    rows = q_all("SELECT d.action, COUNT(*) n, SUM(CASE WHEN p.label = 1 THEN 1 ELSE 0 END) laundering "
                 "FROM payment_event p JOIN decision_record d ON d.event_id = p.event_id WHERE p.split = 'test' GROUP BY d.action")
    m = _read_json("model_metrics.json")
    r = m.get("router", {}).get("results", {}).get("fraudsense_router", {})
    total_test = m.get("dataset", {}).get("splits", {}).get("test", {}).get("rows")
    return {"by_action_in_db": {x["action"]: {"n": x["n"], "laundering": x["laundering"]} for x in rows},
            "test_rates": {"ALLOW": r.get("allow_rate"), "CHALLENGE": r.get("challenge_rate"), "HOLD_FOR_REVIEW": r.get("hold_rate")},
            "test_rows": total_test, "laundering_caught": {"held": r.get("fraud_held"), "held_or_challenged": r.get("fraud_challenged_or_held")},
            "cases": {x["state"]: x["n"] for x in q_all("SELECT state, COUNT(*) n FROM case_record GROUP BY state")},
            "patterns": q_one("SELECT COUNT(*) n FROM pattern_instance")["n"]}


@app.websocket("/ws/live-feed")
async def live_feed(ws: WebSocket):
    await ws.accept()
    ws_clients.append(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        if ws in ws_clients:
            ws_clients.remove(ws)


# --------------------------------------------------------------------------- web UI
# If the React app has been built (cd frontend && npm run build), serve it from this server so
# http://localhost:8000 opens the UI. Registered last so every /api route takes precedence.
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@app.get("/", include_in_schema=False)
@app.get("/{path:path}", include_in_schema=False)
def web_ui(path: str = ""):
    from fastapi.responses import FileResponse, JSONResponse

    if path.startswith(("api/", "ws/")):
        raise HTTPException(404, "Not Found")
    if FRONTEND_DIST.is_dir():
        f = (FRONTEND_DIST / path).resolve()
        if path and f.is_file() and FRONTEND_DIST.resolve() in f.parents:
            # hashed bundles never change; anything else must be revalidated
            immutable = path.startswith("assets/")
            return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache"})
        # client-side routes (/graph, /cases/...): never cache the HTML, so a new build is picked up on reload
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
    return JSONResponse({
        "service": "FraudSense API",
        "status": "ok" if not S.ready_error else "degraded",
        "detail": S.ready_error,
        "ui": "Not built. Run `cd frontend && npm install && npm run build` to serve it here, "
              "or `npm run dev` and open http://localhost:5173",
        "endpoints": ["/api/health", "/api/stats", "/api/transactions", "/api/graph/transactions?ids=TX4981122",
                      "/api/patterns", "/api/cases", "/docs"],
    })
