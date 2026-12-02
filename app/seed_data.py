"""
FraudSense demo data seeder.
Seeds SQLite with realistic simulated accounts, payment events, graph edges,
cases, and rich audit logs (challenge events, customer interactions, etc.).
Idempotent: skips seeding if data already exists.

Run: python app/seed_data.py
Or call: from app.seed_data import seed_all; seed_all()
"""
from __future__ import annotations

import json
import random
import sys
import uuid
from datetime import datetime, timedelta, UTC
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sqlalchemy import text
from fraudsense.audit.log import (
    AuditLogger, DatabaseManager,
    PaymentEventRecord, DecisionRecord, CaseRecord,
    InteractionRecord, OutcomeRecord, AuditLogRecord
)
from fraudsense.graph.store import GraphStore


CHANNELS = ["UPI", "NEFT", "RTGS", "IMPS", "CARD_POS", "CARD_ONLINE"]
DEVICES = [f"DEV_{i:04d}" for i in range(1, 31)]
ACC_COUNT = 50
ACCOUNTS = [f"ACC_{i:03d}" for i in range(1, ACC_COUNT + 1)]
FRAUD_RING = ["ACC_010", "ACC_011", "ACC_012", "ACC_013", "ACC_014"]
FRAUD_RING_DEVICE = "DEV_0099"  # Shared device for the ring

# Account risk profiles
ACCOUNT_PROFILES = {}
for acc in ACCOUNTS:
    if acc in FRAUD_RING:
        ACCOUNT_PROFILES[acc] = {"risk": "HIGH", "avg_amount": 75000, "fraud_score": 0.8}
    elif int(acc.split("_")[1]) % 7 == 0:
        ACCOUNT_PROFILES[acc] = {"risk": "MEDIUM", "avg_amount": 25000, "fraud_score": 0.4}
    else:
        ACCOUNT_PROFILES[acc] = {"risk": "LOW", "avg_amount": 8000, "fraud_score": 0.1}


def _rnd_ts(base: datetime, days_back: int = 30) -> datetime:
    offset_seconds = random.randint(0, days_back * 86400)
    return base - timedelta(seconds=offset_seconds)


def seed_all(db_manager: DatabaseManager | None = None, graph_store: GraphStore | None = None):
    """Main seeder. Idempotent."""
    db = db_manager or DatabaseManager()
    gs = graph_store or GraphStore(db)
    logger = AuditLogger(db)
    now = datetime.now(UTC)
    base = now

    # Check if already seeded
    session = db.get_session()
    try:
        count = session.execute(text("SELECT COUNT(*) FROM payment_event")).scalar()
        if count and count > 100:
            print(f"[seed] Already seeded ({count} events). Skipping.")
            return
    finally:
        session.close()

    print("[seed] Seeding FraudSense database...")
    random.seed(42)

    # === 1. Payment Events + Graph Edges ===
    events = []
    for i in range(300):
        payer = random.choice(ACCOUNTS)
        payee = random.choice([a for a in ACCOUNTS if a != payer])
        profile = ACCOUNT_PROFILES[payer]
        amount = round(random.gauss(profile["avg_amount"], profile["avg_amount"] * 0.4), 2)
        amount = max(100.0, abs(amount))
        channel = random.choice(CHANNELS)
        device = FRAUD_RING_DEVICE if payer in FRAUD_RING else random.choice(DEVICES)
        ts = _rnd_ts(base)
        event_id = f"EVT_{uuid.uuid4().hex[:12].upper()}"
        label = 1 if (payer in FRAUD_RING and random.random() < 0.6) else 0
        events.append({
            "event_id": event_id, "ts": ts, "amount": amount,
            "payer_id": payer, "payee_id": payee,
            "channel": channel, "device_id": device,
            "label": label
        })

    session = db.get_session()
    try:
        for e in events:
            session.add(PaymentEventRecord(
                event_id=e["event_id"], ts=e["ts"], amount=e["amount"],
                payer_id=e["payer_id"], payee_id=e["payee_id"],
                channel=e["channel"], device_id=e["device_id"],
                label=e["label"],
                meta_json=json.dumps({"simulated": True})
            ))
        session.commit()
        print(f"[seed] Inserted {len(events)} payment events.")
    finally:
        session.close()

    # === 2. Graph Edges ===
    edge_count = 0
    for e in events:
        gs.add_edge(e["payer_id"], e["payee_id"], e["ts"], e["amount"], e["event_id"], "PAYMENT", "synthetic")
        edge_count += 1

    # Fraud ring: shared device edges
    for i, acc in enumerate(FRAUD_RING):
        for j, acc2 in enumerate(FRAUD_RING):
            if i < j:
                ts = _rnd_ts(base, 7)
                eid = f"EVT_SD_{acc}_{acc2}"
                gs.add_edge(acc, acc2, ts, 0.0, eid, "SHARED_DEVICE", "synthetic")
                gs.add_edge(acc2, acc, ts, 0.0, eid, "SHARED_DEVICE", "synthetic")
                edge_count += 2

    # Repeat counterparty edges for ring
    for acc in FRAUD_RING:
        other = random.choice([a for a in ACCOUNTS if a not in FRAUD_RING])
        ts = _rnd_ts(base, 14)
        gs.add_edge(acc, other, ts, round(random.uniform(5000, 50000), 2), f"EVT_RC_{acc}", "REPEAT_COUNTERPARTY", "synthetic")
        edge_count += 1

    print(f"[seed] Inserted {edge_count} graph edges.")

    # === 3. Decisions + Cases ===
    case_states = [
        "OPENED", "OPENED", "OPENED",
        "ENRICHED", "ASSIGNED", "ASSIGNED",
        "PENDING_SUPERVISOR", "PENDING_SUPERVISOR",
        "DECIDED_FRAUD", "DECIDED_FRAUD",
        "DECIDED_LEGITIMATE", "CLOSED", "CLOSED",
    ]

    fraud_events = [e for e in events if e["label"] == 1][:25]
    if len(fraud_events) < 13:
        fraud_events = random.sample(events, 13)

    analysts = ["analyst_priya", "analyst_rahul", "analyst_sneha"]
    clause_ids = ["MD-3.4.2", "MD-3.1.1", "FS-RULE-07"]

    session = db.get_session()
    case_records = []
    try:
        for idx, e in enumerate(fraud_events[:13]):
            decision_id = f"DEC_{uuid.uuid4().hex[:12].upper()}"
            action = random.choice(["HOLD_FOR_REVIEW", "CHALLENGE"])
            session.add(DecisionRecord(
                decision_id=decision_id, event_id=e["event_id"],
                action=action, reason="Anomalous transaction pattern detected",
                policy_clauses_json=json.dumps(random.sample(clause_ids, 2)),
                is_fail_safe=False, was_overridden=e["amount"] >= 50000
            ))

            case_id = f"CASE_{uuid.uuid4().hex[:10].upper()}"
            state = case_states[idx % len(case_states)]
            requires_supervisor = e["amount"] >= 50000
            analyst = random.choice(analysts) if state not in ["OPENED", "ENRICHED"] else None
            case_records.append({
                "case_id": case_id, "event_id": e["event_id"],
                "decision_id": decision_id, "state": state,
                "amount": e["amount"], "analyst": analyst,
                "requires_supervisor": requires_supervisor,
                "payer_id": e["payer_id"], "channel": e["channel"]
            })
            session.add(CaseRecord(
                case_id=case_id, event_id=e["event_id"],
                decision_id=decision_id, state=state,
                amount=e["amount"], assigned_analyst=analyst,
                requires_supervisor=requires_supervisor,
                supervisor_approved=(state in ["DECIDED_LEGITIMATE", "CLOSED"] and requires_supervisor),
                created_at=_rnd_ts(base, 7),
                updated_at=_rnd_ts(base, 2)
            ))
        session.commit()
        print(f"[seed] Inserted {len(case_records)} cases.")
    finally:
        session.close()

    # === 4. Rich Audit Logs (customer interaction events) ===
    session = db.get_session()
    try:
        for cr in case_records:
            case_ts = _rnd_ts(base, 5)
            # Log case open
            session.add(AuditLogRecord(
                entity_type="CASE", entity_id=cr["case_id"],
                action="CASE_OPENED",
                details_json=json.dumps({
                    "event_id": cr["event_id"], "amount": cr["amount"],
                    "channel": cr["channel"], "payer_id": cr["payer_id"],
                    "simulated": True
                }),
                model_version="v1.0.0",
                timestamp=case_ts
            ))
            # Challenge sent
            if cr["state"] != "OPENED":
                session.add(AuditLogRecord(
                    entity_type="CASE", entity_id=cr["case_id"],
                    action="CHALLENGE_SENT",
                    details_json=json.dumps({
                        "channel_type": "SMS", "template_id": "TPL_CHALLENGE_001",
                        "payer_id": cr["payer_id"], "simulated": True
                    }),
                    model_version="v1.0.0",
                    timestamp=case_ts + timedelta(seconds=30)
                ))
                # Customer response
                response = random.choice(["CUSTOMER_CONFIRMED", "CUSTOMER_DENIED", "CHALLENGE_TIMEOUT"])
                session.add(AuditLogRecord(
                    entity_type="CASE", entity_id=cr["case_id"],
                    action=response,
                    details_json=json.dumps({
                        "response_delay_seconds": random.randint(30, 310),
                        "channel_type": "SMS", "payer_id": cr["payer_id"],
                        "simulated": True
                    }),
                    model_version="v1.0.0",
                    timestamp=case_ts + timedelta(seconds=random.randint(60, 320))
                ))
            # Analyst assigned
            if cr["analyst"]:
                session.add(AuditLogRecord(
                    entity_type="CASE", entity_id=cr["case_id"],
                    action="ANALYST_ASSIGNED",
                    details_json=json.dumps({
                        "analyst_id": cr["analyst"],
                        "assignment_reason": "Auto-routed by workload balancer",
                        "simulated": True
                    }),
                    model_version="v1.0.0",
                    timestamp=case_ts + timedelta(minutes=random.randint(5, 30))
                ))
            # Supervisor escalation
            if cr["requires_supervisor"]:
                session.add(AuditLogRecord(
                    entity_type="CASE", entity_id=cr["case_id"],
                    action="SUPERVISOR_ESCALATED",
                    details_json=json.dumps({
                        "amount": cr["amount"],
                        "threshold": 50000,
                        "clause": "FS-RULE-SUP-01",
                        "simulated": True
                    }),
                    model_version="v1.0.0",
                    timestamp=case_ts + timedelta(minutes=random.randint(30, 120))
                ))
            # Policy retrieval
            session.add(AuditLogRecord(
                entity_type="CASE", entity_id=cr["case_id"],
                action="POLICY_RETRIEVED",
                details_json=json.dumps({
                    "query": f"{cr['channel']} transaction of ₹{cr['amount']:.0f}",
                    "top_clause": random.choice(clause_ids),
                    "confidence": round(random.uniform(0.55, 0.95), 3),
                    "simulated": True
                }),
                model_version="v1.0.0",
                timestamp=case_ts + timedelta(minutes=random.randint(2, 10))
            ))
            # Also log to account audit trail
            session.add(AuditLogRecord(
                entity_type="ACCOUNT", entity_id=cr["payer_id"],
                action="CASE_OPENED",
                details_json=json.dumps({"case_id": cr["case_id"], "amount": cr["amount"]}),
                model_version="v1.0.0",
                timestamp=case_ts
            ))

        # Payment events audit trail
        for e in random.sample(events, min(50, len(events))):
            session.add(AuditLogRecord(
                entity_type="ACCOUNT", entity_id=e["payer_id"],
                action="PAYMENT_SCORED",
                details_json=json.dumps({
                    "event_id": e["event_id"], "amount": e["amount"],
                    "channel": e["channel"], "device_id": e["device_id"],
                    "p_fraud": round(ACCOUNT_PROFILES[e["payer_id"]]["fraud_score"] + random.gauss(0, 0.1), 3)
                }),
                model_version="v1.0.0",
                timestamp=e["ts"]
            ))

        session.commit()
        print("[seed] Inserted rich audit logs.")
    finally:
        session.close()

    print("[seed] Done! Database seeded successfully.")


if __name__ == "__main__":
    seed_all()
