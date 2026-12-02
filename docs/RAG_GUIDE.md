# FraudSense RAG and model-flow guide

## Gemini-backed RAG

The Policy assistant calls the FastAPI backend. The backend reads the shared local corpus at `data/policy/clauses.json`; only clauses marked verified may be used as evidence or cited. The corpus is paraphrased prototype material, not an authoritative policy feed.

With `GEMINI_API_KEY` configured in the backend environment, a question runs through:

1. **HyDE:** Gemini drafts a hypothetical passage used only as a retrieval query. It is never treated as evidence.
2. **Hybrid retrieval:** BM25 and Gemini text embeddings rank the verified local clauses.
3. **CRAG-style relevance evaluation:** Gemini judges the retrieved passages and produces a corrected search query if evidence is weak; the backend retrieves again.
4. **Gemini reranking:** Gemini orders candidate passages by direct relevance.
5. **Grounded generation and Self-RAG-style reflection:** Gemini drafts an answer and reports whether retrieved evidence supports it.
6. **Citation validation:** the backend discards any citation ID that was not retrieved and abstains if the reflection or citations fail the check.

These are practical CRAG-style and Self-RAG-style components, not reproductions of the original research systems. The frontend's **Step through RAG flow** button displays stage status, timing, query corrections, evidence IDs, and reflection details for each answer. Without a key, the API still offers a clearly labelled local BM25 extractive fallback; HyDE and the Gemini evaluator, reranker, and reflection show as not configured.

## Add the Gemini key

The key belongs only on the backend. Copy `.env.example` to `.env`, set `GEMINI_API_KEY` there, and restart the backend. `.env` is git-ignored; never paste the key into chat, frontend code, or a committed file. `GEMINI_MODEL` and `GEMINI_EMBEDDING_MODEL` can be changed in that file. The backend reports provider readiness at `/api/rag/status` without returning the key.

## Run it

From the repository root, create a Python 3.11+ virtual environment and install `requirements-api.txt`. On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
.\.venv\Scripts\python.exe -m uvicorn app.api_server:app --reload --port 8000
```

Start the frontend from `frontend` with `npm run dev`. The page uses the API only and shows an error instead of silently changing to browser-local answers when the backend is unavailable.

## Fraud model status in this demo

The Priya case is a seeded fixture: its 0.94 risk score and displayed reason codes were not produced by GAT or DQN. The repo contains GAT, risk-head, conformal, and DQN model code, but this workspace has no trained model checkpoint loaded into the serving router. The standalone scoring API passes no GAT embedding and its default router has no fitted risk head or conformal calibration; it therefore uses its fail-safe path. The Case detail page's **Inspect scoring flow and model status** button explains this and shows which components are code-only versus loaded.

To make GAT/DQN inference real, this project needs a reproducible training dataset, training and calibration runs, saved checkpoints, a versioned loader in the scoring service, and evaluation. The demo must continue to report models as inactive until those artifacts are supplied and loaded.

## Judge explanation

“The Policy page performs backend retrieval over a small verified corpus. Gemini improves recall with HyDE, evaluates and can correct weak retrieval, reranks evidence, and drafts an answer with a support reflection. The backend validates cited clause IDs and abstains if support is weak. On the fraud side, the Priya case is illustrative; GAT and DQN architectures are present but not trained or loaded in this demo, so its displayed score is not a model prediction.”
