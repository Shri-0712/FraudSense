# FraudSense

Graph-based detection of money-laundering payments, with calibrated risk, conformal
uncertainty, a cost-aware router (ALLOW / CHALLENGE / HOLD), plain-language reasoning
for every flagged payment, pattern detection (rings, fans, bursts …) and an interactive
graph explorer backed by the database.

> **Research prototype.** Data is the public, synthetic IBM AMLworld dataset, not real
> customers. Policy cards are paraphrased summaries of public RBI directions, not legal
> advice. Internal rules (`FS-RULE-*`) are design choices, not regulations. Nothing is
> sent to a bank, customer or regulator.

## What is in it

| Part | Where | What it does |
|---|---|---|
| Data | `src/fraudsense/aml/data.py` | IBM AMLworld **HI-Small**, 1–10 Sept 2022: 5,077,237 payments, 515,078 accounts, 4,522 laundering (0.089 %), 2,554 with ground-truth pattern labels. See [docs/DATASET.md](docs/DATASET.md). |
| Features | `src/fraudsense/aml/features.py` | 30 causal features (only strictly earlier payments): payer history + 14 counterparty / network features. |
| GAT | `src/fraudsense/aml/gnn.py` | 2-layer, 4-head GAT (64-d) over hourly account-graph snapshots + MLP edge risk head (50,625 parameters). |
| Risk model | `scripts/train_models.py` | Calibrated ensemble 0.25 × GAT + 0.75 × gradient-boosted trees, class-conditional conformal sets, payoff-based router. |
| Patterns | `src/fraudsense/aml/patterns.py` | Cycle, fan-in, fan-out, scatter-gather, gather-scatter, layering chain, burst, rapid pass-through; validated against ground truth (`scripts/validate_patterns.py`). |
| Serving | `src/fraudsense/aml/serving.py`, `live.py` | Scores a new payment from live account history; occlusion attributions → reasons. |
| Database | `scripts/build_database.py` → `data/processed/fraudsense.db` | 660k payments around every held / laundering / sampled payment of the test days, scores, decisions, 8,295 cases, 3,023 pattern instances, account profiles, audit log. |
| Assistant | `src/fraudsense/assistant/` | RAG + Text-to-SQL over 83 documents (47 RBI-direction / internal-rule clauses, the app guide in `docs/knowledge/`, model-report facts) and the database: router → semantic cache → HyDE-style expansion → vector (MiniLM) + BM25 → RRF → cross-encoder rerank → CRAG grade (reformulate + retry) / schema linking → SQL → read-only execution / current record → Self-RAG extractive generation → self-critique → guardrails → cache write. Every answer returns the steps it ran. |
| API | `app/api_server.py` | FastAPI: transactions, per-payment decision **trace**, reasons, graph neighbourhoods, patterns, accounts, live scoring, cases, audit, assistant chat, WebSocket replay. |
| UI | `frontend/` | React + D3: live payments, cases, case detail, **graph explorer**, **decision flow**, patterns, model evaluation, policy assistant, audit, floating chat assistant. |

## Results (held-out test days 9–10 Sept, 862,792 payments, 956 laundering)

| Model | ROC-AUC | PR-AUC | Recall @ 1 % FPR |
|---|---|---|---|
| GBDT, no graph features (baseline) | 0.9754 | 0.277 | 0.637 |
| GBDT + relational features | 0.9834 | 0.461 | 0.731 |
| GAT alone | 0.9829 | 0.242 | 0.701 |
| **FraudSense ensemble (deployed)** | **0.9846** | **0.486** | **0.762** |

Router on the test days: 75.7 % of laundering payments held and 95.5 % held or challenged, 4.5 % allowed;
0.88 % of legitimate payments held, 9.7 % challenged. Conformal: laundering coverage 91.4 % and legitimate coverage 89.4 % (target 90 %).
Full tables: [docs/results.md](docs/results.md) or the **Model** page in the UI.

## Run it

```bash
# Python 3.11
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/download_data.py       # ~510 MB into data/raw/ibm_aml/ (git-ignored)
python scripts/train_models.py        # ~18 min on a laptop CPU -> models/artifacts/, reports/model_metrics.json
python scripts/validate_patterns.py   # -> reports/pattern_validation.json
python scripts/build_database.py      # ~75 s -> data/processed/fraudsense.db

cd frontend && npm install && npm run build && cd ..
python scripts/serve.py                                  # UI + API at http://localhost:8000
```

For frontend development, run `npm run dev` in `frontend/` and open http://localhost:5173
(it calls the API on port 8000). `npm run check:consistency` cross-checks the running API.
API docs: http://localhost:8000/docs.

`python scripts/train_models.py --posthoc-only` redoes calibration, conformal sets,
router and metrics from saved models in about a minute.

Tests: `pytest -q` (70 pass; 4 legacy PaySim/IEEE loader tests skip unless those CSVs are present).

## Using the UI

- **Live payments**: KPIs, the test days replayed over WebSocket with their real decisions, and a
  form that scores a new payment between any two accounts (features computed live from the DB).
- **Graph explorer** (`/graph?tx=TX4981122` or `?tx=A,B,C`, `?account=…`, `?pattern=…`): nodes are accounts,
  edges are payments coloured by risk; click a node for its profile and *Expand neighbours*, click an
  edge for the full reasoning; pick a detected pattern to pin it into its shape; *Play* replays the
  payments in time order; the hourly histogram shows bursts.
- **Cases**: every held test-day payment opens a case with reasons, graph, payer/payee history,
  retrieved policy clauses and a decision form. Releasing a hold of ₹50,000 or more goes to the
  supervisor (`FS-RULE-SUP-01`).
- **Decision flow** (`/flow?tx=TX4981122`, also a tab in each case and a button on graph edges): an n8n-style
  canvas of every module the payment passed through (features → graph → GAT / trees → ensemble → calibration →
  conformal set → router → policy gate → **Allow / Challenge / Hold** → settle / verification / case → policy RAG),
  with the values each produced. The path is green for allow, amber for challenge, red for hold; untaken branches
  are dimmed. *Play the flow* animates it; click a node for every value. Without a payment it shows the overall
  routing shares. The trace recomputes the stored score from its components (error < 1e-6).
- **Assistant**: the round icon (bottom-right; drag it anywhere, the position is remembered) opens a chat window
  over the current page. It uses the case or payment on screen as context for "this", answers policy, app, model and
  data questions with citations (hover to read them) and shows *How I answered* step by step. The **Policy** page
  has the same chat, the full retrieval-flow canvas and the clause corpus. No external LLM is used: HyDE and
  generation run in documented fallback modes (glossary expansion, verbatim extractive answers).
- **Patterns** and **Model** (Fraud head role): detector validation and full evaluation.

Switch roles in the top-right; each role sees its own modules.

## Safety boundary

- Ground-truth labels are stored only for evaluation and shown as such; the model never sees them.
- Text2SQL permits only allowlisted, bounded `SELECT` queries.
- CPFIR/FMR outputs are local checklists; nothing is submitted.
- Challenge timeouts escalate to `HOLD_FOR_REVIEW`; funds are never released silently.

Older material: design notes in `docs/`, the earlier GNN comparison in `experiments/`, and the
Streamlit console `app/analyst_ui.py` (needs `pip install streamlit`).
