# FraudSense — Architecture Decision Log

> This document records key architectural decisions, rationale, and trade-offs for the FraudSense prototype.

---

## ADR-001: Graph Storage and PyG Boundary

**Date**: 2026-10-28  
**Status**: Accepted  
**Decision maker**: System architect  

### Decision
The transaction graph is stored as an **edge table in SQLite** (`graph_edge`), not as an in-memory PyTorch Geometric (PyG) object during serving. PyG `Data` object construction happens **only inside `models/gat.py`**, at training time.

### Context
Early prototype used PyG bipartite graph constructed in `graph/builder.py` and held in memory for scoring. This created a hard runtime dependency on `torch-geometric` for every serving process, and prevented SQL-based queries over the graph.

### Rationale
1. **Serve-time independence**: The FastAPI scoring server, the Analyst UI API, and all feature computations can run without `torch` or `torch-geometric` installed, reducing cold-start time and container size.
2. **SQL-queryable graph**: Analysts can issue Text2SQL queries over graph edges (e.g., "show all accounts that shared a device with ACC_012 in the last 30 days").
3. **Auditability**: Every edge is a persisted record with `event_id` FK, `ts`, and `dataset` provenance — fully auditable.
4. **Decoupled feature computation**: `graph/features.py` uses `pandas` + `networkx` (both lightweight) for PageRank, centrality, and ring detection — no GPU/CUDA dependency.
5. **Clean ML boundary**: `build_pyg_data()` in `models/gat.py` is the single, explicit conversion point. Any developer can find exactly where PyG is used.

### Consequences
- Graph features at serve time are computed from SQL reads (≤ 5 ms for ego-graphs of typical accounts).
- Full PageRank requires loading the full edge table into networkx; for large graphs (> 100k edges), a cached PageRank snapshot in a `graph_node_cache` table is recommended.
- PyG is only needed for training runs (`scripts/train.py`), not for the operational API.

---

## ADR-002: Edge Semantics by Dataset

### Edge Table Schema
```
graph_edge (
  edge_id     INTEGER PRIMARY KEY,
  src_account TEXT NOT NULL,   -- originating account ID
  dst_account TEXT NOT NULL,   -- receiving / linked account ID
  ts          DATETIME,        -- timestamp of the event that created this edge
  amount      REAL,            -- transaction amount in INR (0.0 for non-payment edges)
  event_id    TEXT,            -- FK to payment_event.event_id
  edge_type   TEXT,            -- see below
  dataset     TEXT             -- data source provenance
)
```

### Edge Types
| `edge_type` | Meaning | Directionality |
|---|---|---|
| `PAYMENT` | Direct money transfer from src to dst | Directed (src → dst = payer → payee) |
| `SHARED_DEVICE` | Two accounts observed on same device_id | Undirected (stored as two directed edges) |
| `SHARED_IP` | Two accounts observed from same IP | Undirected (stored as two directed edges) |
| `REPEAT_COUNTERPARTY` | Accounts with ≥ 3 mutual transactions | Bidirectional |

### PaySim Dataset
- **Source**: Synthetic mobile money simulation (Kaggle PaySim).
- **Payer**: `nameOrig` → `src_account`
- **Payee**: `nameDest` → `dst_account`
- **Edge type**: `PAYMENT` for all transaction types (TRANSFER, CASH_OUT, etc.)
- **Amount**: transaction `amount` field in synthetic currency units (treated as INR for prototype).
- **Timestamp**: `step` field mapped to `datetime(2025,1,1) + timedelta(hours=step)`.
- **Fraud ring note**: PaySim merchants (`M*` accounts) that receive cash-outs from multiple originating accounts form natural fraud ring structures; these are labelled `REPEAT_COUNTERPARTY` edges when ≥ 3 connections exist.

### IEEE-CIS Dataset
- **Source**: IEEE-CIS Fraud Detection (Kaggle).
- **Payer**: Composite key `card1 + addr1` → `src_account` (hashed to `IEEEPAY_{hash}`)
- **Payee**: `P_emaildomain` (merchant domain) → `dst_account` (mapped to `IEEEMRCH_{domain}`)
- **Edge type**: `PAYMENT`
- **Shared device**: If two payers share `DeviceInfo` + `DeviceType`, a `SHARED_DEVICE` edge is added.
- **Amount**: `TransactionAmt` in USD (converted at ₹83/USD for prototype display).
- **Timestamp**: `TransactionDT` (seconds offset from reference epoch 2017-11-30).

### European Credit Card Dataset
- **Source**: Anonymized European cardholder transactions (Kaggle).
- **Payer**: Row index hashed → `src_account` (`EUCARD_{idx}`)
- **Payee**: Synthetic merchant based on PCA bucket → `dst_account` (`EUMRCH_{bucket}`)
- **Edge type**: `PAYMENT`
- **Note**: This dataset has no device/IP fields; only `PAYMENT` and `REPEAT_COUNTERPARTY` edges are generated.
- **Amount**: `Amount` field in EUR (converted at ₹90/EUR for prototype display).
- **Timestamp**: `Time` (seconds from first transaction in dataset, offset from 2024-01-01).

### Synthetic / Seed Data
- **Source**: `app/seed_data.py` — procedurally generated for UI demonstration.
- **Accounts**: `ACC_001` through `ACC_050`.
- **Edges**: Mix of `PAYMENT`, `SHARED_DEVICE`, `REPEAT_COUNTERPARTY`.
- **Fraud ring**: Accounts `ACC_010`, `ACC_011`, `ACC_012`, `ACC_013`, `ACC_014` form a cycle with `SHARED_DEVICE` edges — designed to trigger ring detection.
- **Dataset field**: `synthetic`.

---

## ADR-003: Local Clause Retrieval

**Date**: 2026-10-28  
**Status**: Superseded by ADR-005

### Decision
The local fallback retrieves from a versioned corpus with BM25 and optional sentence-transformer embeddings. It can return structured clause cards without an external LLM. This is a retrieval fallback, not an answer-support guarantee or compliance certification.

### Rationale
- Supports offline retrieval when configured dependencies are present.
- Keeps the local clause corpus as the evidence source.
- Retrieval quality and source applicability still require validation; no regulatory compliance claim follows from using local retrieval.

---

## ADR-005: Optional Gemini Grounded RAG

**Date**: 2026-10-29  
**Status**: Accepted for prototype evaluation  

### Decision
Keep the verified clause corpus local and use the backend Gemini API client only when `GEMINI_API_KEY` is configured. With a key, query the local clauses using BM25 plus Gemini embeddings, HyDE query expansion, a CRAG-style relevance/correction stage, Gemini reranking, and grounded answer generation with Self-RAG-style reflection. Validate every citation against retrieved verified clause IDs; abstain when the reflection or citation check fails. Without a key, retain the clearly labelled local BM25 extractive path.

### Rationale
- Gemini credentials remain in the backend environment and never reach the frontend.
- The local corpus stays the source of evidence; HyDE text and generated answers are not policy sources.
- The UI exposes each step and distinguishes Gemini execution from the local fallback.
- These are research-inspired components, not claims of reproducing the full CRAG or Self-RAG papers.

---

## ADR-004: Internal Checker-Maker Supervisor Gate

**Date**: 2026-10-28  
**Status**: Accepted for prototype evaluation

### Decision
The prototype routes cases at or above configurable `high_value_threshold` to supervisor review when an analyst recommends a legitimate release. The value is a development placeholder, not an RBI-prescribed threshold. UI role selection is not authentication or authorization.

### Rationale and limits
- Demonstrates separation between analyst recommendation and supervisor decision.
- `CaseStateMachine.transition_to()` enforces this workflow in that code path. Production enforcement requires authenticated identity, server-side authorization, concurrency control, and an independently reviewed policy.
- RBI Master Direction paragraph 3.4.3 concerns a dedicated Data Analytics & MI unit; it does not establish this supervisor threshold.
