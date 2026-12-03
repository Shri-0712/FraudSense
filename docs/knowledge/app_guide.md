# FraudSense application guide

This guide is the knowledge base the FraudSense assistant answers from. Each "##" section is one
retrievable passage. Exact model metrics are generated from reports/model_metrics.json at index time.

## What FraudSense does
FraudSense scores every payment between bank accounts for money-laundering risk. It reads the payment and the account graph around it, produces a calibrated probability of laundering, wraps it in a conformal prediction set, and routes the payment to ALLOW, CHALLENGE or HOLD_FOR_REVIEW. Held payments open a case for an analyst with plain-language reasons, the account graph, detected money-movement patterns and the relevant policy clauses.

## Data used by the application
The application uses the IBM AMLworld HI-Small dataset (Altman et al., NeurIPS 2023), a public synthetic dataset of bank transfers with laundering labels and ground-truth laundering pattern annotations. FraudSense uses 1 to 10 September 2022: training on 1 to 6 September, tuning on 7 and 8 September, and reporting results on 9 and 10 September, which the model never saw. Amounts are converted to INR at fixed approximate rates. Accounts are identified as bank-account, for example 21749-801F05EF0. The data is synthetic; no real customers are involved.

## Roles and modules
The fraud analyst sees Live payments, Cases, Case detail, Graph, Patterns, Policy and Audit trail, reviews held payments and records decisions citing a policy clause. The supervisor sees the Approval queue, Case detail, Graph and Audit trail, and approves or returns proposed releases of high-value holds. The compliance officer sees Reporting checklists, Policy, Patterns and Audit trail. The fraud head sees Dashboard, Model, Patterns, Graph and Audit trail. Switch role with the Role selector at the top right.

## Live payments page
The Live payments page shows key figures, a payment stream that replays the held-out 9 and 10 September payments in time order with the model's real decisions over a WebSocket, a Score a payment form, the highest-risk held payments and counts of detected patterns. The Score a payment form takes a payer account, payee account, amount, currency and payment format; features are computed live from account history in the database, then the full model, calibration, conformal set and router run. If Save to database is ticked, the payment is stored, streamed and, if held, opens a case.

## Graph explorer
The Graph explorer shows the account graph around one or more payments, an account or a detected pattern. Nodes are accounts and edges are individual payments coloured by calibrated risk band: high, elevated, low, or grey for unscored history. The white edges are the payments you asked about. A node's ring colour is the highest risk of any payment touching it; dashed rings are high-volume hub accounts whose history is truncated. Click a node to see the account profile and use Expand neighbours to load more of the graph; click an edge to see that payment's full reasoning. Selecting a detected pattern pins its accounts into the pattern's shape. Play payments in time order replays the payments chronologically, and the hourly histogram shows bursts. Use hops 1 or 2 and a time window of 24 hours, 72 hours or 7 days.

## Decision flow view
The Decision flow view shows how one payment travelled through every FraudSense module, like a workflow diagram: payment received, feature store, graph snapshot and GAT encoder, gradient-boosted risk head, ensemble, calibration, conformal prediction set, cost-aware router, policy gate, and the final ALLOW, CHALLENGE or HOLD block, with pattern detection, explanation and policy retrieval as side branches. Each node shows the actual values computed for that payment. The path taken is highlighted: green for allow, amber for challenge and red for hold; branches not taken are dimmed. Open it from a case, a payment in the graph, or the Decision flow page.

## Cases and the case workflow
Every payment the router holds opens a case in state OPENED. The analyst reviews the reasons, graph, payer and payee history, policy clauses and audit trail, then records an outcome with a reason and a policy clause: Confirm laundering or fraud and Attempted fraud move the case to DECIDED_FRAUD; Legitimate, release payment moves it to DECIDED_LEGITIMATE; Need more information moves it to ASSIGNED. If the held amount is ₹50,000 or more, a release goes to PENDING_SUPERVISOR instead, and the supervisor approves (DECIDED_LEGITIMATE) or returns it to the analyst (ASSIGNED). Every decision is written to the append-only audit log.

## Supervisor approval gate
Releasing a held payment of ₹50,000 or more requires supervisor approval under internal rule FS-RULE-SUP-01. This is a FraudSense design rule, not an RBI threshold. The ₹50,000 amount is not used to force challenges, because more than half of all payments in the dataset exceed it.

## Reporting checklists
The Reporting checklists page lists cases decided as fraud and shows draft CPFIR and FMR checklists for the compliance officer. They organise case information and cite the relevant clauses. Nothing is submitted to a regulator.

## Audit trail
The Audit trail page shows the append-only audit log written by the API: PAYMENT_SCORED for every scored payment, CASE_OPENED when a hold opens a case, ANALYST_DECISION and SUPERVISOR_DECISION for case decisions, each with the model version and details.

## How a payment is scored
Scoring runs in this order. First, 30 causal features are computed from the payment and strictly earlier payments. Second, the GAT encoder provides embeddings for the payer and payee accounts from the latest hourly graph snapshot. Third, a gradient-boosted tree model scores the 30 features and the GAT edge head scores the two embeddings plus 50 payment features. Fourth, the two scores are combined in an ensemble with weight 0.25 on the GAT and 0.75 on the trees and calibrated with Platt scaling into a probability. Fifth, the conformal step turns the probability into a prediction set. Sixth, the router chooses ALLOW, CHALLENGE or HOLD_FOR_REVIEW. Seventh, the policy gate adds rules such as the supervisor gate.

## Features the model uses
The model uses 30 features computed only from strictly earlier payments, so there is no look-ahead. Payment features: amount (log INR), round amount, currency mismatch, cross-bank, self-transfer, hour, weekday, payment format and currency. Payer history: payer's payments in the previous hour and 24 hours, payer's 24-hour outflow, total prior payments, amount relative to the payer's average payment, minutes since the payer's previous payment, and share of the payer's payments using this format. Relational features: payee receipts in the previous hour and 24 hours, payee 24-hour inflow, payee total receipts, payee onward payments in 24 hours, payer receipts and inflow in 24 hours, pass-through ratio, first-ever payment on this pair, prior payments on the pair, new distinct senders to the payee in 24 hours (fan-in), new distinct payees of the payer in 24 hours (fan-out), minutes since the payee last received funds, and amount relative to the payee's average receipt.

## GAT graph encoder
The GAT is a two-layer graph attention network with 4 heads of 16 dimensions, giving 64-dimensional account embeddings. Nodes are accounts with 24 activity features; edges are account pairs with 5 edge features. It is trained on 6-hour windows and refreshed hourly at inference, so an account's embedding reflects who it transacted with up to the last snapshot. An MLP edge head scores a payment from the payer embedding, payee embedding, their product and 50 payment features. The GAT model has 50,625 parameters.

## Cold start
An account that is not yet in the graph snapshot has no embedding. For such a payment the score falls back to the gradient-boosted model alone and the reasons say cold start. Payments scored live between two new accounts are cold-start payments.

## Gradient-boosted risk head and baseline
The tree model is scikit-learn's HistGradientBoostingClassifier trained on the 30 features, with legitimate training rows downsampled to 25 percent. A second tree model trained on only the 16 payment and payer-history features, without counterparty or graph information, is kept as the no-graph baseline for comparison.

## Calibration
Raw model scores are turned into probabilities with Platt scaling (a temperature and a bias) fitted on 7 September. A calibrated risk of 0.30 means that among payments with that score, about 30 percent were laundering on held-out days.

## Conformal prediction sets
FraudSense uses class-conditional (Mondrian) split conformal prediction at 90 percent target coverage, calibrated on 7 and 8 September. Each payment gets a prediction set: {LEGIT} when fraud is not plausible, {FRAUD} when legitimate is not plausible, both when ambiguous, or empty when the payment looks unlike calibrated examples of either class. FRAUD is in the set when the calibrated risk is at or above the challenge threshold; LEGIT is in the set when the risk is at or below the legitimate threshold.

## Router and expected payoff
The router allows a payment only when its conformal set is {LEGIT}. Otherwise it challenges, and upgrades to HOLD_FOR_REVIEW when the risk is at or above the hold threshold and holding has a higher expected payoff than challenging. Expected payoff for a probability p and amount A: ALLOW loses p times A; CHALLENGE costs (1 minus p) times 5 for customer friction plus p times 0.2 times A for fraud that still gets through; HOLD gains p times (0.9 times A minus 150 analyst cost) and loses (1 minus p) times (300 plus 0.01 times A) for a false hold. The hold threshold was chosen on 8 September to maximise payoff while holding at most 0.5 percent of legitimate payments.

## What ALLOW, CHALLENGE and HOLD mean
ALLOW lets the payment through without friction. CHALLENGE sends the payer a step-up verification; in this prototype it is simulated, and a challenge that is not answered within 5 minutes escalates to HOLD_FOR_REVIEW (FS-RULE-FAILSAFE-01). HOLD_FOR_REVIEW stops the payment and opens a case for an analyst. A hold needs a case record (FS-RULE-CASE-01).

## Risk bands
HIGH means the calibrated risk is at or above the hold threshold. ELEVATED means it is at or above the challenge threshold, so FRAUD is in the conformal set, but below the hold threshold. LOW means it is below the challenge threshold. UNSCORED marks historical payments shown for context that were not scored.

## How reasons are produced
Each flagged payment's reasons come from occlusion on the deployed model: for each of 9 feature groups, and for the network position given by the GAT embeddings, the group is replaced by its typical legitimate value and the drop in calibrated risk is measured. Groups that raised risk the most are listed as drivers with a plain-language description of the actual values, groups that lowered it as mitigating factors. Detected patterns around the payment and the policy clauses linked to the drivers are added. The feature groups are payment format, amount profile, currency and bank routing, first-time payee, payer velocity, payee fan-in, payer fan-out, pass-through (mule) behaviour, timing and network position.

## Why attribution points can add up to more than 100
Each attribution is measured separately: one group is replaced while all others keep their real values. For a payment with very high risk, removing any single strong signal can drop the risk a lot, so the separate drops can sum to more than the total risk. They show which signals matter, not a split of the score.

## Money-movement patterns
FraudSense runs rule-based detectors on the account graph around each scored payment within a 72-hour window. Cycle or ring: funds leave an account and return to it through a time-ordered ring. Fan-out: one account pays many distinct one-off recipients (dispersal). Fan-in: many distinct one-off senders pay one account (collection or mule). Scatter-gather: a source splits funds across intermediaries that all pay one sink. Gather-scatter: a hub collects from many senders then redistributes to many recipients. Layering chain: funds hop through a time-ordered chain of low-activity accounts. Burst: an account's payment rate spikes far above its own previous-day baseline. Rapid pass-through: an account forwards almost the same amount within hours of receiving it.

## How reliable the pattern detectors are
The detectors were validated against the dataset's ground-truth laundering pattern annotations and against a random sample of legitimate payments. They catch roughly half to three quarters of labelled laundering attempts of their type, and some detectors also fire on a few percent of legitimate payments. Patterns are therefore evidence for the analyst, not a verdict; the risk score comes from the model.

## Policy assistant and retrieval pipeline
The assistant answers questions about policy, the application, the data and the payment you are looking at. A router classifies each question. Policy and application questions go through the document path: query expansion, hybrid retrieval with dense vector search and BM25 keyword search, reciprocal rank fusion, cross-encoder re-ranking, and a CRAG relevance grade that reformulates and retries when retrieval is poor. Data questions go through the structured path: schema linking, SQL generation, and safe read-only execution. Answers are generated with citations, checked by a self-critique step that removes unsupported sentences, passed through guardrails, and cached. Without an external language model, generation is extractive: the assistant quotes and combines the most relevant retrieved sentences rather than writing free text.

## Policy corpus
The policy corpus contains paragraph-referenced summaries of the RBI Master Directions on Fraud Risk Management in Commercial Banks and All India Financial Institutions (15 July 2024), cited as MD-<paragraph>, and FraudSense internal rules cited as FS-RULE-*. Summaries are not legal text or legal advice and need compliance review.

## Safety boundary
FraudSense is a research prototype on synthetic data. It does not contact customers, banks or regulators. CPFIR and FMR outputs are local draft checklists. Challenges are simulated. Ground-truth labels are stored only for evaluation, shown as such, and never used by the model at scoring time. The assistant uses read-only database access, allowlisted tables and bounded queries.

## Glossary
PR-AUC: area under the precision-recall curve; the meaningful ranking metric when laundering is rare. ROC-AUC: probability that a random laundering payment scores above a random legitimate one. Recall at 1 percent FPR: share of laundering caught when 1 percent of legitimate payments are flagged. Conformal coverage: share of payments whose prediction set contains the true label. Occlusion: measuring a signal's effect by replacing it with a typical value. Mule account: an account used to receive and pass on illicit funds. EWS: early warning signals. RFA: red-flagged account. FMR: Fraud Monitoring Return. CPFIR: Central Payments Fraud Information Registry. LEA: law enforcement agency. SCBMF: Special Committee of the Board for Monitoring and Follow-up of cases of Frauds.
