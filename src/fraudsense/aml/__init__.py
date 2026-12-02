"""
FraudSense relational fraud pipeline on the IBM "Transactions for Anti-Money
Laundering" (AMLworld HI-Small) dataset.

Modules:
    data      - download-free loading, INR normalisation, ground-truth pattern join
    features  - causal (no-lookahead) transaction and relational features
    gnn       - snapshot graph builder + 2-layer, 4-head GAT edge classifier
    patterns  - structural pattern detectors (cycle/ring, fan-in/out, burst, ...)
    explain   - plain-language reasons for every flagged transaction
    serving   - model bundle used by the API fast path
"""
