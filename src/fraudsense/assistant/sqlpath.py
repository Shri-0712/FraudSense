"""
Structured-data path: schema linking -> SQL generation -> validation -> read-only execution.

SQL is generated from slots parsed out of the question (entity, filters, aggregate, ordering,
limit), never by string-pasting user text: every value is a bound parameter. The validator
then enforces a single read-only SELECT over allowlisted tables with a LIMIT, compiles it
with EXPLAIN, and runs it on a read-only connection with a time budget.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_TABLES = {"payment_event", "score_record", "decision_record", "case_record", "pattern_instance",
                  "account_profile", "audit_log", "transaction_pattern"}

# table -> (description, {column: description})
SCHEMA = {
    "payment_event": ("payments / transactions", {"event_id": "payment id (TX…)", "ts": "time", "payer_id": "payer account",
                      "payee_id": "payee account", "amount": "amount in INR", "channel": "payment format (ACH, Wire …)",
                      "currency": "currency", "label": "ground truth (1 = laundering)", "pattern_type": "ground-truth pattern",
                      "split": "data split (test = 9-10 Sept)"}),
    "score_record": ("model scores", {"p_fraud": "calibrated risk", "risk_band": "HIGH / ELEVATED / LOW", "p_gat": "GAT risk",
                     "p_gbdt": "tree-model risk"}),
    "decision_record": ("router decisions", {"action": "ALLOW / CHALLENGE / HOLD_FOR_REVIEW", "reason": "decision reason"}),
    "case_record": ("cases opened for held payments", {"case_id": "case id", "state": "case state", "amount": "held amount",
                    "requires_supervisor": "≥ ₹50,000 release gate", "created_at": "opened at"}),
    "pattern_instance": ("detected money-movement patterns", {"pattern_type": "CYCLE, FAN_IN …", "center_account": "central account",
                         "n_accounts": "accounts", "n_edges": "payments", "total_amount_inr": "total amount", "max_risk": "highest risk"}),
    "account_profile": ("accounts", {"account_id": "bank-account id", "entity_name": "entity", "bank_name": "bank",
                        "held_count": "payments held", "max_risk": "highest payment risk", "tx_out": "payments sent",
                        "tx_in": "payments received"}),
}

ACTION_WORDS = {"HOLD_FOR_REVIEW": r"\bheld\b|\bhold(s|ing)?\b", "CHALLENGE": r"challeng", "ALLOW": r"\ballow(ed|s)?\b"}
STATE_WORDS = [("PENDING_SUPERVISOR", r"pending supervisor|awaiting supervisor|supervisor (queue|approval|review)|approval queue"),
               ("DECIDED_FRAUD", r"(decided|confirmed) (as )?(fraud|laundering)|confirmed fraud"),
               ("DECIDED_LEGITIMATE", r"(decided|released) (as )?legit|false positive|released"),
               ("ASSIGNED", r"need(s)? (more )?info|assigned"),
               ("OPENED", r"\bopen(ed)?\b|unreviewed|new cases")]
PATTERN_WORDS = {"CYCLE": r"cycle|ring", "FAN_OUT": r"fan[- ]?out|dispersal", "FAN_IN": r"fan[- ]?in|collection",
                 "SCATTER_GATHER": r"scatter[- ]?gather", "GATHER_SCATTER": r"gather[- ]?scatter",
                 "LAYERING_CHAIN": r"layering|chain", "BURST": r"burst|spike", "RAPID_PASS_THROUGH": r"pass[- ]?through"}
FORMATS = ["ACH", "Bitcoin", "Cash", "Cheque", "Credit Card", "Reinvestment", "Wire"]
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "fifteen": 15, "twenty": 20, "fifty": 50, "hundred": 100}

TX_RE = re.compile(r"\b(TX\d{7}|LIVE\d{5})\b", re.I)
CASE_RE = re.compile(r"\bCASE-[A-Z0-9]+\b", re.I)
ACC_RE = re.compile(r"\b\d{1,6}-[0-9A-F]{8,10}\b", re.I)


@dataclass
class Plan:
    entity: str = "payments"
    op: str = "list"                     # list | count | sum | avg | group | lookup
    filters: list[tuple[str, str, object, str]] = field(default_factory=list)   # (sql, param, value, human)
    order: str = "risk"
    limit: int = 10
    group_by: str | None = None
    lookup_id: str | None = None
    linked: list[str] = field(default_factory=list)


class SQLError(ValueError):
    pass


def _amount(text: str) -> float | None:
    m = re.search(r"(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d+)?)\s*(crore|cr|lakh|lac|l|k|thousand)?\b", text, re.I)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    return v * {"crore": 1e7, "cr": 1e7, "lakh": 1e5, "lac": 1e5, "l": 1e5, "k": 1e3, "thousand": 1e3}.get(unit, 1)


def link_schema(q: str) -> list[str]:
    ql = q.lower()
    linked = []
    syn = {"payment_event": r"payment|transaction|transfer|tx\b|amount|format|ach|wire", "case_record": r"\bcase",
           "pattern_instance": r"pattern|ring|cycle|fan|burst|scatter|gather|layering|pass[- ]?through",
           "account_profile": r"account|entity|bank|customer|mule", "decision_record": r"held|hold|challeng|allow|decision|route",
           "score_record": r"risk|score|probab|high-risk|risky"}
    for t, rx in syn.items():
        if re.search(rx, ql):
            linked.append(t)
    return linked


def plan(q: str) -> Plan:
    ql = q.lower()
    p = Plan(linked=link_schema(q))
    if m := TX_RE.search(q):
        return Plan(entity="payment", op="lookup", lookup_id=m.group(1).upper(), linked=["payment_event", "score_record", "decision_record"])
    if m := CASE_RE.search(q):
        return Plan(entity="case", op="lookup", lookup_id=m.group(0).upper(), linked=["case_record", "payment_event"])
    acc = ACC_RE.search(q)
    if acc and not re.search(r"counterpart|payees?|payers?|sent to|received from|transactions? of|payments? of", ql):
        return Plan(entity="account", op="lookup", lookup_id=acc.group(0).upper(), linked=["account_profile"])

    if re.search(r"\bcases?\b|queue", ql):
        p.entity = "cases"
    elif re.search(r"pattern|rings?\b|cycles?\b|fan[- ]?(in|out)|burst|scatter|gather|layering|pass[- ]?through", ql) and not re.search(r"payments?|transactions?", ql):
        p.entity = "patterns"
    elif re.search(r"\baccounts?\b|entities|mules?\b", ql) and not re.search(r"payments? (from|to|of)|transactions? (from|to|of)", ql):
        p.entity = "accounts"
    if acc:
        p.entity = "payments"

    if re.search(r"how many|number of|count|how much of", ql):
        p.op = "count"
    if re.search(r"total (amount|value)|sum of|how much money|total of", ql):
        p.op = "sum"
    if re.search(r"average|mean", ql):
        p.op = "avg"
    if re.search(r"\b(by|per|each|breakdown|split by|distribution)\b\s*(state|status|format|channel|type|pattern|action|route|decision|band)?", ql) and re.search(r"breakdown|distribution|\bper\b|\bby (state|status|format|channel|type|pattern|action|route|decision|risk band)|each (state|format|type|action)", ql):
        p.op = "group"
        p.group_by = ("state" if re.search(r"state|status", ql) else "pattern" if re.search(r"type|pattern", ql)
                      else "format" if re.search(r"format|channel", ql) else "band" if "band" in ql else "action")

    n = re.search(r"\b(top|first|last|latest|recent|largest|biggest|highest|riskiest)\s+(\d+|" + "|".join(NUM_WORDS) + r")\b", ql)
    if n:
        p.limit = min(50, int(n.group(2)) if n.group(2).isdigit() else NUM_WORDS[n.group(2)])
    if re.search(r"largest|biggest|highest amount|most money|by amount", ql):
        p.order = "amount"
    elif re.search(r"latest|recent|newest|last", ql):
        p.order = "time"
    elif re.search(r"most held|most holds", ql):
        p.order = "held"

    F = p.filters
    if p.entity in ("payments", "cases", "accounts"):
        for act, rx in ACTION_WORDS.items():
            if re.search(rx, ql) and p.entity == "payments":
                F.append(("d.action = :act", "act", act, f"route = {act}"))
                break
    if p.entity == "cases":
        for st, rx in STATE_WORDS:
            if re.search(rx, ql):
                F.append(("c.state = :st", "st", st, f"state = {st}"))
                break
        if re.search(r"supervisor gate|need(s)? supervisor|high[- ]value", ql) and not any(f[1] == "st" for f in F):
            F.append(("c.requires_supervisor = 1", "", None, "≥ ₹50,000 (supervisor gate)"))
    for pt, rx in PATTERN_WORDS.items():
        if re.search(rx, ql) and p.entity in ("patterns", "payments", "cases"):
            if p.entity == "patterns":
                F.append(("pattern_type = :pt", "pt", pt, f"type = {pt}"))
            else:
                alias = "p" if p.entity == "payments" else "c"
                F.append((f"{alias}.event_id IN (SELECT tp.event_id FROM transaction_pattern tp JOIN pattern_instance pi ON pi.pattern_id = tp.pattern_id WHERE pi.pattern_type = :pt)",
                          "pt", pt, f"in a {pt} pattern"))
            break
    for fmt in FORMATS:
        if re.search(rf"\b{re.escape(fmt.lower())}\b", ql) and p.entity in ("payments", "cases"):
            F.append(("p.channel = :fmt", "fmt", fmt, f"format = {fmt}"))
            break
    m = re.search(r"(above|over|more than|greater than|at least|>=?|exceeding|below|under|less than|<=?)\s*((?:₹|rs\.?|inr)?\s*[\d,.]+\s*(?:crore|cr|lakh|lac|k|thousand)?)", ql)
    if m and (v := _amount(m.group(2))) is not None and p.entity in ("payments", "cases", "patterns"):
        op = "<" if re.match(r"below|under|less|<", m.group(1)) else ">="
        col = {"payments": "p.amount", "cases": "c.amount", "patterns": "total_amount_inr"}[p.entity]
        F.append((f"{col} {op} :amt", "amt", v, f"amount {op} ₹{v:,.0f}"))
    m = re.search(r"risk (?:above|over|of at least|>=?|greater than)\s*(\d+(?:\.\d+)?)\s*(%)?", ql)
    if m and p.entity in ("payments", "cases", "patterns", "accounts"):
        v = float(m.group(1)) / (100 if m.group(2) or float(m.group(1)) > 1 else 1)
        col = {"payments": "s.p_fraud", "cases": "s.p_fraud", "patterns": "max_risk", "accounts": "max_risk"}[p.entity]
        F.append((f"{col} >= :risk", "risk", v, f"risk ≥ {v:.0%}"))
    if p.entity == "payments" and re.search(r"(actual|confirmed|true|real|labell?ed) (laundering|fraud)|ground truth", ql):
        F.append(("p.label = 1", "", None, "ground truth = laundering"))
    if acc and p.entity == "payments":
        F.append(("(p.payer_id = :acc OR p.payee_id = :acc)", "acc", acc.group(0).upper(), f"involving {acc.group(0).upper()}"))
        if re.search(r"counterpart|payees?|payers?|sent to|received from", ql):
            p.op = "counterparties"
    if p.entity == "payments" and not any(f[1] in ("act", "acc") for f in F) and re.search(r"risk|flag|suspicious|scored", ql):
        F.append(("s.p_fraud IS NOT NULL", "", None, "scored"))
    return p


PAY_FROM = ("FROM payment_event p LEFT JOIN score_record s ON s.event_id = p.event_id "
            "LEFT JOIN decision_record d ON d.event_id = p.event_id")
CASE_FROM = ("FROM case_record c JOIN payment_event p ON p.event_id = c.event_id "
             "LEFT JOIN score_record s ON s.event_id = c.event_id")


def generate_sql(p: Plan) -> tuple[str, dict, str]:
    """Returns (sql, params, human-readable description)."""
    params = {f[1]: f[2] for f in p.filters if f[1]}
    where = " AND ".join(f[0] for f in p.filters) or "1=1"
    human = ", ".join(f[3] for f in p.filters)
    lim = int(p.limit)
    if p.op == "lookup":
        if p.entity == "payment":
            return (f"SELECT p.event_id, p.ts, p.payer_id, p.payee_id, p.amount, p.channel, p.currency, s.p_fraud, s.risk_band, "
                    f"d.action, d.reason, p.label {PAY_FROM} WHERE p.event_id = :id LIMIT 1", {"id": p.lookup_id}, f"payment {p.lookup_id}")
        if p.entity == "case":
            return (f"SELECT c.case_id, c.state, c.amount, c.requires_supervisor, c.created_at, c.event_id, p.payer_id, p.payee_id, "
                    f"p.channel, s.p_fraud {CASE_FROM} WHERE c.case_id = :id LIMIT 1", {"id": p.lookup_id}, f"case {p.lookup_id}")
        return ("SELECT account_id, entity_name, bank_name, tx_out, tx_in, total_out_inr, total_in_inr, distinct_payees, "
                "distinct_payers, max_risk, held_count, challenged_count FROM account_profile WHERE account_id = :id LIMIT 1",
                {"id": p.lookup_id}, f"account {p.lookup_id}")
    if p.entity == "patterns":
        if p.op in ("count", "group") and not any(f[1] == "pt" for f in p.filters):
            return (f"SELECT pattern_type, COUNT(*) AS n FROM pattern_instance WHERE {where} GROUP BY pattern_type ORDER BY n DESC LIMIT 20",
                    params, human or "all patterns, by type")
        if p.op == "count":
            return f"SELECT COUNT(*) AS n FROM pattern_instance WHERE {where} LIMIT 1", params, human
        order = {"amount": "total_amount_inr DESC", "time": "last_ts DESC"}.get(p.order, "max_risk DESC")
        return (f"SELECT pattern_id, pattern_type, center_account, n_accounts, n_edges, total_amount_inr, max_risk, summary "
                f"FROM pattern_instance WHERE {where} ORDER BY {order} LIMIT {lim}", params, human or "all patterns")
    if p.entity == "accounts":
        if p.op == "count":
            return f"SELECT COUNT(*) AS n FROM account_profile WHERE {where.replace('s.p_fraud', 'max_risk')} LIMIT 1", params, human
        order = {"held": "held_count DESC", "amount": "(total_out_inr + total_in_inr) DESC"}.get(p.order, "max_risk DESC, held_count DESC")
        return (f"SELECT account_id, entity_name, bank_name, held_count, challenged_count, tx_out, tx_in, max_risk "
                f"FROM account_profile WHERE {where} ORDER BY {order} LIMIT {lim}", params, human or "all accounts")
    if p.entity == "cases":
        if p.op == "group":
            return f"SELECT c.state, COUNT(*) AS n {CASE_FROM} WHERE {where} GROUP BY c.state ORDER BY n DESC LIMIT 20", params, human or "all cases"
        if p.op in ("count", "sum", "avg"):
            agg = {"count": "COUNT(*)", "sum": "SUM(c.amount)", "avg": "AVG(c.amount)"}[p.op]
            return f"SELECT {agg} AS value, COUNT(*) AS n {CASE_FROM} WHERE {where} LIMIT 1", params, human or "all cases"
        order = {"amount": "c.amount DESC", "time": "c.created_at DESC"}.get(p.order, "s.p_fraud DESC")
        return (f"SELECT c.case_id, c.state, c.amount, p.channel, s.p_fraud, c.requires_supervisor, c.created_at {CASE_FROM} "
                f"WHERE {where} ORDER BY {order} LIMIT {lim}", params, human or "all cases")
    # payments
    if p.op == "counterparties":
        return (f"SELECT CASE WHEN p.payer_id = :acc THEN p.payee_id ELSE p.payer_id END AS counterparty, "
                f"SUM(CASE WHEN p.payer_id = :acc THEN 1 ELSE 0 END) AS sent_to, SUM(CASE WHEN p.payee_id = :acc THEN 1 ELSE 0 END) AS received_from, "
                f"SUM(p.amount) AS total_inr {PAY_FROM} WHERE {where} GROUP BY counterparty ORDER BY COUNT(*) DESC LIMIT {lim}", params, human)
    if p.op == "group":
        col = {"format": "p.channel", "band": "s.risk_band", "pattern": "p.pattern_type"}.get(p.group_by, "d.action")
        return f"SELECT {col} AS grp, COUNT(*) AS n {PAY_FROM} WHERE {where} AND {col} IS NOT NULL GROUP BY grp ORDER BY n DESC LIMIT 20", params, human or "scored payments"
    if p.op in ("count", "sum", "avg"):
        agg = {"count": "COUNT(*)", "sum": "SUM(p.amount)", "avg": "AVG(p.amount)"}[p.op]
        return f"SELECT {agg} AS value, COUNT(*) AS n {PAY_FROM} WHERE {where} LIMIT 1", params, human or "all payments in the database"
    order = {"amount": "p.amount DESC", "time": "p.ts DESC"}.get(p.order, "s.p_fraud DESC")
    if p.order == "risk" and "s.p_fraud" not in where:
        where += " AND s.p_fraud IS NOT NULL"
    return (f"SELECT p.event_id, p.ts, p.payer_id, p.payee_id, p.amount, p.channel, s.p_fraud, d.action {PAY_FROM} "
            f"WHERE {where} ORDER BY {order} LIMIT {lim}", params, human or "scored payments")


_FORBIDDEN = re.compile(r"\b(attach|detach|pragma|insert|update|delete|drop|alter|create|replace|vacuum|reindex|grant|"
                        r"revoke|begin|commit|rollback|savepoint|load_extension)\b|--|/\*|;", re.I)


def validate(sql: str) -> list[str]:
    checks = []
    if not re.match(r"^\s*SELECT\b", sql, re.I):
        raise SQLError("Only SELECT statements are allowed")
    checks.append("single SELECT")
    if _FORBIDDEN.search(sql):
        raise SQLError("Statement contains a forbidden keyword")
    checks.append("no write / DDL / comments")
    tables = {t.lower() for t in re.findall(r"\b(?:from|join)\s+([a-z_]+)", sql, re.I)}
    if not tables <= ALLOWED_TABLES:
        raise SQLError(f"Table not allowed: {sorted(tables - ALLOWED_TABLES)}")
    checks.append("tables allowlisted: " + ", ".join(sorted(tables)))
    if not re.search(r"\bLIMIT\s+\d+\s*$", sql, re.I):
        raise SQLError("Query must end with a LIMIT")
    checks.append("bounded with LIMIT")
    return checks


def execute(db_path: Path, sql: str, params: dict, budget_s: float = 3.0) -> list[dict]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    deadline = time.monotonic() + budget_s
    con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        con.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
        return [dict(r) for r in con.execute(sql, params).fetchall()]
    except sqlite3.OperationalError as exc:
        raise SQLError(f"Query failed: {exc}") from exc
    finally:
        con.close()
