# FraudSense Prototype

> **Status: research prototype.** The UI uses seeded scenario records; it is not connected to live payment rails or an institution's production data. Policy cards are paraphrased summaries of public sources, not legal advice. Workflow thresholds are internal placeholders. External actions and reporting are not connected.

---
## 1. Overview & Constraints

FraudSense contains prototype implementations of:
1. **Relational Graph Learning (GAT)**: Code for dynamic temporal graph modeling is present, but no trained checkpoint is loaded in the current seeded UI.
2. **Split Conformal Prediction**: Calibration code is present, but there is no fitted calibrator loaded in the current serving router.
3. **Reinforcement Learning (DQN)**: A contextual action-policy implementation is present, but no trained policy is loaded into the current serving router.
4. **Fast Path / Slow Path Separation**: The standalone score API defaults to a fail-safe when fitted risk and conformal models are missing. Policy assistance runs separately and never scores payments.
5. **Backend Policy RAG**: Optional Gemini generation with hybrid BM25 and Gemini embeddings, HyDE, CRAG-style corrective retrieval, reranking, Self-RAG-style reflection, and citation validation. See the [RAG guide](docs/RAG_GUIDE.md).
6. **Prototype Data and Rules**: Seeded transactions and paraphrased policy clauses, not live payment data or official policy feeds.
7. **Zero Silent Payment Releases**: The design escalates challenge timeouts to `HOLD_FOR_REVIEW`.

---

## 2. Repository Structure

```
fraudsense/
  config/params.yaml          # All proposed thresholds, reward weights, timers
  data/
    raw/                      # PaySim, IEEE-CIS, European Credit Card CSVs
    processed/                # Processed caches
    policy/clauses.json       # Paraphrased RBI Master Direction clauses
  src/fraudsense/
    ingest/                   # Dataset loaders, schema normalisation, chronological replay
    graph/                    # PyG dynamic graph builder with recency decay
    features/                 # Account feature store (velocities, ratios)
    models/                   # GAT, calibrated risk head, split conformal, DQN, baselines
    policy/                   # Regulatory action mask rules and high-value override
    decision/router.py        # Decision arbitrator & sub-200ms fail-safe fallback
    scoring/api.py            # FastAPI fast path
    cases/                    # Case record lifecycle and strict state machine
    challenge/handler.py      # Simulated challenge handler with timeout escalation
    feedback/                 # Label maturity window and importance weighting
    enrichment/               # Guarded Text2SQL, CRAG RAG, customer templates, CPFIR/FMR drafts
    audit/log.py              # Append-only SQLite audit log
    monitoring/               # PSI, hold rate, latency, and conformal coverage
    simulation/               # Simulated customers, analysts, and virtual replay clock
  app/analyst_ui.py           # Streamlit analyst workstation
  scripts/                    # run_replay.py, train.py, evaluate.py, red_team.py
  tests/                      # pytest test suite
  docs/
    DECISIONS.md              # Every assumption and deviation with rationale
    results.md                # Comparative benchmark metrics
  requirements.txt            # Pinned dependencies
  README.md
```

---

## 3. Normalized Schema

All datasets (PaySim, IEEE-CIS, European) are normalized into the canonical schema:
$$\langle \text{event\_id}, \text{ts}, \text{amount}, \text{payer\_id}, \text{payee\_id}, \text{channel}, \text{device\_id}, \text{label} \rangle$$

- **PaySim**: `step` mapped to hourly timestamps; `nameOrig` / `nameDest` accounts become graph nodes; transactions become edges.
- **IEEE-CIS**: Joined transaction and identity tables; graph constructed from cards, addresses, emails, and devices.
- **European Credit Card**: Normalized for tabular risk head and DQN baseline sanity checks.

---

## 4. Quickstart & Testing

```bash
# 1. Activate Python 3.11 virtual environment
source .venv/bin/activate

# 2. Run unit and integration tests
pytest tests/ -v

# 3. Check code formatting
ruff check src tests
```

## 5. Run the simulated prototype

```bash
# Fast scoring API (local SQLite; no LLM calls)
uvicorn fraudsense.scoring.api:app --reload

# Replay public PaySim data in timestamp order
python scripts/run_replay.py --samples 100

# Local analyst console
streamlit run app/analyst_ui.py

# Security checks; output is reports/red_team_results.json
python scripts/red_team.py
```

`run_replay.py` requires a PaySim CSV in `data/raw/`. The red-team script never
contacts external systems. Its graph-camouflage and feature-perturbation portions
are reported as not evaluated unless a trained model checkpoint is supplied; the
project does not fabricate those metrics.

## 6. Safety boundary

- The policy corpus is paraphrased prototype material, not legal advice or RBI text.
- Text2SQL permits only allowlisted, bounded `SELECT` queries; it rejects prompt
  injection, DDL/DML, comments, multiple statements, and unapproved tables.
- CPFIR/FMR outputs are local JSON checklists whose filenames and contents say
  `SIMULATED`; they cannot submit reports.
- The UI records only local, simulated analyst outcomes and has a permanent warning banner.

## 7. GNN architecture experiment

The exploratory 100-payment comparison of GCN, GraphSAGE, and GAT is in [`experiments/gnn_architecture_comparison`](experiments/gnn_architecture_comparison/README.md). Open its generated [`results/index.html`](experiments/gnn_architecture_comparison/results/index.html) for charts and metrics. This sample has only nine synthetic fraud labels; it does not justify claiming GAT is more accurate than GCN or selecting a production model.


