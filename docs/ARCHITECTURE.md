# FraudSense detailed design

**Review date:** 2026-10-30 · **Status:** rubric-aligned prototype design; not a production deployment or compliance attestation.

## Purpose and scope

FraudSense demonstrates a payment-risk workflow: ingest a payment, build account and transaction context, score it, route it to allow/challenge/hold, open and review cases, retrieve policy evidence, record human decisions, and prepare reporting drafts. The browser dashboard uses deterministic seeded scenario data. The Python repository contains separate API, replay, model, case, audit, and RAG components. Those code paths are not automatically the source of every browser demo value.

## Component design

| Component | Responsibility | Current status |
|---|---|---|
| React/Vite workstation | Role-aware dashboard, live-payment scenarios, cases, graph, policy cards, audit and guided walkthrough | Implemented for seeded scenarios; role selection is a presentation control, not security authorization |
| FastAPI scoring service | Validate event, load feature context, request risk outputs, apply policy mask and return route | Code exists; fitted GAT/risk/conformal/DQN checkpoints are not loaded in the active seeded UI path |
| Ingestion and replay | Normalize PaySim/IEEE-CIS/European records and replay chronologically | Code exists; depends on local dataset files; no live bank connector |
| Account feature and graph layer | Maintain velocity, counterparty, device and graph features; query bounded account neighborhoods | Code exists; data provenance and scale assumptions depend on dataset |
| Model layer | GAT embeddings, calibrated risk head, conformal prediction and DQN action selection | Research implementations exist; evaluation artifacts are not proof of live inference or validated deployment |
| Decision and policy guardrails | Choose ALLOW/CHALLENGE/HOLD and fail-safe behavior using configurable thresholds | Internal prototype rules; thresholds are not regulatory requirements |
| Case state machine | Track analyst work, information requests, supervisor review, decisions and closure | Code exists; production identity, authorization and full lifecycle validation remain required |
| Policy RAG | Local clause corpus; lexical/semantic retrieval, HyDE, corrective retrieval, reranking, grounded generation, citation/reflection validation | Backend implementation; Gemini optional. External API key stays backend-side. Must abstain if support checks fail |
| Reporting drafts | Prepare CPFIR/FMR-style draft content after relevant case outcomes | Drafting workflow only; no regulator/LEA submission integration |
| Audit and monitoring | Persist decisions, clause IDs, model/version and health metrics | SQLite append-oriented prototype; not tamper-evident/WORM storage or a certified audit service |

## Runtime flow

1. **Receive:** an authenticated payment gateway should publish a normalized event with event ID, timestamp, amount, payer/payee, channel and provenance. Current demo records are pre-seeded; no gateway is connected.
2. **Enrich:** read recent payment history, device/counterparty links and bounded graph neighborhood. Apply time-window and missing-data checks.
3. **Score:** produce risk probability and model metadata only when a compatible fitted model is loaded. In current demo path, scores come from scenario records. If the API path lacks fitted components, treat its fail-safe output as fallback behavior, not model inference.
4. **Route:** a deterministic router maps risk and uncertainty into ALLOW, CHALLENGE or HOLD. Internal thresholds are configuration values, subject to validation and approval. A failed/late challenge should never silently release funds in the proposed control design.
5. **Create case:** hold or unresolved challenge creates a case with source event, prior state, reason codes, evidence snapshots and owner.
6. **Analyst review:** inspect payment, reasons, account history, ego graph and relevant policy clauses; enter a reason and outcome. Human classification is a workflow decision, not a model label.
7. **Supervisor review:** only when the configured internal gate is triggered and an analyst proposes release, the supervisor reviews prior state, evidence and rationale. Record reviewer identity and decision.
8. **Compliance and reporting:** after confirmed fraud or a reportable suspected/attempted event, compliance staff review applicable obligations, prepare the appropriate draft, and route it through institution-approved channels. No automatic reporting is implemented.
9. **Audit and monitoring:** append actor, role, timestamp, case/payment ID, action, cited clause/rule IDs, model/version, score and before/after states. Monitor false holds, missed fraud, drift, latency and queue load.

## Data model and trust boundaries

Core entities are `payment_event`, `feature_snapshot`, `score_record`, `decision_record`, `case_record`, graph edges, clause documents, and audit events. IDs link the payment to the case and all downstream actions. Monetary amount, risk score, timestamps and model/corpus versions should be immutable snapshots in decision/audit records.

Trust boundaries: (A) payment source to ingestion; (B) case database and graph store; (C) model service; (D) RAG provider boundary for prompts and retrieved text; (E) analyst browser; (F) reporting and external recipients. Production controls should authenticate every service, encrypt data in transit/at rest, minimize PII sent to any LLM, use strict tenant and case authorization, validate retrieved source versions, and prevent retrieved text from acting as instructions.

## RAG pipeline

Question → normalize/PII screen → retrieve candidate clauses from a versioned local corpus using lexical and embedding retrieval → optional HyDE query expansion (generated query is never evidence) → relevance grading → CRAG-style corrective retrieval when coverage is weak → rerank → generate answer using only selected clause passages → Self-RAG-inspired support/reflection check → citation-ID and quote-span validation → answer or abstain → persist retrieval trace and corpus/model versions. This is an implementation inspired by CRAG/Self-RAG/HyDE concepts, not a claim of exact reproduction. Gemini adds external cost, latency, data-transfer and availability risks. The browser should expose each stage and clearly distinguish generated text from source clauses.

## Failure behavior

| Failure | Required behavior |
|---|---|
| Model/checkpoint unavailable or inference timeout | Mark model unavailable; use explicitly reviewed conservative fallback; never label a fallback number as model output |
| Feature or graph source missing/stale | Lower confidence, retain provenance, route to review or challenge under approved policy |
| RAG has no supported clause or citation mismatch | Abstain and show retrieved candidates/reason; do not invent a rule |
| Gemini unavailable | Use configured local retrieval-only behavior or show unavailable; do not fabricate an answer |
| Audit/database write fails | Fail closed for consequential workflow transitions; surface operator alert |
| Supervisor service unavailable | Keep gated case pending; do not release based on absent approval |
| Reporting integration unavailable | Preserve draft and deadline; escalate to compliance queue; do not claim submission |

## Standards, constraints and risk controls

- **RBI 2024 Fraud Risk Management Directions:** map EWS/RFA and transaction monitoring to control objectives; paragraph 2.1.1 includes natural justice, notice and response steps before fraud classification. Paragraph 3.4.3 calls for a dedicated Data Analytics & MI unit, not this prototype's supervisor threshold. Applicability depends on regulated entity and legal review.
- **CERT-In Directions (2022):** assess incident-reporting timelines, point of contact, synchronized clocks and log-retention/location controls if the organization and system fall in scope.
- **DPDP Act/Rules:** determine data-fiduciary role, lawful purpose, notice, minimization, retention/deletion, security safeguards, processor contracts, rights and breach handling; phased commencement must be checked for the deployment date.
- **OWASP ASVS 5.0.0:** use as a security verification checklist for authentication, authorization, input validation, logging and API controls; no certification is claimed.
- **Operational limits:** no production payments connector, no production-grade identity/RBAC, seeded frontend data can diverge from backend records, SQLite is a prototype store, audit is not tamper-proof, model checkpoints absent in current UI, public datasets may not represent bank behavior, labels can be delayed/noisy, and graph/LLM features introduce privacy and cost concerns.

## Design decisions and optimization

- Separate deterministic payment decision path from slower policy assistance; RAG must never decide payment routing.
- Bound graph expansion (two hops and a node cap in UI); precompute a stable layout for analyst readability.
- Use one canonical source/version for each screen's amounts, scores, counts and case state; run consistency checks before demo release.
- Keep clause retrieval source-grounded and versioned; abstention is a valid outcome.
- Use internal rule IDs for product thresholds and verified legal source IDs only for accurately paraphrased source clauses.
- Optimize only after representative workload measurement: graph query indexes/caching, async RAG, bounded top-k, request timeouts, model warm-up and p95/p99 instrumentation.

## Validation required before deployment

1. Institution-specific legal/compliance mapping and approved thresholds.
2. Threat model, privacy impact assessment, data-flow review and vendor assessment for Gemini.
3. Authenticated RBAC and maker-checker authorization enforced server-side.
4. Independent model validation, time-split/leakage audit, segment and fairness analysis, calibration, uncertainty intervals and adversarial testing.
5. Load, resilience, restore, retention, key rotation, audit-integrity and incident-response exercises.
6. Controlled pilot with shadow scoring, manual adjudication, rollback/kill switch and approved operating thresholds.
