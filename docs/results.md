# FraudSense results (IBM AMLworld HI-Small)

Model `fraudsense-20261203-0049`. Every number on this page comes from `reports/model_metrics.json`
and `reports/pattern_validation.json`, produced by `scripts/train_models.py` and
`scripts/validate_patterns.py`. Test = 9–10 Sept 2022: 862,792 payments, 956 laundering (0.11 %).
Nothing on these days was used for fitting or for choosing thresholds.

## 1. Ranking quality

| Model | ROC-AUC | PR-AUC | Recall @ 0.1 % FPR | Recall @ 1 % FPR | Brier |
|---|---|---|---|---|---|
| GBDT, payment + payer history only (no graph) | 0.9754 | 0.277 | 0.338 | 0.637 | 0.000921 |
| GBDT + 14 relational features | 0.9834 | 0.461 | 0.507 | 0.731 | 0.000768 |
| GAT alone (64-d embeddings + MLP head) | 0.9829 | 0.242 | 0.326 | 0.701 | 0.000959 |
| **Ensemble 0.25 × GAT + 0.75 × GBDT (deployed)** | **0.9846** | **0.486** | **0.520** | **0.762** | **0.000753** |

A random model scores PR-AUC ≈ 0.001 here. Graph information lifts PR-AUC from 0.277 to 0.486 (+75 %),
and the GAT adds to the relational GBDT (0.461 → 0.486). The ensemble weight was chosen on 7 Sept only.

## 2. Confidence: calibration and conformal sets

Platt calibration was fitted on 7 Sept. Class-conditional split conformal (α = 0.10) was calibrated on 7–8 Sept.

| | Test |
|---|---|
| Laundering payments whose set contains FRAUD | 91.4 % |
| Legitimate payments whose set contains LEGIT | 89.4 % |
| Single-label sets / their accuracy | 96.5 % / 92.7 % |
| Empty sets (routed to CHALLENGE) | 3.5 % |

Both classes are close to the 90 % target, so the conformal guarantee holds on unseen days.

## 3. Routing decisions (same payoff parameters for every row)

| Policy | Laundering held | Held or challenged | Missed | Legit held | Legit challenged | Laundered value held | Net payoff / 10k payments |
|---|---|---|---|---|---|---|---|
| **FraudSense router** | **75.7 %** | **95.5 %** | **4.5 %** | 0.88 % | 9.7 % | **83.2 %** | **₹21.4 Cr** |
| Baseline GBDT, same hold volume | 63.1 % | 92.1 % | 8.0 % | 0.89 % | 9.7 % | 62.5 % | ₹11.9 Cr |
| GBDT + relational, same volume | 72.3 % | 94.8 % | 5.2 % | 0.88 % | 9.7 % | 52.1 % | ₹10.7 Cr |
| GAT alone, same volume | 68.4 % | 94.3 % | 5.8 % | 0.89 % | 9.7 % | 97.6 % | ₹26.2 Cr |
| Allow everything | 0 % | 0 % | 100 % | 0 % | 0 % | 0 % | −₹36.5 Cr |

Notes:
- The hold threshold (0.0167) was chosen on 8 Sept for at most 0.5 % of legitimate payments held.
  On the test days it held 0.88 %, so the false-hold rate drifted up on new data.
- GAT-alone holds more laundered *value* because it ranks very large payments higher. It catches
  fewer laundering payments by count. The router is amount-aware, so it captures much of that value too.
- Hold precision is 8.7 %: about 1 in 11 held payments is laundering, at a 0.11 % base rate.

## 4. By ground-truth laundering pattern (test)

| Pattern | Laundering payments | Held | Held or challenged |
|---|---|---|---|
| FAN-OUT | 65 | 100 % | 100 % |
| SCATTER-GATHER | 110 | 100 % | 100 % |
| FAN-IN | 57 | 96.5 % | 100 % |
| GATHER-SCATTER | 127 | 94.5 % | 100 % |
| RANDOM | 43 | 93.0 % | 100 % |
| CYCLE | 55 | 92.7 % | 100 % |
| BIPARTITE | 44 | 90.9 % | 100 % |
| STACK | 84 | 90.5 % | 100 % |
| Laundering with no pattern label | 371 | 45.0 % | 88.4 % |

## 5. Pattern detectors vs ground truth

| Ground-truth type | Attempts | Detected by matching detector | Any structure detected |
|---|---|---|---|
| CYCLE | 54 | 77.8 % | 88.9 % |
| FAN-OUT | 48 | 50.0 % | 79.2 % |
| FAN-IN | 40 | 55.0 % | 82.5 % |
| SCATTER-GATHER | 44 | 50.0 % | 95.5 % |
| GATHER-SCATTER | 51 | 49.0 % | 82.4 % |
| STACK | 40 | 52.5 % | 82.5 % |
| BIPARTITE | 45 | 42.2 % | 73.3 % |
| RANDOM | 41 | 78.0 % | 78.0 % |

On a random sample of 3,000 legitimate payments, the detectors fire at these rates: cycle 0.07 %,
scatter-gather 0.03 %, pass-through 1.3 %, burst 2.4 %, fan-in 3.6 %, layering 4.8 %, fan-out 5.8 %.
Any detector fires on 14 % of them. Patterns are evidence for the analyst; the risk score comes from the model.

## 6. Latency

Model inference is 2.5 ms at p50 and 4.4 ms at p99 per payment (CPU, cached node embeddings).
Through the API, live feature computation adds about 10 ms. Explanations (occlusion over 12
feature groups) add about 40 ms and run only when asked for.

## 7. Comparison with the Phase II presentation

| Deck claim | Status now |
|---|---|
| PaySim data, AUC 0.967 | Replaced by IBM AMLworld (graph-structured, with pattern labels). Test ROC-AUC 0.985, PR-AUC 0.486. |
| GAT risk head | Trained (50,625 parameters) and deployed in the ensemble. Alone it reaches ROC-AUC 0.983. |
| Conformal coverage 96.81 % | 91.4 % laundering and 89.4 % legitimate on unseen days, against a 90 % target. |
| Fast path 0.082 ms | 2.5 ms p50 for model inference. The earlier figure did not include a real model. |
| DQN policy | Not used. A transparent expected-payoff router with thresholds chosen on validation days replaced it. |
| "Always challenge ≥ ₹50,000" | Dropped as a routing rule because 54 % of payments exceed ₹50k. Kept as the supervisor gate for releasing a hold (FS-RULE-SUP-01). |
| 63 tests | 70 pass, 4 legacy loader tests skip without PaySim/IEEE files. |
