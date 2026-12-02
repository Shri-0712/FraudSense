# Review III: Design and prototype report

**FraudSense · Draft for mentor/judge review · 30 October 2026**

## Executive summary

This repository supports a strong **prototype design demonstration**, but it does not establish production readiness or regulatory compliance. The browser UI uses seeded scenario data. The codebase contains a separate Python scoring/replay stack and a backend RAG pipeline, but the active UI scores and examples should not be described as live GAT/DQN inference. A Gemini key enables an optional RAG generation path; it does not make payment data live or make the model stack active.

This revision improves rubric alignment by adding a detailed architecture, mapping controls to standards, distinguishing internal workflow assumptions from official source summaries, and documenting risks and validation needs. One incorrect claim has been corrected: RBI MD 3.4.3 describes a dedicated Data Analytics & MI unit; it is not the source of the prototype supervisor threshold.

## Rubric evidence and status

| Criterion | Weight | Evidence in this repository | Current status and remaining gap |
|---|---:|---|---|
| Detailed design | 15 | [Detailed architecture](ARCHITECTURE.md), [decision log](DECISIONS.md), normalized schema and workflow code | Comprehensive prototype design is documented. Optimized production design still needs institution workload sizing, deployment topology, high availability and measured capacity. |
| Prototype progress | 15 | React/Vite UI and role-specific views; deterministic seed data; Python FastAPI/API, case state machine, graph/model/RAG modules; consistency script | Functional demonstration paths exist. The seeded UI is not live payment data. GAT, calibrated risk head, conformal predictor and DQN are not loaded into the active seeded UI. Gemini RAG is an optional API-backed path; external dependency may be unavailable. |
| Standards, constraints and risk analysis | 10 | This report and architecture map RBI, CERT-In, DPDP and OWASP controls to design responsibilities | Preliminary mapping only. Applicability, effective dates, control owners, retention, lawful basis, thresholds and legal interpretations require institution-specific counsel/compliance approval. No compliance certification is claimed. |
| Draft report and documentation | 10 | This report, architecture, updated policy corpus, README and RAG guide | Draft is documented and source-linked. Final submission should add author/course details, supervisor feedback, screenshots from the final running build, and institution-specific approvals. |

## Verification performed\n\n- `npm run check:consistency`: passed; cases, graph counts, account risk scores, amounts and supervisor-gate state agree.\n- `npm run build`: passed with Vite 5.4.21.\n- `python -m compileall -q src app`: passed.\n- The local frontend build is verified, but the backend RAG API was stopped at last status check; Gemini-backed queries require that service to be started and reachable. No live external API call is claimed by this report.\n\n## Verification performed

- `npm run check:consistency`: passed; cases, graph counts, account risk scores, amounts and supervisor-gate state agree.
- `npm run build`: passed with Vite 5.4.21.
- `python -m compileall -q src app`: passed.
- The local frontend build is verified, but the backend RAG API was stopped at last status check; Gemini-backed queries require that service to be started and reachable. No live external API call is claimed by this report.
## Current system behavior

### Prototype paths

- **Browser workstation:** deterministic records in `frontend/src/data/demoData.js`; includes allow, challenge and hold examples, graph variants, policy cards, audit rows and role-conditioned navigation.
- **Python payment path:** source code contains event normalization, feature/graph processing, model interfaces, a decision router, policy mask, case lifecycle, audit and monitoring. The current browser seed does not call this path for its displayed risk scores.
- **Learning models:** GAT, risk head, conformal and DQN implementations exist, but no fitted checkpoint is loaded in the active browser scenario. Do not tell a judge that a 0.94 screen value was computed live by a GAT/DQN.
- **RAG:** backend contains a grounded policy retrieval and generation pipeline with HyDE, corrective retrieval, reranking, reflection/support checks and citation validation. These are research-inspired stages, not exact reproduction claims. The corpus contains paraphrased RBI summaries. Gemini is optional and adds latency, cost, data transfer and availability dependencies. When evidence fails support/citation validation, abstention is expected behavior.
- **Persistence:** SQLite is used in prototype components. It is not a managed high-availability or tamper-evident audit deployment.
- **External actions:** no bank payment rail, customer messaging system, CPFIR/FMR submission endpoint or LEA integration is established.

## Standards and control mapping

| Source | Relevant design objective | Prototype status |
|---|---|---|
| RBI Master Direction on Fraud Risk Management in Commercial Banks (including paragraph 2.1.1) | Board-approved policy and fair, reasoned process before fraud classification, including notice and opportunity to respond | Case review is demonstrative; no institution-approved notice, deadlines, delivery evidence or adjudication control is implemented. |
| RBI Direction paragraph 3.1.1 | EWS/RFA framework for deeper investigation and preventive response | Scenario reason codes illustrate alerts; no approved bank EWS/RFA process is integrated. |
| RBI Direction paragraph 3.4.2 | Resilient EWS, data integrity/security, monitoring and attention to unusual/mule activity | Prototype graph/monitoring concepts map to the objective; no live operational monitoring or control evidence. |
| RBI Direction paragraph 3.4.3 | Dedicated Data Analytics & MI unit monitoring digital transactions and unusual patterns | Organizational control; this software does not create or satisfy the unit. It is not the supervisor-review threshold. |
| RBI Direction paragraphs 6.2.2 and 6.3.1 | Applicable CPFIR/FMR reporting and timing after classification | UI can represent drafts; no actual transmission, deadline service or receipt tracking. Applicability must be confirmed for entity and case. |
| CERT-In Directions under section 70B (28 April 2022) | Where in scope, incident reporting, point of contact, clock synchronization and log retention/location controls | Not implemented as an operational incident response or compliant log service. |
| Digital Personal Data Protection Act 2023 and Rules 2025 | Map personal-data processing, notices, purpose, safeguards, processor obligations, retention and rights under applicable commencement | Demo uses seeded names/accounts. No completed DPIA, consent/notice, production deletion or rights workflow. Confirm phased commencement and scope with counsel. |
| OWASP ASVS 5.0.0 | Verifiable application security requirements | A future verification checklist; no ASVS assessment or certification performed. |

## Safety, cost and risk analysis

| Risk | Consequence | Proposed control / evidence needed |
|---|---|---|
| False positive or false negative | Customer harm, loss, complaints, missed fraud | Shadow mode, human review, threshold approval, segmented evaluation, confidence intervals, appeal/correction path and kill switch |
| Dataset shift or label delay | Performance estimates fail in live traffic | Time-based validation, mature labels, drift alerts, periodic independent validation and rollback criteria |
| Unsupported policy answer | Analyst follows an invented or outdated obligation | Versioned trusted corpus, source links, retrieval trace, citation validation, abstention and compliance approval |
| PII leakage to Gemini | Unauthorized third-party processing | Minimize/redact prompts, approved processor terms/region, no raw account identifiers, access control, retention review and vendor approval |
| Unauthorized case decision | Improper release or classification | Server-side identity and RBAC, maker-checker authorization, MFA, dual control, separation of duties and immutable evidence |
| Audit alteration/loss | Investigation or regulatory evidence unreliable | Central append-only/tamper-evident storage, signed events, access monitoring, backup/restore and retention policy |
| Outage or timeout | Delayed payment/case handling | Circuit breakers, measured fallback, pending-review queue, alerts, recovery objectives and manual procedure |
| Reporting deadline missed | Regulatory/LEA escalation failure | Event-driven deadline register, accountable owner, reminders, submission connector, receipt reconciliation and escalation |
| Cost and latency | Queue delays and unbounded API spend | Separate fast decision path from optional RAG, token/top-k limits, timeouts, caching, budgets and p95/p99 cost/latency dashboards |
| Graph overreach or bias | Innocent accounts associated by shared attributes | Provenance/time-window display, explainable link type, bounded ego graph, analyst review and fairness/impact analysis |

Configured thresholds, false-hold settings and reward weights are development parameters. The ₹50,000 supervisor trigger and ₹5 lakh/0.90 demo logic are internal scenario choices; they must not be represented as RBI limits. The results document reports PR-AUC 1.0 for a test set with six fraud examples; that is weak evidence and needs repeated larger validation, confidence intervals and leakage review. The reported sub-millisecond latency likewise needs a reproducible benchmark environment and workload specification.

## Recommended judge walkthrough

1. Start at Live payments and compare an allow, challenge and hold; explain these are seeded scenarios.
2. Open Priya's hold and show payment amount, 0.94 scenario score, plain-language reasons and matching case ID.
3. Open the ego graph; explain node IDs, risk indicators, mule-ring borders, payment edge amount/time and bounded account neighborhood.
4. Open Policy and show source-linked clause summaries beside separately labeled internal rules.
5. Open the RAG page and ask a narrow question. Expand the retrieval, correction, rerank, generation and citation-validation stages. Explain an abstention means evidence was insufficient.
6. Show supervisor queue only when a legitimate release recommendation triggers the configured internal gate. Explain compliance/reporting follows a confirmed/reportable outcome and is draft-only here; Fraud Head sees oversight metrics.
7. Show audit trail to explain actor as the human reviewer or named service that performed the event, with the full event payload available.

## Source references

1. [RBI Master Direction: Fraud Risk Management in Commercial Banks (2024)](https://systemhealth.rbi.org.in/Scripts/BS_ViewMasDirections.aspx_id%3D12702%281%29.html) — verify paragraph text and applicability against the official current RBI publication before relying on a clause.
2. [RBI press release announcing the 2024 Directions](https://systemhealth.rbi.org.in/Scripts/FS_PressRelease.aspx_prid%3D58294%26fn%3D14.html).
3. [CERT-In Directions under section 70B, 28 April 2022 (PDF)](https://www.cert-in.org.in/PDF/CERT-In_Directions_70B_28.04.2022.pdf).
4. [Digital Personal Data Protection Act 2023 (MeitY PDF)](https://www.meity.gov.in/writereaddata/files/Digital%20Personal%20Data%20Protection%20Act%202023.pdf); [Digital Personal Data Protection Rules 2025](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025%3B); [commencement notification](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf).
5. [OWASP Application Security Verification Standard](https://asvs.owasp.org/) — version 5.0.0 is the current stable baseline referenced for this review.

## Conclusion

The current evidence best supports **a functional research prototype with a documented and standards-aware design**. It does not support describing FraudSense as connected to live payment data, as using active GAT/DQN scoring in the UI, as an operational regulatory reporting system, or as legally compliant. Those are explicit implementation and approval gaps for the next project stage.


