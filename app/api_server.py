"""
FraudSense FastAPI Gateway
Serves all REST and WebSocket endpoints for the React frontend.
Run with: uvicorn app.api_server:app --reload --port 8000
"""
from __future__ import annotations

import asyncio
import json
import random
import sys
import uuid
from datetime import datetime, UTC
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # project root for app.seed_data

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

from fraudsense.audit.log import (
    AuditLogger, DatabaseManager, CaseRecord, OutcomeRecord, AuditLogRecord, PaymentEventRecord, DecisionRecord
)
from fraudsense.cases.state_machine import CaseState, CaseStateMachine
from fraudsense.enrichment.rag import PolicyRAG
from fraudsense.graph.store import GraphStore
from fraudsense.graph.features import GraphFeatureComputer

# ── Startup ───────────────────────────────────────────────────────────────────
app = FastAPI(title="FraudSense API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = DatabaseManager()
graph_store = GraphStore(db)
rag = PolicyRAG()
logger = AuditLogger(db)
feature_computer = GraphFeatureComputer(graph_store)

# ── WebSocket manager ─────────────────────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, message: dict):
        dead = []
        for ws in self.active:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


ws_manager = ConnectionManager()


@app.on_event("startup")
async def startup():
    try:
        from app.seed_data import seed_all
    except ModuleNotFoundError:
        # Fallback: direct file import when running from project root
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "seed_data", Path(__file__).resolve().parent / "seed_data.py"
        )
        _mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_mod)
        seed_all = _mod.seed_all
    seed_all(db, graph_store)
    asyncio.create_task(_live_feed_loop())


async def _live_feed_loop():
    """Pushes synthetic live events to WebSocket clients every 3-5 seconds."""
    channels = ["UPI", "NEFT", "IMPS", "CARD_ONLINE"]
    accounts = [f"ACC_{i:03d}" for i in range(1, 51)]
    actions = ["ALLOW", "ALLOW", "ALLOW", "CHALLENGE", "HOLD_FOR_REVIEW"]
    while True:
        await asyncio.sleep(random.uniform(2.5, 5.0))
        payer = random.choice(accounts)
        payee = random.choice([a for a in accounts if a != payer])
        event = {
            "type": "TRANSACTION",
            "event_id": f"LIVE_{uuid.uuid4().hex[:8].upper()}",
            "ts": datetime.now(UTC).isoformat(),
            "payer_id": payer,
            "payee_id": payee,
            "amount": round(random.uniform(500, 150000), 2),
            "channel": random.choice(channels),
            "action": random.choice(actions),
            "p_fraud": round(random.uniform(0.01, 0.95), 3),
        }
        await ws_manager.broadcast(event)


# ── Pydantic schemas ──────────────────────────────────────────────────────────
class DecisionRequest(BaseModel):
    outcome: str  # CONFIRM_FRAUD, ATTEMPTED_FRAUD, LEGITIMATE, NEED_INFO
    reason: str
    clause_id: str
    role: str  # ANALYST, SUPERVISOR


class SuperviseRequest(BaseModel):
    approved: bool
    note: str = ""


class RAGRequest(BaseModel):
    question: str


class CreateCaseRequest(BaseModel):
    payer_id: str
    amount: float
    channel: str = "UPI"
    device_id: str = "DEV_0001"


# ── Helper ────────────────────────────────────────────────────────────────────
def _query_all(sql: str, params: dict | None = None) -> list[dict]:
    session = db.get_session()
    try:
        rows = session.execute(text(sql), params or {}).mappings().all()
        return [dict(r) for r in rows]
    finally:
        session.close()


def _query_one(sql: str, params: dict | None = None) -> dict | None:
    rows = _query_all(sql, params)
    return rows[0] if rows else None


def _serialize(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    return obj


def _clean(d: dict) -> dict:
    return {k: _serialize(v) for k, v in d.items()}


# ── Endpoints ────────────────────────────────────────────────────────────────
@app.get("/api/health")
def health():
    return {"status": "ok", "timestamp": datetime.now(UTC).isoformat()}


@app.get("/api/stats")
def stats():
    """Dashboard KPIs."""
    cases_total = _query_one("SELECT COUNT(*) as n FROM case_record")["n"]
    cases_open = _query_one("SELECT COUNT(*) as n FROM case_record WHERE state IN ('OPENED','ENRICHED','ASSIGNED','PENDING_SUPERVISOR')")["n"]
    cases_fraud = _query_one("SELECT COUNT(*) as n FROM case_record WHERE state='DECIDED_FRAUD'")["n"]
    avg_amount = _query_one("SELECT AVG(amount) as v FROM case_record")["v"] or 0
    events_today = _query_one(
        "SELECT COUNT(*) as n FROM payment_event WHERE ts >= date('now', '-1 day')"
    )["n"]
    edge_count = graph_store.get_edge_count()
    fraud_rate = round(cases_fraud / max(cases_total, 1) * 100, 1)
    return {
        "cases_total": cases_total,
        "cases_open": cases_open,
        "cases_fraud": cases_fraud,
        "fraud_rate_pct": fraud_rate,
        "avg_case_amount": round(avg_amount, 2),
        "events_today": events_today,
        "graph_edge_count": edge_count,
    }


@app.get("/api/rag/status")
def get_rag_status():
    """Provider readiness without ever returning credentials."""
    return rag.status()


@app.get("/api/model-status")
def get_model_status():
    """Tell the demo UI which ML components are code-only versus loaded in its runtime."""
    return {
        "scenario_source": "Priya case scenario record",
        "scenario_scored_live": False,
        "reason_codes_generated_by_model": False,
        "message": "The displayed score and reasons are scenario values, not model predictions. No trained fraud model is currently loaded into the scoring flow.",
        "stages": [
            {"name": "GAT graph encoder", "implemented": True, "loaded": False, "used": False,
             "detail": "Training architecture exists. No trained checkpoint is present, and the scoring API currently receives no GAT embedding."},
            {"name": "Risk head", "implemented": True, "loaded": False, "used": False,
             "detail": "Classifier code exists, but the serving router has no fitted model injected."},
            {"name": "Conformal prediction", "implemented": True, "loaded": False, "used": False,
             "detail": "Calibration code exists, but no calibrated quantile/model is loaded in the serving router."},
            {"name": "DQN action policy", "implemented": True, "loaded": False, "used": False,
             "detail": "DQN code exists, but no trained policy is injected into the router."},
            {"name": "Policy mask and fail-safe", "implemented": True, "loaded": True, "used": False,
             "detail": "The standalone scoring service uses deterministic rules and falls back safely when models are missing. It is not the source of the Priya scenario values."},
        ],
    }


@app.get("/api/cases")
def list_cases(
    state: str | None = None,
    min_amount: float = 0.0,
    page: int = 1,
    limit: int = 20
):
    where = "WHERE c.amount >= :min_amount"
    params = {"min_amount": min_amount}
    if state and state != "All":
        where += " AND c.state = :state"
        params["state"] = state
    offset = (page - 1) * limit
    params["limit"] = limit
    params["offset"] = offset
    rows = _query_all(
        f"SELECT c.case_id, c.state, c.amount, c.assigned_analyst, "
        f"c.requires_supervisor, c.supervisor_approved, c.created_at, c.updated_at, "
        f"p.payer_id, p.payee_id, p.channel, p.device_id, d.action, d.policy_clauses_json "
        f"FROM case_record c "
        f"JOIN payment_event p ON c.event_id=p.event_id "
        f"JOIN decision_record d ON c.decision_id=d.decision_id "
        f"{where} ORDER BY c.created_at DESC LIMIT :limit OFFSET :offset",
        params
    )
    total = _query_one(
        f"SELECT COUNT(*) as n FROM case_record c {where}",
        {k: v for k, v in params.items() if k not in ("limit", "offset")}
    )["n"]
    return {"cases": [_clean(r) for r in rows], "total": total, "page": page, "limit": limit}


@app.post("/api/cases")
def create_case(req: CreateCaseRequest):
    """Create a new simulated case."""
    event_id = f"EVT_{uuid.uuid4().hex[:12].upper()}"
    decision_id = f"DEC_{uuid.uuid4().hex[:12].upper()}"
    case_id = f"CASE_{uuid.uuid4().hex[:10].upper()}"
    now = datetime.now(UTC)
    payee = "ACC_001" if req.payer_id != "ACC_001" else "ACC_002"

    session = db.get_session()
    try:
        session.add(PaymentEventRecord(
            event_id=event_id, ts=now, amount=req.amount,
            payer_id=req.payer_id, payee_id=payee,
            channel=req.channel, device_id=req.device_id, label=1
        ))
        session.add(DecisionRecord(
            decision_id=decision_id, event_id=event_id,
            action="HOLD_FOR_REVIEW", reason="Triggered manually or via high risk score",
            policy_clauses_json=json.dumps(["MD-3.4.2"]), is_fail_safe=False, was_overridden=False
        ))
        session.add(CaseRecord(
            case_id=case_id, event_id=event_id, decision_id=decision_id,
            state="OPENED", amount=req.amount, requires_supervisor=req.amount >= 50000,
            supervisor_approved=False, created_at=now, updated_at=now
        ))
        session.commit()
    finally:
        session.close()

    graph_store.add_edge(req.payer_id, payee, now, req.amount, event_id, "PAYMENT", "synthetic")

    logger.log("CASE", case_id, "CASE_OPENED", {
        "event_id": event_id, "amount": req.amount,
        "payer_id": req.payer_id, "channel": req.channel, "simulated": True
    })

    return {"status": "ok", "case_id": case_id}


@app.get("/api/cases/{case_id}")
def get_case(case_id: str):
    """Full case detail including triple-check results."""
    case = _query_one(
        "SELECT c.*, p.payer_id, p.payee_id, p.channel, p.device_id, p.amount as event_amount, "
        "d.action, d.reason, d.policy_clauses_json, d.is_fail_safe, d.was_overridden "
        "FROM case_record c "
        "JOIN payment_event p ON c.event_id=p.event_id "
        "JOIN decision_record d ON c.decision_id=d.decision_id "
        "WHERE c.case_id=:cid",
        {"cid": case_id}
    )
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    payer_id = case["payer_id"]
    amount = float(case["amount"])
    channel = case["channel"]

    # ① Graph Check
    try:
        ego = graph_store.get_ego_graph(payer_id, max_hops=2, limit=80)
        edge_df = graph_store.get_edge_dataframe()
        feats = feature_computer.compute_features(payer_id, edge_df)
        graph_check = {
            "ego_nodes": ego["nodes"],
            "ego_edges": [
                {**e, "ts": e["ts"].isoformat() if isinstance(e["ts"], datetime) else str(e["ts"])}
                for e in ego["edges"]
            ],
            "features": feats,
            "risk_level": "HIGH" if feats["risk_score"] > 0.6 else ("MEDIUM" if feats["risk_score"] > 0.3 else "LOW"),
            "anomaly_flags": [
                f for f, v in [
                    ("RING_DETECTED", feats["ring_score"] > 0.3),
                    ("SHARED_DEVICE", feats["shared_device_links"] > 0),
                    ("HIGH_DEGREE", feats["total_degree"] > 15),
                    ("FRAUD_NEIGHBOR", feats["fraud_neighbor_count"] > 2),
                ] if v
            ]
        }
    except Exception as e:
        graph_check = {"error": str(e), "ego_nodes": [], "ego_edges": [], "features": {}}

    # ② RAG Check
    try:
        auto_query = f"What RBI policy applies to a {channel} transaction of ₹{amount:.0f} flagged for review?"
        clauses = rag.retrieve(auto_query)
        rag_text = rag.answer(auto_query)
        rag_check = {
            "auto_query": auto_query,
            "result": {
                "text": rag_text,
                "clauses": [
                    {
                        "id": c.clause_id,
                        "topic": c.topic,
                        "summary": c.summary,
                        "score": round(c.score, 3)
                    } for c in clauses
                ]
            },
            "passed_confidence_gate": len(clauses) > 0 and clauses[0].score >= rag.minimum_score
        }
    except Exception as e:
        rag_check = {"error": str(e), "auto_query": "", "result": {}, "passed_confidence_gate": False}

    # ③ DB Check
    try:
        velocity_30d = _query_one(
            "SELECT COALESCE(SUM(amount),0) as v FROM payment_event "
            "WHERE payer_id=:pid AND ts >= datetime('now','-30 days')",
            {"pid": payer_id}
        )["v"]
        avg_daily = round(float(velocity_30d) / 30, 2)
        device_count = _query_one(
            "SELECT COUNT(DISTINCT device_id) as n FROM payment_event WHERE payer_id=:pid",
            {"pid": payer_id}
        )["n"]
        failed_challenges = _query_one(
            "SELECT COUNT(*) as n FROM audit_log WHERE entity_id=:pid AND action='CHALLENGE_TIMEOUT'",
            {"pid": payer_id}
        )["n"]
        open_cases = _query_one(
            "SELECT COUNT(*) as n FROM case_record c "
            "JOIN payment_event p ON c.event_id=p.event_id "
            "WHERE p.payer_id=:pid AND c.state NOT IN ('CLOSED','DECIDED_LEGITIMATE')",
            {"pid": payer_id}
        )["n"]
        db_flags = []
        if float(velocity_30d) > 200000: db_flags.append("HIGH_VELOCITY")
        if device_count > 3: db_flags.append("MULTI_DEVICE")
        if failed_challenges > 1: db_flags.append("REPEATED_CHALLENGES")
        if open_cases > 1: db_flags.append("MULTIPLE_OPEN_CASES")
        if amount >= 50000: db_flags.append("HIGH_VALUE")
        db_check = {
            "payer_id": payer_id,
            "velocity_30d": round(float(velocity_30d), 2),
            "avg_daily_spend": avg_daily,
            "device_count": device_count,
            "failed_challenges_30d": failed_challenges,
            "open_cases": open_cases,
            "anomaly_flags": db_flags,
        }
    except Exception as e:
        db_check = {"error": str(e)}

    audit_trail = logger.get_audit_trail(case_id)

    return {
        "case": _clean(case),
        "graph_check": graph_check,
        "rag_check": rag_check,
        "db_check": db_check,
        "audit_trail": audit_trail,
    }


@app.post("/api/cases/{case_id}/decision")
def submit_decision(case_id: str, req: DecisionRequest):
    """Submit analyst or supervisor decision on a case."""
    case = _query_one("SELECT * FROM case_record WHERE case_id=:cid", {"cid": case_id})
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    # Validate clause
    known_clauses = {c["id"] for c in rag.clauses}
    if req.clause_id not in known_clauses:
        raise HTTPException(status_code=400, detail=f"Unknown clause ID: {req.clause_id}")

    session = db.get_session()
    try:
        session.add(OutcomeRecord(
            case_id=case_id,
            decision_id=case["decision_id"],
            analyst_decision=req.outcome,
            reason_code=req.reason,
            clause_ids_json=json.dumps([req.clause_id]),
            simulated_flag="SIMULATED"
        ))
        # Update case state
        new_state = "DECIDED_FRAUD" if req.outcome in ["CONFIRM_FRAUD", "ATTEMPTED_FRAUD"] else "DECIDED_LEGITIMATE"
        if case["requires_supervisor"] and new_state == "DECIDED_LEGITIMATE" and req.role != "SUPERVISOR":
            new_state = "PENDING_SUPERVISOR"
        session.execute(
            text("UPDATE case_record SET state=:s, updated_at=datetime('now') WHERE case_id=:cid"),
            {"s": new_state, "cid": case_id}
        )
        session.commit()
    finally:
        session.close()

    logger.log("CASE", case_id, "ANALYST_DECISION", {
        "outcome": req.outcome,
        "reason": req.reason,
        "clause_id": req.clause_id,
        "role": req.role,
        "simulated": True
    })
    return {"status": "ok", "new_state": new_state}


@app.post("/api/cases/{case_id}/supervise")
def supervise_case(case_id: str, req: SuperviseRequest):
    """Supervisor approval or escalation gate."""
    case = _query_one("SELECT * FROM case_record WHERE case_id=:cid", {"cid": case_id})
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    new_state = "DECIDED_LEGITIMATE" if req.approved else "DECIDED_FRAUD"
    session = db.get_session()
    try:
        session.execute(
            text("UPDATE case_record SET state=:s, supervisor_approved=:app, updated_at=datetime('now') WHERE case_id=:cid"),
            {"s": new_state, "app": req.approved, "cid": case_id}
        )
        session.commit()
    finally:
        session.close()

    logger.log("CASE", case_id, "SUPERVISOR_DECISION", {
        "approved": req.approved,
        "note": req.note,
        "simulated": True
    })
    return {"status": "ok", "new_state": new_state}


@app.get("/api/graph/full")
def get_full_graph(limit: int = 500):
    """Returns sampled list of nodes and edges for full graph view."""
    edges = graph_store.get_all_edges(limit=limit)
    edge_df = graph_store.get_edge_dataframe()
    all_accounts = set()
    for e in edges:
        all_accounts.add(e["src_account"])
        all_accounts.add(e["dst_account"])

    nodes = []
    for acc in all_accounts:
        feats = feature_computer.compute_features(acc, edge_df)
        risk = feats["risk_score"]
        nodes.append({
            "id": acc,
            "risk_score": risk,
            "degree": feats["total_degree"],
            "risk_level": "HIGH" if risk > 0.6 else ("MEDIUM" if risk > 0.3 else "LOW"),
            "in_ring": feats["ring_score"] > 0.3
        })
    return {
        "nodes": nodes,
        "edges": [
            {**e, "ts": e["ts"].isoformat() if isinstance(e["ts"], datetime) else str(e["ts"])}
            for e in edges
        ]
    }


@app.get("/api/graph/account/{account_id}")
@app.get("/api/graph/{account_id}")
def get_account_graph(account_id: str, max_hops: int = 2, limit: int = 80):
    """Ego graph centered on an account."""
    ego = graph_store.get_ego_graph(account_id, max_hops=max_hops, limit=limit)
    edge_df = graph_store.get_edge_dataframe()
    feats = feature_computer.compute_features(account_id, edge_df)
    return {
        "nodes": ego["nodes"],
        "edges": [
            {**e, "ts": e["ts"].isoformat() if isinstance(e["ts"], datetime) else str(e["ts"])}
            for e in ego["edges"]
        ],
        "features": feats
    }


@app.get("/api/accounts")
def list_accounts(search: str | None = None, page: int = 1, limit: int = 20):
    """List accounts with aggregate risk and transactional features."""
    where = ""
    params = {}
    if search:
        where = "WHERE payer_id LIKE :q"
        params["q"] = f"%{search}%"

    query = f"""
        SELECT 
            payer_id as account_id,
            COUNT(*) as tx_count,
            ROUND(SUM(amount), 2) as total_amount,
            ROUND(AVG(amount), 2) as avg_amount,
            COUNT(DISTINCT device_id) as device_count
        FROM payment_event
        {where}
        GROUP BY payer_id
        ORDER BY total_amount DESC
    """
    all_rows = _query_all(query, params)
    total = len(all_rows)

    offset = (page - 1) * limit
    page_rows = all_rows[offset:offset + limit]

    edge_df = graph_store.get_edge_dataframe()
    accounts = []
    for r in page_rows:
        acc_id = r["account_id"]
        feats = feature_computer.compute_features(acc_id, edge_df)
        risk = feats["risk_score"]
        accounts.append({
            **r,
            "risk_score": risk,
            "risk_level": "HIGH" if risk > 0.6 else ("MEDIUM" if risk > 0.3 else "LOW"),
            "ring_score": feats["ring_score"]
        })
    return {"accounts": accounts, "total": total, "page": page, "limit": limit}


@app.get("/api/accounts/{account_id}")
def get_account_detail(account_id: str):
    """Full detail of an account including transactions, audit logs, and cases."""
    account_stats = _query_one("""
        SELECT 
            payer_id as account_id,
            COUNT(*) as tx_count,
            ROUND(SUM(amount), 2) as total_amount,
            ROUND(AVG(amount), 2) as avg_amount,
            COUNT(DISTINCT device_id) as device_count
        FROM payment_event
        WHERE payer_id = :aid
        GROUP BY payer_id
    """, {"aid": account_id})
    if not account_stats:
        account_stats = {
            "account_id": account_id,
            "tx_count": 0,
            "total_amount": 0.0,
            "avg_amount": 0.0,
            "device_count": 0
        }

    edge_df = graph_store.get_edge_dataframe()
    feats = feature_computer.compute_features(account_id, edge_df)
    risk_level = "HIGH" if feats["risk_score"] > 0.6 else ("MEDIUM" if feats["risk_score"] > 0.3 else "LOW")

    history = _query_all("""
        SELECT event_id, ts, amount, payer_id, payee_id, channel, device_id, label
        FROM payment_event
        WHERE payer_id = :aid OR payee_id = :aid
        ORDER BY ts DESC LIMIT 50
    """, {"aid": account_id})

    cases = _query_all("""
        SELECT c.*, p.payer_id, p.payee_id, p.channel, p.amount as event_amount
        FROM case_record c
        JOIN payment_event p ON c.event_id=p.event_id
        WHERE p.payer_id = :aid
        ORDER BY c.created_at DESC
    """, {"aid": account_id})

    trail = logger.get_audit_trail(account_id)

    return {
        "account": account_stats,
        "graph_features": feats,
        "risk_level": risk_level,
        "transaction_history": [_clean(tx) for tx in history],
        "cases": [_clean(c) for c in cases],
        "audit_trail": trail
    }


@app.get("/api/audit/{entity_id}")
def get_audit(entity_id: str):
    """Audit trail for a single entity (account or case)."""
    trail = logger.get_audit_trail(entity_id)
    return {
        "entity_id": entity_id,
        "events": trail,
        "count": len(trail)
    }


@app.get("/api/audit")
def list_recent_audit(limit: int = 50, action: str | None = None):
    """Recent system-wide audit logs."""
    where = ""
    params = {"lim": limit}
    if action:
        where = "WHERE action = :action"
        params["action"] = action
    rows = _query_all(
        f"SELECT * FROM audit_log {where} ORDER BY timestamp DESC LIMIT :lim",
        params
    )
    return {
        "events": [
            {
                "log_id": r["log_id"],
                "entity_type": r["entity_type"],
                "entity_id": r["entity_id"],
                "action": r["action"],
                "details": json.loads(r["details_json"]) if r["details_json"] else {},
                "model_version": r["model_version"],
                "timestamp": r["timestamp"].isoformat() if isinstance(r["timestamp"], datetime) else str(r["timestamp"])
            }
            for r in rows
        ],
        "count": len(rows)
    }


@app.post("/api/rag/query")
def rag_query(req: RAGRequest):
    """Grounded policy retrieval endpoint, with backward-compatible citations."""
    retrieval = rag.query(req.question)
    clauses = retrieval["clauses"]
    answer_text = retrieval["answer"]
    clause_payload = [
        {
            "id": clause.clause_id,
            "topic": clause.topic,
            "summary": clause.summary,
            "paragraph": clause.paragraph,
            "source": clause.source,
            "verified": clause.verified,
            "score": clause.score,
        }
        for clause in clauses
    ]
    return {
        "question": req.question,
        "answer": answer_text,
        "clauses": clause_payload,
        "pipeline": retrieval["pipeline"],
        "result": {
            "text": answer_text,
            "clauses": clause_payload,
            "pipeline": retrieval["pipeline"],
        }
    }


@app.post("/api/seed")
def trigger_seed():
    """Trigger DB re-seeding."""
    try:
        from app.seed_data import seed_all
    except ModuleNotFoundError:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "seed_data", Path(__file__).resolve().parent / "seed_data.py"
        )
        _mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_mod)
        seed_all = _mod.seed_all
    seed_all(db, graph_store)
    return {"status": "ok", "message": "Database seeded successfully"}


@app.websocket("/ws/live-feed")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
