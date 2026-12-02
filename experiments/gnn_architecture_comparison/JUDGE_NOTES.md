# Judge notes: why compare these graph encoders?

## Question

Does learning how much to attend to each linked payment help identify fraud in FraudSense's transaction graph?

## Architectures

- **GCN:** mixes each event with a degree-normalized average of its graph neighbors.
- **GraphSAGE:** combines an event's own features with an aggregated neighbor representation; this experiment uses mean aggregation.
- **GAT:** computes learned attention weights over neighboring events, so not every shared-account or shared-device link must contribute equally.

All three were trained on the same 100-event sample, the same feature set, the same directed historical interaction graph and repeated stratified folds. The output charts compare accuracy, balanced accuracy, fraud recall and average precision, with a majority-class baseline.

## What we can claim

The project evaluates GAT because its attention mechanism is a plausible fit for heterogeneous account and device relationships. This run **does not show GAT winning on accuracy**:

| Model | Accuracy | Balanced accuracy | Fraud recall | Average precision |
|---|---:|---:|---:|---:|
| Majority-class baseline | 0.910 | 0.500 | 0.000 | 0.090 |
| GCN | **0.930 ± 0.010** | **0.928 ± 0.063** | 0.926 ± 0.128 | **0.456 ± 0.018** |
| GraphSAGE | 0.880 ± 0.026 | 0.667 ± 0.044 | 0.407 ± 0.128 | 0.390 ± 0.049 |
| GAT | 0.907 ± 0.006 | 0.915 ± 0.031 | **0.926 ± 0.064** | 0.455 ± 0.030 |

GAT's fraud recall matches GCN's mean in this exploratory run, and its average precision is close to GCN, but GCN has the highest accuracy, balanced accuracy and average precision. The difference is tiny on average precision and the sample has only nine synthetic positives. Therefore, **do not claim GAT was chosen because it was more accurate**. The defensible statement is that GAT remains a candidate because learned attention may model heterogeneous graph links; this benchmark does not prove it is the best architecture.

## Suggested 20-second explanation

“We compared GCN, GraphSAGE and GAT on 100 synthetic payment events using repeated stratified folds. GCN led this run on accuracy and balanced accuracy; GAT had similar average precision and the same mean fraud recall, but it did not beat GCN overall. We included GAT because attention can learn different weights for different graph neighbors. With only nine positive labels, this is exploratory, not enough to select a production model.”
